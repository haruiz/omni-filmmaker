"""Provider client policy for non-idempotent project generation submissions."""

import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
from pathlib import Path

from google import genai

from omni_filmmaker.domain.production.failures import (
    GenerationRejected,
    OutputUnavailable,
)


def generation_client(deadline_seconds: int, api_key: str | None = None) -> genai.Client:
    """Disable SDK-level submission retries; ambiguous acceptance belongs to reconciliation.

    Use explicit settings credentials before SDK environment fallbacks, so a
    worker that reads the key from the root .env authorizes the same way the
    runtime service does from its own process environment.
    """
    # Request minimum retries for the Files API; explicitly disable NextGen retries below.
    client = genai.Client(
        **({"api_key": api_key} if api_key else {}),
        http_options={
            "timeout": deadline_seconds * 1000,
            "retry_options": {"attempts": 0},
        },
    )

    # This pinned SDK normalizes HttpRetryOptions(0) to 1, then treats that as
    # one *retry* in the NextGen adapter. Disable the generated transport policy
    # explicitly; a regression test counts actual HTTP requests on a 500 response.
    client.interactions.sdk_configuration.retry_config = None
    return client


def conclusively_rejected(error: Exception) -> bool:
    """Recognize only explicit provider validation/auth/refusal responses, never timeouts."""
    from google.genai._gaos.errors import GenAiError
    from google.genai._gaos.lib.compat_errors import APIError as InteractionsAPIError
    from google.genai.errors import APIError

    return (
        isinstance(error, (NotSubmitted, GenerationRejected))
        or isinstance(error, (GenAiError, APIError, InteractionsAPIError))
        and getattr(error, "status_code", getattr(error, "code", None))
        in {400, 401, 403, 404, 422}
    )


class NotSubmitted(ValueError):
    """Preparation failed before a video interaction could be submitted."""


def rejection_reason(error: Exception) -> GenerationRejected | None:
    """Map explicit provider rejections to public messages without exposing raw payloads."""
    if not conclusively_rejected(error) or isinstance(error, NotSubmitted):
        return None
    body = getattr(error, "body", None)
    detail = body.get("error", body) if isinstance(body, dict) else {}
    if isinstance(detail, dict) and detail.get("code") == "content_blocked":
        code = (
            "provider_children_blocked"
            if "photorealistic children" in str(detail.get("message", "")).lower()
            else "provider_content_blocked"
        )
    elif getattr(error, "status_code", getattr(error, "code", None)) in {401, 403}:
        code = "provider_auth_rejected"
    else:
        code = "provider_request_rejected"
    return GenerationRejected(code)


def validated_video_path(path: Path, workspace: Path) -> Path:
    """Resolve a nonempty local MP4 within the current attempt workspace."""
    try:
        resolved = path.resolve(strict=True)
        root = workspace.resolve(strict=True)
    except OSError as error:
        raise NotSubmitted("Previous video path does not exist") from error
    if not resolved.is_relative_to(root):
        raise NotSubmitted("Previous video belongs to a different workspace")
    if resolved.suffix.lower() != ".mp4" or not resolved.is_file() or resolved.stat().st_size == 0:
        raise NotSubmitted("Previous video must be a nonempty MP4 file")
    return resolved


class VideoGeneration:
    """Bounded provider adapter with fresh authorization immediately before paid dispatch."""

    def __init__(self, deadline_seconds: int, api_key: str | None = None) -> None:
        """Own one no-replay provider client for the attempt workspace lifetime."""
        self.client = generation_client(deadline_seconds, api_key)
        self.deadline = deadline_seconds
        self.downloaded_interactions: dict[Path, str] = {}

    async def register_reference(self, uri: str, mime_type: str) -> dict[str, str]:
        """Register a private GCS object through ADC without transferring its bytes."""
        import google.auth

        try:
            credentials, _ = await asyncio.to_thread(
                google.auth.default,
                scopes=[
                    "https://www.googleapis.com/auth/cloud-platform",
                    "https://www.googleapis.com/auth/devstorage.read_only",
                ],
            )
            result = await asyncio.to_thread(
                self.client.files.register_files, auth=credentials, uris=[uri]
            )
            files = result.files or []
            if len(files) != 1 or not files[0].uri:
                raise ValueError("Registration returned no file")
            return {"type": "image", "uri": files[0].uri, "mime_type": mime_type}
        except Exception as error:
            if "ACCESS_TOKEN_SCOPE_INSUFFICIENT" in str(error):
                raise NotSubmitted(
                    "GCS reference registration failed: the ADC access token lacks required OAuth scopes. "
                    "Run ./scripts/setup-gemini-gcs-access.sh --login to grant cloud-platform and "
                    "devstorage.read_only scopes, then restart the production runtime and worker. "
                    "No video request was submitted."
                ) from error
            raise NotSubmitted(
                "GCS reference registration failed. Check application-default credentials and Gemini service-agent Storage Object Viewer access to the bucket. No video request was submitted."
            ) from error

    async def submit_remote(
        self, reference: dict, prompt: str, duration: Decimal,
        aspect_ratio: str, previous_id: str | None,
        authorize: Callable[[], Awaitable[None]],
    ) -> object:
        """Submit one stored interaction without reading or uploading local media."""
        from omni_filmmaker.agents.cinematography import tools as legacy

        options = legacy._omni_request_options(aspect_ratio)
        if previous_id:
            options = legacy._extension_request_options(options)
            options["previous_interaction_id"] = previous_id
            inputs = [reference, {"type": "text", "text": legacy._extension_prompt_text(prompt, float(duration))}]
        else:
            inputs = legacy._first_chunk_interaction_input(reference, prompt)
        await authorize()
        try:
            return await asyncio.to_thread(
                self.client.interactions.create, model=legacy.OMNI_VIDEO_MODEL,
                input=inputs, **options,
            )
        except Exception as error:
            reason = rejection_reason(error)
            if reason:
                raise reason from error
            raise

    async def wait_completed(self, interaction: object) -> object:
        """Poll a known interaction to completion; never infer readiness from an ID."""
        identifier = getattr(interaction, "id", None)
        if not isinstance(identifier, str) or not identifier:
            raise ValueError("Provider response has no interaction ID")
        async with asyncio.timeout(self.deadline):
            current = interaction
            while True:
                if getattr(current, "id", None) != identifier:
                    raise ValueError("Provider returned a different interaction ID")
                status = str(getattr(current, "status", ""))
                if status == "completed":
                    return current
                if status in {"failed", "cancelled", "incomplete"}:
                    raise RuntimeError(f"Video interaction ended with status {status}")
                if status not in {"in_progress", "requires_action"}:
                    raise RuntimeError("Provider returned an unsupported video status")
                await asyncio.sleep(2)
                current = await asyncio.to_thread(self.client.interactions.get, identifier, timeout=30)

    async def active_file(self, file: object, kind: str = "image") -> str:
        """Poll uploaded reference readiness with bounded, read-only operations."""
        name = getattr(file, "name", None)
        uri = getattr(file, "uri", None)
        if not name or not uri:
            raise NotSubmitted("Uploaded reference identity unavailable")
        for _ in range(120):
            try:
                latest = await asyncio.to_thread(self.client.files.get, name=name)
            except Exception as error:
                # Readiness polling is a read taken before any paid dispatch, so a
                # transient provider failure is worth another poll; only an
                # explicit rejection ends the preparation.
                if conclusively_rejected(error):
                    raise
                await asyncio.sleep(5)
                continue
            state = getattr(getattr(latest, "state", None), "name", None)
            if state == "ACTIVE":
                return uri
            if state == "FAILED":
                raise GenerationRejected("provider_video_input_failed" if kind == "video" else "provider_image_input_failed")
            await asyncio.sleep(5)
        raise NotSubmitted("Reference upload readiness deadline exceeded")

    async def submit(
        self,
        strategy: str,
        reference: dict,
        prompt: str,
        previous: Path | None,
        original: Path,
        workspace: Path,
        sequence: int,
        duration: Decimal,
        aspect_ratio: str,
        authorize: Callable[[], Awaitable[None]],
    ) -> object:
        """Prepare references, revalidate current authority, then submit once only."""
        from omni_filmmaker.agents.cinematography import tools as legacy
        from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia

        async with asyncio.timeout(self.deadline):
            try:
                await authorize()
                if previous is not None:
                    previous = await asyncio.to_thread(validated_video_path, previous, workspace)
                options = legacy._omni_request_options(aspect_ratio)
                if strategy == "image_to_video":
                    inputs = legacy._first_chunk_interaction_input(reference, prompt)
                    task = "image_to_video"
                elif strategy == "extend_generated_video" and previous is not None:
                    identifier = self.downloaded_interactions.get(previous)
                    if not identifier:
                        raise NotSubmitted("Previous generated video has no matching interaction ID")
                    inputs = [reference, {"type": "text", "text": (
                        "Extend the previously generated video with a seamless continuation. "
                        + legacy._extension_prompt_text(prompt, float(duration))
                    )}]
                    task = "extend"
                    options = legacy._extension_request_options(options)
                    options["previous_interaction_id"] = identifier
                elif strategy == "extend_uploaded_video" and previous is not None:
                    video_file = await asyncio.to_thread(
                        self.client.files.upload, file=str(previous)
                    )
                    await authorize()
                    reference_file = await asyncio.to_thread(
                        self.client.files.upload, file=str(original)
                    )
                    video_uri, reference_uri = await asyncio.gather(
                        self.active_file(video_file, "video"), self.active_file(reference_file, "image")
                    )
                    inputs = [
                        {"type": "video", "uri": video_uri, "mime_type": "video/mp4"},
                        {
                            "type": "image",
                            "uri": reference_uri,
                            "mime_type": reference["mime_type"],
                        },
                        {
                            "type": "text",
                            "text": legacy._uploaded_extension_prompt_text(
                                prompt, float(duration)
                            ),
                        },
                    ]
                    task = "extend"
                    options = legacy._extension_request_options(options)
                elif strategy == "edit_video" and previous is not None:
                    # Omni edits an uploaded video in place: video + instruction, task "edit".
                    video_file = await asyncio.to_thread(
                        self.client.files.upload, file=str(previous)
                    )
                    await authorize()
                    video_uri = await self.active_file(video_file, "video")
                    inputs = [
                        {"type": "video", "uri": video_uri, "mime_type": "video/mp4"},
                        {"type": "text", "text": prompt},
                    ]
                    task = "edit"
                    # An edit keeps the shape of the video it edits, and Omni
                    # rejects the request outright when one is requested anyway.
                    options = legacy._extension_request_options(options)
                elif strategy == "reference_to_video" and previous is not None:
                    frame = workspace / f"continuity-{sequence}.png"
                    await FFmpegMedia(min(self.deadline, 600)).command(
                        "ffmpeg",
                        "-v",
                        "error",
                        "-y",
                        "-sseof",
                        "-0.1",
                        "-i",
                        str(previous),
                        "-frames:v",
                        "1",
                        str(frame),
                    )
                    inputs = legacy._continuation_chunk_interaction_input(
                        legacy._image_input(frame), reference, prompt
                    )
                    task = "reference_to_video"
                else:
                    raise NotSubmitted(
                        "Unsupported generation strategy or missing previous video"
                    )
                await authorize()
            except (GenerationRejected, NotSubmitted):
                raise
            except Exception as error:
                raise NotSubmitted(
                    "Preparation ended before video submission"
                ) from error
            # This thread performs only the final request, never a chain that could
            # submit much later after its original lease validation expired.
            try:
                return await asyncio.to_thread(
                    self.client.interactions.create,
                    model=legacy.OMNI_VIDEO_MODEL,
                    input=inputs,
                    generation_config=legacy._video_generation_config(task),
                    **options,
                )
            except Exception as error:
                reason = rejection_reason(error)
                if reason is not None:
                    raise reason from error
                raise

    async def write_output(
        self, interaction: object, destination: Path, sequence: int
    ) -> None:
        """Download known output without issuing a replacement generation request."""
        from omni_filmmaker.agents.cinematography import tools as legacy

        destination = destination.resolve()
        if not destination.parent.is_dir() or destination.suffix.lower() != ".mp4":
            raise ValueError("Video destination must be an MP4 inside an existing workspace")
        try:
            await asyncio.wait_for(
                asyncio.to_thread(
                    legacy._write_output_video,
                    self.client,
                    interaction,
                    destination,
                    sequence,
                ),
                self.deadline,
            )
        except legacy.GeneratedVideoFileFailed as error:
            # Proven loss of a paid output; the caller may authorize a replacement.
            raise OutputUnavailable(str(error)) from error

        if not destination.is_file() or destination.stat().st_size == 0:
            raise ValueError("Provider download did not create a nonempty video file")
        identifier = getattr(interaction, "id", None)
        if isinstance(identifier, str) and identifier:
            self.downloaded_interactions[destination] = identifier

    async def close(self) -> None:
        """Release provider HTTP resources even after an interrupted attempt."""
        await asyncio.to_thread(self.client.close)
