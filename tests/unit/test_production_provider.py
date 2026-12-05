"""Exercise pinned SDK retry behavior with an in-memory HTTP transport."""

from pathlib import Path

import httpx
import pytest
from google import genai

from omni_filmmaker.infrastructure.providers import video_generation


def test_cli_extensions_omit_aspect_ratio_without_changing_fallback_options(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Both CLI extension forms omit aspect ratio while fallback options retain it."""
    from types import SimpleNamespace

    from omni_filmmaker.agents.cinematography import tools

    previous = tmp_path / "previous.mp4"
    previous.write_bytes(b"fixture")
    original = Path("tests/fixtures/reference.png")
    requests = []
    client = SimpleNamespace(
        files=SimpleNamespace(
            upload=lambda **_: SimpleNamespace(uri="fixture://uploaded")
        ),
        interactions=SimpleNamespace(create=lambda **kwargs: requests.append(kwargs)),
    )
    monkeypatch.setattr(tools, "_wait_for_active_uploaded_file", lambda *_: None)
    options = tools._omni_request_options("9:16")
    tools._create_uploaded_extension_interaction(
        client, "fixture", previous, original, "Continue", 9, options
    )
    tools._create_multi_turn_extension_interaction(
        client,
        "fixture",
        "previous-interaction",
        tools._image_input(original),
        "Continue",
        9,
        options,
    )
    assert len(requests) == 2
    assert all(
        r["response_format"] == {"type": "video", "delivery": "uri"} for r in requests
    )
    assert options["response_format"]["aspect_ratio"] == "9:16"


@pytest.mark.parametrize(
    "status,rejected",
    [(400, True), (401, True), (403, True), (429, False), (500, False)],
)
def test_generation_never_replays_an_ambiguous_http_failure(
    monkeypatch: pytest.MonkeyPatch,
    status: int,
    rejected: bool,
) -> None:
    """Each HTTP failure sends once; only explicit rejection statuses prove no submission."""
    calls = []
    original = genai.Client

    def respond(request: httpx.Request) -> httpx.Response:
        """Return a controlled potentially ambiguous provider failure."""
        calls.append(request.method)
        return httpx.Response(
            status,
            json={
                "error": {
                    "code": status,
                    "message": "Controlled unavailable",
                    "status": "INTERNAL",
                }
            },
        )

    def client(**kwargs: object) -> genai.Client:
        """Inject fake credentials and a local transport while preserving production retry policy."""
        options = dict(kwargs["http_options"])
        options["client_args"] = {"transport": httpx.MockTransport(respond)}
        return original(api_key="fixture", vertexai=False, http_options=options)

    monkeypatch.setattr(video_generation.genai, "Client", client)
    with (
        video_generation.generation_client(5) as provider,
        pytest.raises(Exception) as failure,
    ):
        provider.interactions.create(model="fixture", input="No real generation")
    assert calls == ["POST"]
    assert video_generation.conclusively_rejected(failure.value) is rejected


@pytest.mark.anyio
async def test_original_reference_and_fresh_authority_on_every_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "Path"
) -> None:
    """All three strategies preserve the original; revoked authority prevents final dispatch."""
    import base64
    from decimal import Decimal
    from pathlib import Path
    from types import SimpleNamespace

    from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia

    original_bytes = Path("tests/fixtures/reference.png").read_bytes()
    original, previous = tmp_path / "original.png", tmp_path / "previous.mp4"
    original.write_bytes(original_bytes)
    previous.write_bytes(b"fixture")
    reference = {
        "type": "image",
        "mime_type": "image/png",
        "data": base64.b64encode(original_bytes).decode(),
    }
    submissions, uploads = [], []

    def create(**kwargs: object) -> object:
        """Capture the final provider request without contacting a provider."""
        submissions.append(kwargs)
        return SimpleNamespace(id="operation")

    def upload(*, file: str) -> object:
        """Return a stable uploaded reference identity."""
        uploads.append(file)
        return SimpleNamespace(name=file, uri="fixture://" + file)

    client = SimpleNamespace(
        interactions=SimpleNamespace(create=create),
        files=SimpleNamespace(
            upload=upload,
            get=lambda **_: SimpleNamespace(state=SimpleNamespace(name="ACTIVE")),
        ),
    )
    monkeypatch.setattr(video_generation, "generation_client", lambda *_: client)

    async def frame(self: FFmpegMedia, *args: str) -> bytes:
        """Controlled frame output; real FFmpeg extraction is covered separately."""
        Path(args[-1]).write_bytes(original_bytes)
        return b""

    monkeypatch.setattr(FFmpegMedia, "command", frame)
    calls = 0

    async def authorize() -> None:
        """Represent a fresh short-transaction authority check."""
        nonlocal calls
        calls += 1

    provider = video_generation.VideoGeneration(5)
    for strategy in ("image_to_video", "extend_uploaded_video", "reference_to_video"):
        await provider.submit(
            strategy,
            reference,
            "Preserve Spanish and the saved story",
            previous,
            original,
            tmp_path,
            2,
            Decimal(9),
            "16:9",
            authorize,
        )
    assert reference in submissions[0]["input"]
    assert submissions[0]["response_format"]["aspect_ratio"] == "16:9"
    assert "aspect_ratio" not in submissions[1]["response_format"]
    assert submissions[1]["response_format"] == {"type": "video", "delivery": "uri"}
    assert submissions[2]["response_format"]["aspect_ratio"] == "16:9"
    assert str(original) in uploads and str(previous) in uploads
    assert {
        "type": "image",
        "uri": "fixture://" + str(original),
        "mime_type": "image/png",
    } in submissions[1]["input"]
    videos = [part for part in submissions[1]["input"] if part["type"] == "video"]
    assert videos == [
        {"type": "video", "uri": "fixture://" + str(previous), "mime_type": "video/mp4"}
    ]
    assert reference in submissions[2]["input"] and calls >= 6
    revoked_calls = 0

    async def revoke_before_dispatch() -> None:
        """Allow preparation and revoke the lease just before the paid request."""
        nonlocal revoked_calls
        revoked_calls += 1
        if revoked_calls == 2:
            raise ValueError("Expired lease")

    with pytest.raises(video_generation.NotSubmitted):
        await provider.submit(
            "image_to_video",
            reference,
            "Story",
            previous,
            original,
            tmp_path,
            1,
            Decimal(9),
            "16:9",
            revoke_before_dispatch,
        )
    assert len(submissions) == 3


def test_content_rejection_has_safe_actionable_reason() -> None:
    """Provider details select a public explanation without exposing arbitrary provider text."""
    from google.genai._gaos.lib.compat_errors import BadRequestError

    body = {
        "error": {
            "code": "content_blocked",
            "message": "Input contains photorealistic children. PRIVATE_PROVIDER_DETAIL",
        }
    }
    error = BadRequestError(
        "blocked",
        response=httpx.Response(
            400, request=httpx.Request("POST", "https://example.test")
        ),
        body=body,
    )
    reason = video_generation.rejection_reason(error)
    assert reason is not None and reason.code == "provider_children_blocked"
    assert "different reference" in str(reason)
    assert "PRIVATE_PROVIDER_DETAIL" not in str(reason)
    assert video_generation.rejection_reason(TimeoutError()) is None


@pytest.mark.anyio
@pytest.mark.parametrize("kind", ["video", "image"])
async def test_failed_input_processing_has_specific_public_error(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """A failed input is conclusively pre-submission and retains its identity."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from omni_filmmaker.domain.production.failures import GenerationRejected

    client = SimpleNamespace(files=SimpleNamespace(get=Mock(
        return_value=SimpleNamespace(state=SimpleNamespace(name="FAILED"))
    )))
    monkeypatch.setattr(video_generation, "generation_client", lambda *_: client)
    provider = video_generation.VideoGeneration(5)
    with pytest.raises(GenerationRejected) as caught:
        await provider.active_file(SimpleNamespace(name="file", uri="fixture://input"), kind)
    assert caught.value.code == f"provider_{kind}_input_failed"
    assert video_generation.conclusively_rejected(caught.value)


def test_previous_video_paths_are_resolved_and_attempt_scoped(tmp_path: Path) -> None:
    """Reject missing, empty, directory and cross-attempt paths before upload."""
    workspace = tmp_path / "attempt"
    workspace.mkdir()
    video = workspace / "cumulative.mp4"
    video.write_bytes(b"video")
    assert video_generation.validated_video_path(video, workspace) == video.resolve()
    outside = tmp_path / "other.mp4"
    outside.write_bytes(b"other")
    empty = workspace / "empty.mp4"
    empty.touch()
    alias = workspace / "alias.mp4"
    alias.symlink_to(outside)
    for path in (workspace / "missing.mp4", empty, workspace, outside, alias):
        with pytest.raises(video_generation.NotSubmitted):
            video_generation.validated_video_path(path, workspace)


def test_output_uri_poll_and_download_use_returned_file(tmp_path: Path) -> None:
    """The generated file URI is distinct from the destination on local disk."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from omni_filmmaker.agents.cinematography import tools

    uri = "https://generativelanguage.googleapis.com/v1beta/files/generated123:download?alt=media"
    client = SimpleNamespace(files=SimpleNamespace(
        get=Mock(return_value=SimpleNamespace(state=SimpleNamespace(name="ACTIVE"))),
        download=Mock(return_value=b"video output"),
    ))
    destination = tmp_path / "cumulative.mp4"
    tools._write_output_video(client, SimpleNamespace(output_video=SimpleNamespace(data=None, uri=uri)), destination, 2)
    client.files.get.assert_called_once_with(name="files/generated123")
    client.files.download.assert_called_once_with(file=uri)
    assert destination.read_bytes() == b"video output"


@pytest.mark.anyio
async def test_generated_extension_uses_matching_interaction_without_upload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A downloaded cumulative clip is continued by its exact stored interaction ID."""
    from decimal import Decimal
    from types import SimpleNamespace
    from unittest.mock import AsyncMock, Mock
    from omni_filmmaker.agents.cinematography import tools

    create = Mock(return_value=SimpleNamespace(id="next"))
    upload = Mock()
    client = SimpleNamespace(interactions=SimpleNamespace(create=create), files=SimpleNamespace(upload=upload))
    monkeypatch.setattr(video_generation, "generation_client", lambda *_: client)
    monkeypatch.setattr(tools, "_write_output_video", lambda client, interaction, path, index: path.write_bytes(b"video"))
    provider = video_generation.VideoGeneration(5)
    previous = tmp_path / "previous-cumulative.mp4"
    await provider.write_output(SimpleNamespace(id="previous-id"), previous, 1)
    reference = {"type":"image", "data":"fixture", "mime_type":"image/png"}
    await provider.submit("extend_generated_video", reference, "Continue speaking", previous,
                          tmp_path / "original.png", tmp_path, 2, Decimal(5), "16:9", AsyncMock())
    request = create.call_args.kwargs
    assert request["previous_interaction_id"] == "previous-id"
    assert request["store"] is True
    assert "aspect_ratio" not in request["response_format"]
    assert reference in request["input"]
    upload.assert_not_called()
    other = tmp_path / "other.mp4"
    other.write_bytes(b"unrelated")
    with pytest.raises(video_generation.NotSubmitted, match="interaction ID"):
        await provider.submit("extend_generated_video", reference, "Continue", other,
                              tmp_path / "original.png", tmp_path, 3, Decimal(5), "16:9", AsyncMock())
    assert create.call_count == 1


@pytest.mark.parametrize("recoverable", [True, False])
def test_failed_uri_reads_same_interaction_without_regeneration(tmp_path: Path, recoverable: bool) -> None:
    """Read-only recovery never issues another generation or writes missing output."""
    import base64
    from types import SimpleNamespace
    from unittest.mock import Mock
    from omni_filmmaker.agents.cinematography import tools

    get = Mock(return_value=SimpleNamespace(
        id="original",
        output_video=SimpleNamespace(
            data=base64.b64encode(b"recovered video").decode() if recoverable else None
        ),
        model_dump=Mock(return_value={}),
    ))
    create = Mock()
    download = Mock(side_effect=RuntimeError("file is gone"))
    client = SimpleNamespace(
        files=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state=SimpleNamespace(name="FAILED"))), download=download),
        interactions=SimpleNamespace(get=get, create=create),
    )
    output = SimpleNamespace(id="original", output_video=SimpleNamespace(data=None, uri="files/failed"))
    destination = tmp_path / "video.mp4"
    if recoverable:
        tools._write_output_video(client, output, destination, 1)
        assert destination.read_bytes() == b"recovered video"
    else:
        with pytest.raises(RuntimeError, match="No replacement generation"):
            tools._write_output_video(client, output, destination, 1)
        assert not destination.exists()
    get.assert_called_with("original", timeout=30)
    create.assert_not_called()
    assert download.called


def test_failed_file_state_still_downloads_the_delivered_bytes(tmp_path: Path) -> None:
    """A FAILED Files API state never blocks a delivery URL that still serves the video."""
    from types import SimpleNamespace
    from unittest.mock import Mock
    from omni_filmmaker.agents.cinematography import tools

    uri = "https://generativelanguage.googleapis.com/v1beta/files/h1uoowatmbyt:download?alt=media"
    download = Mock(return_value=b"delivered video")
    get = Mock()
    create = Mock()
    client = SimpleNamespace(
        files=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state=SimpleNamespace(name="FAILED"))), download=download),
        interactions=SimpleNamespace(get=get, create=create),
    )
    destination = tmp_path / "video.mp4"
    tools._write_output_video(client, SimpleNamespace(id="original", output_video=SimpleNamespace(data=None, uri=uri)), destination, 1)
    assert destination.read_bytes() == b"delivered video"
    download.assert_called_once_with(file=uri)
    get.assert_not_called()
    create.assert_not_called()


def test_payload_video_is_found_when_the_shortcut_field_is_empty(tmp_path: Path) -> None:
    """The SDK-only output_video shortcut being empty does not mean the video is lost."""
    import base64
    from types import SimpleNamespace
    from unittest.mock import Mock
    from omni_filmmaker.agents.cinematography import tools

    payload = {"output": [{"content": [
        {"type": "text", "text": "ignored"},
        {"type": "video", "mime_type": "video/mp4", "data": base64.b64encode(b"payload video").decode()},
    ]}]}
    client = SimpleNamespace(
        files=SimpleNamespace(get=Mock(return_value=SimpleNamespace(state=SimpleNamespace(name="FAILED"))),
                              download=Mock(side_effect=RuntimeError("gone"))),
        interactions=SimpleNamespace(
            get=Mock(return_value=SimpleNamespace(id="original", output_video=None, model_dump=Mock(return_value=payload))),
            create=Mock(),
        ),
    )
    destination = tmp_path / "video.mp4"
    tools._write_output_video(client, SimpleNamespace(id="original", output_video=SimpleNamespace(data=None, uri="files/failed")), destination, 1)
    assert destination.read_bytes() == b"payload video"
    client.interactions.create.assert_not_called()


@pytest.mark.anyio
async def test_edit_task_omits_the_aspect_ratio_its_input_video_decides(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Omni rejects an explicit aspect ratio on an edit, so the request must omit it."""
    from decimal import Decimal
    from types import SimpleNamespace

    source = tmp_path / "editing.mp4"
    source.write_bytes(b"fixture")
    submissions = []
    client = SimpleNamespace(
        interactions=SimpleNamespace(
            create=lambda **kwargs: submissions.append(kwargs) or SimpleNamespace(id="i")
        ),
        files=SimpleNamespace(
            upload=lambda *, file: SimpleNamespace(name=file, uri="fixture://" + file),
            get=lambda **_: SimpleNamespace(state=SimpleNamespace(name="ACTIVE")),
        ),
    )
    monkeypatch.setattr(video_generation, "generation_client", lambda *_: client)

    async def authorize() -> None:
        """Represent a fresh short-transaction authority check."""

    await video_generation.VideoGeneration(5).submit(
        "edit_video",
        {"type": "image", "uri": "fixture://reference", "mime_type": "image/jpeg"},
        "Change the car colour to red",
        source,
        tmp_path / "reference-image",
        tmp_path,
        1,
        Decimal(9),
        "16:9",
        authorize,
    )
    assert submissions[0]["generation_config"] == {"video_config": {"task": "edit"}}
    assert submissions[0]["response_format"] == {"type": "video", "delivery": "uri"}
    assert [part["type"] for part in submissions[0]["input"]] == ["video", "text"]


@pytest.mark.anyio
async def test_readiness_polling_survives_a_transient_provider_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A 500 while polling a read is retried; an explicit rejection is not."""
    from types import SimpleNamespace

    from omni_filmmaker.domain.production.failures import GenerationRejected

    async def instant(_: float) -> None:
        """Remove the poll interval from the test's wall clock."""

    monkeypatch.setattr(video_generation.asyncio, "sleep", instant)
    states = [RuntimeError("500 INTERNAL"), SimpleNamespace(state=SimpleNamespace(name="ACTIVE"))]

    def get(**_: object) -> object:
        """Fail once the way a transient provider error arrives, then succeed."""
        result = states.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    client = SimpleNamespace(files=SimpleNamespace(get=get))
    monkeypatch.setattr(video_generation, "generation_client", lambda *_: client)
    provider = video_generation.VideoGeneration(5)
    uploaded = SimpleNamespace(name="files/x", uri="fixture://x")
    assert await provider.active_file(uploaded, "video") == "fixture://x"

    def rejected(**_: object) -> object:
        """Represent a conclusive provider refusal of the uploaded input."""
        raise GenerationRejected("provider_request_rejected")

    client.files.get = rejected
    with pytest.raises(GenerationRejected):
        await provider.active_file(uploaded, "video")
