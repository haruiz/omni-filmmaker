"""Persistence contract for verified provider identities."""

from datetime import datetime
from typing import Protocol

from omni_filmmaker.domain.accounts.entities import User


class ProviderIdentities(Protocol):
    """Transaction-bound provider-subject lookup and account creation."""

    async def find(self, provider: str, subject: str) -> User | None:
        """Return the account identified by provider/subject, or None."""
        ...

    async def create(
        self, provider: str, subject: str, email: str, name: str | None, now: datetime
    ) -> User:
        """Persist a new verified provider/subject identity at now with email/name."""
        ...
