"""Provider identities share the single application-owned account schema."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession as Session

from omni_filmmaker.domain.accounts.entities import User
from omni_filmmaker.infrastructure.persistence.models.accounts import (
    IdentityRecord,
    UserRecord,
)


class ProviderRepository:
    """Map provider identities to domain records within db's transaction.

    Args:
        db: Caller-owned SQLAlchemy async session.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    async def find(self, provider: str, subject: str) -> User | None:
        """Return account for provider/subject, without using mutable email as identity."""
        identity = (
            await self.db.scalars(
                select(IdentityRecord).where(
                    IdentityRecord.provider == provider,
                    IdentityRecord.subject == subject,
                )
            )
        ).first()
        row = await self.db.get(UserRecord, identity.user_id) if identity else None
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

    async def create(
        self, provider: str, subject: str, email: str, name: str | None, now: datetime
    ) -> User:
        """Create a verified provider/subject account with email/name at UTC now."""
        row = UserRecord(
            email_normalized=email,
            display_name=name,
            email_verified_at=now,
            created_at=now,
            updated_at=now,
        )
        self.db.add(row)
        await self.db.flush()
        self.db.add(IdentityRecord(user_id=row.id, provider=provider, subject=subject))
        await self.db.flush()
        return User(row.id, email, name, now)
