"""Short-transaction production lifecycle adapter; external calls occur in use cases."""

import hashlib
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
    ProductionChunk,
    ProductionCommand,
    ProductionEvent,
    ProductionFallback,
    ProductionJob,
    RuntimeDispatch,
    ScreenplayRevision,
)
from omni_filmmaker.infrastructure.persistence.models.projects import (
    ProjectRecord,
    ReferenceRecord,
)
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    ProductionRepository,
    StaleExecution,
    locked_execution,
)


def now_utc() -> datetime:
    """Return current aware UTC time for runtime-owned mutations."""
    return datetime.now(UTC)


class ProductionLifecycle(ProductionRepository):
    """Persist owner commands and runtime results with distinct execution authorities."""

    async def bind_invocation(
        self, context: ExecutionContext, invocation: str
    ) -> ExecutionContext:
        """Bind a new ADK invocation once and record actual execution start."""
        async with transaction(self.engine) as db:
            current_dispatch = await db.get(RuntimeDispatch, context.dispatch_id)
            if (
                current_dispatch
                and context.invocation_id is None
                and current_dispatch.expected_invocation_id == invocation
            ):
                context = replace(context, invocation_id=invocation)
            attempt, dispatch = await locked_execution(db, context, now_utc())
            if attempt.invocation_id not in {
                None,
                invocation,
            } or dispatch.expected_invocation_id not in {None, invocation}:
                raise StaleExecution("Invocation mismatch")
            changed = (
                attempt.invocation_id is None
                or attempt.started_at is None
                or attempt.status == "queued"
            )
            attempt.invocation_id = invocation
            dispatch.expected_invocation_id = invocation
            if attempt.started_at is None:
                attempt.started_at = now_utc()
            attempt.status = "processing"
            attempt.stage = attempt.stage or "preparing"
            if changed:
                attempt.updated_at = now_utc()
                attempt.version += 1
        return replace(context, invocation_id=invocation)

    async def record_event(
        self, context: ExecutionContext, event_id: str, invocation: str, stage: str
    ) -> ExecutionContext:
        """Persist each runtime event identity once under the current execution fence."""
        context = await self.bind_invocation(context, invocation)
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            prior = (
                await db.scalars(
                    select(ProductionEvent).where(
                        ProductionEvent.attempt_id == attempt.id,
                        ProductionEvent.event_id == event_id,
                    )
                )
            ).first()
            if prior is None:
                db.add(
                    ProductionEvent(
                        attempt_id=attempt.id, event_id=event_id, created_at=now_utc()
                    )
                )
                attempt.last_event_id = event_id
                if stage in {"screenplay", "storyboard"}:
                    attempt.stage = stage
                attempt.version += 1
                attempt.updated_at = now_utc()
        return context

    async def execution_inputs(self, context: ExecutionContext) -> dict[str, Any]:
        """Return saved inputs and server-owned destinations only to validated execution."""
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            project = await db.get(ProjectRecord, attempt.project_id)
            assert project
            reference = await db.get(
                ReferenceRecord, UUID(attempt.snapshot["reference_id"])
            )
            if not reference:
                raise ValueError("Original reference record unavailable")
            return {
                "reference_content_type": reference.content_type,
                "snapshot": dict(attempt.snapshot),
                "project_id": project.id,
                "prefix": project.prefix,
                "bucket": project.bucket_name,
                "snapshot_digest": attempt.snapshot_digest,
            }

    async def close_turn(self, context: ExecutionContext) -> None:
        """Close a known completed runtime turn while retaining its job lease for feedback."""
        async with transaction(self.engine) as db:
            _, dispatch = await locked_execution(db, context, now_utc())
            dispatch.state = "closed"
            dispatch.updated_at = now_utc()

    async def recover_feedback(self, context: ExecutionContext, interrupt: str) -> None:
        """Queue only the persisted revision notes for a confirmed unanswered feedback interrupt."""
        async with transaction(self.engine) as db:
            attempt, dispatch = await locked_execution(db, context, now_utc())
            job = await db.get(ProductionJob, context.job_id)
            if (
                job is None
                or job.kind != "resume"
                or not job.payload.get("feedback")
                or not interrupt
            ):
                raise StaleExecution("Persisted revision feedback required")
            # The old dispatch is closed, never upgraded to the next claim's authority.
            dispatch.state, dispatch.updated_at = "closed", now_utc()
            job.payload = {
                **job.payload,
                "interrupt_id": interrupt,
                "response": job.payload["feedback"],
            }
            job.status, job.lease_expires_at, job.available_at = (
                "queued",
                None,
                now_utc(),
            )
            attempt.status, attempt.stage = "queued", "screenplay"
            attempt.version += 1
            attempt.updated_at = now_utc()

    async def require_approval(self, context: ExecutionContext) -> None:
        """Reject downstream effects unless the current snapshot has explicit approval."""
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            review = (
                await db.scalars(
                    select(ScreenplayRevision)
                    .where(ScreenplayRevision.attempt_id == attempt.id)
                    .order_by(ScreenplayRevision.version.desc())
                    .limit(1)
                )
            ).first()
            if (
                review is None
                or review.decision != "approved"
                or review.snapshot_digest != attempt.snapshot_digest
            ):
                raise StaleExecution("Current screenplay approval required")

    async def capture_review(
        self, context: ExecutionContext, interrupt_id: str, screenplay: str
    ) -> None:
        """Atomically persist a versioned review and release execution into owner waiting."""
        async with transaction(self.engine) as db:
            attempt, dispatch = await locked_execution(db, context, now_utc())
            existing = (
                await db.scalars(
                    select(ScreenplayRevision).where(
                        ScreenplayRevision.attempt_id == attempt.id,
                        ScreenplayRevision.interrupt_id == interrupt_id,
                    )
                )
            ).first()
            if existing:
                return
            version = (
                await db.scalar(
                    select(func.max(ScreenplayRevision.version)).where(
                        ScreenplayRevision.attempt_id == attempt.id
                    )
                )
                or 0
            ) + 1
            db.add(
                ScreenplayRevision(
                    attempt_id=attempt.id,
                    version=version,
                    screenplay=screenplay,
                    screenplay_digest=hashlib.sha256(screenplay.encode()).hexdigest(),
                    snapshot_digest=attempt.snapshot_digest,
                    interrupt_id=interrupt_id,
                    invocation_id=context.invocation_id or "",
                    created_at=now_utc(),
                )
            )
            attempt.status, attempt.stage = "needs_approval", "screenplay"
            attempt.version += 1
            attempt.updated_at = now_utc()
            dispatch.state = "closed"
            dispatch.updated_at = attempt.updated_at
            job = await db.get(ProductionJob, context.job_id)
            assert job
            job.status, job.lease_expires_at = "waiting", None

    async def review(self, owner: UUID, project: UUID, attempt: UUID) -> dict[str, Any]:
        """Return owner-visible current review; foreign attempts are indistinguishable."""
        await self.read(owner, project, attempt)
        async with transaction(self.engine) as db:
            row = (
                await db.scalars(
                    select(ScreenplayRevision)
                    .where(ScreenplayRevision.attempt_id == attempt)
                    .order_by(ScreenplayRevision.version.desc())
                    .limit(1)
                )
            ).first()
            if row is None:
                raise ApplicationError(
                    "conflict", "No screenplay is available for review."
                )
            return {
                "id": row.id,
                "attempt_id": attempt,
                "version": row.version,
                "screenplay": row.screenplay,
                "created_at": row.created_at,
                "decision": row.decision,
            }

    async def decide(
        self,
        owner: UUID,
        project_id: UUID,
        attempt_id: UUID,
        key: UUID,
        review_id: UUID,
        version: int,
        decision: str,
        feedback: str | None,
    ) -> bool:
        """Accept an owner decision once and enqueue the matching persisted interrupt."""
        import json

        digest = hashlib.sha256(
            json.dumps([str(review_id), version, decision, feedback]).encode()
        ).hexdigest()
        async with transaction(self.engine) as db:
            project = await db.get(ProjectRecord, project_id, with_for_update=True)
            attempt = await db.get(ProductionAttempt, attempt_id, with_for_update=True)
            if (
                not project
                or project.owner_id != owner
                or not attempt
                or attempt.project_id != project_id
            ):
                raise ApplicationError("not_found", "Production unavailable.")
            prior = (
                await db.scalars(
                    select(ProductionCommand).where(
                        ProductionCommand.owner_id == owner,
                        ProductionCommand.project_id == project_id,
                        ProductionCommand.operation == "review",
                        ProductionCommand.idempotency_key == key,
                    )
                )
            ).first()
            if prior:
                if prior.request_digest != digest:
                    raise ApplicationError("conflict", "Command key was already used.")
                return False
            row = await db.get(ScreenplayRevision, review_id, with_for_update=True)
            if (
                not row
                or row.attempt_id != attempt_id
                or row.version != version
                or row.decision != "pending"
                or attempt.status != "needs_approval"
            ):
                raise ApplicationError(
                    "conflict", "The screenplay has changed. Refresh the review."
                )
            row.decision, row.feedback, row.decision_owner_id, row.decision_at = (
                decision,
                feedback,
                owner,
                now_utc(),
            )
            db.add(
                ProductionJob(
                    attempt_id=attempt_id,
                    kind="resume",
                    command_key=f"review:{review_id}",
                    available_at=now_utc(),
                    payload={
                        "interrupt_id": row.interrupt_id,
                        "response": "yes" if decision == "approved" else "no",
                        "feedback": feedback,
                        "review_id": str(review_id),
                    },
                )
            )
            db.add(
                ProductionCommand(
                    owner_id=owner,
                    project_id=project_id,
                    attempt_id=attempt_id,
                    operation="review",
                    idempotency_key=key,
                    request_digest=digest,
                    response_status=202,
                    response_identifier=review_id,
                    created_at=now_utc(),
                )
            )
            attempt.status, attempt.stage = (
                "queued",
                "screenplay" if decision == "revise" else "storyboard",
            )
            attempt.version += 1
            attempt.updated_at = now_utc()
            return True

    async def detail(
        self, owner: UUID, project_id: UUID, attempt_id: UUID
    ) -> dict[str, Any]:
        """Return safe persisted detail including fallback notices even after failure."""
        from dataclasses import asdict

        base = await self.read(owner, project_id, attempt_id)
        assert base
        result = asdict(base)
        result["attempt_id"] = result.pop("id")
        async with transaction(self.engine) as db:
            row = await db.get(ProductionAttempt, attempt_id)
            assert row
            result["error"] = (
                {
                    "code": row.failure_code,
                    "message": row.failure_message,
                    "stage": row.failure_stage,
                    "chunk_id": row.failure_chunk_id,
                }
                if row.failure_code
                else None
            )
            result["reconciliation_checked_at"] = row.reconciliation_checked_at
            result["review_id"] = await db.scalar(
                select(ScreenplayRevision.id)
                .where(
                    ScreenplayRevision.attempt_id == attempt_id,
                    ScreenplayRevision.decision == "pending",
                )
                .limit(1)
            )
            sequences = {
                identifier: sequence
                for identifier, sequence in (
                    await db.execute(
                        select(ProductionChunk.id, ProductionChunk.sequence).where(
                            ProductionChunk.attempt_id == attempt_id
                        )
                    )
                ).all()
            }
            result["fallbacks"] = [
                {
                    "id": f.id,
                    "chunk_id": f.chunk_id,
                    "chunk_sequence": sequences[f.chunk_id],
                    "original_generation_path": f.original_generation_path,
                    "fallback_generation_path": f.fallback_generation_path,
                    "reason_code": f.reason_code,
                    "reason": f.reason,
                    "created_at": f.created_at,
                }
                for f in (
                    await db.scalars(
                        select(ProductionFallback)
                        .where(ProductionFallback.attempt_id == attempt_id)
                        .order_by(ProductionFallback.created_at)
                    )
                ).all()
            ]
            result["chunks"] = [
                {
                    "id": c.id,
                    "sequence": c.sequence,
                    "status": c.status,
                    "planned_duration_text": c.planned_duration_text,
                    "actual_duration_text": c.actual_duration_text,
                }
                for c in (
                    await db.scalars(
                        select(ProductionChunk)
                        .where(ProductionChunk.attempt_id == attempt_id)
                        .order_by(ProductionChunk.sequence)
                    )
                ).all()
            ]
        return result

    async def fail(
        self, context: ExecutionContext, unresolved: bool, message: str
    ) -> None:
        """Record a current failed execution without assuming an unknown remote call stopped."""
        from omni_filmmaker.domain.production.failures import FAILURE_MESSAGES

        async with transaction(self.engine) as db:
            attempt, dispatch = await locked_execution(db, context, now_utc())
            attempt.status = "failed"
            attempt.finished_at = now_utc()
            attempt.updated_at = now_utc()
            attempt.version += 1
            if attempt.failure_code not in FAILURE_MESSAGES:
                attempt.failure_code = (
                    "outcome_unresolved" if unresolved else "production_failed"
                )
                attempt.failure_message = message
            attempt.failure_stage = attempt.stage
            if attempt.failure_chunk_id:
                chunk = await db.get(
                    ProductionChunk, attempt.failure_chunk_id, with_for_update=True
                )
                if chunk and chunk.status != "ready":
                    chunk.status = "failed"
                    chunk.error = attempt.failure_message
            attempt.outcome_unresolved = unresolved
            attempt.reconciliation_status = "pending" if unresolved else "resolved"
            attempt.retry_allowed = not unresolved
            dispatch.state = "uncertain" if unresolved else "closed"
            dispatch.updated_at = attempt.updated_at
            job = await db.get(ProductionJob, context.job_id)
            assert job
            job.status = "failed"
            job.lease_expires_at = None

    async def summaries(
        self, owner: UUID, projects: list[UUID]
    ) -> dict[UUID, dict[str, Any]]:
        """Fetch one page of latest owned attempts in one bounded join, never per card."""
        from dataclasses import asdict

        from omni_filmmaker.infrastructure.persistence.repositories.production import (
            summary,
        )

        async with transaction(self.engine) as db:
            rows = (
                await db.scalars(
                    select(ProductionAttempt)
                    .join(
                        ProjectRecord,
                        ProjectRecord.latest_production_attempt_id
                        == ProductionAttempt.id,
                    )
                    .where(
                        ProjectRecord.owner_id == owner,
                        ProjectRecord.id.in_(projects[:100]),
                    )
                )
            ).all()
            result = {}
            for row in rows:
                value = asdict(summary(row))
                value["attempt_id"] = value.pop("id")
                result[row.project_id] = value
            return result
