"""Real PostgreSQL evidence gates, immutable timestamps and explicit retry checks."""

from uuid import uuid4
from unittest.mock import Mock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
    ProductionJob,
    ReconciliationEvidence,
)
from omni_filmmaker.infrastructure.persistence.models.projects import ProjectRecord
from omni_filmmaker.infrastructure.persistence.repositories.production_recovery import (
    ProductionRecovery,
)
from tests.integration.test_production_jobs import seed


@pytest.mark.anyio
@pytest.mark.parametrize(
    "state,operation,resolved,observation",
    [
        ("prepared", None, False, None),
        ("submitted", "provider-1", False, None),
        ("submitted", "provider-1", False, "cancellation_requested"),
        ("submitted", "provider-1", True, "completed"),
        ("observed", "provider-1", True, None),
    ],
)
async def test_evidence_controls_retry(
    initialized_database: AsyncEngine,
    state: str,
    operation: str | None,
    resolved: bool,
    observation: str | None,
) -> None:
    """Unknown submissions remain blocked; proven completion and revoked authority resolve."""
    engine = initialized_database
    owner, attempt, _, now = await seed(engine)
    queue, repo = ProductionQueue(engine), ProductionRecovery(engine)
    lease = await queue.claim("worker", now)
    assert lease
    context = await repo.prepare_dispatch(lease, now, "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now)
    context = await repo.bind_invocation(context, "invocation")
    await repo.checkpoint(context, now, "video-1", "prepared", "digest")
    if state != "prepared":
        await repo.checkpoint(context, now, "video-1", "submitted", "digest", operation)
    if state == "observed":
        await repo.checkpoint(context, now, "video-1", "observed", "digest", operation)
    await repo.fail(context, True, "Checking generation outcome.")
    async with transaction(engine) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row
        times = row.started_at, row.finished_at
        project = await db.get(ProjectRecord, row.project_id)
        assert project
        project.latest_production_attempt_id = attempt
        project_id = project.id
    from omni_filmmaker.domain.production.results import ProviderObservation

    observations = (
        (ProviderObservation(operation, observation, now),)
        if observation and operation
        else ()
    )
    assert await repo.reconcile(attempt, observations=observations) is resolved
    async with transaction(engine) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row and row.status == "failed"
        assert (row.started_at, row.finished_at) == times
        assert row.retry_allowed is resolved
        assert row.outcome_unresolved is not resolved
        assert (await db.scalars(select(ReconciliationEvidence))).all()
    if not resolved:
        with pytest.raises(ApplicationError, match="Previous generation"):
            await repo.retry(owner, project_id, attempt, uuid4())
        with pytest.raises(ApplicationError, match="unavailable"):
            await repo.retry(uuid4(), project_id, attempt, uuid4(), True)
        key = uuid4()
        new, created = await repo.retry(owner, project_id, attempt, key, True)
        replay, duplicate = await repo.retry(owner, project_id, attempt, key, True)
        assert created and not duplicate and new.id == replay.id
        async with transaction(engine) as db:
            row = await db.get(ProductionAttempt, attempt)
            assert row and (row.started_at, row.finished_at) == times
            assert "remains unknown" in row.failure_message
            evidence = (await db.scalars(select(ReconciliationEvidence).where(
                ReconciliationEvidence.observed_outcome == "duplicate_risk_accepted"
            ))).all()
            assert len(evidence) == 1 and evidence[0].source_identifier == f"owner:{owner}"
        return
    key = uuid4()
    new, created = await repo.retry(owner, project_id, attempt, key)
    replay, duplicate = await repo.retry(owner, project_id, attempt, key)
    assert created and not duplicate and new.id == replay.id
    assert new.started_at is None and new.finished_at is None
    async with transaction(engine) as db:
        old = await db.get(ProductionAttempt, attempt)
        successor = await db.get(ProductionAttempt, new.id)
        assert old and successor and old.snapshot == successor.snapshot
        assert (
            len(
                (
                    await db.scalars(
                        select(ProductionJob).where(ProductionJob.attempt_id == new.id)
                    )
                ).all()
            )
            == 1
        )


@pytest.mark.anyio
async def test_reconciliation_claim_and_terminal_provider_evidence(
    initialized_database: AsyncEngine,
) -> None:
    """Read-only reconcile work uses its own fence and terminal evidence permits retry."""
    from dataclasses import replace

    from omni_filmmaker.domain.production.results import ProviderObservation
    from omni_filmmaker.infrastructure.persistence.repositories.production import (
        StaleExecution,
    )
    from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
        now_utc,
    )

    _, attempt, _, _ = await seed(initialized_database)
    repo, queue = (
        ProductionRecovery(initialized_database),
        ProductionQueue(initialized_database),
    )
    lease = await queue.claim("worker", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    await repo.checkpoint(context, now_utc(), "operation", "prepared", "digest")
    await repo.checkpoint(
        context, now_utc(), "operation", "submitted", "digest", "provider-1"
    )
    await repo.fail(context, True, "Checking outcome")
    await repo.enqueue_reconciliation(attempt)
    await repo.enqueue_reconciliation(attempt)
    recovery = await queue.claim("reconciler", now_utc(), kinds=("reconcile",))
    assert recovery
    assert await queue.claim("other", now_utc(), kinds=("reconcile",)) is None
    evidence = (ProviderObservation("provider-1", "completed", now_utc()),)
    with pytest.raises(StaleExecution):
        await repo.reconcile(
            attempt,
            observations=evidence,
            lease=replace(recovery, fence=recovery.fence + 1),
        )
    assert await repo.reconcile(attempt, observations=evidence, lease=recovery)
    assert await queue.release(recovery, now_utc())


@pytest.mark.anyio
async def test_bounded_checks_reach_later_operations_when_provider_is_unavailable(
    initialized_database: AsyncEngine,
) -> None:
    """A missing response stays unsafe and cannot starve later operations in the journal."""
    from omni_filmmaker.application.use_cases.reconcile_production import (
        reconcile_production,
    )
    from omni_filmmaker.domain.production.results import ProviderObservation
    from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
        now_utc,
    )

    _, attempt, _, _ = await seed(initialized_database)
    repo = ProductionRecovery(initialized_database)
    lease = await ProductionQueue(initialized_database).claim("worker", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    for index in range(10):
        operation = f"operation-{index}"
        await repo.checkpoint(context, now_utc(), operation, "prepared", "digest")
        await repo.checkpoint(
            context, now_utc(), operation, "submitted", "digest", operation
        )
    await repo.fail(context, True, "Checking outcome")
    checked: set[str] = set()

    class UnavailableProvider:
        """Record read attempts without manufacturing terminal evidence."""

        async def observe(self, identifier: str) -> ProviderObservation | None:
            """Return no evidence, representing a timeout or missing remote result."""
            checked.add(identifier)
            return None

    provider = UnavailableProvider()
    assert not await reconcile_production(repo, provider, attempt, interval=0)
    assert len(checked) == 8
    assert not await reconcile_production(repo, provider, attempt, interval=0)
    assert len(checked) == 10
    async with transaction(initialized_database) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row and row.outcome_unresolved and not row.retry_allowed


@pytest.mark.anyio
async def test_clear_failed_attempt_retains_history(initialized_database: AsyncEngine) -> None:
    """Clearing is owner-bound and cannot detach an active or unresolved attempt."""
    engine = initialized_database
    owner, attempt, _, now = await seed(engine)
    repo, queue = ProductionRecovery(engine), ProductionQueue(engine)
    storage = Mock()
    async with transaction(engine) as db:
        row = await db.get(ProductionAttempt, attempt)
        project_id = row.project_id
        project = await db.get(ProjectRecord, project_id)
        project.latest_production_attempt_id = attempt
    with pytest.raises(ApplicationError):
        await repo.clear_retry(owner, project_id, attempt, storage)
    lease = await queue.claim("worker", now)
    context = await repo.prepare_dispatch(lease, now, "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now)
    context = await repo.bind_invocation(context, "invocation")
    await repo.fail(context, True, "Checking outcome")
    with pytest.raises(ApplicationError):
        await repo.clear_retry(owner, project_id, attempt, storage)
    assert await repo.reconcile(attempt)
    with pytest.raises(ApplicationError):
        await repo.clear_retry(uuid4(), project_id, attempt, storage)
    from omni_filmmaker.infrastructure.persistence.models.production import ProductionAsset
    async with transaction(engine) as db:
        db.add(ProductionAsset(attempt_id=attempt,kind="movie",bucket="test",
            object_key="attempt/movie.mp4",object_generation=42,sha256="a"*64,
            size_bytes=100,content_type="video/mp4",verified_at=now))
    storage.delete.side_effect = RuntimeError("unavailable")
    with pytest.raises(ApplicationError, match="cleanup"):
        await repo.clear_retry(owner, project_id, attempt, storage)
    assert await repo.read(owner, project_id) is not None
    storage.delete.side_effect = None
    await repo.clear_retry(owner, project_id, attempt, storage)
    storage.delete.assert_called_with("test", "attempt/movie.mp4", 42)
    await repo.clear_retry(owner, project_id, attempt, storage)
    assert await repo.read(owner, project_id) is None
    async with transaction(engine) as db:
        assert not (await db.scalars(select(ProductionAsset))).all()
    async with transaction(engine) as db:
        assert await db.get(ProductionAttempt, attempt) is not None
        project = await db.get(ProjectRecord, project_id)
        assert project.latest_production_attempt_id is None
