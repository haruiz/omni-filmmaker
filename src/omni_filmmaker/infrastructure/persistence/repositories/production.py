"""Atomic execution fences and checkpoint mutations over owned async sessions."""

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.production.entities import (
    AttemptSummary,
    ExecutionContext,
    JobLease,
    ProductionSnapshot,
)
from omni_filmmaker.infrastructure.jobs.production_queue import current
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
    ProductionCheckpoint,
    ProductionCommand,
    ProductionJob,
    RuntimeDispatch,
)
from omni_filmmaker.infrastructure.persistence.models.projects import (
    ProjectRecord,
    ReferenceRecord,
)


class StaleExecution(ValueError):
    """Execution no longer has persisted authority to mutate production."""


async def locked_execution(
    db: AsyncSession, context: ExecutionContext, now: datetime
) -> tuple[ProductionAttempt, RuntimeDispatch]:
    """Lock and validate job then attempt then dispatch; callers retain the transaction."""
    job = await db.get(ProductionJob, context.job_id, with_for_update=True)
    if (
        job is None
        or job.status != "leased"
        or job.attempt_id != context.attempt_id
        or job.lease_owner != context.lease_owner
        or job.lease_token != context.lease_token
        or job.fence != context.fence
        or job.lease_expires_at is None
        or job.lease_expires_at <= now
    ):
        raise StaleExecution("Current production lease required")
    attempt = await db.get(ProductionAttempt, context.attempt_id, with_for_update=True)
    dispatch = await db.get(RuntimeDispatch, context.dispatch_id, with_for_update=True)
    if (
        attempt is None
        or dispatch is None
        or attempt.owner_id != context.owner_id
        or attempt.status not in {"queued", "processing", "needs_approval"}
        or dispatch.attempt_id != context.attempt_id
        or dispatch.job_id != context.job_id
        or dispatch.lease_token != context.lease_token
        or dispatch.fence != context.fence
        or dispatch.lease_owner != context.lease_owner
        or dispatch.owner_id != context.owner_id
        or dispatch.runtime_session_id != context.session_id
        or attempt.runtime_session_id != context.session_id
        or dispatch.expected_invocation_id != context.invocation_id
        or (
            attempt.invocation_id is not None
            and attempt.invocation_id != context.invocation_id
        )
        or dispatch.state != "started"
    ):
        raise StaleExecution("Matching active production dispatch required")
    return attempt, dispatch


class ProductionRepository:
    """Guard checkpoint writes by immutable dispatch identity and current database lease."""

    def __init__(self, engine: AsyncEngine) -> None:
        """Bind to engine; each operation owns a fresh transaction."""
        self.engine = engine

    async def start(
        self, owner: UUID, project_id: UUID, key: UUID, now: datetime
    ) -> tuple[AttemptSummary, bool]:
        """Atomically snapshot a valid owned project and enqueue once under its lock."""
        async with transaction(self.engine) as db:
            project = (
                await db.scalars(
                    select(ProjectRecord)
                    .where(
                        ProjectRecord.id == project_id,
                        ProjectRecord.owner_id == owner,
                        ProjectRecord.state == "draft",
                    )
                    .with_for_update()
                )
            ).first()
            if project is None:
                raise ApplicationError("not_found", "Project unavailable.")
            replay = (
                await db.scalars(
                    select(ProductionCommand).where(
                        ProductionCommand.owner_id == owner,
                        ProductionCommand.project_id == project_id,
                        ProductionCommand.operation == "start",
                        ProductionCommand.idempotency_key == key,
                    )
                )
            ).first()
            if replay:
                attempt = await db.get(ProductionAttempt, replay.attempt_id)
                assert attempt is not None
                return summary(attempt), False
            blocked = (
                await db.scalars(
                    select(ProductionAttempt).where(
                        ProductionAttempt.project_id == project_id,
                        ProductionAttempt.outcome_unresolved.is_(True),
                    )
                )
            ).first()
            if blocked:
                raise ApplicationError(
                    "production_outcome_unresolved",
                    "Previous generation outcome is still being checked.",
                )
            latest = (
                await db.get(ProductionAttempt, project.latest_production_attempt_id)
                if project.latest_production_attempt_id
                else None
            )
            if latest:
                if latest.status in {"queued", "processing", "needs_approval"}:
                    return summary(latest), False
                raise ApplicationError("conflict", "Use the existing attempt action.")
            reference = (
                await db.scalars(
                    select(ReferenceRecord).where(
                        ReferenceRecord.project_id == project_id,
                        ReferenceRecord.state == "attached",
                    )
                )
            ).first()
            if (
                reference is None
                or reference.object_key is None
                or reference.object_generation is None
            ):
                raise ApplicationError(
                    "image_unavailable", "Original reference is unavailable."
                )
            try:
                saved = ProductionSnapshot(
                    project.title,
                    project.description,
                    str(project.duration_seconds),
                    project.language,
                    project.video_type,
                    reference.id,
                    reference.bucket_name,
                    reference.object_key,
                    reference.object_generation,
                    reference.sha256,
                )
            except ValueError:
                raise ApplicationError(
                    "validation",
                    "Saved project settings are invalid. Check duration, language, and video type.",
                ) from None
            snapshot = json.loads(json.dumps(asdict(saved), default=str))
            digest = hashlib.sha256(
                json.dumps(snapshot, sort_keys=True).encode()
            ).hexdigest()
            identifier = uuid4()
            attempt = ProductionAttempt(
                id=identifier,
                project_id=project_id,
                owner_id=owner,
                snapshot=snapshot,
                snapshot_digest=digest,
                runtime_session_id=str(identifier),
                created_at=now,
                updated_at=now,
                status="queued",
                version=1,
                completed_chunks=0,
                retry_allowed=False,
                outcome_unresolved=False,
                reconciliation_status="none",
            )
            db.add(attempt)
            await db.flush()
            db.add(
                ProductionJob(
                    attempt_id=identifier,
                    kind="start",
                    command_key=f"start:{identifier}",
                    available_at=now,
                )
            )
            db.add(
                ProductionCommand(
                    owner_id=owner,
                    project_id=project_id,
                    attempt_id=identifier,
                    operation="start",
                    idempotency_key=key,
                    request_digest="{}",
                    response_status=202,
                    response_identifier=identifier,
                    created_at=now,
                )
            )
            project.latest_production_attempt_id = identifier
            return summary(attempt), True

    async def read(
        self, owner: UUID, project_id: UUID, attempt_id: UUID | None = None
    ) -> AttemptSummary | None:
        """Read only an owned project's current or explicitly selected attempt."""
        async with transaction(self.engine) as db:
            project = await db.get(ProjectRecord, project_id)
            if project is None or project.owner_id != owner or project.state != "draft":
                raise ApplicationError("not_found", "Project unavailable.")
            target = attempt_id or project.latest_production_attempt_id
            if target is None:
                return None
            row = await db.get(ProductionAttempt, target)
            if row is None or row.project_id != project_id or row.owner_id != owner:
                raise ApplicationError("not_found", "Production unavailable.")
            return summary(row)

    async def prepare_dispatch(
        self, lease: JobLease, now: datetime, request_digest: str
    ) -> ExecutionContext:
        """Persist a new request binding for current work before sending it to ADK."""
        async with transaction(self.engine) as db:
            job = await db.get(ProductionJob, lease.job_id, with_for_update=True)
            if job is None or not current(job, lease, now):
                raise StaleExecution("Current lease required for dispatch")
            attempt = await db.get(
                ProductionAttempt, lease.attempt_id, with_for_update=True
            )
            if attempt is None or attempt.status not in {
                "queued",
                "processing",
                "needs_approval",
            }:
                raise StaleExecution("Active attempt required for dispatch")
            existing = (
                await db.scalars(
                    select(RuntimeDispatch).where(
                        RuntimeDispatch.job_id == lease.job_id,
                        RuntimeDispatch.state.in_(["prepared", "started", "uncertain"]),
                    )
                )
            ).first()
            if existing is not None:
                raise StaleExecution(
                    "Existing dispatch must be reconciled before another run"
                )
            identifier = uuid4()
            db.add(
                RuntimeDispatch(
                    id=identifier,
                    attempt_id=attempt.id,
                    job_id=job.id,
                    lease_owner=lease.owner,
                    lease_token=lease.token,
                    fence=lease.fence,
                    app_name="production_workflow",
                    owner_id=attempt.owner_id,
                    runtime_session_id=attempt.runtime_session_id,
                    expected_invocation_id=attempt.invocation_id,
                    request_digest=request_digest,
                    state="prepared",
                    created_at=now,
                    updated_at=now,
                )
            )
            return ExecutionContext(
                attempt.id,
                job.id,
                identifier,
                attempt.owner_id,
                lease.owner,
                lease.token,
                lease.fence,
                attempt.runtime_session_id,
                attempt.invocation_id,
            )

    async def claim_dispatch(
        self, identifier: UUID, request_digest: str, now: datetime
    ) -> ExecutionContext:
        """Claim a bound dispatch once; duplicate and mismatched requests fail closed."""
        async with transaction(self.engine) as db:
            initial = await db.get(RuntimeDispatch, identifier)
            if initial is None:
                raise StaleExecution("Unknown dispatch")
            job_id, attempt_id = initial.job_id, initial.attempt_id
            job = await db.get(ProductionJob, job_id, with_for_update=True)
            attempt = await db.get(ProductionAttempt, attempt_id, with_for_update=True)
            row = await db.get(
                RuntimeDispatch,
                identifier,
                with_for_update=True,
                populate_existing=True,
            )
            if (
                row is None
                or job is None
                or attempt is None
                or row.state != "prepared"
                or row.request_digest != request_digest
                or job.status != "leased"
                or job.lease_token != row.lease_token
                or job.fence != row.fence
                or job.lease_owner != row.lease_owner
                or job.lease_expires_at is None
                or job.lease_expires_at <= now
                or attempt.owner_id != row.owner_id
                or attempt.runtime_session_id != row.runtime_session_id
                or attempt.invocation_id != row.expected_invocation_id
                or attempt.status not in {"queued", "processing", "needs_approval"}
            ):
                raise StaleExecution("Dispatch identity or current lease mismatch")
            row.state = "started"
            row.updated_at = now
            return ExecutionContext(
                attempt.id,
                job.id,
                row.id,
                attempt.owner_id,
                row.lease_owner,
                row.lease_token,
                row.fence,
                row.runtime_session_id,
                row.expected_invocation_id,
            )

    async def rejected_submission(
        self, context: ExecutionContext, operation: str, failure_code: str | None = None
    ) -> None:
        """Record explicit provider rejection without confusing it with unknown acceptance."""
        from omni_filmmaker.domain.production.failures import FAILURE_MESSAGES

        if failure_code is not None and failure_code not in FAILURE_MESSAGES:
            raise ValueError("Unknown public generation failure code")
        async with transaction(self.engine) as db:
            attempt, dispatch = await locked_execution(db, context, datetime.now(UTC))
            row = (
                await db.scalars(
                    select(ProductionCheckpoint)
                    .where(
                        ProductionCheckpoint.attempt_id == attempt.id,
                        ProductionCheckpoint.operation_key == operation,
                    )
                    .with_for_update()
                )
            ).one()
            if row.dispatch_id != dispatch.id or row.state != "prepared":
                raise StaleExecution(
                    "Submission rejection does not match prepared intent"
                )
            row.state = "observed"
            row.artifact_metadata = {"submission": "conclusively_rejected"}
            if failure_code:
                attempt.failure_code = failure_code
                attempt.failure_message = FAILURE_MESSAGES[failure_code]
            row.updated_at = datetime.now(UTC)
            attempt.version += 1
            attempt.updated_at = row.updated_at

    async def checkpoint(
        self,
        context: ExecutionContext,
        now: datetime,
        operation: str,
        state: str,
        request_digest: str,
        provider_operation_id: str | None = None,
    ) -> UUID:
        """Journal one operation atomically; reject stale context and replayed submission."""
        allowed = {
            "prepared": {"submitted", "uncertain"},
            "submitted": {"observed", "uncertain"},
            "observed": {"completed", "uncertain"},
            "completed": set(),
            "uncertain": set(),
        }
        async with transaction(self.engine) as db:
            attempt, dispatch = await locked_execution(db, context, now)
            row = (
                await db.scalars(
                    select(ProductionCheckpoint)
                    .where(
                        ProductionCheckpoint.attempt_id == attempt.id,
                        ProductionCheckpoint.operation_key == operation,
                    )
                    .with_for_update()
                )
            ).first()
            if row is None:
                if state != "prepared":
                    raise ValueError("Checkpoint intent must be prepared first")
                row = ProductionCheckpoint(
                    id=uuid4(),
                    attempt_id=attempt.id,
                    operation_key=operation,
                    dispatch_id=dispatch.id,
                    job_id=context.job_id,
                    fence=context.fence,
                    state=state,
                    request_digest=request_digest,
                    created_at=now,
                    updated_at=now,
                )
                db.add(row)
            else:
                if (
                    row.dispatch_id != dispatch.id
                    or row.fence != context.fence
                    or row.request_digest != request_digest
                    or state not in allowed[row.state]
                ):
                    raise StaleExecution("Checkpoint cannot be replayed or reassigned")
                row.state = state
                row.updated_at = now
                if provider_operation_id is not None:
                    row.provider_operation_id = provider_operation_id
            attempt.version += 1
            attempt.updated_at = now
            return row.id


def summary(row: ProductionAttempt) -> "AttemptSummary":
    """Map a loaded attempt to a detached application value without runtime internals."""
    return AttemptSummary(
        row.id,
        row.project_id,
        row.status,
        row.stage,
        row.version,
        row.created_at,
        row.updated_at,
        row.started_at,
        row.finished_at,
        row.completed_chunks,
        row.total_chunks,
        row.retry_allowed,
        row.outcome_unresolved,
        row.reconciliation_status,
        row.predecessor_id,
        row.reconciliation_checked_at,
        f"/projects/{row.project_id}/timeline" if row.status == "ready" else None,
    )
