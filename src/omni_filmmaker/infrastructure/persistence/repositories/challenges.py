"""Atomic lifecycle persistence with transaction-scoped PostgreSQL advisory locks."""

import json
from datetime import datetime, timedelta
from uuid import UUID

from cryptography.fernet import Fernet
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession as Session

from omni_filmmaker.domain.accounts.challenges import ChallengePurpose
from omni_filmmaker.domain.accounts.entities import User
from omni_filmmaker.infrastructure.persistence.models.accounts import (
    IdentityRecord,
    SessionRecord,
    UserRecord,
)
from omni_filmmaker.infrastructure.persistence.models.challenges import (
    ChallengeRecord,
    MailOutboxRecord,
    ThrottleRecord,
)
from omni_filmmaker.infrastructure.settings import Settings


class LifecycleRepository:
    """Persist lifecycle operations within db using settings for encrypted mail.

    Args:
        db: Caller-owned transaction; does not commit independently.
        settings: Outbox key and public link origin.
    """

    def __init__(self, db: Session, settings: Settings) -> None:
        self.db, self.settings = (db, settings)

    async def lock(self, key: str) -> None:
        """Serialize hashed key through PostgreSQL until transaction completion."""
        number = int(key[:16], 16) - 2**63
        await self.db.execute(
            text("SELECT pg_advisory_xact_lock(:key)"), {"key": number}
        )

    async def by_email(self, email: str) -> User | None:
        """Return normalized email's domain user or None."""
        row = (
            await self.db.scalars(
                select(UserRecord)
                .where(UserRecord.email_normalized == email)
                .with_for_update()
            )
        ).first()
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

    async def create(self, email: str, password_hash: str, now: datetime) -> User:
        """Persist pending email/password_hash and a stable credentials identity at now."""
        row = UserRecord(
            email_normalized=email,
            password_hash=password_hash,
            created_at=now,
            updated_at=now,
        )
        self.db.add(row)
        await self.db.flush()
        self.db.add(
            IdentityRecord(user_id=row.id, provider="credentials", subject=str(row.id))
        )
        await self.db.flush()
        return User(row.id, email, None, None, password_hash)

    async def count(
        self,
        key: str,
        purpose: str,
        now: datetime,
        seconds: int,
        increment: bool = False,
    ) -> int:
        """Read or atomically increment key/purpose's fixed seconds-wide window at now."""
        start = datetime.fromtimestamp(
            int(now.timestamp()) // seconds * seconds, tz=now.tzinfo
        )
        if increment:
            statement = insert(ThrottleRecord).values(
                key_hash=key,
                purpose=purpose,
                window_start=start,
                count=1,
                blocked_until=start + timedelta(seconds=seconds),
            )
            statement = statement.on_conflict_do_update(
                index_elements=["key_hash", "purpose", "window_start"],
                set_={"count": ThrottleRecord.count + 1},
            ).returning(ThrottleRecord.count)
            return (await self.db.execute(statement)).scalar_one()
        row = await self.db.get(ThrottleRecord, (key, purpose, start))
        return row.count if row else 0

    async def challenge(
        self,
        user_id: UUID,
        purpose: ChallengePurpose,
        digest: str,
        now: datetime,
        expires: datetime,
    ) -> UUID:
        """Invalidate unused proofs for user_id/purpose and create digest expiring at expires."""
        await self.db.execute(
            update(ChallengeRecord)
            .where(
                ChallengeRecord.user_id == user_id,
                ChallengeRecord.purpose == purpose,
                ChallengeRecord.consumed_at.is_(None),
            )
            .values(consumed_at=now)
        )
        row = ChallengeRecord(
            user_id=user_id,
            purpose=purpose,
            token_hash=digest,
            created_at=now,
            expires_at=expires,
        )
        self.db.add(row)
        await self.db.flush()
        return row.id

    async def consume(
        self, digest: str, purpose: ChallengePurpose, now: datetime
    ) -> UUID | None:
        """Consume digest once for purpose before expiry, returning its owner or None."""
        owner = (
            await self.db.scalars(
                select(ChallengeRecord.user_id).where(
                    ChallengeRecord.token_hash == digest,
                    ChallengeRecord.purpose == purpose,
                )
            )
        ).first()
        if owner is None:
            return None
        (
            await self.db.scalars(
                select(UserRecord).where(UserRecord.id == owner).with_for_update()
            )
        ).first()
        row = (
            await self.db.scalars(
                select(ChallengeRecord)
                .where(
                    ChallengeRecord.token_hash == digest,
                    ChallengeRecord.purpose == purpose,
                )
                .with_for_update()
            )
        ).first()
        if row is None or row.consumed_at is not None or row.expires_at <= now:
            return None
        row.consumed_at = now
        self.db.add(row)
        await self.db.flush()
        return row.user_id

    async def verify(self, user_id: UUID, now: datetime) -> None:
        """Set verification timestamp for user_id without changing its password."""
        await self.db.execute(
            update(UserRecord)
            .where(UserRecord.id == user_id)
            .values(email_verified_at=now, updated_at=now)
        )

    async def enqueue(
        self,
        challenge_id: UUID,
        email: str,
        token: str,
        purpose: ChallengePurpose,
        now: datetime,
        expires: datetime,
    ) -> None:
        """Encrypt link payload for challenge_id/email/token using purpose and UTC deadline."""
        route = "verify-email" if purpose == "verify_email" else "reset-password"
        payload = {
            "destination": email,
            "subject": "Verify your email"
            if purpose == "verify_email"
            else "Reset your password",
            "url": f"{self.settings.app_origin}/{route}?token={token}",
        }
        encrypted = (
            Fernet(self.settings.outbox_encryption_key.get_secret_value().encode())
            .encrypt(json.dumps(payload).encode())
            .decode()
        )
        self.db.add(
            MailOutboxRecord(
                challenge_id=challenge_id,
                encrypted_payload=encrypted,
                state="pending",
                attempts=0,
                next_attempt_at=now,
                created_at=now,
                expires_at=expires,
            )
        )

    async def replace_password(
        self, user_id: UUID, password_hash: str, now: datetime
    ) -> None:
        """Replace user credentials and revoke every current session atomically."""
        await self.db.execute(
            update(UserRecord)
            .where(UserRecord.id == user_id)
            .values(password_hash=password_hash, updated_at=now)
        )
        await self.db.execute(
            update(SessionRecord)
            .where(SessionRecord.user_id == user_id, SessionRecord.revoked_at.is_(None))
            .values(revoked_at=now)
        )
