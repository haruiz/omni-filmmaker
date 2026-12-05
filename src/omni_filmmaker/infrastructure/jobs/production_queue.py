"""Short-transaction PostgreSQL claims; external work never owns a DB session."""

from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.domain.production.entities import JobLease
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import ProductionJob


class ProductionQueue:
    """Lease jobs on engine; callers supply time and run heartbeat independently."""

    def __init__(self, engine: AsyncEngine) -> None:
        """Bind the queue to an async engine without opening a connection."""
        self.engine = engine

    async def claim(
        self, owner: str, now: datetime, seconds: int = 60, kinds: tuple[str, ...] = ("start", "resume", "reconcile")
    ) -> JobLease | None:
        """Claim one due queued job; expired execution is reconciled, never replayed."""
        if seconds <= 0 or not owner:
            raise ValueError("Invalid lease configuration")
        async with transaction(self.engine) as db:
            row = (
                await db.scalars(
                    select(ProductionJob)
                    .where(
                        ProductionJob.status == "queued",
                        ProductionJob.kind.in_(kinds),
                        ProductionJob.available_at <= now,
                    )
                    .order_by(ProductionJob.available_at, ProductionJob.id)
                    .with_for_update(skip_locked=True)
                    .limit(1)
                )
            ).first()
            if row is None:
                return None
            row.status = "leased"
            row.lease_owner = owner
            token = uuid4()
            row.lease_token = token
            row.fence += 1
            row.execution_count += 1
            row.heartbeat_at = now
            expiry = now + timedelta(seconds=seconds)
            row.lease_expires_at = expiry
            return JobLease(
                row.id,
                row.attempt_id,
                row.kind,
                owner,
                token,
                row.fence,
                expiry,
            )

    async def heartbeat(
        self, lease: JobLease, now: datetime, seconds: int = 60
    ) -> bool:
        """Extend a still-current lease; return false if expired or superseded."""
        async with transaction(self.engine) as db:
            row = await db.get(ProductionJob, lease.job_id, with_for_update=True)
            if row is None or not current(row, lease, now):
                return False
            row.heartbeat_at = now
            row.lease_expires_at = now + timedelta(seconds=seconds)
            return True

    async def release(
        self, lease: JobLease, now: datetime, waiting: bool = False
    ) -> bool:
        """Finish or pause a current job without cancelling external provider work."""
        async with transaction(self.engine) as db:
            row = await db.get(ProductionJob, lease.job_id, with_for_update=True)
            if row is None or not current(row, lease, now):
                return False
            row.status = "waiting" if waiting else "done"
            row.lease_expires_at = None
            return True


def current(row: ProductionJob, lease: JobLease, now: datetime) -> bool:
    """Return whether the locked row still grants this exact job/attempt lease."""
    return (
        row.status == "leased"
        and row.attempt_id == lease.attempt_id
        and row.lease_owner == lease.owner
        and row.lease_token == lease.token
        and row.fence == lease.fence
        and row.lease_expires_at is not None
        and row.lease_expires_at > now
    )
