"""Transactional project state transitions required by application use cases."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from omni_filmmaker.domain.projects.entities import (
    ImageDetails,
    ProjectInput,
    ProjectSnapshot,
)


class ProjectPersistence(Protocol):
    """Short, atomic persistence operations; cloud I/O happens between transactions."""

    async def reserve(
        self,
        owner: UUID,
        key: UUID,
        digest: str,
        value: ProjectInput,
        bucket: str,
        now: datetime,
    ) -> tuple[ProjectSnapshot, bool]:
        """Reserve value under owner/key in bucket at now; replay only matching digest."""
        ...

    async def attempt(self, owner: UUID, identifier: UUID) -> ProjectSnapshot:
        """Read owner-only identifier state without exposing another owner's records."""
        ...

    async def claim(
        self, owner: UUID, identifier: UUID, now: datetime
    ) -> ProjectSnapshot:
        """Claim a ten-minute upload lease for identifier; completed uploads replay and active ones return processing."""
        ...

    async def prepare(
        self,
        owner: UUID,
        identifier: UUID,
        lease: UUID,
        details: ImageDetails,
        now: datetime,
    ) -> ProjectSnapshot:
        """Persist validated details and deterministic object key under the active lease."""
        ...

    async def finalize(
        self,
        owner: UUID,
        identifier: UUID,
        lease: UUID,
        generation: int,
        token_hash: str,
        now: datetime,
    ) -> ProjectSnapshot:
        """Revalidate session/owner and attach generation in the same transaction as draft completion."""
        ...

    async def fail(self, owner: UUID, identifier: UUID, lease: UUID, code: str) -> None:
        """Release only the matching upload lease; never change completed or cleaning states."""
        ...

    async def get(self, owner: UUID, identifier: UUID) -> ProjectSnapshot:
        """Return completed identifier for owner or the same not-found error for any inaccessible record."""
        ...

    async def list(
        self, owner: UUID, limit: int, cursor: tuple[datetime, UUID] | None
    ) -> list[ProjectSnapshot]:
        """Return newest completed projects for owner with limit and optional stable cursor."""
        ...

    async def claim_cleanup(self, now: datetime) -> ProjectSnapshot | None:
        """Claim an expired inactive attempt or reclaim its expired five-minute cleanup lease."""
        ...

    async def cleaning_generation(
        self, owner: UUID, identifier: UUID, lease: UUID, generation: int, now: datetime
    ) -> None:
        """Persist verified generation before deletion, fenced by lease and now."""
        ...

    async def finish_cleanup(
        self, owner: UUID, identifier: UUID, lease: UUID, now: datetime
    ) -> None:
        """Mark only the currently leased attempt expired after its known generation is gone."""
        ...
