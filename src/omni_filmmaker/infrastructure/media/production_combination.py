"""Combine owned, verified Ready clips only after an explicit user command."""

import asyncio
import hashlib
from dataclasses import asdict
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage
from omni_filmmaker.infrastructure.artifacts.production_gcs import ProductionGCS
from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia
from omni_filmmaker.infrastructure.media.workspace import attempt_workspace
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import ProductionAsset, ProductionAttempt
from omni_filmmaker.infrastructure.persistence.repositories.production_playback import ProductionPlayback
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import now_utc
from omni_filmmaker.application.use_cases.generate_production_chunk import check_duration


async def combine_saved_videos(
    engine: AsyncEngine, storage: GCSStorage, media: FFmpegMedia,
    owner: UUID, project: UUID, attempt: UUID,
) -> dict:
    """Return a timeline with one combined movie, preserving every original clip.

    Authorize using owner/project/attempt before any storage reads. Verify pinned
    bytes, assemble locally, and publish under a locked Ready attempt. Repeated
    commands return the existing movie; no video-generation API is called.
    """
    reader = ProductionPlayback(engine)
    timeline = await reader.timeline(owner, project, attempt)
    if timeline["movie_url"]:
        return timeline
    with attempt_workspace(attempt) as workspace:
        paths = []
        first = None
        for index, chunk in enumerate(timeline["chunks"]):
            data = await reader.asset(owner, project, attempt, UUID(chunk["url"].rsplit("/", 1)[1]))
            first = first or data
            content = await asyncio.to_thread(storage.read, data["bucket"], data["key"], data["generation"])
            if len(content) != data["size"] or hashlib.sha256(content).hexdigest() != data["sha256"]:
                raise ValueError("Saved clip failed integrity verification")
            path = workspace / f"{index}.mp4"
            await asyncio.to_thread(path.write_bytes, content)
            paths.append(path)
        movie = workspace / "movie.mp4"
        probed = await media.assemble(tuple(paths), movie)
        check_duration(probed, Decimal(timeline["duration_text"]))
        if first is None:
            raise ValueError("No saved clips to combine")
        # The deterministic key makes interrupted uploads recoverable on retry.
        artifact = await ProductionGCS(storage).upload(
            movie, first["bucket"], first["key"].rsplit("/chunks/", 1)[0] + "/movie.mp4", "video/mp4"
        )
        async with transaction(engine) as db:
            row = await db.get(ProductionAttempt, attempt, with_for_update=True)
            if not row or row.owner_id != owner or row.project_id != project or row.status != "ready":
                raise ApplicationError("conflict", "The production is no longer ready.")
            existing = await db.scalar(select(ProductionAsset).where(
                ProductionAsset.attempt_id == attempt, ProductionAsset.kind == "movie"
            ))
            if existing is None:
                db.add(ProductionAsset(
                    id=uuid4(), attempt_id=attempt, kind="movie", chunk_id=None,
                    bucket=artifact.bucket, object_key=artifact.key, object_generation=artifact.generation,
                    sha256=artifact.sha256, size_bytes=artifact.size_bytes, content_type=artifact.content_type,
                    actual_duration_text=str(probed.duration), frame_rate_numerator=probed.frame_rate_numerator,
                    frame_rate_denominator=probed.frame_rate_denominator,
                    stream_metadata=asdict(probed) | {"duration": str(probed.duration)}, verified_at=now_utc(),
                ))
                row.version += 1
                row.updated_at = now_utc()
    return await reader.timeline(owner, project, attempt)
