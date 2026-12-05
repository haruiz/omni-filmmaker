"""Challenge, throttle and encrypted outbox mappings."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from omni_filmmaker.infrastructure.persistence.models import Base


class ChallengeRecord(Base):
    """Expiring challenge with a persisted digest and single-use timestamp."""

    __tablename__ = "account_challenges"
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    purpose: Mapped[str] = mapped_column()
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class ThrottleRecord(Base):
    """Fixed-window counters keyed by private digest, never by plaintext email/IP."""

    __tablename__ = "throttle_windows"
    __table_args__ = (UniqueConstraint("key_hash", "purpose", "window_start"),)
    key_hash: Mapped[str] = mapped_column(primary_key=True)
    purpose: Mapped[str] = mapped_column(primary_key=True)
    window_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True
    )
    count: Mapped[int] = mapped_column(default=0)
    blocked_until: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class MailOutboxRecord(Base):
    """Encrypted transient delivery payload, cleared on success or expiry."""

    __tablename__ = "mail_outbox"
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    challenge_id: Mapped[UUID] = mapped_column(ForeignKey("account_challenges.id"))
    encrypted_payload: Mapped[str | None] = mapped_column(default=None)
    state: Mapped[str] = mapped_column(default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
