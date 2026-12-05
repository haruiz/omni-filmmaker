"""Account lifecycle persistence and encrypted delivery ports."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from omni_filmmaker.domain.accounts.challenges import ChallengePurpose
from omni_filmmaker.domain.accounts.entities import User


class Lifecycle(Protocol):
    """Transaction-bound account operations with explicit locking and throttles."""

    async def lock(self, key: str) -> None:
        """Serialize the private digest key until transaction ends."""
        ...

    async def by_email(self, email: str) -> User | None:
        """Return normalized email's account or None."""
        ...

    async def create(self, email: str, password_hash: str, now: datetime) -> User:
        """Persist email/password_hash as a pending credentials account at now."""
        ...

    async def count(
        self,
        key: str,
        purpose: str,
        now: datetime,
        seconds: int,
        increment: bool = False,
    ) -> int:
        """Return counter for key/purpose window; optionally increment atomically."""
        ...

    async def challenge(
        self,
        user_id: UUID,
        purpose: ChallengePurpose,
        digest: str,
        now: datetime,
        expires: datetime,
    ) -> UUID:
        """Replace outstanding proofs and create digest with given UTC validity."""
        ...

    async def consume(
        self, digest: str, purpose: ChallengePurpose, now: datetime
    ) -> UUID | None:
        """Atomically consume unexpired digest and return its owner, or None."""
        ...

    async def verify(self, user_id: UUID, now: datetime) -> None:
        """Mark user_id verified at now."""
        ...

    async def enqueue(
        self,
        challenge_id: UUID,
        email: str,
        token: str,
        purpose: ChallengePurpose,
        now: datetime,
        expires: datetime,
    ) -> None:
        """Encrypt and persist mail for challenge_id; never deliver within request."""
        ...

    async def replace_password(
        self, user_id: UUID, password_hash: str, now: datetime
    ) -> None:
        """Replace credentials and revoke all user sessions within the caller transaction."""
        ...
