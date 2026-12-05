"""PostgreSQL concurrency and stale-execution regression checks."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.accounts import UserRecord
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
    ProductionCheckpoint,
    ProductionJob,
    RuntimeDispatch,
)
from omni_filmmaker.infrastructure.persistence.models.projects import ProjectRecord
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    ProductionRepository,
    StaleExecution,
)


async def seed(engine: AsyncEngine) -> tuple[UUID, UUID, UUID, datetime]:
    """Create one complete project and queued attempt/job in the isolated schema."""
    now = datetime.now(UTC)
    owner, project, attempt, job = (uuid4() for _ in range(4))
    async with transaction(engine) as db:
        db.add(
            UserRecord(
                id=owner,
                email_normalized=f"{owner}@example.com",
                created_at=now,
                updated_at=now,
            )
        )
        await db.flush()
        db.add(
            ProjectRecord(
                id=project,
                owner_id=owner,
                title="Fixture",
                description="Story",
                duration_seconds=Decimal(9),
                language="English",
                video_type="narrative",
                bucket_name="fixture",
                prefix=f"projects/{project}/",
                state="draft",
                created_at=now,
                updated_at=now,
            )
        )
        await db.flush()
        db.add(
            ProductionAttempt(
                id=attempt,
                project_id=project,
                owner_id=owner,
                snapshot={"duration_text": "9"},
                snapshot_digest="fixture",
                runtime_session_id=str(attempt),
                created_at=now,
                updated_at=now,
            )
        )
        await db.flush()
        db.add(
            ProductionJob(
                id=job,
                attempt_id=attempt,
                kind="start",
                command_key=str(uuid4()),
                available_at=now,
            )
        )
    return owner, attempt, job, now


@pytest.mark.anyio
async def test_concurrent_claim_and_expired_lease(
    initialized_database: AsyncEngine,
) -> None:
    """Only one worker claims a job; expired lease cannot renew or be blindly replayed."""
    _, _, _, now = await seed(initialized_database)
    queue = ProductionQueue(initialized_database)
    results = await asyncio.gather(
        queue.claim("first", now), queue.claim("second", now)
    )
    assert sum(lease is not None for lease in results) == 1
    lease = next(lease for lease in results if lease)
    assert await queue.heartbeat(lease, now + timedelta(seconds=15))
    assert not await queue.heartbeat(lease, now + timedelta(seconds=100))
    assert await queue.claim("third", now + timedelta(seconds=100)) is None


@pytest.mark.anyio
async def test_checkpoint_rejects_changed_fence(
    initialized_database: AsyncEngine,
) -> None:
    """A stale dispatch cannot create or modify an operation after lease replacement."""
    owner, attempt, job, now = await seed(initialized_database)
    lease = await ProductionQueue(initialized_database).claim("worker", now)
    assert lease
    dispatch_id = uuid4()
    async with transaction(initialized_database) as db:
        db.add(
            RuntimeDispatch(
                id=dispatch_id,
                attempt_id=attempt,
                job_id=job,
                lease_owner=lease.owner,
                lease_token=lease.token,
                fence=lease.fence,
                app_name="production_workflow",
                owner_id=owner,
                runtime_session_id=str(attempt),
                expected_invocation_id="invocation",
                request_digest="request",
                state="started",
                created_at=now,
                updated_at=now,
            )
        )
    context = ExecutionContext(
        attempt,
        job,
        dispatch_id,
        owner,
        lease.owner,
        lease.token,
        lease.fence,
        str(attempt),
        "invocation",
    )
    repository = ProductionRepository(initialized_database)
    await repository.checkpoint(context, now, "chunk-1/generate", "prepared", "digest")
    with pytest.raises(StaleExecution):
        await repository.checkpoint(
            replace(context, fence=lease.fence + 1),
            now,
            "chunk-2/generate",
            "prepared",
            "digest",
        )
    async with transaction(initialized_database) as db:
        row = await db.get(ProductionJob, job)
        assert row
        row.fence += 1
        row.lease_token = uuid4()
    with pytest.raises(StaleExecution):
        await repository.checkpoint(
            context, now, "chunk-1/generate", "submitted", "digest", "provider-id"
        )
    async with transaction(initialized_database) as db:
        rows = (await db.scalars(select(ProductionCheckpoint))).all()
        assert len(rows) == 1 and rows[0].state == "prepared"


@pytest.mark.anyio
async def test_finish_timestamp_constraint(initialized_database: AsyncEngine) -> None:
    """A terminal transition cannot commit without its actual finish timestamp."""
    _, attempt, _, now = await seed(initialized_database)
    with pytest.raises(IntegrityError):
        async with transaction(initialized_database) as db:
            row = await db.get(ProductionAttempt, attempt)
            assert row
            row.status = "failed"
    async with transaction(initialized_database) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row and row.status == "queued"
        row.status = "failed"
        row.finished_at = now
        assert row.started_at is None


@pytest.mark.anyio
async def test_dispatch_claim_is_once(initialized_database: AsyncEngine) -> None:
    """Concurrent delivery of a persisted dispatch may enter the runtime only once."""
    _, _, _, now = await seed(initialized_database)
    queue = ProductionQueue(initialized_database)
    lease = await queue.claim("worker", now)
    assert lease
    repo = ProductionRepository(initialized_database)
    prepared = await repo.prepare_dispatch(lease, now, "body-digest")
    with pytest.raises(StaleExecution):
        await repo.claim_dispatch(prepared.dispatch_id, "different-body", now)
    results = await asyncio.gather(
        repo.claim_dispatch(prepared.dispatch_id, "body-digest", now),
        repo.claim_dispatch(prepared.dispatch_id, "body-digest", now),
        return_exceptions=True,
    )
    assert sum(isinstance(result, ExecutionContext) for result in results) == 1
    assert sum(isinstance(result, StaleExecution) for result in results) == 1
    with pytest.raises(StaleExecution):
        await repo.prepare_dispatch(lease, now, "body-digest")


@pytest.mark.anyio
async def test_atomic_start_snapshot_and_owner(
    initialized_database: AsyncEngine,
) -> None:
    """Two starts converge and preserve exact inputs; foreign reads fail closed."""
    from omni_filmmaker.domain.exceptions import ApplicationError
    from omni_filmmaker.infrastructure.persistence.models.projects import (
        ReferenceRecord,
    )

    owner, previous, job, now = await seed(initialized_database)
    async with transaction(initialized_database) as db:
        old = await db.get(ProductionAttempt, previous)
        assert old
        project_id = old.project_id
        existing_job = await db.get(ProductionJob, job)
        assert existing_job
        await db.delete(existing_job)
        await db.flush()
        await db.delete(old)
        db.add(
            ReferenceRecord(
                project_id=project_id,
                original_filename="reference.png",
                content_type="image/png",
                size_bytes=12,
                sha256="a" * 64,
                bucket_name="fixture",
                object_key=f"projects/{project_id}/reference.png",
                object_generation=1,
                state="attached",
            )
        )
    repo = ProductionRepository(initialized_database)
    results = await asyncio.gather(
        repo.start(owner, project_id, uuid4(), now),
        repo.start(owner, project_id, uuid4(), now),
    )
    assert results[0][0].id == results[1][0].id
    assert sum(created for _, created in results) == 1
    async with transaction(initialized_database) as db:
        row = await db.get(ProductionAttempt, results[0][0].id)
        assert row and row.snapshot["duration_text"] == "9"
        assert row.snapshot["language"] == "English"
        assert row.started_at is None and row.finished_at is None
        assert len((await db.scalars(select(ProductionJob))).all()) == 1
    with pytest.raises(ApplicationError, match="Project unavailable"):
        await repo.read(uuid4(), project_id)
