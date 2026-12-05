"""Persistence capabilities owned by production use cases."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from omni_filmmaker.domain.production.entities import (
    AttemptSummary,
    ExecutionContext,
    JobLease,
)


class ProductionCheckpointRepository(Protocol):
    """Atomic operation-journal mutations; stale authority must be rejected."""

    async def checkpoint(
        self,
        context: ExecutionContext,
        now: datetime,
        operation: str,
        state: str,
        request_digest: str,
        provider_operation_id: str | None = None,
    ) -> UUID:
        """Record intent/outcome under current lease; return checkpoint identity."""
        ...


class ProductionRepository(ProductionCheckpointRepository, Protocol):
    """Owned reads, atomic enqueue and one-time dispatch claims."""

    async def start(
        self, owner: UUID, project_id: UUID, key: UUID, now: datetime
    ) -> tuple[AttemptSummary, bool]:
        """Return the accepted/replayed attempt and whether it was newly created."""
        ...

    async def read(
        self, owner: UUID, project_id: UUID, attempt_id: UUID | None = None
    ) -> AttemptSummary | None:
        """Return owned status or None before production, rejecting foreign identities."""
        ...

    async def prepare_dispatch(
        self, lease: JobLease, now: datetime, request_digest: str
    ) -> ExecutionContext:
        """Record immutable dispatch authority before sending an external request."""
        ...

    async def claim_dispatch(
        self, identifier: UUID, request_digest: str, now: datetime
    ) -> ExecutionContext:
        """Return authority only for the first matching current dispatch claim."""
        ...
