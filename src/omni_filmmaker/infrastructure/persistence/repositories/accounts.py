"""Account repository bound to the caller's SQLAlchemy async transaction."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession as DBSession

from omni_filmmaker.domain.accounts.entities import Session, User
from omni_filmmaker.infrastructure.persistence.models.accounts import (
    SessionRecord,
    UserRecord,
)


class AccountRepository:
    """Translate persistence rows to domain records.

    Args:
        db: Transaction owned by the request or worker unit of work.
    """

    def __init__(self, db: DBSession) -> None:
        self.db = db

    async def user(self, user_id: UUID) -> User | None:
        """Return domain account user_id or None."""
        row = await self.db.get(UserRecord, user_id)
        return (
            None
            if row is None
            else User(
                row.id,
                row.email_normalized,
                row.display_name,
                row.email_verified_at,
                row.password_hash,
            )
        )

    async def session(self, token_hash: str) -> Session | None:
        """Return a domain session matching token_hash or None."""
        row = (
            await self.db.scalars(
                select(SessionRecord).where(SessionRecord.token_hash == token_hash)
            )
        ).first()
        return (
            None
            if row is None
            else Session(
                row.id,
                row.user_id,
                row.token_hash,
                row.issued_at,
                row.expires_at,
                row.revoked_at,
            )
        )

    async def add_session(self, session: Session) -> None:
        """Persist domain session without committing the surrounding transaction."""
        self.db.add(
            SessionRecord(
                id=session.id,
                user_id=session.user_id,
                token_hash=session.token_hash,
                issued_at=session.issued_at,
                expires_at=session.expires_at,
                revoked_at=session.revoked_at,
            )
        )
        await self.db.flush()

    async def revoke(self, token_hash: str, now: datetime) -> None:
        """Idempotently revoke token_hash at now without altering prior revocation times."""
        await self.db.execute(
            update(SessionRecord)
            .where(
                SessionRecord.token_hash == token_hash,
                SessionRecord.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
