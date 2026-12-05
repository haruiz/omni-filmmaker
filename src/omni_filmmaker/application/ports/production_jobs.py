"""Application-owned durable job lease interface."""

from datetime import datetime
from typing import Protocol

from omni_filmmaker.domain.production.entities import JobLease


class ProductionJobs(Protocol):
    """Claim and renew work without holding resources across provider calls."""

    async def claim(
        self, owner: str, now: datetime, seconds: int = 60
    ) -> JobLease | None:
        """Return one due job lease, or None when no work is available."""
        ...

    async def heartbeat(
        self, lease: JobLease, now: datetime, seconds: int = 60
    ) -> bool:
        """Return whether a current unexpired lease was renewed."""
        ...

    async def release(
        self, lease: JobLease, now: datetime, waiting: bool = False
    ) -> bool:
        """Complete or pause this lease, returning false for lost authority."""
        ...
