"""Bounded read-only recovery; never resumes or creates a provider interaction."""

import asyncio
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from omni_filmmaker.domain.production.entities import JobLease
from omni_filmmaker.domain.production.results import ProviderObservation


class EvidenceRepository(Protocol):
    """Read operation identities and atomically append evidence under persisted fences."""

    async def pending_operations(self, attempt: UUID) -> tuple[str, ...]:
        """Return known nonterminal provider identifiers for a pending failed attempt."""
        ...

    async def reconcile(
        self,
        attempt_id: UUID,
        interval: int = 30,
        observations: tuple[ProviderObservation, ...] = (),
        lease: JobLease | None = None,
        notice_seconds: int = 1800,
    ) -> bool:
        """Persist current evidence and clear exclusion only when every operation is safe."""
        ...


class ProviderStatus(Protocol):
    """Read-only provider evidence capability; contains no generation method."""

    async def observe(self, identifier: str) -> ProviderObservation | None:
        """Return an authenticated status observation, or no evidence on failure."""
        ...


async def reconcile_production(
    repository: EvidenceRepository,
    provider: ProviderStatus,
    attempt: UUID,
    lease: JobLease | None = None,
    *,
    interval: int = 30,
    notice_seconds: int = 1800,
) -> bool:
    """Collect bounded observations outside transactions and submit one evidence pass."""
    identifiers = await repository.pending_operations(attempt)
    # Cap network work per pass; later passes can revisit unresolved records.
    observations = await asyncio.gather(*(provider.observe(i) for i in identifiers[:8]))
    return await repository.reconcile(
        attempt,
        interval=interval,
        notice_seconds=notice_seconds,
        lease=lease,
        observations=tuple(
            observation
            or ProviderObservation(identifier, "unavailable", datetime.now(UTC))
            for identifier, observation in zip(
                identifiers[:8], observations, strict=True
            )
        ),
    )
