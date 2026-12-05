"""Validate and save replacement project inputs, retaining historical reference objects."""

import asyncio
import io
from collections.abc import Callable
from datetime import datetime
from typing import Protocol
from uuid import UUID

from omni_filmmaker.application.ports.projects import ObjectStorage
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import (
    ImageDetails,
    ProjectInput,
    ProjectSnapshot,
)
from omni_filmmaker.domain.projects.validation import validate_project


class EditableProjects(Protocol):
    """Atomic persistence boundary for input changes and preflight validation."""

    async def save(
        self,
        owner: UUID,
        identifier: UUID,
        revision: str,
        description: str,
        duration: str,
        language: str,
        video_type: str,
        now: datetime,
        image: ImageDetails | None = None,
        filename: str | None = None,
        key: str | None = None,
        generation: int | None = None,
        check_only: bool = False,
    ) -> ProjectSnapshot:
        """Validate owned inputs and return their snapshot, mutating only outside check_only mode."""
        ...


async def edit_project(
    repository: EditableProjects,
    storage: ObjectStorage,
    validator: Callable[[bytes], ImageDetails],
    owner: UUID,
    identifier: UUID,
    revision: str,
    description: str,
    duration: str,
    language: str,
    video_type: str,
    now: datetime,
    data: bytes | None = None,
    filename: str | None = None,
) -> ProjectSnapshot:
    """Upload validated bytes outside transactions, then recheck revision and execution before attachment."""
    before = await repository.save(
        owner, identifier, revision, description, duration, language, video_type,
        now, check_only=True,
    )
    image = await asyncio.to_thread(validator, data) if data is not None else None
    value = validate_project(
        ProjectInput(
            before.title,
            description,
            duration,
            language,
            video_type,
            filename if image else before.filename,
            image.size_bytes if image else before.size_bytes,
            image.sha256 if image else before.expected_sha256,
        )
    )
    key, generation = None, None
    if image and image.sha256 != before.expected_sha256:
        key = f"{before.prefix}references/{image.sha256}.{image.extension}"
        metadata = {
            "project_id": str(identifier),
            "owner_id": str(owner),
            "sha256": image.sha256,
        }
        stored = await asyncio.to_thread(storage.metadata, before.bucket_name, key)
        if stored is None:
            try:
                stored = await asyncio.to_thread(
                    storage.upload,
                    before.bucket_name,
                    key,
                    io.BytesIO(data),
                    image.content_type,
                    metadata,
                )
            except Exception as error:
                stored = await asyncio.to_thread(
                    storage.metadata, before.bucket_name, key
                )
                if stored is None:
                    raise ApplicationError(
                        "unavailable",
                        "The replacement image could not be saved. Your existing project is unchanged; retry saving.",
                    ) from error
        if stored.size_bytes != image.size_bytes or stored.metadata != metadata:
            raise ApplicationError(
                "conflict", "Replacement image storage could not be verified."
            )
        generation = stored.generation
    return await repository.save(
        owner,
        identifier,
        revision,
        value.description,
        value.duration_seconds,
        value.language,
        value.video_type,
        now,
        image,
        value.filename,
        key,
        generation,
    )
