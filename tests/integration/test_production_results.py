"""Ready finalization and owned manifests require a complete verified asset inventory."""

from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.persistence.repositories.production_playback import (
    ProductionPlayback,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from tests.fixtures.production_attempt import approved_execution


@pytest.mark.anyio
@pytest.mark.parametrize("combined", [False, True])
async def test_ready_inventory_and_owned_playback(
    initialized_database: AsyncEngine,
    combined: bool,
) -> None:
    """Missing movie/manifest cannot finalize; successful offsets preserve exact order."""
    owner, project, context = await approved_execution(initialized_database)
    repo = ProductionResults(initialized_database)
    chunks = await repo.plan(context, [Decimal(4), Decimal(5)])
    root = f"projects/{project}/productions/{context.attempt_id}/"
    for identifier, duration in zip(chunks, (4, 5), strict=True):
        artifact = ProductionArtifact(
            "fixture", root + f"chunks/{identifier}.mp4", 1, "digest", 100, "video/mp4"
        )
        await repo.asset(
            context,
            artifact,
            ProbedMedia(Decimal(duration), 30, 1, True, True),
            "chunk",
            identifier,
        )
    with pytest.raises(ValueError, match="incomplete"):
        await repo.finalize(context)
    if combined:
        await repo.asset(
            context,
            ProductionArtifact("fixture", root + "movie.mp4", 1, "movie", 200, "video/mp4"),
            ProbedMedia(Decimal(9), 30, 1, True, True),
            "movie",
        )
    with pytest.raises(ValueError, match="incomplete"):
        await repo.finalize(context)
    await repo.asset(
        context,
        ProductionArtifact(
            "fixture", root + "manifest.json", 1, "manifest", 200, "application/json"
        ),
        None,
        "manifest",
    )
    await repo.finalize(context)
    reader = ProductionPlayback(initialized_database)
    timeline = await reader.timeline(owner, project, context.attempt_id)
    assert [c["start_text"] for c in timeline["chunks"]] == ["0", "4"]
    assert [c["end_text"] for c in timeline["chunks"]] == ["4", "9"]
    assert timeline["duration_text"] == "9"
    assert bool(timeline["movie_url"]) is combined
    with pytest.raises(ApplicationError):
        await reader.timeline(uuid4(), project, context.attempt_id)
    with pytest.raises(ApplicationError):
        await reader.asset(owner, project, context.attempt_id, uuid4())
