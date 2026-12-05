"""Bounded preflight and atomic start of production from saved creative inputs."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from datetime import datetime
from uuid import UUID

from omni_filmmaker.application.ports.production_repository import (
    ProductionRepository,
)
from omni_filmmaker.application.ports.project_repository import ProjectPersistence
from omni_filmmaker.application.ports.projects import ObjectStorage
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.production.entities import AttemptSummary


async def start_production(
    repo: ProductionRepository,
    owner: UUID,
    project: UUID,
    key: UUID,
    now: datetime,
    *,
    projects: ProjectPersistence,
    storage: ObjectStorage,
    ready: Callable[[], Awaitable[None]],
) -> tuple[AttemptSummary, bool]:
    """Validate ownership, availability and exact original bytes; then enqueue atomically.

    Existing command replay does not depend on a currently available external service.
    The repository repeats exclusion checks under its project lock after preflight.
    """
    if await repo.read(owner, project) is not None:
        return await repo.start(owner, project, key, now)
    saved = await projects.get(owner, project)
    if saved.object_key is None or saved.generation is None:
        raise ApplicationError(
            "image_unavailable", "Original reference is unavailable."
        )
    try:
        # Both checks share a bounded budget instead of adding their worst-case waits.
        async with asyncio.timeout(4):
            _, image = await asyncio.gather(
                ready(),
                asyncio.to_thread(
                    storage.read, saved.bucket_name, saved.object_key, saved.generation
                ),
            )
    except (OSError, TimeoutError):
        raise ApplicationError(
            "production_unavailable",
            "Unable to verify production availability. Please retry.",
        ) from None
    if hashlib.sha256(image).hexdigest() != saved.expected_sha256:
        raise ApplicationError(
            "image_unavailable", "The original reference could not be verified."
        )
    return await repo.start(owner, project, key, now)
