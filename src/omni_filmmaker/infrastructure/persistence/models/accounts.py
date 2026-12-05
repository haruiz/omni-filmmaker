"""PostgreSQL mappings; never used as public API response models."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from omni_filmmaker.infrastructure.persistence.models import Base


class UserRecord(Base):
    """Persistent account with one normalized unique email and private password hash."""

    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    email_normalized: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    display_name: Mapped[str | None] = mapped_column(default=None)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    password_hash: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class IdentityRecord(Base):
    """Immutable provider subject; one sign-in identity per account this release."""

    __tablename__ = "sign_in_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject"),
        CheckConstraint("provider IN ('credentials','google','github')"),
    )
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), unique=True)
    provider: Mapped[str] = mapped_column()
    subject: Mapped[str] = mapped_column()


class SessionRecord(Base):
    """Only bearer digests are stored; absolute expiration is enforced by PostgreSQL."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint(
            "expires_at > issued_at AND expires_at <= issued_at + interval '7 days'"
        ),
    )
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
