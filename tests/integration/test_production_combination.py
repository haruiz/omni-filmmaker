"""On-demand combination preserves clips, ownership and repeated-command semantics."""

from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.artifacts.production_gcs import ProductionGCS
from omni_filmmaker.infrastructure.media.production_combination import combine_saved_videos
from omni_filmmaker.infrastructure.persistence.repositories.production_results import ProductionResults
from omni_filmmaker.infrastructure.persistence.repositories.production_playback import ProductionPlayback
from tests.fixtures.adapters import FakeStorage
from tests.fixtures.production_attempt import approved_execution


@pytest.mark.anyio
async def test_combine_is_owned_idempotent_and_preserves_clips(
    initialized_database: AsyncEngine, tmp_path: Path,
) -> None:
    """Combine two verified clips once; repeated and foreign commands do no media work."""
    owner, project, context = await approved_execution(initialized_database)
    repo = ProductionResults(initialized_database)
    inputs = {"bucket": "fixture", "prefix": f"projects/{project}/"}
    storage = FakeStorage()
    uploads = ProductionGCS(storage)
    root = f"{inputs['prefix']}productions/{context.attempt_id}/"
    identifiers = await repo.plan(context, [Decimal(4), Decimal(5)])
    for index, (identifier, duration) in enumerate(zip(identifiers, (4, 5), strict=True)):
        path = tmp_path / f"{index}.mp4"
        path.write_bytes(f"clip-{index}".encode())
        artifact = await uploads.upload(path, inputs["bucket"], root + f"chunks/{identifier}.mp4", "video/mp4")
        await repo.asset(context, artifact, ProbedMedia(Decimal(duration), 30, 1, True, True), "chunk", identifier)
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{}')
    await repo.asset(context, await uploads.upload(manifest, inputs["bucket"], root + "manifest.json", "application/json"), None, "manifest")
    await repo.finalize(context)
    before = await ProductionPlayback(initialized_database).timeline(owner, project, context.attempt_id)
    assert before["movie_url"] is None

    async def assemble(paths: tuple[Path, ...], target: Path) -> ProbedMedia:
        """Assert input order and provide deterministic fake encoded output."""
        assert [p.read_bytes() for p in paths] == [b"clip-0", b"clip-1"]
        target.write_bytes(b"combined")
        return ProbedMedia(Decimal(9), 30, 1, True, True)

    media = AsyncMock()
    media.assemble.side_effect = assemble
    with pytest.raises(ApplicationError):
        await combine_saved_videos(initialized_database, storage, media, uuid4(), project, context.attempt_id)
    media.assemble.assert_not_called()
    after = await combine_saved_videos(initialized_database, storage, media, owner, project, context.attempt_id)
    assert after["movie_url"]
    assert after["chunks"] == before["chunks"]
    again = await combine_saved_videos(initialized_database, storage, media, owner, project, context.attempt_id)
    assert again == after
    media.assemble.assert_awaited_once()
    assert len(storage.objects) == 4
