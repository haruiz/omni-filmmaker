"""Framework-independent project input and immutable storage snapshots."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class ProjectInput:
    """Explicit creative metadata and the selected original image fingerprint."""

    title: str
    description: str
    duration_seconds: str
    language: str
    video_type: str
    filename: str
    size_bytes: int
    sha256: str


@dataclass(frozen=True)
class ProjectSnapshot:
    """Persisted movie metadata, original reference location and creation attempt state."""

    id: UUID
    owner_id: UUID
    title: str
    description: str
    duration_seconds: str
    language: str
    video_type: str
    bucket_name: str
    prefix: str
    state: str
    created_at: datetime
    attempt_id: UUID
    attempt_state: str
    expires_at: datetime
    expected_sha256: str
    filename: str
    size_bytes: int
    image_id: UUID
    content_type: str | None
    object_key: str | None
    generation: int | None
    lease_token: UUID | None
    lease_until: datetime | None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class ImageDetails:
    """Validated decoded format, original byte fingerprint and size."""

    content_type: str
    extension: str
    sha256: str
    size_bytes: int
