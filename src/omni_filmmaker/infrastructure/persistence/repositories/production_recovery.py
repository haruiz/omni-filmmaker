"""Evidence-based failure reconciliation and explicit immutable-snapshot retries."""

import asyncio
import hashlib
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, select

from omni_filmmaker.application.ports.projects import ObjectStorage
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.production.entities import AttemptSummary, JobLease
from omni_filmmaker.domain.production.failures import FAILURE_MESSAGES
from omni_filmmaker.domain.production.results import ProviderObservation
from omni_filmmaker.infrastructure.jobs.production_queue import current
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAsset,
    ProductionChunk,
    ProductionAttempt,
    ProductionCheckpoint,
    ProductionCommand,
    ProductionJob,
    ReconciliationEvidence,
    RuntimeDispatch,
)
from omni_filmmaker.infrastructure.persistence.models.projects import ProjectRecord
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    StaleExecution,
    summary,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
    now_utc,
)


class ProductionRecovery(ProductionLifecycle):
    """Keep ambiguous submissions blocked; never infer safety from missing remote results."""

    async def enqueue_reconciliation(self, attempt_id: UUID) -> None:
        """Schedule one due read-only reconciliation job under the attempt lock."""
        async with transaction(self.engine) as db:
            row = await db.get(ProductionAttempt, attempt_id, with_for_update=True)
            now = now_utc()
            if (
                not row
                or row.reconciliation_status != "pending"
                or (
                    row.reconciliation_next_check_at
                    and row.reconciliation_next_check_at > now
                )
            ):
                return
            active = (
                await db.scalars(
                    select(ProductionJob).where(
                        ProductionJob.attempt_id == attempt_id,
                        ProductionJob.status.in_(["queued", "leased"]),
                    )
                )
            ).first()
            if active is None:
                db.add(
                    ProductionJob(
                        attempt_id=attempt_id,
                        kind="reconcile",
                        command_key=f"reconcile:{attempt_id}:{uuid4()}",
                        available_at=now,
                    )
                )

    async def pending_operations(self, attempt: UUID) -> tuple[str, ...]:
        """Read pending operation IDs after releasing database resources before network IO."""
        async with transaction(self.engine) as db:
            row = await db.get(ProductionAttempt, attempt)
            if (
                not row
                or row.reconciliation_status != "pending"
                or (
                    row.reconciliation_next_check_at
                    and row.reconciliation_next_check_at > now_utc()
                )
            ):
                return ()
            terminal = select(ReconciliationEvidence.source_identifier).where(
                ReconciliationEvidence.attempt_id == attempt,
                ReconciliationEvidence.source_kind == "provider",
                ReconciliationEvidence.observed_outcome.in_(
                    ["completed", "failed", "cancelled"]
                ),
            )
            last_observed = (
                select(func.max(ReconciliationEvidence.observed_at))
                .where(
                    ReconciliationEvidence.attempt_id == attempt,
                    ReconciliationEvidence.source_kind == "provider",
                    ReconciliationEvidence.source_identifier
                    == ProductionCheckpoint.provider_operation_id,
                )
                .correlate(ProductionCheckpoint)
                .scalar_subquery()
            )
            return tuple(
                value
                for value in (
                    await db.scalars(
                        select(ProductionCheckpoint.provider_operation_id)
                        .where(
                            ProductionCheckpoint.attempt_id == attempt,
                            ProductionCheckpoint.state.in_(
                                ["prepared", "submitted", "uncertain"]
                            ),
                            ProductionCheckpoint.provider_operation_id.is_not(None),
                            ProductionCheckpoint.provider_operation_id.not_in(terminal),
                        )
                        .order_by(
                            last_observed.asc().nulls_first(), ProductionCheckpoint.id
                        )
                    )
                ).all()
                if value is not None
            )

    async def reconcile(
        self,
        attempt_id: UUID,
        interval: int = 30,
        observations: tuple[ProviderObservation, ...] = (),
        lease: JobLease | None = None,
        notice_seconds: int = 1800,
    ) -> bool:
        """Record a bounded local evidence pass after execution authority is revoked.

        Every provider effect must have a durable prepared checkpoint before dispatch.
        Only observed/completed checkpoints prove provider completion. A prepared or
        submitted checkpoint stays unresolved even if its operation identifier is missing.
        Revoked jobs plus the failed-attempt fence exclude any new checkpoint/dispatch.
        """
        async with transaction(self.engine) as db:
            # Match execution lock order: jobs, then attempt, then dispatch/checkpoints.
            jobs = (
                await db.scalars(
                    select(ProductionJob)
                    .where(ProductionJob.attempt_id == attempt_id)
                    .with_for_update()
                )
            ).all()
            if lease is not None:
                active = next((j for j in jobs if j.id == lease.job_id), None)
                if (
                    active is None
                    or lease.kind != "reconcile"
                    or not current(active, lease, now_utc())
                ):
                    raise StaleExecution("Current reconciliation lease required")
            row = await db.get(ProductionAttempt, attempt_id, with_for_update=True)
            if (
                not row
                or row.status != "failed"
                or row.reconciliation_status != "pending"
            ):
                return False
            now = now_utc()
            if (
                row.reconciliation_next_check_at
                and row.reconciliation_next_check_at > now
            ):
                return False
            points = (
                await db.scalars(
                    select(ProductionCheckpoint).where(
                        ProductionCheckpoint.attempt_id == attempt_id
                    )
                )
            ).all()
            dispatches = (
                await db.scalars(
                    select(RuntimeDispatch).where(
                        RuntimeDispatch.attempt_id == attempt_id
                    )
                )
            ).all()
            revoked = all(
                j.status not in {"queued", "leased"}
                for j in jobs
                if j.kind != "reconcile"
            )
            # An empty journal is conclusive only with our dispatch/checkpoint protocol;
            # do not promote legacy or untracked execution with no dispatch record.
            proven = (
                await db.scalars(
                    select(ReconciliationEvidence.source_identifier).where(
                        ReconciliationEvidence.attempt_id == attempt_id,
                        ReconciliationEvidence.source_kind == "provider",
                        ReconciliationEvidence.observed_outcome.in_(
                            ["completed", "failed", "cancelled"]
                        ),
                    )
                )
            ).all()
            terminal_ids = set(proven) | {
                o.operation_id for o in observations if o.terminal
            }
            resolved = (
                revoked
                and bool(dispatches)
                and all(
                    (
                        (
                            p.state in {"observed", "completed"}
                            or p.provider_operation_id in terminal_ids
                        )
                        and bool(p.provider_operation_id)
                    )
                    or (
                        p.state == "observed"
                        and (p.artifact_metadata or {}).get("submission")
                        == "conclusively_rejected"
                    )
                    for p in points
                )
            )
            check = uuid4()
            records = [
                ("runtime", str(attempt_id), "fenced" if revoked else "active", None)
            ]
            records += [
                ("checkpoint", str(p.id), p.state, p.operation_key) for p in points
            ]
            records += [
                ("provider", o.operation_id, o.status, None)
                for o in observations
                if any(p.provider_operation_id == o.operation_id for p in points)
            ]
            for kind, identifier, outcome, operation in records:
                detail = "Persisted execution fence and durable submission journal inspected."
                db.add(
                    ReconciliationEvidence(
                        attempt_id=attempt_id,
                        check_id=check,
                        source_kind=kind,
                        source_identifier=identifier,
                        observed_outcome=outcome,
                        observed_at=now,
                        operation_key=operation,
                        detail=detail,
                        evidence_digest=hashlib.sha256(
                            f"{check}:{identifier}:{outcome}".encode()
                        ).hexdigest(),
                    )
                )
            row.reconciliation_checked_at = now
            row.reconciliation_next_check_at = (
                None if resolved else now + timedelta(seconds=interval)
            )
            row.updated_at = now
            row.version += 1
            if resolved:
                row.outcome_unresolved = False
                row.reconciliation_status = "resolved"
                row.reconciliation_resolved_at = now
                row.retry_allowed = True
                if row.failure_code not in FAILURE_MESSAGES:
                    row.failure_message = "Creation failed. The previous execution is safely stopped; you can retry."
            elif row.finished_at and now - row.finished_at >= timedelta(
                seconds=notice_seconds
            ):
                if row.failure_code not in FAILURE_MESSAGES:
                    row.failure_message = "The generation outcome is still unresolved. Checks continue; an operator may need to inspect the provider operation."
            # started_at and finished_at deliberately remain immutable.
            return resolved

    async def clear_retry(
        self, owner: UUID, project_id: UUID, attempt_id: UUID, storage: ObjectStorage
    ) -> None:
        """Delete recorded output generations before detaching a stopped attempt."""
        assets = await self._clear_state(owner, project_id, attempt_id, False)
        for bucket, key, generation in assets:
            try:
                await asyncio.to_thread(storage.delete, bucket, key, generation)
            except Exception as error:
                raise ApplicationError("storage_unavailable", "Video cleanup could not finish. Some files may already be deleted. Retry clearing to finish; the project has not been reset.") from error
        await self._clear_state(owner, project_id, attempt_id, True)

    async def _clear_state(
        self, owner: UUID, project_id: UUID, attempt_id: UUID, finalize: bool
    ) -> list[tuple[str, str, int]]:
        """Validate cleanup or commit it after storage deletion, preserving audit history."""
        async with transaction(self.engine) as db:
            project = await db.get(ProjectRecord, project_id, with_for_update=True)
            attempt = await db.get(ProductionAttempt, attempt_id)
            if not project or project.owner_id != owner or not attempt or attempt.project_id != project_id:
                raise ApplicationError("not_found", "Production unavailable.")
            if project.latest_production_attempt_id is None:
                return []
            if project.latest_production_attempt_id != attempt_id:
                raise ApplicationError("conflict", "Production changed. Refresh status before clearing.")
            blocked = (await db.scalars(select(ProductionAttempt).where(
                ProductionAttempt.project_id == project_id,
                (ProductionAttempt.outcome_unresolved.is_(True)) |
                (ProductionAttempt.status.in_(["queued", "processing", "needs_approval"])),
            ))).first()
            if blocked or attempt.status != "failed" or attempt.reconciliation_status != "resolved":
                raise ApplicationError("conflict", "Only a stopped, resolved failed attempt can be cleared. Wait for recovery or review retry options.")
            assets = (await db.scalars(select(ProductionAsset).where(
                ProductionAsset.attempt_id == attempt_id
            ))).all()
            inventory = [(a.bucket, a.object_key, a.object_generation) for a in assets]
            if not finalize:
                return inventory
            chunks = (await db.scalars(select(ProductionChunk).where(
                ProductionChunk.attempt_id == attempt_id
            ))).all()
            for chunk in chunks:
                chunk.asset_id = None
                chunk.status = "failed"
                chunk.error = "Generated output deleted by the owner."
            await db.execute(delete(ProductionAsset).where(ProductionAsset.attempt_id == attempt_id))
            attempt.completed_chunks = 0
            attempt.failure_message = "Generated outputs deleted by the owner."
            attempt.version += 1
            attempt.updated_at = now_utc()
            project.latest_production_attempt_id = None
            project.updated_at = max(now_utc(), project.updated_at + timedelta(microseconds=1))
            return inventory

    async def retry(
        self, owner: UUID, project_id: UUID, predecessor: UUID, key: UUID,
        acknowledge_duplicate_risk: bool = False
    ) -> tuple[AttemptSummary, bool]:
        """Create at most one explicitly requested successor from the original snapshot."""
        async with transaction(self.engine) as db:
            project = await db.get(ProjectRecord, project_id, with_for_update=True)
            # Lock jobs before the attempt, matching runtime/reconciliation lock order.
            jobs = (await db.scalars(
                select(ProductionJob).where(ProductionJob.attempt_id == predecessor).with_for_update()
            )).all()
            old = await db.get(ProductionAttempt, predecessor, with_for_update=True)
            if (
                not project
                or project.owner_id != owner
                or not old
                or old.project_id != project_id
            ):
                raise ApplicationError("not_found", "Production unavailable.")
            prior = (
                await db.scalars(
                    select(ProductionCommand).where(
                        ProductionCommand.owner_id == owner,
                        ProductionCommand.project_id == project_id,
                        ProductionCommand.operation == "retry",
                        ProductionCommand.idempotency_key == key,
                    )
                )
            ).first()
            if prior:
                if prior.request_digest != str(predecessor):
                    raise ApplicationError("conflict", "Command key was already used.")
                successor = await db.get(ProductionAttempt, prior.attempt_id)
                assert successor
                return summary(successor), False
            successor = (
                await db.scalars(
                    select(ProductionAttempt).where(
                        ProductionAttempt.predecessor_id == predecessor
                    )
                )
            ).first()
            if successor:
                return summary(successor), False
            if acknowledge_duplicate_risk and old.outcome_unresolved:
                if old.status != "failed" or project.latest_production_attempt_id != old.id:
                    raise ApplicationError("conflict", "This attempt cannot be retried.")
                if any(j.kind != "reconcile" and j.status in {"queued", "leased"} for j in jobs):
                    raise ApplicationError("conflict", "The previous execution is still active. Refresh status before retrying.")
                now, check = now_utc(), uuid4()
                # Resolve the owner's recovery decision, not the unknown remote outcome.
                # Keep checkpoints and assets unchanged as evidence of that uncertainty.
                db.add(ReconciliationEvidence(
                    attempt_id=old.id, check_id=check, source_kind="runtime",
                    source_identifier=f"owner:{owner}", observed_outcome="duplicate_risk_accepted",
                    observed_at=now, operation_key=None,
                    detail="Owner explicitly authorized a new full attempt despite an unknown provider outcome and possible duplicate charges. Existing chunks retained.",
                    evidence_digest=hashlib.sha256(f"{owner}:{old.id}:{key}:duplicate_risk_accepted".encode()).hexdigest(),
                ))
                old.outcome_unresolved = False
                old.reconciliation_status = "resolved"
                old.reconciliation_resolved_at = now
                old.reconciliation_next_check_at = None
                old.retry_allowed = True
                old.failure_message = "Provider outcome remains unknown. The owner accepted possible duplicate generation and charges and requested a new attempt. Saved chunks were retained."
                old.updated_at = now
                old.version += 1
                for job in jobs:
                    if job.kind == "reconcile" and job.status in {"queued", "leased"}:
                        job.status = "failed"
                        job.fence += 1
                        job.lease_token = None
                        job.lease_expires_at = None
                await db.flush()
            blocked = (
                await db.scalars(
                    select(ProductionAttempt).where(
                        ProductionAttempt.project_id == project_id,
                        ProductionAttempt.outcome_unresolved.is_(True),
                    )
                )
            ).first()
            if (
                blocked
                or old.outcome_unresolved
                or old.reconciliation_status != "resolved"
            ):
                raise ApplicationError(
                    "production_outcome_unresolved",
                    "Previous generation outcome is still being checked.",
                )
            if (
                old.status != "failed"
                or not old.retry_allowed
                or project.latest_production_attempt_id != old.id
            ):
                raise ApplicationError("conflict", "This attempt cannot be retried.")
            now, identifier = now_utc(), uuid4()
            new = ProductionAttempt(
                id=identifier,
                project_id=project_id,
                owner_id=owner,
                predecessor_id=old.id,
                snapshot=dict(old.snapshot),
                snapshot_digest=old.snapshot_digest,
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
            db.add(new)
            await db.flush()
            db.add(
                ProductionJob(
                    attempt_id=identifier,
                    kind="start",
                    command_key=f"retry:{identifier}",
                    available_at=now,
                )
            )
            db.add(
                ProductionCommand(
                    owner_id=owner,
                    project_id=project_id,
                    attempt_id=identifier,
                    operation="retry",
                    idempotency_key=key,
                    request_digest=str(predecessor),
                    response_status=202,
                    response_identifier=identifier,
                    created_at=now,
                )
            )
            project.latest_production_attempt_id = identifier
            return summary(new), True
