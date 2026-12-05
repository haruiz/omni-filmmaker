"""Verify generation ordering and readiness without downloading media or paid calls."""

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from omni_filmmaker.application.use_cases.generate_remote_sequence import generate_remote_sequence
from omni_filmmaker.infrastructure.providers.video_generation import VideoGeneration


@pytest.mark.anyio
@pytest.mark.parametrize("failure_stage", [None, "download", "validation", "upload", "checkpoint"])
async def test_persistence_finishes_before_any_successor(tmp_path: Path, failure_stage: str | None) -> None:
    """Real save orchestration blocks successor submission at each failure boundary."""
    from omni_filmmaker.application.use_cases.generate_production_chunk import save_production_chunk
    from omni_filmmaker.application.ports.production_media import ProbedMedia

    events = []
    repo, media, storage = AsyncMock(), AsyncMock(), AsyncMock()
    provider = SimpleNamespace(submit_remote=AsyncMock(), wait_completed=AsyncMock(), write_output=AsyncMock())
    provider.submit_remote.side_effect = [SimpleNamespace(id="first"), SimpleNamespace(id="second")]
    provider.wait_completed.side_effect = [SimpleNamespace(id="first"), SimpleNamespace(id="second")]
    media.probe.return_value = media.tail.return_value = ProbedMedia(Decimal(5), 30, 1, True, True)
    for stage, operation in [("download", provider.write_output), ("validation", media.probe), ("upload", storage.upload)]:
        if failure_stage == stage:
            operation.side_effect = RuntimeError(stage)
    async def checkpoint(*args: object) -> None:
        """Record durable completion or model a failed final database write."""
        if args[3] == "completed":
            if failure_stage == "checkpoint":
                raise RuntimeError("checkpoint")
            events.append("saved")
    repo.checkpoint.side_effect = checkpoint
    identifiers = [uuid4(), uuid4()]
    async def save(sequence: int, result: object, digest: str, extension: bool, key: str) -> None:
        """Use the same materialization function wired into the production runtime."""
        assert provider.submit_remote.await_count == sequence
        await save_production_chunk(repo, provider, media, storage, Mock(), identifiers[sequence - 1], sequence,
                                    Decimal(5), "extend_generated_video" if extension else "image_to_video",
                                    result, tmp_path, "bucket", "root/", digest, operation_key=key)
    async def progress(*args: object) -> None:
        """Check the next chunk cannot enter generating before the first is saved."""
        if args[1] == "generating" and args[2] == identifiers[1]:
            assert events == ["saved"]
    repo.progress.side_effect = progress
    request = generate_remote_sequence(repo, provider, Mock(), [(i, "scene", Decimal(5)) for i in identifiers],
                                       {}, "16:9", lambda _: False, save_output=save)
    if failure_stage:
        with pytest.raises(RuntimeError, match=failure_stage):
            await request
        provider.submit_remote.assert_awaited_once()
    else:
        await request
        assert events == ["saved", "saved"]


@pytest.mark.anyio
async def test_remote_chain_waits_before_next_submission() -> None:
    """Only completed IDs feed successors; the provider needs no media download API."""
    events = []
    async def submit(reference, prompt, duration, aspect, previous, authorize):
        await authorize()
        events.append(("submit", previous))
        return SimpleNamespace(id=str(len(events)), status="in_progress")
    async def completed(result):
        events.append(("completed", result.id))
        return SimpleNamespace(id=result.id, status="completed")
    provider = SimpleNamespace(submit_remote=submit, wait_completed=completed)
    journal = AsyncMock()
    chunks = [(uuid4(), "story", Decimal(5)) for _ in range(3)]
    outputs = await generate_remote_sequence(journal, provider, Mock(), chunks,
                                            {"type":"image","uri":"gs://bucket/image.png"}, "16:9", lambda _: False, save_output=AsyncMock())
    assert events == [("submit",None),("completed","1"),("submit","1"),("completed","3"),("submit","3"),("completed","5")]
    assert len(outputs) == 3
    assert [call.args[3] for call in journal.checkpoint.await_args_list] == ["prepared","submitted"] * 3


@pytest.mark.anyio
async def test_failed_completion_never_submits_next_chunk() -> None:
    """A returned interaction ID is insufficient to authorize continuation."""
    provider = SimpleNamespace(
        submit_remote=AsyncMock(return_value=SimpleNamespace(id="first")),
        wait_completed=AsyncMock(side_effect=RuntimeError("failed")),
    )
    with pytest.raises(RuntimeError):
        await generate_remote_sequence(AsyncMock(), provider, Mock(),
            [(uuid4(),"story",Decimal(5)) for _ in range(2)], {}, "16:9", lambda _:False, save_output=AsyncMock())
    provider.submit_remote.assert_awaited_once()


@pytest.mark.anyio
async def test_long_movie_starts_fresh_chains_every_three_turns() -> None:
    """Seven nine-second clips never extend a chain beyond its third turn."""
    results = [SimpleNamespace(id=f"clip-{i}", status="completed") for i in range(7)]
    provider = SimpleNamespace(
        submit_remote=AsyncMock(side_effect=results),
        wait_completed=AsyncMock(side_effect=results),
    )
    reference = {"uri": "files/original"}
    outputs = await generate_remote_sequence(AsyncMock(), provider, Mock(),
        [(uuid4(), "scene", Decimal(9)) for _ in range(7)], reference, "16:9", lambda _: False, save_output=AsyncMock())
    assert [c.args[4] for c in provider.submit_remote.await_args_list] == [
        None, "clip-0", "clip-1", None, "clip-3", "clip-4", None,
    ]
    assert all(c.args[0] is reference for c in provider.submit_remote.await_args_list)
    assert [output[2] for output in outputs] == [False, True, True, False, True, True, False]


@pytest.mark.anyio
async def test_completion_rejects_failed_or_missing_identity() -> None:
    """No local-file existence check substitutes for remote readiness."""
    provider = object.__new__(VideoGeneration)
    provider.deadline = 1
    with pytest.raises(RuntimeError, match="failed"):
        await provider.wait_completed(SimpleNamespace(id="id",status="failed"))
    with pytest.raises(ValueError, match="ID"):
        await provider.wait_completed(SimpleNamespace(status="completed"))
    ready = SimpleNamespace(id="id",status="completed")
    assert await provider.wait_completed(ready) is ready


@pytest.mark.anyio
async def test_gcs_registration_does_not_upload_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pass the exact GCS URI to the SDK registration API with ADC."""
    import google.auth
    credentials = Mock()
    default_credentials = Mock(return_value=(credentials, "project"))
    monkeypatch.setattr(google.auth, "default", default_credentials)
    register = Mock(return_value=SimpleNamespace(files=[SimpleNamespace(uri="files/reference")]))
    provider = object.__new__(VideoGeneration)
    provider.client = SimpleNamespace(files=SimpleNamespace(register_files=register))
    result = await provider.register_reference("gs://private-bucket/reference.png", "image/png")
    default_credentials.assert_called_once_with(scopes=[
        "https://www.googleapis.com/auth/cloud-platform",
        "https://www.googleapis.com/auth/devstorage.read_only",
    ])
    register.assert_called_once_with(auth=credentials, uris=["gs://private-bucket/reference.png"])
    assert result == {"type":"image","uri":"files/reference","mime_type":"image/png"}


@pytest.mark.anyio
async def test_registration_scope_failure_explains_reauthentication(monkeypatch: pytest.MonkeyPatch) -> None:
    """Preserve the scope failure cause and explain recovery without exposing payloads."""
    import google.auth
    from google.genai.errors import ClientError
    from omni_filmmaker.infrastructure.providers.video_generation import NotSubmitted

    monkeypatch.setattr(google.auth, "default", Mock(return_value=(Mock(), "project")))
    error = ClientError(403, {"error": {
        "message": "Request had insufficient authentication scopes.",
        "details": [{"reason": "ACCESS_TOKEN_SCOPE_INSUFFICIENT"}],
    }})
    provider = object.__new__(VideoGeneration)
    provider.client = SimpleNamespace(files=SimpleNamespace(register_files=Mock(side_effect=error)))
    with pytest.raises(NotSubmitted, match="setup-gemini-gcs-access.sh --login") as caught:
        await provider.register_reference("gs://private-bucket/reference.png", "image/png")
    assert caught.value.__cause__ is error
    assert "No video request was submitted" in str(caught.value)


@pytest.mark.anyio
async def test_remote_submission_uses_registered_image_and_completed_id() -> None:
    """Continuation requests have no local paths or Files API upload dependency."""
    create = Mock(return_value=SimpleNamespace(id="next",status="completed"))
    provider = object.__new__(VideoGeneration)
    provider.client = SimpleNamespace(interactions=SimpleNamespace(create=create))
    reference = {"type":"image","uri":"files/reference","mime_type":"image/png"}
    authorize = AsyncMock()
    await provider.submit_remote(reference, "Continue", Decimal(5), "16:9", "previous", authorize)
    request = create.call_args.kwargs
    assert request["previous_interaction_id"] == "previous"
    assert request["input"][0] == reference
    assert request["store"] is True
    assert "aspect_ratio" not in request["response_format"]
    authorize.assert_awaited_once()


@pytest.mark.anyio
@pytest.mark.parametrize("losses", [1, 3])
async def test_proven_output_loss_regenerates_under_its_own_journal_key(losses: int) -> None:
    """Only a proven loss is generated again, bounded, and never reusing a journal key."""
    from omni_filmmaker.domain.production.failures import OutputUnavailable

    results = [SimpleNamespace(id=f"clip-{i}", status="completed") for i in range(6)]
    provider = SimpleNamespace(
        submit_remote=AsyncMock(side_effect=results),
        wait_completed=AsyncMock(side_effect=results),
    )
    saved, keys = [], []
    async def save(sequence: int, result: object, digest: str, extension: bool, key: str) -> None:
        """Lose the first `losses` outputs the way a failed delivery file does."""
        keys.append(key)
        if len(keys) <= losses:
            raise OutputUnavailable("delivery file failed")
        saved.append(result.id)
    journal = AsyncMock()
    identifier = uuid4()
    request = generate_remote_sequence(journal, provider, Mock(), [(identifier, "scene", Decimal(5))],
                                       {}, "16:9", lambda _: False, save_output=save)
    if losses > 2:
        with pytest.raises(OutputUnavailable):
            await request
        assert provider.submit_remote.await_count == 3
    else:
        await request
        assert saved == ["clip-1"]
    expected = [f"{identifier}/generate"] + [
        f"{identifier}/generate/replacement-{n}" for n in range(1, 3)
    ]
    assert keys == expected[: min(losses + 1, 3)]


@pytest.mark.anyio
async def test_ambiguous_download_failure_is_never_generated_again() -> None:
    """Any failure other than a proven loss keeps the no-resubmission guarantee."""
    provider = SimpleNamespace(
        submit_remote=AsyncMock(return_value=SimpleNamespace(id="only")),
        wait_completed=AsyncMock(return_value=SimpleNamespace(id="only", status="completed")),
    )
    with pytest.raises(TimeoutError):
        await generate_remote_sequence(AsyncMock(), provider, Mock(), [(uuid4(), "scene", Decimal(5))],
                                       {}, "16:9", lambda _: False,
                                       save_output=AsyncMock(side_effect=TimeoutError("download")))
    provider.submit_remote.assert_awaited_once()
