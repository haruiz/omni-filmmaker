"""Explicit owner-facing production responses; runtime credentials never cross here."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class EmptyCommand(BaseModel):
    """Start and retry accept no client creative or runtime identity overrides."""

    model_config = ConfigDict(extra="forbid")


class RetryCommand(BaseModel):
    """Explicit acknowledgement of an unknown provider outcome and duplicate charges."""

    model_config = ConfigDict(extra="forbid", strict=True)
    acknowledge_duplicate_risk: bool = False


class ReviewCommand(BaseModel):
    """Owner decision about one immutable screenplay revision."""

    model_config = ConfigDict(extra="forbid")
    review_id: UUID
    version: int = Field(gt=0)
    decision: Literal["approve", "revise"]
    feedback: str | None = None

    @model_validator(mode="after")
    def validate_feedback(self) -> "ReviewCommand":
        """Require trimmed revision notes and forbid feedback on approval."""
        if self.decision == "approve" and self.feedback is not None:
            raise ValueError("Approval must not include revision notes")
        if self.decision == "revise":
            self.feedback = (self.feedback or "").strip()
            if not 1 <= len(self.feedback) <= 2000:
                raise ValueError("Revision notes must contain 1–2000 characters")
        return self


class NoProduction(BaseModel):
    """A project with no attempt has no invented attempt timestamps."""

    status: Literal["not_started"] = "not_started"
    attempt_id: None = None
    retry_allowed: bool = False
    outcome_unresolved: bool = False
    reconciliation_status: Literal["none"] = "none"


class SafeFailure(BaseModel):
    """Sanitized failure context suitable for owner-visible error messages."""

    code: str
    message: str
    stage: str | None
    chunk_id: UUID | None = None


class FallbackView(BaseModel):
    """Durable chunk-attributed generation-strategy disclosure."""

    id: UUID
    chunk_id: UUID
    chunk_sequence: int
    original_generation_path: str
    fallback_generation_path: str
    reason_code: str
    reason: str
    created_at: datetime


class ChunkView(BaseModel):
    """Recorded planned/actual segment progress without storage internals."""

    id: UUID
    sequence: int
    status: str
    planned_duration_text: str
    actual_duration_text: str | None


class ProductionView(BaseModel):
    """Existing attempt with required real timestamps and safe persisted results."""

    attempt_id: UUID
    project_id: UUID
    status: Literal["queued", "processing", "needs_approval", "ready", "failed"]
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
    reconciliation_status: Literal["none", "pending", "resolved"]
    predecessor_id: UUID | None = None
    review_id: UUID | None = None
    timeline_path: str | None = None
    reconciliation_checked_at: datetime | None = None
    error: SafeFailure | None = None
    fallbacks: list[FallbackView] = Field(default_factory=list)
    chunks: list[ChunkView] = Field(default_factory=list)


class ReviewView(BaseModel):
    """Current immutable screenplay and owner decision state."""

    id: UUID
    attempt_id: UUID
    version: int
    screenplay: str
    created_at: datetime
    decision: Literal["pending", "approved", "revise"]


class AcceptedCommand(BaseModel):
    """Durable acceptance, not a claim that production has completed."""

    status: Literal["accepted"] = "accepted"


class ChunkScript(BaseModel):
    """Authored storyboard fields explaining how one chunk was generated."""

    characters: list[str] = Field(default_factory=list)
    scene_description: str | None = None
    script: str | None = None
    opening_continuity: str | None = None
    completed_action: str | None = None
    starting_state: str | None = None
    continuation_action: str | None = None
    forbidden_repetition: str | None = None
    ending_continuity: str | None = None
    transition_to_next: str | None = None
    story_mode: str | None = None
    language: str | None = None


class TimelineChunk(BaseModel):
    """One verified segment with exact decimal movie offsets."""

    id: UUID
    sequence: int
    duration_text: str
    start_text: str
    end_text: str
    url: str
    script: ChunkScript | None = None
    status: Literal["planned", "generating", "saving", "ready", "failed"] = "ready"
    error: str | None = None


class ChunkScriptEdit(BaseModel):
    """Owner-edited storyboard for one clip, before regenerating it."""

    model_config = ConfigDict(extra="forbid")

    characters: list[str] = Field(default_factory=list, max_length=12)
    scene_description: str = Field(min_length=1, max_length=4000)
    script: str = Field(default="", max_length=4000)
    opening_continuity: str = Field(default="", max_length=4000)
    completed_action: str = Field(default="", max_length=4000)
    starting_state: str = Field(default="", max_length=4000)
    continuation_action: str = Field(default="", max_length=4000)
    forbidden_repetition: str = Field(default="", max_length=4000)
    ending_continuity: str = Field(default="", max_length=4000)
    transition_to_next: str = Field(default="", max_length=4000)
    story_mode: str = Field(default="", max_length=40)
    language: str = Field(default="", max_length=40)


class RegenerateCommand(BaseModel):
    """Owner request to replace one clip, by edit instruction or from its script."""

    model_config = ConfigDict(extra="forbid")

    aspect_ratio: Literal["16:9", "9:16", "1:1"] = "16:9"
    instruction: str = Field(default="", max_length=2000)


class TimelineView(BaseModel):
    """Ready owner-visible manifest containing only same-origin media URLs."""

    attempt_id: UUID
    project_id: UUID
    duration_text: str
    movie_url: str | None
    chunks: list[TimelineChunk]
