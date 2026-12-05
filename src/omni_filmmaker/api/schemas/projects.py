"""Typed project request/response contracts, independent of persistence mappings."""

from datetime import datetime
from typing import Literal, cast
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from omni_filmmaker.api.schemas.production import NoProduction, ProductionView
from omni_filmmaker.domain.projects.entities import ProjectSnapshot
from omni_filmmaker.domain.projects.revision import project_revision


class ImageInput(BaseModel):
    """Declared original image metadata; actual bytes are independently checked."""

    model_config = ConfigDict(extra="forbid", strict=True)
    filename: str = Field(min_length=1, max_length=255)
    size_bytes: int = Field(ge=1, le=20971520)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ImageGenerationInput(BaseModel):
    """Explicit user prompt for a generated reference preview."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    prompt: str = Field(min_length=1, max_length=4000)


class DescriptionGenerationInput(BaseModel):
    """User idea to expand into a reviewable movie description."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    prompt: str = Field(min_length=1, max_length=4000)


class GeneratedDescriptionView(BaseModel):
    """Draft text that is saved only after explicit user acceptance."""

    description: str = Field(min_length=1, max_length=2000)


class GeneratedImageView(BaseModel):
    """Private validated image preview, accepted through the same upload flow as a file."""

    data: str
    content_type: str
    filename: str


class ProjectInputBody(BaseModel):
    """Required explicit creative settings; storage and owner fields are forbidden."""

    model_config = ConfigDict(extra="forbid", strict=True)
    title: str
    description: str
    duration_seconds: str
    language: str
    video_type: Literal["narrative", "dialogue", "mixed"]
    image: ImageInput


class ReferenceView(BaseModel):
    """Authenticated preview reference without public cloud credentials."""

    id: UUID
    filename: str
    content_type: str
    size_bytes: int
    preview_path: str


class ProjectView(BaseModel):
    """Completed private movie container and exact saved creative settings."""

    id: UUID
    revision: str
    title: str
    description: str
    duration_seconds: str
    language: str
    video_type: Literal["narrative", "dialogue", "mixed"]
    status: Literal["draft"] = "draft"
    output_uri: str
    created_at: datetime
    reference_image: ReferenceView
    production: ProductionView | NoProduction = Field(default_factory=NoProduction)


class AttemptView(BaseModel):
    """Explicit reservation state; only completed attempts carry a saved project."""

    attempt_id: UUID
    project_id: UUID
    state: str
    expires_at: datetime
    upload_path: str
    project: ProjectView | None = None


class ProjectPage(BaseModel):
    """A bounded stable page of owned completed movies."""

    items: list[ProjectView]
    next_cursor: str | None


def project_view(value: ProjectSnapshot) -> ProjectView:
    """Map completed domain value to public metadata and an authenticated preview path."""
    return ProjectView(
        id=value.id,
        revision=project_revision(value),
        title=value.title,
        description=value.description,
        duration_seconds=value.duration_seconds,
        language=value.language,
        video_type=cast(Literal["narrative", "dialogue", "mixed"], value.video_type),
        output_uri=f"gs://{value.bucket_name}/{value.prefix}",
        created_at=value.created_at,
        reference_image=ReferenceView(
            id=value.image_id,
            filename=value.filename,
            content_type=value.content_type or "application/octet-stream",
            size_bytes=value.size_bytes,
            preview_path=f"/api/projects/{value.id}/reference",
        ),
    )


def attempt_view(value: ProjectSnapshot) -> AttemptView:
    """Map domain value to an explicit state; pending data never masquerades as a draft."""
    return AttemptView(
        attempt_id=value.attempt_id,
        project_id=value.id,
        state=value.attempt_state,
        expires_at=value.expires_at,
        upload_path=f"/api/project-attempts/{value.attempt_id}/reference",
        project=project_view(value) if value.state == "draft" else None,
    )
