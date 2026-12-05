"""Immutable values shared by production use cases and adapters."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID

ProductionStatus = Literal["queued", "processing", "needs_approval", "ready", "failed"]
ACTIVE_STATUSES = frozenset({"queued", "processing", "needs_approval"})


@dataclass(frozen=True)
class ProductionSnapshot:
    """Saved creative inputs and pinned original media for one immutable attempt."""

    title: str
    description: str
    duration_text: str
    language: str
    video_type: str
    reference_id: UUID
    bucket: str
    object_key: str
    generation: int
    sha256: str

    def __post_init__(self) -> None:
        """Reject missing or invalid saved values without substituting defaults."""
        if not all(
            (
                self.title.strip(),
                self.description.strip(),
                self.language.strip(),
                self.bucket,
                self.object_key,
                self.sha256,
            )
        ):
            raise ValueError("Incomplete production inputs")
        try:
            duration = Decimal(self.duration_text)
        except InvalidOperation as error:
            raise ValueError("Invalid duration") from error
        if not duration.is_finite() or duration <= 0 or self.generation <= 0:
            raise ValueError("Invalid duration or reference generation")
        if self.video_type not in {"narrative", "dialogue", "mixed"}:
            raise ValueError("Invalid video type")


@dataclass(frozen=True)
class ExecutionContext:
    """Immutable authority binding; issued by the runtime boundary, never model input."""

    attempt_id: UUID
    job_id: UUID
    dispatch_id: UUID
    owner_id: UUID
    lease_owner: str
    lease_token: UUID
    fence: int
    session_id: str
    invocation_id: str | None


@dataclass(frozen=True)
class JobLease:
    """Claimed durable work; expiry must be rechecked at every guarded mutation."""

    job_id: UUID
    attempt_id: UUID
    kind: str
    owner: str
    token: UUID
    fence: int
    expires_at: datetime


@dataclass(frozen=True)
class AttemptSummary:
    """Owner-visible production status without internal lease or provider details."""

    id: UUID
    project_id: UUID
    status: str
    stage: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    completed_chunks: int
    total_chunks: int | None
    retry_allowed: bool
    outcome_unresolved: bool
    reconciliation_status: str
    predecessor_id: UUID | None = None
    reconciliation_checked_at: datetime | None = None
    timeline_path: str | None = None
