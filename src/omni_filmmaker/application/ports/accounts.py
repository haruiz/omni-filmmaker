"""Persistence boundary for account/session operations."""

from datetime import datetime
from typing import Protocol
from uuid import UUID

from omni_filmmaker.domain.accounts.entities import Session, User


class Accounts(Protocol):
    """Transaction-bound account access; commit is owned by the outer unit of work."""

    async def user(self, user_id: UUID) -> User | None:
        """Return user_id or None if absent."""
        ...

    async def session(self, token_hash: str) -> Session | None:
        """Look up a session by token_hash."""
        ...

    async def add_session(self, session: Session) -> None:
        """Persist session within the current transaction."""
        ...

    async def revoke(self, token_hash: str, now: datetime) -> None:
        """Idempotently revoke token_hash at UTC now."""
        ...


class UnitOfWork(Protocol):
    """Transaction control implemented by the persistence adapter."""

    async def commit(self) -> None:
        """Commit current changes atomically."""
        ...

    async def rollback(self) -> None:
        """Discard uncommitted changes."""
        ...
