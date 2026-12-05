"""Assemble an explicit verified inventory and publish its immutable manifest."""

import asyncio
import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifacts
from omni_filmmaker.application.ports.production_generation import GenerationJournal
from omni_filmmaker.application.ports.production_media import ProductionMedia
from omni_filmmaker.application.use_cases.generate_production_chunk import (
    check_duration,
)
from omni_filmmaker.domain.production.entities import ExecutionContext


async def assemble_production(
    repository: GenerationJournal,
    media: ProductionMedia,
    storage: ProductionArtifacts,
    context: ExecutionContext,
    videos: tuple[Path, ...],
    workspace: Path,
    expected: Decimal,
    bucket: str,
    root: str,
    inventory: list[dict[str, Any]],
    fallbacks: list[dict[str, Any]],
    *,
    combine: bool = True,
) -> None:
    """Publish a provenance manifest and optionally combine the supplied local clips.

    Set combine=False for normal generation; clips become Ready independently.
    The legacy combined path validates the movie against expected seconds.
    """
    await repository.require_approval(context)
    await repository.progress(context, "assembling")
    movie_artifact = None
    total = sum((Decimal(item["duration_text"]) for item in inventory), Decimal(0))
    if combine:
        movie = workspace / "movie.mp4"
        probed = await media.assemble(videos, movie)
        check_duration(probed, expected)
        await repository.require_approval(context)
        artifact = await storage.upload(movie, bucket, root + "movie.mp4", "video/mp4")
        await repository.asset(context, artifact, probed, "movie")
        movie_artifact = asdict(artifact)
        total = probed.duration
    manifest = workspace / "manifest.json"
    await asyncio.to_thread(
        manifest.write_text,
        json.dumps(
            {
                "attempt_id": str(context.attempt_id),
                "chunks": inventory,
                "movie": movie_artifact,
                "duration_text": str(total),
                "fallbacks": fallbacks,
            }
        ),
    )
    await repository.require_approval(context)
    artifact = await storage.upload(
        manifest, bucket, root + "manifest.json", "application/json"
    )
    await repository.asset(context, artifact, None, "manifest")
    await repository.progress(context, "validating")
    await repository.finalize(context)
