"""Durable production attempts, commands, jobs and fenced runtime dispatches."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from omni_filmmaker.infrastructure.persistence.models import Base


class ProductionAttempt(Base):
    """Immutable saved inputs with monotonic version and truthful lifecycle times."""

    __tablename__ = "production_attempts"
    __table_args__ = (
        UniqueConstraint("id", "project_id"),
        CheckConstraint(
            "status IN ('queued','processing','needs_approval','ready','failed')"
        ),
        CheckConstraint(
            "stage IS NULL OR stage IN ('preparing','screenplay','storyboard','generating','saving','assembling','validating','reconciling')"
        ),
        CheckConstraint(
            "version > 0 AND completed_chunks >= 0 AND (total_chunks IS NULL OR total_chunks >= completed_chunks)"
        ),
        CheckConstraint(
            "updated_at >= created_at AND (started_at IS NULL OR started_at >= created_at)"
        ),
        CheckConstraint(
            "finished_at IS NULL OR (finished_at >= created_at AND (started_at IS NULL OR finished_at >= started_at))"
        ),
        CheckConstraint("(status IN ('ready','failed')) = (finished_at IS NOT NULL)"),
        CheckConstraint("reconciliation_status IN ('none','pending','resolved')"),
        CheckConstraint(
            "NOT outcome_unresolved OR (reconciliation_status = 'pending' AND NOT retry_allowed)"
        ),
        CheckConstraint(
            "NOT retry_allowed OR (status = 'failed' AND reconciliation_status = 'resolved' AND NOT outcome_unresolved)"
        ),
        Index(
            "one_active_production",
            "project_id",
            unique=True,
            postgresql_where=text("status IN ('queued','processing','needs_approval')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("movie_projects.id"), index=True
    )
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    predecessor_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("production_attempts.id"), unique=True
    )
    snapshot: Mapped[dict] = mapped_column(JSONB)
    snapshot_digest: Mapped[str]
    status: Mapped[str] = mapped_column(default="queued")
    stage: Mapped[str | None]
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_chunks: Mapped[int] = mapped_column(default=0)
    total_chunks: Mapped[int | None]
    failure_code: Mapped[str | None]
    failure_message: Mapped[str | None]
    failure_stage: Mapped[str | None]
    failure_chunk_id: Mapped[UUID | None]
    retry_allowed: Mapped[bool] = mapped_column(default=False)
    outcome_unresolved: Mapped[bool] = mapped_column(default=False)
    reconciliation_status: Mapped[str] = mapped_column(default="none")
    reconciliation_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    reconciliation_next_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    reconciliation_resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    runtime_session_id: Mapped[str]
    invocation_id: Mapped[str | None]
    last_event_id: Mapped[str | None]


class ProductionJob(Base):
    """Transactional queue row; only a current lease may commit production progress."""

    __tablename__ = "production_jobs"
    __table_args__ = (
        UniqueConstraint("id", "attempt_id"),
        CheckConstraint("kind IN ('start','resume','reconcile','regenerate')"),
        CheckConstraint("status IN ('queued','leased','waiting','done','failed')"),
        CheckConstraint("fence >= 0 AND execution_count >= 0"),
        Index(
            "one_runnable_production_job",
            "attempt_id",
            unique=True,
            postgresql_where=text("status IN ('queued','leased')"),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    kind: Mapped[str]
    command_key: Mapped[str] = mapped_column(unique=True)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(default="queued")
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    lease_owner: Mapped[str | None]
    lease_token: Mapped[UUID | None]
    fence: Mapped[int] = mapped_column(default=0)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_count: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None]


class RuntimeDispatch(Base):
    """Immutable request/lease binding, claimed once before invoking the ADK runner."""

    __tablename__ = "production_dispatches"
    __table_args__ = (
        UniqueConstraint("id", "job_id", "attempt_id"),
        ForeignKeyConstraint(
            ["job_id", "attempt_id"],
            ["production_jobs.id", "production_jobs.attempt_id"],
        ),
        CheckConstraint("state IN ('prepared','started','closed','uncertain')"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID]
    job_id: Mapped[UUID]
    lease_owner: Mapped[str]
    lease_token: Mapped[UUID]
    fence: Mapped[int]
    app_name: Mapped[str]
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    runtime_session_id: Mapped[str]
    expected_invocation_id: Mapped[str | None]
    request_digest: Mapped[str]
    state: Mapped[str] = mapped_column(default="prepared")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProductionCommand(Base):
    """Owner-scoped idempotency response committed before external dispatch."""

    __tablename__ = "production_commands"
    __table_args__ = (
        UniqueConstraint("owner_id", "project_id", "operation", "idempotency_key"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[UUID] = mapped_column(ForeignKey("movie_projects.id"))
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    operation: Mapped[str]
    idempotency_key: Mapped[UUID]
    request_digest: Mapped[str]
    response_status: Mapped[int]
    response_identifier: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProductionCheckpoint(Base):
    """Side-effect intent and outcome journal; uncertain submission is never replayed."""

    __tablename__ = "production_checkpoints"
    __table_args__ = (
        UniqueConstraint("id", "attempt_id"),
        UniqueConstraint("attempt_id", "operation_key"),
        ForeignKeyConstraint(
            ["dispatch_id", "job_id", "attempt_id"],
            [
                "production_dispatches.id",
                "production_dispatches.job_id",
                "production_dispatches.attempt_id",
            ],
        ),
        CheckConstraint(
            "state IN ('prepared','submitted','observed','completed','uncertain')"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID]
    operation_key: Mapped[str]
    dispatch_id: Mapped[UUID]
    job_id: Mapped[UUID]
    fence: Mapped[int]
    state: Mapped[str]
    provider_operation_id: Mapped[str | None]
    runtime_event_id: Mapped[str | None]
    request_digest: Mapped[str]
    artifact_metadata: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ScreenplayRevision(Base):
    """Immutable screenplay text and version-bound owner decision."""

    __tablename__ = "production_reviews"
    __table_args__ = (
        UniqueConstraint("attempt_id", "version"),
        CheckConstraint("version > 0 AND decision IN ('pending','approved','revise')"),
        CheckConstraint(
            "decision <> 'revise' OR (feedback IS NOT NULL AND length(trim(feedback)) BETWEEN 1 AND 2000)"
        ),
        Index(
            "one_pending_production_review",
            "attempt_id",
            unique=True,
            postgresql_where=text("decision = 'pending'"),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    version: Mapped[int]
    screenplay: Mapped[str]
    screenplay_digest: Mapped[str]
    snapshot_digest: Mapped[str]
    interrupt_id: Mapped[str]
    invocation_id: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decision: Mapped[str] = mapped_column(default="pending")
    decision_owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    decision_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    feedback: Mapped[str | None]


class ProductionChunk(Base):
    """One ordered non-overlapping segment of the approved production plan."""

    __tablename__ = "production_chunks"
    __table_args__ = (
        UniqueConstraint("attempt_id", "sequence"),
        UniqueConstraint("id", "attempt_id"),
        CheckConstraint(
            "sequence > 0 AND status IN ('planned','generating','saving','ready','failed')"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    sequence: Mapped[int]
    planned_duration_text: Mapped[str]
    actual_duration_text: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="planned")
    asset_id: Mapped[UUID | None]
    error: Mapped[str | None]
    # Authored storyboard fields, kept so an owner can audit how a chunk was made.
    storyboard: Mapped[dict | None] = mapped_column(JSONB, nullable=True)


class ProductionAsset(Base):
    """Verified immutable generation-pinned chunk/movie/manifest stored in the project."""

    __tablename__ = "production_assets"
    __table_args__ = (
        UniqueConstraint("bucket", "object_key", "object_generation"),
        ForeignKeyConstraint(
            ["chunk_id", "attempt_id"],
            ["production_chunks.id", "production_chunks.attempt_id"],
        ),
        CheckConstraint("kind IN ('chunk','movie','manifest') AND size_bytes > 0"),
        Index(
            "one_production_movie",
            "attempt_id",
            unique=True,
            postgresql_where=text("kind = 'movie'"),
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    chunk_id: Mapped[UUID | None]
    kind: Mapped[str]
    bucket: Mapped[str]
    object_key: Mapped[str]
    object_generation: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str]
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_type: Mapped[str]
    actual_duration_text: Mapped[str | None]
    frame_rate_numerator: Mapped[int | None]
    frame_rate_denominator: Mapped[int | None]
    stream_metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ReconciliationEvidence(Base):
    """Append-only observations; an absent record never proves non-submission."""

    __tablename__ = "production_reconciliation_evidence"
    __table_args__ = (
        CheckConstraint(
            "source_kind IN ('runtime','provider','checkpoint','artifact')"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    check_id: Mapped[UUID]
    source_kind: Mapped[str]
    source_identifier: Mapped[str]
    observed_outcome: Mapped[str]
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    operation_key: Mapped[str | None]
    detail: Mapped[str]
    evidence_digest: Mapped[str]


class ProductionFallback(Base):
    """Persisted strategy change before submission, retained even if production fails."""

    __tablename__ = "production_fallbacks"
    __table_args__ = (
        UniqueConstraint("checkpoint_id", "ordinal"),
        ForeignKeyConstraint(
            ["checkpoint_id", "attempt_id"],
            ["production_checkpoints.id", "production_checkpoints.attempt_id"],
        ),
        ForeignKeyConstraint(
            ["chunk_id", "attempt_id"],
            ["production_chunks.id", "production_chunks.attempt_id"],
        ),
        CheckConstraint(
            "ordinal > 0 AND length(original_generation_path) > 0 AND length(fallback_generation_path) > 0 AND length(reason) > 0"
        ),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    chunk_id: Mapped[UUID]
    checkpoint_id: Mapped[UUID] = mapped_column(ForeignKey("production_checkpoints.id"))
    ordinal: Mapped[int]
    original_generation_path: Mapped[str]
    fallback_generation_path: Mapped[str]
    reason_code: Mapped[str]
    reason: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ProductionEvent(Base):
    """Durable deduplication identity for runtime progress; stores no raw provider text."""

    __tablename__ = "production_events"
    __table_args__ = (UniqueConstraint("attempt_id", "event_id"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    attempt_id: Mapped[UUID] = mapped_column(ForeignKey("production_attempts.id"))
    event_id: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
