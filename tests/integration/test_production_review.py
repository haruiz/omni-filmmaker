"""Explicit versioned approval releases work and rejects stale owner commands."""

from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
    ProductionJob,
)
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    StaleExecution,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
)
from tests.integration.test_production_jobs import seed


@pytest.mark.anyio
async def test_approval_is_owner_version_bound_and_releases_lease(
    initialized_database: AsyncEngine,
) -> None:
    """Review survives reload, rejects foreign/stale writes, and enqueues only once."""
    owner, attempt, _, now = await seed(initialized_database)
    repo = ProductionLifecycle(initialized_database)
    lease = await ProductionQueue(initialized_database).claim("worker", now)
    assert lease
    context = await repo.prepare_dispatch(lease, now, "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now)
    context = await repo.bind_invocation(context, "invocation")
    with pytest.raises(StaleExecution, match="approval"):
        await repo.require_approval(context)
    await repo.capture_review(
        context, "interrupt-1", "A screenplay with <script>literal text</script>."
    )
    async with transaction(initialized_database) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row and row.status == "needs_approval" and row.finished_at is None
        project = row.project_id
        job = await db.get(ProductionJob, lease.job_id)
        assert job and job.status == "waiting" and job.lease_expires_at is None
    review = await ProductionLifecycle(initialized_database).review(
        owner, project, attempt
    )
    assert "<script>" in review["screenplay"]
    with pytest.raises(ApplicationError):
        await repo.decide(
            uuid4(),
            project,
            attempt,
            uuid4(),
            review["id"],
            review["version"],
            "approved",
            None,
        )
    with pytest.raises(ApplicationError):
        await repo.decide(
            owner, project, attempt, uuid4(), review["id"], 99, "approved", None
        )
    key = uuid4()
    await repo.decide(
        owner, project, attempt, key, review["id"], review["version"], "approved", None
    )
    await repo.decide(
        owner, project, attempt, key, review["id"], review["version"], "approved", None
    )
    async with transaction(initialized_database) as db:
        jobs = (
            await db.scalars(
                select(ProductionJob).where(
                    ProductionJob.attempt_id == attempt, ProductionJob.kind == "resume"
                )
            )
        ).all()
        assert len(jobs) == 1 and jobs[0].payload["interrupt_id"] == "interrupt-1"


@pytest.mark.anyio
async def test_lost_feedback_stream_requeues_only_saved_notes_under_new_fence(
    initialized_database: AsyncEngine,
) -> None:
    """Known feedback recovery retains the invocation and never replays the initial prompt."""
    from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
        now_utc,
    )

    owner, attempt, _, _ = await seed(initialized_database)
    repo, queue = (
        ProductionLifecycle(initialized_database),
        ProductionQueue(initialized_database),
    )
    lease = await queue.claim("worker", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "initial")
    await repo.claim_dispatch(context.dispatch_id, "initial", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    await repo.capture_review(context, "approval", "Saved screenplay")
    async with transaction(initialized_database) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row
        project = row.project_id
    review = await repo.review(owner, project, attempt)
    await repo.decide(
        owner,
        project,
        attempt,
        uuid4(),
        review["id"],
        review["version"],
        "revise",
        "Saved notes",
    )
    lease = await queue.claim("worker", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "no")
    await repo.claim_dispatch(context.dispatch_id, "no", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    await repo.recover_feedback(context, "persisted-feedback-interrupt")
    with pytest.raises(StaleExecution):
        await repo.checkpoint(context, now_utc(), "stale", "prepared", "digest")
    recovered = await queue.claim("new-worker", now_utc())
    assert (
        recovered and recovered.fence > lease.fence and recovered.job_id == lease.job_id
    )
    async with transaction(initialized_database) as db:
        job = await db.get(ProductionJob, recovered.job_id)
        assert job and job.payload["response"] == "Saved notes"
        assert job.payload["interrupt_id"] == "persisted-feedback-interrupt"
        row = await db.get(ProductionAttempt, attempt)
        assert row and row.invocation_id == "invocation" and row.finished_at is None
