"""Verify single-clip regeneration protects the published sequence."""

import hashlib
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.application.use_cases.regenerate_production_chunk import (
    DurationDrift,
    regenerate_production_chunk,
)

REFERENCE = b"reference-bytes"
PREVIOUS = b"previous-clip"
CURRENT = b"current-clip"


def build(tmp_path: Path, actual: str, sequence: int = 3):
    """Assemble collaborators for one regeneration of a mid-sequence clip."""
    chunk = uuid4()
    plan = {
        "chunk_id": chunk, "sequence": sequence, "planned_duration_text": "9",
        "storyboard": {"scene_description": "A quiet hall", "script": "Hola"},
        "aspect_ratio": "16:9", "previous": {
            "bucket": "b", "key": "chunks/prev.mp4", "generation": 7,
            "sha256": hashlib.sha256(PREVIOUS).hexdigest(), "size": len(PREVIOUS),
        },
        "snapshot": {"bucket": "b", "object_key": "reference.png", "generation": 3,
                     "sha256": hashlib.sha256(REFERENCE).hexdigest()},
        "bucket": "b", "root": "prefix/productions/attempt/", "instruction": "",
        "current": {"bucket": "b", "key": "chunks/current.mp4", "generation": 11,
                    "sha256": hashlib.sha256(CURRENT).hexdigest(), "size": len(CURRENT)},
    }
    repository = SimpleNamespace(inputs=AsyncMock(return_value=plan), publish=AsyncMock())
    interaction = SimpleNamespace(id="regenerated", status="completed")

    async def write_output(_result: object, destination: Path, _sequence: int) -> None:
        """Write the replacement the provider produced."""
        destination.write_bytes(b"new clip")

    provider = SimpleNamespace(
        register_reference=AsyncMock(return_value={"type": "image", "uri": "files/ref", "mime_type": "image/png"}),
        submit=AsyncMock(return_value=interaction), wait_completed=AsyncMock(return_value=interaction),
        write_output=AsyncMock(side_effect=write_output),
    )
    media = SimpleNamespace(probe=AsyncMock(return_value=ProbedMedia(Decimal(actual), 30, 1, True, True)))
    sources = {"reference.png": REFERENCE, "chunks/prev.mp4": PREVIOUS, "chunks/current.mp4": CURRENT}
    storage = SimpleNamespace(read=Mock(side_effect=lambda bucket, key, generation: sources[key]))
    blobs = SimpleNamespace(upload=AsyncMock(return_value=SimpleNamespace(
        bucket="b", key="prefix/productions/attempt/chunks/new.mp4", generation=9,
        sha256="d", size_bytes=8, content_type="video/mp4")))
    return plan, repository, provider, media, storage, blobs


@pytest.mark.anyio
async def test_replacement_is_anchored_on_the_previous_clip(tmp_path: Path) -> None:
    """A mid-sequence clip continues from its predecessor's final frame."""
    plan, repository, provider, media, storage, blobs = build(tmp_path, "9")
    duration = await regenerate_production_chunk(
        repository, provider, media, storage, blobs, uuid4(), uuid4(), tmp_path
    )
    assert duration == Decimal(9)
    strategy, _reference, prompt, previous, original, *_ = provider.submit.await_args.args
    assert strategy == "reference_to_video"
    assert previous is not None and previous.read_bytes() == PREVIOUS
    assert original.read_bytes() == REFERENCE
    assert "A quiet hall" in prompt
    repository.publish.assert_awaited_once()
    assert blobs.upload.await_args.args[2].startswith("prefix/productions/attempt/chunks/")


@pytest.mark.anyio
async def test_first_clip_regenerates_from_the_reference_image(tmp_path: Path) -> None:
    """Clip one has no predecessor, so it starts from the pinned reference."""
    plan, repository, provider, media, storage, blobs = build(tmp_path, "9", sequence=1)
    plan["previous"] = None
    await regenerate_production_chunk(repository, provider, media, storage, blobs, uuid4(), uuid4(), tmp_path)
    assert provider.submit.await_args.args[0] == "image_to_video"


@pytest.mark.anyio
async def test_a_different_length_is_discarded_instead_of_published(tmp_path: Path) -> None:
    """Publishing a longer clip would shift every later clip on the timeline."""
    _plan, repository, provider, media, storage, blobs = build(tmp_path, "9.5")
    with pytest.raises(DurationDrift, match="9.5"):
        await regenerate_production_chunk(repository, provider, media, storage, blobs, uuid4(), uuid4(), tmp_path)
    repository.publish.assert_not_awaited()
    blobs.upload.assert_not_awaited()


@pytest.mark.anyio
async def test_tampered_input_media_never_reaches_the_provider(tmp_path: Path) -> None:
    """A pinned digest mismatch stops the paid submission."""
    _plan, repository, provider, media, storage, blobs = build(tmp_path, "9")
    storage.read = Mock(return_value=b"tampered")
    with pytest.raises(ValueError, match="digest mismatch"):
        await regenerate_production_chunk(repository, provider, media, storage, blobs, uuid4(), uuid4(), tmp_path)
    provider.submit.assert_not_awaited()


@pytest.mark.anyio
async def test_written_edit_modifies_the_clip_itself(tmp_path: Path) -> None:
    """An owner's instruction edits this clip's own media, not its predecessor."""
    plan, repository, provider, media, storage, blobs = build(tmp_path, "9")
    plan["instruction"] = "make the lighting warmer at sunset"
    await regenerate_production_chunk(repository, provider, media, storage, blobs, uuid4(), uuid4(), tmp_path)
    strategy, _reference, prompt, source, *_ = provider.submit.await_args.args
    assert strategy == "edit_video"
    assert source is not None and source.read_bytes() == CURRENT
    assert "make the lighting warmer at sunset" in prompt
    assert "exactly 9 seconds" in prompt
    repository.publish.assert_awaited_once()


@pytest.mark.anyio
async def test_an_edit_that_changes_length_is_discarded(tmp_path: Path) -> None:
    """The clip's slot is fixed, so a longer edited result never replaces it."""
    plan, repository, provider, media, storage, blobs = build(tmp_path, "10")
    plan["instruction"] = "add a slow zoom"
    with pytest.raises(DurationDrift):
        await regenerate_production_chunk(repository, provider, media, storage, blobs, uuid4(), uuid4(), tmp_path)
    repository.publish.assert_not_awaited()
