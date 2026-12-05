"""Private projects and their durable original-image creation attempts."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from omni_filmmaker.infrastructure.persistence.models import Base


class ProjectRecord(Base):
    """Movie container; only draft rows are visible as successfully created projects."""

    __tablename__ = "movie_projects"
    __table_args__ = (
        UniqueConstraint("bucket_name", "prefix"),
        ForeignKeyConstraint(
            ["latest_production_attempt_id", "id"],
            ["production_attempts.id", "production_attempts.project_id"],
            name="project_latest_production",
            use_alter=True,
        ),
        CheckConstraint(
            "duration_seconds > 0 AND duration_seconds <> 'NaN'::numeric AND duration_seconds <> 'Infinity'::numeric"
        ),
        CheckConstraint("video_type IN ('narrative','dialogue','mixed')"),
    )
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column()
    description: Mapped[str] = mapped_column()
    duration_seconds: Mapped[Decimal] = mapped_column(Numeric(), nullable=False)
    language: Mapped[str] = mapped_column()
    video_type: Mapped[str] = mapped_column()
    bucket_name: Mapped[str] = mapped_column()
    prefix: Mapped[str] = mapped_column()
    latest_production_attempt_id: Mapped[UUID | None] = mapped_column(default=None)
    state: Mapped[str] = mapped_column(default="pending_upload")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class AttemptRecord(Base):
    """Owner-scoped idempotency fingerprint with upload/cleanup leases and terminal tombstones."""

    __tablename__ = "creation_attempts"
    __table_args__ = (UniqueConstraint("owner_id", "idempotency_key"),)
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("movie_projects.id"), unique=True
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    idempotency_key: Mapped[UUID] = mapped_column()
    payload_digest: Mapped[str] = mapped_column()
    expected_image_sha256: Mapped[str] = mapped_column()
    state: Mapped[str] = mapped_column(default="pending_upload")
    lease_token: Mapped[UUID | None] = mapped_column(default=None)
    lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    last_error_code: Mapped[str | None] = mapped_column(default=None)


class ReferenceRecord(Base):
    """Original image metadata; generation and decoded content are nullable until validated/stored."""

    __tablename__ = "reference_images"
    __table_args__ = (UniqueConstraint("bucket_name", "object_key"),)
    id: Mapped[UUID] = mapped_column(default=uuid4, primary_key=True)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("movie_projects.id"), unique=True
    )
    original_filename: Mapped[str] = mapped_column()
    content_type: Mapped[str | None] = mapped_column(default=None)
    size_bytes: Mapped[int] = mapped_column()
    sha256: Mapped[str] = mapped_column()
    bucket_name: Mapped[str] = mapped_column()
    object_key: Mapped[str | None] = mapped_column(default=None)
    object_generation: Mapped[int | None] = mapped_column(BigInteger(), default=None)
    state: Mapped[str] = mapped_column(default="reserved")
    uploaded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
