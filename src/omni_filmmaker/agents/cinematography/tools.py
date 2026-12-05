"""Tools for generating chunk videos with Gemini Omni Flash."""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.adk.tools import ToolContext
from google.genai import types as genai_types

from omni_filmmaker.agents.production_tools import combine_generated_videos


OMNI_VIDEO_MODEL = "gemini-omni-1.1-flash"
CHUNK_VIDEO_SECONDS = 9
MAX_EXTENSION_TOTAL_SECONDS = 40
STORED_VIDEO_READ_ATTEMPTS = 3
STORED_VIDEO_READ_DELAY_SECONDS = 5
OUTPUT_VIDEOS_DIR_NAME = "output_videos"
REFERENCE_IMAGE_ARTIFACT_NAME = "reference_image.png"
COMBINED_MOVIE_ARTIFACT_NAME = "combined_movie.mp4"


async def generate_videos_from_session(
    tool_context: ToolContext,
    initial_reference_path: str = "",
    output_dir: str = OUTPUT_VIDEOS_DIR_NAME,
    aspect_ratio: str = "16:9",
    use_video_extension: bool = True,
) -> dict[str, Any]:
    """Generate videos from storyboard data saved in ADK session state.

    Args:
        tool_context: ADK tool context used to read session state and uploaded
            image references.
        initial_reference_path: Deprecated compatibility argument. The reference
            image is always loaded from the ``reference_image.png`` ADK artifact.
        output_dir: Compatibility argument forwarded to
            ``generate_chunk_videos``. Generated videos are still saved in the
            repository-level ``output_videos`` folder.
        aspect_ratio: Video aspect ratio supported by Gemini Omni, such as
            ``16:9`` or ``9:16``.
        use_video_extension: Prefer reference-anchored Gemini Omni extension for
            continuation chunks using the previous clip and original image.

    Returns:
        Dictionary with generation status, output folder, and local video URLs.
    """
    from omni_filmmaker.runtime.execution_context import authority
    if authority.get() is not None:
        from omni_filmmaker.runtime.generate import generate_project_video
        return await generate_project_video(tool_context, aspect_ratio)
    state = _session_state(tool_context)
    producer_chunk_plan = state.get("producer_chunk_plan")
    if producer_chunk_plan is None:
        return {
            "status": "error",
            "message": "No producer_chunk_plan was found in ADK session state.",
            "videos": [],
        }

    chunks_json = json.dumps(
        {
            "producer_chunk_plan": _jsonable(producer_chunk_plan),
            "director_evaluation": _jsonable(state.get("director_evaluation", {})),
        },
        default=str,
    )

    return await generate_chunk_videos(
        chunks_json=chunks_json,
        initial_reference_path=initial_reference_path,
        output_dir=output_dir,
        aspect_ratio=aspect_ratio,
        tool_context=tool_context,
        use_video_extension=use_video_extension,
    )


async def generate_chunk_videos(
    chunks_json: str,
    initial_reference_path: str,
    output_dir: str,
    aspect_ratio: str,
    tool_context: ToolContext,
    use_video_extension: bool = True,
) -> dict[str, Any]:
    """Generate one video segment per producer chunk.

    Args:
        chunks_json: JSON string containing either a list of scored chunks or an
            object with a ``chunks`` list.
        initial_reference_path: Deprecated compatibility argument. Ignored so
            video generation always uses the ``reference_image.png`` ADK
            artifact.
        output_dir: Ignored for placement. Generated MP4 files are always saved
            in the repository-level ``output_videos`` folder.
        aspect_ratio: Video aspect ratio supported by Gemini Omni, such as
            ``16:9`` or ``9:16``.
        use_video_extension: Prefer reference-anchored Gemini Omni extension for
            continuation chunks using the previous clip and original image.

    Returns:
        Dictionary with generation status, output folder, and local video URLs.

    Raises:
        RuntimeError: If a previous chunk video is missing during sequential
            generation or Gemini Omni does not return video data.
        TimeoutError: If a URI-delivered Gemini video does not become active.
    """
    load_dotenv()

    chunks = _extract_chunks(chunks_json)
    if not chunks:
        return {
            "status": "error",
            "message": "No chunks were provided.",
            "videos": [],
        }

    reference_input = await _resolve_initial_reference_input(
        initial_reference_path,
        tool_context,
    )
    if reference_input is None:
        return {
            "status": "error",
            "message": (
                "No reference_image.png ADK artifact was found. Upload the "
                "reference image in the same ADK session before running the "
                "production workflow."
            ),
            "videos": [],
        }

    output_path = _output_videos_path()
    output_path.mkdir(parents=True, exist_ok=True)
    reference_image_path = _write_reference_image_file(reference_input, output_path)

    client = genai.Client()
    request_options = _omni_request_options(aspect_ratio)
    videos: list[dict[str, Any]] = []
    previous_video_path: Path | None = None
    previous_interaction_id: str | None = None
    generated_duration_seconds = 0.0
    overall_start = time.monotonic()
    _log_progress(
        f"Starting Gemini Omni video generation for {len(chunks)} chunks "
        f"into {output_path}."
    )

    for index, chunk in enumerate(chunks, start=1):
        chunk_start = time.monotonic()
        prompt = _build_video_prompt(chunk, index)
        chunk_duration_seconds = _chunk_duration_seconds(chunk)
        file_name = f"chunk_{index:03d}.mp4"
        video_path = output_path / file_name
        extension_output_path: Path | None = None
        use_extension_for_chunk = _should_extend_from_previous_interaction(
            enabled=use_video_extension,
            chunk_index=index,
            previous_interaction_id=previous_interaction_id,
            generated_duration_seconds=generated_duration_seconds,
            chunk_duration_seconds=chunk_duration_seconds,
        )
        task = _chunk_generation_task(index, use_extension_for_chunk)
        _log_progress(
            f"Chunk {index}/{len(chunks)}: requesting {chunk_duration_seconds:g}s "
            f"video with task={task}."
        )

        fallback_reason: str | None = None
        if index == 1:
            interaction = client.interactions.create(
                model=OMNI_VIDEO_MODEL,
                input=_first_chunk_interaction_input(reference_input, prompt),
                generation_config=_video_generation_config("image_to_video"),
                **request_options,
            )
        elif use_extension_for_chunk:
            try:
                extension_output_path = (
                    output_path / f"extended_chunk_{index:03d}.mp4"
                )
                interaction = _create_uploaded_extension_interaction(
                    client=client,
                    model=OMNI_VIDEO_MODEL,
                    previous_video_path=previous_video_path,
                    reference_image_path=reference_image_path,
                    prompt=prompt,
                    duration_seconds=chunk_duration_seconds,
                    request_options=request_options,
                )
                task = "extend_uploaded_video"
            except Exception as exc:
                fallback_reason = f"{type(exc).__name__}: {exc}"
                _log_progress(
                    f"Chunk {index}/{len(chunks)}: reference-anchored uploaded "
                    "extension failed; falling back to multi-turn extension. "
                    f"{fallback_reason}"
                )
                try:
                    interaction = _create_multi_turn_extension_interaction(
                        client=client,
                        model=OMNI_VIDEO_MODEL,
                        previous_interaction_id=previous_interaction_id,
                        reference_input=reference_input,
                        prompt=prompt,
                        duration_seconds=chunk_duration_seconds,
                        request_options=request_options,
                    )
                    task = "extend"
                except Exception as multi_turn_exc:
                    fallback_reason = (
                        f"{fallback_reason}; multi-turn extension failed with "
                        f"{type(multi_turn_exc).__name__}: {multi_turn_exc}"
                    )
                    _log_progress(
                        f"Chunk {index}/{len(chunks)}: multi-turn extension failed; "
                        "falling back to previous-frame reference_to_video. "
                        f"{type(multi_turn_exc).__name__}: {multi_turn_exc}"
                    )
                    interaction = _create_reference_to_video_interaction(
                        client=client,
                        model=OMNI_VIDEO_MODEL,
                        previous_video_path=previous_video_path,
                        output_path=output_path,
                        chunk_index=index,
                        reference_input=reference_input,
                        prompt=prompt,
                        request_options=request_options,
                    )
                    task = "reference_to_video"
                    extension_output_path = None
        else:
            if use_video_extension and previous_interaction_id is None:
                _log_progress(
                    f"Chunk {index}/{len(chunks)}: no previous interaction id; "
                    "using uploaded-video extension."
                )
                extension_output_path = (
                    output_path / f"extended_chunk_{index:03d}.mp4"
                )
                try:
                    interaction = _create_uploaded_extension_interaction(
                        client=client,
                        model=OMNI_VIDEO_MODEL,
                        previous_video_path=previous_video_path,
                        reference_image_path=reference_image_path,
                        prompt=prompt,
                        duration_seconds=chunk_duration_seconds,
                        request_options=request_options,
                    )
                    task = "extend_uploaded_video"
                except Exception as exc:
                    fallback_reason = (
                        f"uploaded extension failed with {type(exc).__name__}: {exc}"
                    )
                    _log_progress(
                        f"Chunk {index}/{len(chunks)}: uploaded extension failed; "
                        "falling back to previous-frame reference_to_video. "
                        f"{type(exc).__name__}: {exc}"
                    )
                    interaction = _create_reference_to_video_interaction(
                        client=client,
                        model=OMNI_VIDEO_MODEL,
                        previous_video_path=previous_video_path,
                        output_path=output_path,
                        chunk_index=index,
                        reference_input=reference_input,
                        prompt=prompt,
                        request_options=request_options,
                    )
                    task = "reference_to_video"
                    extension_output_path = None
            elif use_video_extension:
                _log_progress(
                    f"Chunk {index}/{len(chunks)}: extension total would exceed "
                    f"{MAX_EXTENSION_TOTAL_SECONDS}s; using previous-frame "
                    "reference_to_video."
                )
                interaction = _create_reference_to_video_interaction(
                    client=client,
                    model=OMNI_VIDEO_MODEL,
                    previous_video_path=previous_video_path,
                    output_path=output_path,
                    chunk_index=index,
                    reference_input=reference_input,
                    prompt=prompt,
                    request_options=request_options,
                )
            else:
                interaction = _create_reference_to_video_interaction(
                    client=client,
                    model=OMNI_VIDEO_MODEL,
                    previous_video_path=previous_video_path,
                    output_path=output_path,
                    chunk_index=index,
                    reference_input=reference_input,
                    prompt=prompt,
                    request_options=request_options,
                )

        _log_progress(
            f"Chunk {index}/{len(chunks)}: Gemini request returned in "
            f"{_elapsed_seconds(chunk_start)}s; writing output video."
        )
        if extension_output_path is None:
            _write_output_video(client, interaction, video_path, index)
        else:
            _write_output_video(client, interaction, extension_output_path, index)
            _extract_video_tail(
                input_path=extension_output_path,
                output_path=video_path,
                duration_seconds=chunk_duration_seconds,
            )
        previous_video_path = video_path
        previous_interaction_id = getattr(interaction, "id", None)
        generated_duration_seconds += chunk_duration_seconds
        _log_progress(
            f"Chunk {index}/{len(chunks)}: saved {video_path} in "
            f"{_elapsed_seconds(chunk_start)}s."
        )

        videos.append(
            {
                "chunk_id": chunk.get("chunk_id", index),
                "score": chunk.get("score"),
                "path": str(video_path),
                "url": video_path.as_uri(),
                "interaction_id": getattr(interaction, "id", None),
                "duration_seconds": chunk_duration_seconds,
                "task": task,
                "reference_image_artifact": REFERENCE_IMAGE_ARTIFACT_NAME,
                "reference_image_passed": True,
                "extension_fallback_reason": fallback_reason,
            }
        )

    combine_start = time.monotonic()
    _log_progress("Combining generated chunks with ffmpeg.")
    combined_video = combine_generated_videos(
        input_dir=str(output_path),
        output_path=str(output_path / COMBINED_MOVIE_ARTIFACT_NAME),
        reencode=False,
    )
    _log_progress(f"ffmpeg combine finished in {_elapsed_seconds(combine_start)}s.")
    artifact_start = time.monotonic()
    _log_progress(f"Saving {COMBINED_MOVIE_ARTIFACT_NAME} as an ADK artifact.")
    combined_video_artifact = await _save_video_artifact(
        tool_context=tool_context,
        video_path=Path(combined_video["path"]),
        artifact_name=COMBINED_MOVIE_ARTIFACT_NAME,
    )
    _log_progress(
        f"Video generation completed in {_elapsed_seconds(overall_start)}s."
    )
    _log_progress(
        f"Saved combined artifact in {_elapsed_seconds(artifact_start)}s."
    )

    return {
        "status": "success",
        "model": OMNI_VIDEO_MODEL,
        "reference_image_artifact": REFERENCE_IMAGE_ARTIFACT_NAME,
        "reference_image_passed_to_all_chunks": True,
        "output_dir": str(output_path),
        "videos": videos,
        "video_urls": [video["url"] for video in videos],
        "combined_video": combined_video,
        "combined_video_url": combined_video["url"],
        "combined_video_artifact": combined_video_artifact,
    }


def _session_state(tool_context: ToolContext) -> dict[str, Any]:
    """Return the current ADK session state as a dictionary.

    Args:
        tool_context: ADK tool context for the current invocation.

    Returns:
        Session state dictionary, or an empty dictionary when unavailable.
    """
    invocation_context = tool_context.get_invocation_context()
    session = getattr(invocation_context, "session", None)
    state = getattr(session, "state", {}) if session else {}
    return dict(state) if isinstance(state, dict) else {}


def _jsonable(value: Any) -> Any:
    """Convert common ADK state values into JSON-compatible values.

    Args:
        value: Object read from ADK session state.

    Returns:
        JSON-compatible representation when possible.
    """
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _video_generation_config(task: str) -> dict[str, dict[str, str]]:
    """Return Gemini Omni video config with an explicit task value.

    Args:
        task: Gemini Omni video task, such as ``image_to_video`` or
            ``reference_to_video``.

    Returns:
        Generation config containing the selected video task.

    Raises:
        ValueError: If ``task`` is not supported by Gemini Omni.
    """
    allowed_tasks = {
        "text_to_video",
        "image_to_video",
        "reference_to_video",
        "edit",
        "extend",
    }
    if task not in allowed_tasks:
        raise ValueError(f"Unsupported Gemini Omni video task: {task}")
    return {"video_config": {"task": task}}


def _chunk_generation_task(chunk_index: int, use_extension: bool) -> str:
    """Return the Gemini Omni task name for the current chunk."""
    if chunk_index == 1:
        return "image_to_video"
    if use_extension:
        return "extend"
    return "reference_to_video"


def _should_extend_from_previous_interaction(
    enabled: bool,
    chunk_index: int,
    previous_interaction_id: str | None,
    generated_duration_seconds: float,
    chunk_duration_seconds: float,
) -> bool:
    """Return whether a chunk can use Gemini Omni multi-turn extension."""
    if not enabled or chunk_index == 1 or previous_interaction_id is None:
        return False
    return (
        generated_duration_seconds + chunk_duration_seconds
        <= MAX_EXTENSION_TOTAL_SECONDS
    )


def _output_videos_path() -> Path:
    """Return the enforced repository-level output_videos folder.

    Returns:
        Absolute path to the project ``output_videos`` directory.
    """
    return Path(__file__).resolve().parents[4] / OUTPUT_VIDEOS_DIR_NAME


def _omni_request_options(aspect_ratio: str) -> dict[str, Any]:
    """Return shared Gemini Omni options for URI delivery and synchronous speed.

    Args:
        aspect_ratio: Requested output aspect ratio, such as ``16:9`` or
            ``9:16``.

    Returns:
        Keyword arguments passed to ``client.interactions.create``.
    """
    return {
        "background": False,
        # Gemini Omni requires store=True when video delivery is set to URI.
        # Continuation chunks can reference previous_interaction_id.
        "store": True,
        "stream": False,
        "response_format": {
            "type": "video",
            "aspect_ratio": aspect_ratio,
            "delivery": "uri",
        },
    }


def _extension_request_options(request_options: dict[str, Any]) -> dict[str, Any]:
    """Copy request_options without aspect ratio, which the input video decides.

    Omni rejects an explicit aspect ratio on the extend and edit tasks, whose
    output keeps the shape of the video they continue or modify.

    Returns:
        Extension-safe options without mutating options used by later fallback requests.
    """
    response_format = dict(request_options.get("response_format", {}))
    response_format.pop("aspect_ratio", None)
    return {**request_options, "response_format": response_format}


async def _save_video_artifact(
    tool_context: ToolContext,
    video_path: Path,
    artifact_name: str,
) -> dict[str, Any]:
    """Save a generated video file as an ADK artifact.

    Args:
        tool_context: ADK tool context used to save artifacts.
        video_path: Local MP4 file to save.
        artifact_name: Artifact filename to use in the ADK session.

    Returns:
        Artifact metadata with name, version, path, and URL.
    """
    artifact = genai_types.Part.from_bytes(
        data=video_path.read_bytes(),
        mime_type="video/mp4",
    )
    version = await tool_context.save_artifact(artifact_name, artifact=artifact)
    return {
        "name": artifact_name,
        "version": version,
        "path": str(video_path),
        "url": video_path.as_uri(),
        "mime_type": "video/mp4",
    }


def _text_input(text: str) -> dict[str, str]:
    """Build a Gemini Omni text content block."""
    return {"type": "text", "text": text}


def _first_chunk_interaction_input(
    reference_input: dict[str, str],
    prompt: str,
) -> list[dict[str, str]]:
    """Build the image-to-video input with the reference image as first frame."""
    return [
        reference_input,
        _text_input(
            "[# Sources <FIRST_FRAME>@Image1]\n"
            "<FIRST_FRAME> is the exact first frame and the absolute source of "
            "truth for style, character identity, environment design, background "
            "details, lighting, clothing, colors, proportions, props, silhouette, "
            "materials, rendering quality, and overall aesthetic. Inspect the "
            "image before generating, then preserve every visible environment and "
            "character detail throughout the video. Use this image as the starting "
            "frame.\n\n"
            + prompt
        ),
    ]


def _continuation_chunk_interaction_input(
    previous_frame_input: dict[str, str],
    reference_input: dict[str, str],
    prompt: str,
) -> list[dict[str, str]]:
    """Build reference-to-video input for a continuation chunk.

    The previous final frame is intentionally first because it should define the
    next segment's opening frame. The original image follows so Gemini Omni still
    receives the character and style reference on every generated chunk.
    """
    return [
        previous_frame_input,
        reference_input,
        _text_input(
            "[# Sources <FIRST_FRAME>@Image1] "
            "[# References <IMAGE_REF_0>@Image2]\n"
            "Use <FIRST_FRAME> as the exact opening-frame continuity state for "
            "this segment: preserve its pose, object placement, camera position, "
            "lighting direction, and screen layout. It represents an already "
            "completed moment, so continue forward without replaying its action.\n"
            "Before generating, inspect <IMAGE_REF_0>. It is the sole authority "
            "for character identity, clothing, proportions, palette, props, "
            "silhouette, facial or helmet details, environment design, background "
            "elements, lighting quality, materials, rendering quality, and overall "
            "style. If <FIRST_FRAME> has drifted in any of those traits, restore "
            "and follow <IMAGE_REF_0> while preserving the opening composition. "
            "Use this first image as the starting frame. Use the second image as "
            "a reference for video generation; do not use it as a literal initial "
            "frame. Keep everything else the same.\n\n"
            + prompt
        ),
    ]


def _extension_chunk_interaction_input(
    reference_input: dict[str, str],
    prompt: str,
    duration_seconds: float,
) -> list[dict[str, str]]:
    """Build input for extending the previous generated video interaction."""
    return [
        reference_input,
        _text_input(_extension_prompt_text(prompt, duration_seconds)),
    ]


def _create_multi_turn_extension_interaction(
    client: Any,
    model: str,
    previous_interaction_id: str | None,
    reference_input: dict[str, str],
    prompt: str,
    duration_seconds: float,
    request_options: dict[str, Any],
) -> Any:
    """Extend a stored interaction while re-supplying the original image."""
    if not previous_interaction_id:
        raise RuntimeError("Previous interaction id was unavailable for extension.")

    return client.interactions.create(
        model=model,
        previous_interaction_id=previous_interaction_id,
        input=_extension_chunk_interaction_input(
            reference_input,
            prompt,
            duration_seconds,
        ),
        generation_config=_video_generation_config("extend"),
        **_extension_request_options(request_options),
    )


def _create_uploaded_extension_interaction(
    client: Any,
    model: str,
    previous_video_path: Path | None,
    reference_image_path: Path,
    prompt: str,
    duration_seconds: float,
    request_options: dict[str, Any],
) -> Any:
    """Extend a previous local chunk using the Files API extension form."""
    if previous_video_path is None or not previous_video_path.is_file():
        raise RuntimeError("Previous video was not available for upload extension.")
    if not reference_image_path.is_file():
        raise RuntimeError("Reference image was not available for upload extension.")

    upload_start = time.monotonic()
    _log_progress("Uploading previous video and reference image for extension.")
    video_file = client.files.upload(file=str(previous_video_path))
    reference_file = client.files.upload(file=str(reference_image_path))
    _wait_for_active_uploaded_file(client, video_file)
    _wait_for_active_uploaded_file(client, reference_file)
    _log_progress(
        "Uploaded extension references became active in "
        f"{_elapsed_seconds(upload_start)}s."
    )

    return client.interactions.create(
        model=model,
        input=[
            {"type": "video", "uri": video_file.uri, "mime_type": "video/mp4"},
            {"type": "image", "uri": reference_file.uri, "mime_type": _image_input(reference_image_path)["mime_type"]},
            {"type": "text", "text": _uploaded_extension_prompt_text(prompt, duration_seconds)},
        ],
        generation_config=_video_generation_config("extend"),
        **_extension_request_options(request_options),
    )


def _create_reference_to_video_interaction(
    client: Any,
    model: str,
    previous_video_path: Path | None,
    output_path: Path,
    chunk_index: int,
    reference_input: dict[str, str],
    prompt: str,
    request_options: dict[str, Any],
) -> Any:
    """Create a continuation video from the previous final frame fallback."""
    if previous_video_path is None or not previous_video_path.is_file():
        raise RuntimeError(
            f"Previous video was not created before chunk {chunk_index}."
        )

    frame_start = time.monotonic()
    _log_progress(f"Chunk {chunk_index}: extracting previous final frame.")
    previous_frame_input = _previous_video_frame_input(
        previous_video_path,
        output_path,
        chunk_index,
    )
    _log_progress(
        f"Chunk {chunk_index}: frame extraction finished in "
        f"{_elapsed_seconds(frame_start)}s."
    )
    return client.interactions.create(
        model=model,
        input=_continuation_chunk_interaction_input(
            previous_frame_input,
            reference_input,
            prompt,
        ),
        generation_config=_video_generation_config("reference_to_video"),
        **request_options,
    )


def _extension_prompt_text(prompt: str, duration_seconds: float) -> str:
    """Return a tagged prompt for multi-turn extension with image reference."""
    return (
        "[# Sources <PREVIOUS_VIDEO>@Video1] "
        "[# References <IMAGE_REF_0>@Image1]\n"
        "Extend this video. The same scene continues in a single unbroken shot "
        "with no scene cut from the final moment of "
        f"<PREVIOUS_VIDEO>. Append exactly {duration_seconds:g} seconds of new "
        "video. Use the last 10 seconds of the previous video as motion, camera, "
        "character-position, and audio context. Some final frames may be adjusted "
        "only as needed to make the transition seamless.\n"
        "Before generating, inspect <IMAGE_REF_0>. Use it as the persistent and "
        "authoritative reference for environment, "
        "background details, lighting quality, character identity, clothing, "
        "palette, proportions, props, silhouette, materials, rendering quality, "
        "and overall style. If <PREVIOUS_VIDEO> differs from <IMAGE_REF_0> in any "
        "of those traits, restore and follow <IMAGE_REF_0> while preserving only "
        "the prior video's motion, pose, placement, camera, and audio continuity. "
        "Use the given image as a reference for video generation. The image should "
        "not be used as a literal initial frame. Keep everything else the same.\n"
        "Continue the audio, ambience, voices, and music seamlessly according to "
        "the production prompt. If timestamps are used, "
        "0s means the beginning of this newly extended part.\n"
        "The detailed production prompt below describes only the newly appended "
        f"continuation segment:\n{prompt}"
    )


def _uploaded_extension_prompt_text(prompt: str, duration_seconds: float) -> str:
    """Return a tagged prompt for Files API video extension."""
    return (
        "[# Sources <PREVIOUS_VIDEO>@Video1] "
        "[# References <IMAGE_REF_0>@Image1]\n"
        "Extend this video using <PREVIOUS_VIDEO> as the source video. The same "
        "scene continues in a single unbroken shot with no scene cut from the "
        "final moment of the uploaded video. "
        f"Append exactly {duration_seconds:g} seconds of new video. Use the last "
        "10 seconds of <PREVIOUS_VIDEO> as motion, camera, character-position, "
        "and audio context. Some final frames may be adjusted only as needed to "
        "make the transition seamless.\n"
        "Before generating, inspect <IMAGE_REF_0>. Use it as the persistent and "
        "authoritative reference image for environment, "
        "background details, lighting quality, character identity, clothing, "
        "palette, proportions, props, silhouette, materials, rendering quality, "
        "and overall style. If <PREVIOUS_VIDEO> differs from <IMAGE_REF_0> in any "
        "of those traits, restore and follow <IMAGE_REF_0> while preserving only "
        "the prior video's motion, pose, placement, camera, and audio continuity. "
        "Use the given image as a reference for video generation. The image should "
        "not be used as a literal initial frame. Keep everything else the same.\n"
        "Continue the audio, ambience, voices, and music seamlessly according to "
        "the production prompt. If timestamps are used, "
        "0s means the beginning of this newly extended part.\n"
        "The detailed production prompt below describes only the newly appended "
        f"continuation segment:\n{prompt}"
    )


def _previous_video_frame_input(
    video_path: Path,
    output_path: Path,
    chunk_index: int,
) -> dict[str, str]:
    """Extract the previous video's final frame as an image reference.

    Args:
        video_path: Existing MP4 file from the previous chunk.
        output_path: Directory where the extracted frame should be written.
        chunk_index: One-based index of the chunk currently being generated.

    Returns:
        Gemini Omni image input for the extracted PNG frame.

    Raises:
        RuntimeError: If ffmpeg fails to extract the frame.
        ValueError: If the extracted frame has an unsupported image type.
    """
    frame_path = output_path / f"chunk_{chunk_index - 1:03d}_last_frame.png"
    command = [
        "ffmpeg",
        "-y",
        "-sseof",
        "-0.1",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        str(frame_path),
    ]
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0 or not frame_path.is_file():
        raise RuntimeError(
            "Failed to extract a reference frame from the previous video: "
            f"{result.stderr.strip()}"
        )

    return _image_input(frame_path)


def _write_reference_image_file(
    reference_input: dict[str, str],
    output_path: Path,
) -> Path:
    """Write the in-memory ADK reference image to disk for Files API upload."""
    mime_type = reference_input.get("mime_type", "image/png")
    extension = mimetypes.guess_extension(mime_type) or ".png"
    reference_path = output_path / f"omni_reference_image{extension}"
    reference_path.write_bytes(base64.b64decode(reference_input["data"]))
    return reference_path


def _extract_video_tail(
    input_path: Path,
    output_path: Path,
    duration_seconds: float,
) -> None:
    """Write the newly extended tail segment to ``output_path``.

    Gemini Omni video extension may return a cumulative extended clip. The movie
    combiner expects per-chunk segments, so keep only the newest tail duration.
    If the provider returns only the continuation segment, this keeps the whole
    returned clip.
    """
    command = [
        "ffmpeg",
        "-y",
        "-sseof",
        f"-{duration_seconds:g}",
        "-i",
        str(input_path),
        "-c",
        "copy",
        str(output_path),
    ]
    result = subprocess.run(
        command,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0 and output_path.is_file() and output_path.stat().st_size:
        return

    reencode_command = [
        "ffmpeg",
        "-y",
        "-sseof",
        f"-{duration_seconds:g}",
        "-i",
        str(input_path),
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    reencode_result = subprocess.run(
        reencode_command,
        check=False,
        capture_output=True,
        text=True,
    )
    if (
        reencode_result.returncode != 0
        or not output_path.is_file()
        or not output_path.stat().st_size
    ):
        raise RuntimeError(
            "Failed to extract the extended video tail: "
            f"{reencode_result.stderr.strip() or result.stderr.strip()}"
        )


async def _resolve_initial_reference_input(
    initial_reference_path: str,
    tool_context: ToolContext,
) -> dict[str, str] | None:
    """Resolve the first reference image from the named ADK artifact.

    Args:
        initial_reference_path: Deprecated compatibility argument. Ignored.
        tool_context: ADK tool context used to inspect artifacts.

    Returns:
        Gemini Omni image input, or ``None`` when ``reference_image.png`` is not
        available in ADK artifacts.
    """
    _ = initial_reference_path
    return await _uploaded_image_artifact_input(tool_context)


async def _uploaded_image_artifact_input(
    tool_context: ToolContext,
) -> dict[str, str] | None:
    """Find the ``reference_image.png`` image saved as an ADK artifact.

    Args:
        tool_context: ADK tool context used to list and load artifacts.

    Returns:
        Gemini Omni image input for ``reference_image.png``, or ``None``.
    """
    try:
        reference_artifact = await tool_context.load_artifact(
            REFERENCE_IMAGE_ARTIFACT_NAME
        )
    except ValueError:
        reference_artifact = None

    image_input = _part_to_image_input(reference_artifact)
    if image_input:
        return image_input
    return None


def _part_to_image_input(part: Any) -> dict[str, str] | None:
    """Convert a GenAI Part with inline image data to an Omni image input.

    Args:
        part: GenAI content part that may contain inline image data.

    Returns:
        Gemini Omni image input dictionary, or ``None`` when the part is not an
        inline image.
    """
    inline_data = getattr(part, "inline_data", None)
    if inline_data is None:
        return None

    mime_type = getattr(inline_data, "mime_type", None)
    if not mime_type or not mime_type.startswith("image/"):
        return None

    data = getattr(inline_data, "data", None)
    if data is None:
        return None
    if isinstance(data, str):
        encoded_data = data
    else:
        encoded_data = base64.b64encode(data).decode("utf-8")

    return {
        "type": "image",
        "data": encoded_data,
        "mime_type": mime_type,
    }


class GeneratedVideoFileFailed(RuntimeError):
    """Google marked its generated delivery file as failed."""


class StoredVideoUnavailable(ValueError):
    """The paid interaction definitively holds no stored video bytes."""


def _write_output_video(
    client: Any,
    interaction: Any,
    video_path: Path,
    chunk_index: int,
) -> None:
    """Write an Omni output video to disk from inline data or URI delivery.

    Args:
        client: Gemini client used to download URI-delivered videos.
        interaction: Gemini Omni interaction response.
        video_path: Destination MP4 path for the chunk.
        chunk_index: One-based chunk index for diagnostics.

    Raises:
        GeneratedVideoFileFailed: If Google marked the delivery file failed and
            the stored interaction had no usable video bytes. Callers may
            regenerate the chunk.
        RuntimeError: If the interaction does not include video data or URI.
        TimeoutError: If a URI-delivered video does not become active in time.
    """
    output_video = getattr(interaction, "output_video", None)
    video_data = getattr(output_video, "data", None)
    if video_data:
        video_path.write_bytes(base64.b64decode(video_data))
        return

    video_uri = getattr(output_video, "uri", None)
    if video_uri:
        _log_progress(f"Chunk {chunk_index}: waiting for URI video to become ACTIVE.")
        try:
            _wait_for_active_file(client, video_uri)
        except GeneratedVideoFileFailed:
            _log_progress(
                f"Chunk {chunk_index}: URI delivery reported FAILED; trying every "
                "read-only source for the bytes of this paid interaction."
            )
            video_path.write_bytes(
                _recover_failed_delivery(client, interaction, video_uri, chunk_index)
            )
            return
        download_start = time.monotonic()
        _log_progress(f"Chunk {chunk_index}: downloading active URI video.")
        video_path.write_bytes(client.files.download(file=video_uri))
        _log_progress(
            f"Chunk {chunk_index}: download finished in "
            f"{_elapsed_seconds(download_start)}s."
        )
        return

    raise RuntimeError(f"Gemini Omni did not return video data for chunk {chunk_index}.")


def _recover_failed_delivery(
    client: Any,
    interaction: Any,
    video_uri: str,
    chunk_index: int,
) -> bytes:
    """Exhaust every read-only way to obtain an already paid video.

    A FAILED Files API state is not proof the bytes are gone: the delivery URL
    can still serve them, and the stored interaction may hold the video inline
    or under a second URI. Every source here only reads, so none of them can
    issue a replacement generation.

    Args:
        client: Gemini client used to download files and read interactions.
        interaction: Completed interaction whose delivery file failed.
        video_uri: Delivery URI reported by the interaction.
        chunk_index: One-based chunk index for diagnostics.

    Returns:
        MP4 bytes for the chunk.

    Raises:
        GeneratedVideoFileFailed: If no source yielded the video.
    """
    identifier = getattr(interaction, "id", None)
    sources: list[tuple[str, Any]] = [
        ("delivery uri download", lambda: client.files.download(file=video_uri)),
    ]
    resource = _file_resource_name(video_uri)
    if resource:
        sources.append(
            (f"{resource} download", lambda: client.files.download(file=resource))
        )
    if isinstance(identifier, str) and identifier:
        sources.extend(
            [
                (
                    "stored interaction inline data",
                    lambda: _stored_interaction_video(client, identifier, chunk_index),
                ),
                (
                    "stored interaction payload",
                    lambda: _interaction_payload_video(client, identifier),
                ),
            ]
        )

    failures = []
    for label, read in sources:
        try:
            recovered = read()
        except Exception as error:
            failures.append(f"{label} -> {type(error).__name__}: {error}")
            continue
        if recovered:
            _log_progress(f"Chunk {chunk_index}: recovered video from {label}.")
            return recovered
        failures.append(f"{label} -> empty response")

    raise GeneratedVideoFileFailed(
        f"Google's output file failed for chunk {chunk_index} and no read-only "
        "source returned the video. No replacement generation was requested; "
        "this chunk must be generated again. Tried: " + "; ".join(failures)
    )


def _interaction_payload_video(client: Any, identifier: str) -> bytes | None:
    """Search a stored interaction's whole payload for its video bytes.

    The SDK-only ``output_video`` shortcut can be empty while the serialized
    interaction still carries the video inline or behind another URI.

    Args:
        client: Gemini client used to read the interaction and download files.
        identifier: Interaction id that produced the failed delivery file.

    Returns:
        MP4 bytes, or ``None`` when the payload holds no video.
    """
    recovered = client.interactions.get(identifier, timeout=30)
    dump = getattr(recovered, "model_dump", None)
    payload = dump() if callable(dump) else None
    if not isinstance(payload, dict):
        return None

    inline, uris = _video_payload_parts(payload)
    for candidate in inline:
        try:
            decoded = base64.b64decode(candidate, validate=True)
        except (ValueError, TypeError):
            continue
        if decoded:
            return decoded
    for uri in uris:
        try:
            downloaded = client.files.download(file=uri)
        except Exception:  # noqa: BLE001 - any unreadable URI simply is not the copy.
            continue
        if downloaded:
            return downloaded
    return None


def _video_payload_parts(payload: Any) -> tuple[list[str], list[str]]:
    """Collect inline video data and video URIs from a serialized interaction.

    Args:
        payload: Interaction payload, or any nested fragment of one.

    Returns:
        Base64 payloads and URIs belonging to video content.
    """
    inline: list[str] = []
    uris: list[str] = []
    if isinstance(payload, dict):
        mime = payload.get("mime_type") or payload.get("mimeType") or ""
        video = str(mime).startswith("video/") or payload.get("type") == "video"
        data = payload.get("data")
        if video and isinstance(data, str) and data:
            inline.append(data)
        uri = payload.get("uri") or payload.get("download_uri")
        if video and isinstance(uri, str) and uri:
            uris.append(uri)
        fragments = payload.values()
    elif isinstance(payload, list):
        fragments = payload
    else:
        return inline, uris

    for fragment in fragments:
        nested_inline, nested_uris = _video_payload_parts(fragment)
        inline.extend(nested_inline)
        uris.extend(nested_uris)
    return inline, uris


def _file_resource_name(video_uri: str) -> str | None:
    """Return the ``files/<id>`` resource name contained in a delivery URI."""
    match = re.search(r"files/([^/:?]+)", video_uri)
    return f"files/{match.group(1)}" if match else None


def _stored_interaction_video(
    client: Any,
    identifier: str,
    chunk_index: int,
) -> bytes:
    """Read the video bytes Google stored for an already paid interaction.

    Reads only the same interaction, so no replacement generation is issued.
    Transient read failures are retried because the stored bytes are the sole
    remaining copy once the delivery file is marked failed.

    Args:
        client: Gemini client used to read the stored interaction.
        identifier: Interaction id that produced the failed delivery file.
        chunk_index: One-based chunk index for diagnostics.

    Returns:
        Decoded MP4 bytes for the interaction.

    Raises:
        StoredVideoUnavailable: If the interaction definitively holds no video.
        ValueError: If every read attempt failed for another reason.
    """
    last_error: Exception | None = None
    for attempt in range(1, STORED_VIDEO_READ_ATTEMPTS + 1):
        try:
            return _read_stored_interaction_video(client, identifier)
        except StoredVideoUnavailable:
            raise
        except Exception as error:
            last_error = error
            if attempt == STORED_VIDEO_READ_ATTEMPTS:
                break
            _log_progress(
                f"Chunk {chunk_index}: stored interaction read "
                f"{attempt}/{STORED_VIDEO_READ_ATTEMPTS} failed; retrying in "
                f"{STORED_VIDEO_READ_DELAY_SECONDS}s. {type(error).__name__}: {error}"
            )
            time.sleep(STORED_VIDEO_READ_DELAY_SECONDS)
    raise ValueError(
        f"Stored interaction {identifier} could not be read"
    ) from last_error


def _read_stored_interaction_video(client: Any, identifier: str) -> bytes:
    """Read one stored interaction and decode its video bytes.

    Args:
        client: Gemini client used to read the stored interaction.
        identifier: Interaction id that produced the failed delivery file.

    Returns:
        Decoded MP4 bytes for the interaction.

    Raises:
        StoredVideoUnavailable: If the interaction definitively holds no video.
    """
    recovered = client.interactions.get(identifier, timeout=30)
    if getattr(recovered, "id", None) != identifier:
        raise StoredVideoUnavailable("Stored interaction id does not match the request")
    recovered_video = getattr(recovered, "output_video", None)
    data = getattr(recovered_video, "data", None)
    if isinstance(data, bytes):
        decoded = data
    elif isinstance(data, str) and data:
        # Documented behaviour: GET returns inline base64 even for uri delivery.
        decoded = base64.b64decode(data, validate=True)
    else:
        raise StoredVideoUnavailable(
            "Stored interaction has no video bytes "
            f"(status={getattr(recovered, 'status', None)!r}, "
            f"data={type(data).__name__}, "
            f"uri={getattr(recovered_video, 'uri', None)!r})"
        )
    if not decoded:
        raise StoredVideoUnavailable("Stored interaction video is empty")
    return decoded


def _wait_for_active_file(
    client: Any,
    video_uri: str,
) -> None:
    """Poll a Gemini file URI until it is ready for download.

    Args:
        client: Gemini client used to inspect file state.
        video_uri: Gemini file URI returned by Omni video generation.

    Raises:
        RuntimeError: If the URI cannot be parsed or Gemini marks the file as
            failed.
        TimeoutError: If the file does not become active before the retry limit.
    """
    file_name = _file_resource_name(video_uri)
    if not file_name:
        raise RuntimeError(f"Could not parse Gemini file id from URI: {video_uri}")
    for attempt in range(120):
        file_info = client.files.get(name=file_name)
        state = getattr(getattr(file_info, "state", None), "name", None)
        if state == "ACTIVE":
            return
        if state == "FAILED":
            raise GeneratedVideoFileFailed(f"Gemini video file generation failed: {file_name}")
        if attempt == 0 or (attempt + 1) % 12 == 0:
            _log_progress(
                f"Waiting for Gemini video file {file_name}; state={state}; "
                f"elapsed={(attempt + 1) * 5}s."
            )
        time.sleep(5)

    raise TimeoutError(f"Timed out waiting for Gemini video file: {file_name}")


def _wait_for_active_uploaded_file(client: Any, file_info: Any) -> None:
    """Poll an uploaded Gemini file until it is ready to use."""
    file_name = getattr(file_info, "name", None)
    if not file_name:
        raise RuntimeError("Gemini upload did not return a file name.")

    for attempt in range(120):
        latest_file = client.files.get(name=file_name)
        state = getattr(getattr(latest_file, "state", None), "name", None)
        if state in {None, "ACTIVE"}:
            return
        if state == "FAILED":
            raise RuntimeError(f"Gemini uploaded file processing failed: {file_name}")
        if attempt == 0 or (attempt + 1) % 12 == 0:
            _log_progress(
                f"Waiting for uploaded Gemini file {file_name}; state={state}; "
                f"elapsed={(attempt + 1) * 5}s."
            )
        time.sleep(5)

    raise TimeoutError(f"Timed out waiting for uploaded Gemini file: {file_name}")


def _elapsed_seconds(start_time: float) -> float:
    """Return elapsed wall time rounded for progress logs."""
    return round(time.monotonic() - start_time, 2)


def _log_progress(message: str) -> None:
    """Print a timestamped progress line for long-running video generation."""
    print(f"[omni-filmmaker] {message}", flush=True)


def _extract_chunks(chunks_json: str) -> list[dict[str, Any]]:
    """Parse chunk data from a JSON string.

    Args:
        chunks_json: JSON string containing either a chunk list, a
            ``producer_chunk_plan`` object, or a plan with director evaluation.

    Returns:
        List of chunk dictionaries ready for video generation.

    Raises:
        json.JSONDecodeError: If ``chunks_json`` is not valid JSON.
        ValueError: If the decoded payload does not contain a chunk list.
    """
    data = json.loads(chunks_json)
    if isinstance(data, dict):
        plan = data.get("producer_chunk_plan", data)
        if isinstance(plan, str):
            plan = json.loads(plan)

        chunks = plan.get("chunks", []) if isinstance(plan, dict) else []
        character_reference = (
            plan.get("character_reference", []) if isinstance(plan, dict) else []
        )
        chunks = _attach_plan_context(chunks, plan, character_reference)
        director = data.get("director_evaluation", {})
        if isinstance(director, str):
            director = json.loads(director)
        if isinstance(director, dict):
            chunks = _merge_chunk_scores(chunks, director.get("chunk_scores", []))
    else:
        chunks = data

    if not isinstance(chunks, list):
        raise ValueError("chunks_json must contain a list or an object with a chunks list.")

    return [chunk for chunk in chunks if isinstance(chunk, dict)]


def _attach_plan_context(
    chunks: list[Any],
    plan: dict[str, Any],
    character_reference: list[Any],
) -> list[dict[str, Any]]:
    """Attach plan-level production context to each chunk.

    Args:
        chunks: Raw chunk objects from the producer chunk plan.
        plan: Producer chunk plan containing shared context.
        character_reference: Plan-level character reference objects.

    Returns:
        Chunk dictionaries with per-chunk context values.
    """
    if not isinstance(chunks, list):
        return []
    if not isinstance(plan, dict):
        plan = {}
    if not isinstance(character_reference, list):
        character_reference = []

    language = str(plan.get("language", "") or "").strip()
    story_mode = _normalize_story_mode(plan.get("story_mode"))
    reference_by_name = {
        str(reference.get("name")): reference.get("visual_identity", "")
        for reference in character_reference
        if isinstance(reference, dict) and reference.get("name")
    }

    attached: list[dict[str, Any]] = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        chunk_copy = dict(chunk)
        if language and not chunk_copy.get("language"):
            chunk_copy["language"] = language
        if story_mode and not chunk_copy.get("story_mode"):
            chunk_copy["story_mode"] = story_mode
        chunk_characters = chunk_copy.get("characters") or []
        chunk_copy["character_reference"] = [
            {
                "name": str(character_name),
                "visual_identity": reference_by_name.get(str(character_name), ""),
            }
            for character_name in chunk_characters
        ]
        attached.append(chunk_copy)
    return attached


def _normalize_story_mode(value: Any) -> str:
    """Normalize user/model story-mode wording for prompt instructions."""
    normalized = str(value or "").strip().lower()
    if normalized in {"narrative", "narration", "narrator", "voiceover", "voice-over"}:
        return "narrative"
    if normalized in {"dialogue", "dialog", "conversation", "conversational"}:
        return "dialogue"
    if normalized in {"mixed", "both", "hybrid", "narrative and dialogue"}:
        return "mixed"
    return ""


def _merge_chunk_scores(
    chunks: list[Any],
    chunk_scores: list[Any],
) -> list[dict[str, Any]]:
    """Attach director scores to producer chunks when both lists are present.

    Args:
        chunks: Producer chunk objects.
        chunk_scores: Director score objects keyed by ``chunk_id``.

    Returns:
        Chunk dictionaries with optional ``score`` and ``director_feedback``.
    """
    if not isinstance(chunks, list):
        return []
    if not isinstance(chunk_scores, list):
        return [chunk for chunk in chunks if isinstance(chunk, dict)]

    scores_by_id = {
        score.get("chunk_id"): score
        for score in chunk_scores
        if isinstance(score, dict) and "chunk_id" in score
    }
    merged: list[dict[str, Any]] = []
    for chunk in chunks:
        if not isinstance(chunk, dict):
            continue
        chunk_copy = dict(chunk)
        score = scores_by_id.get(chunk_copy.get("chunk_id"))
        if score:
            chunk_copy["score"] = score.get("score")
            chunk_copy["director_feedback"] = score.get("feedback")
        merged.append(chunk_copy)
    return merged


def _image_input(path: Path) -> dict[str, str]:
    """Build a Gemini Omni image input part from a local image path.

    Args:
        path: Local image path to read and encode.

    Returns:
        Gemini Omni image input dictionary with base64 data and MIME type.

    Raises:
        ValueError: If the image MIME type is missing or unsupported.
    """
    mime_type, _ = mimetypes.guess_type(path)
    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError(f"Unsupported reference image type: {path}")

    return {
        "type": "image",
        "data": base64.b64encode(path.read_bytes()).decode("utf-8"),
        "mime_type": mime_type,
    }


def _build_video_prompt(chunk: dict[str, Any], index: int) -> str:
    """Create the Gemini Omni prompt for one chunk capped at 9 seconds.

    Args:
        chunk: Storyboard chunk data with script, scene, character, and
            continuity fields.
        index: One-based fallback chunk index.

    Returns:
        Prompt text passed to Gemini Omni for this chunk.
    """
    chunk_id = chunk.get("chunk_id", index)
    chunk_duration_seconds = _chunk_duration_seconds(chunk)
    character_aliases = _character_aliases(chunk.get("characters") or [])
    character_names = ", ".join(character_aliases.values())
    character_reference = _format_character_reference(
        _alias_character_references(
            chunk.get("character_reference", []),
            character_aliases,
        )
    )
    scene_description = _replace_character_names(
        chunk.get("scene_description", ""),
        character_aliases,
    )
    opening_continuity = _replace_character_names(
        chunk.get("opening_continuity", ""),
        character_aliases,
    )
    completed_action = _replace_character_names(
        chunk.get("completed_action", ""),
        character_aliases,
    )
    starting_state = _replace_character_names(
        chunk.get("starting_state", ""),
        character_aliases,
    )
    continuation_action = _replace_character_names(
        chunk.get("continuation_action", ""),
        character_aliases,
    )
    forbidden_repetition = _replace_character_names(
        chunk.get("forbidden_repetition", ""),
        character_aliases,
    )
    script = _replace_character_names(chunk.get("script", ""), character_aliases)
    language = str(chunk.get("language") or "").strip()
    story_mode = _normalize_story_mode(chunk.get("story_mode"))
    spoken_audio_instruction = _spoken_audio_instruction(language, story_mode)
    ending_continuity = _replace_character_names(
        chunk.get("ending_continuity", ""),
        character_aliases,
    )
    transition = _replace_character_names(
        chunk.get("transition_to_next", ""),
        character_aliases,
    )
    score = chunk.get("score")
    director_feedback = chunk.get("director_feedback")
    score_note = f"\nDirector score for this chunk: {score}/5." if score else ""
    feedback_note = (
        f"\nDirector feedback to address in this segment: {director_feedback}"
        if director_feedback
        else ""
    )

    return (
        f"Create exactly a {chunk_duration_seconds:g}-second cinematic video segment "
        f"for chunk {chunk_id}. Make it a single continuous shot with no scene "
        f"cuts. Preserve visual continuity with the provided references. Use the "
        f"initial reference image as the only source of truth for named character "
        f"identity, environment design, background details, lighting quality, "
        f"clothing, colors, props, silhouette, proportions, face/hair/helmet "
        f"traits, materials, rendering quality, and overall style. Extract these "
        f"environment and character details from the reference image and preserve "
        f"them across every chunk. Never let a previous generated video or "
        f"previous-frame reference gradually mutate or override those traits. "
        f"When a previous final-frame image is provided, use it only as an "
        f"already-completed transition state anchor: match opening pose, object "
        f"positions, camera position, lighting direction, screen layout, and "
        f"environment continuity briefly, then advance to the next distinct beat. "
        f"Do not use the previous frame as the style reference, character identity "
        f"reference, costume reference, palette reference, environment design "
        f"reference, or rendering quality reference. Do not recreate the motion "
        f"that produced the previous frame. Avoid visible jumps, resets, sudden "
        f"costume changes, camera-angle changes, lighting flips, or hard cuts "
        f"unless explicitly required by the transition. Do not include captions, "
        f"subtitles, text overlays, logos, or watermarks. Do not include, imitate, "
        f"portray, or refer to any real "
        f"person, public figure, celebrity, private individual, real-person name, "
        f"or likeness. Use only the neutral fictional character labels below.\n\n"
        f"Named characters to preserve from the reference images:\n"
        f"{character_names or 'Use the named characters described in the scene.'}\n\n"
        f"Character visual identities from the initial reference image:\n"
        f"{character_reference}\n\n"
        f"Spoken audio contract:\n{spoken_audio_instruction}\n\n"
        "State-transition continuity contract:\n"
        "- Previous chunk action -> final state.\n"
        "- This chunk opening -> preserve that final state.\n"
        "- This chunk action -> advance from that state.\n"
        "- The previous frame is the result, not an instruction to repeat the action.\n"
        "- The previous frame controls only transition continuity; the original reference image controls style, environment, and character consistency.\n\n"
        "Opening continuity for the first 1-2 seconds:\n"
        f"{opening_continuity or 'Begin by matching the previous reference state without redesigning characters or replaying the prior action.'}\n\n"
        "Completed action from the previous chunk, if any:\n"
        f"{completed_action or 'For chunk 1, no previous action exists. For later chunks, infer that the previous frame shows an already-completed state.'}\n\n"
        "Starting state to preserve before moving:\n"
        f"{starting_state or 'Preserve the provided previous/reference frame as the starting state: pose, object positions, camera, lighting, environment, and character identity.'}\n\n"
        "New continuation action for this chunk:\n"
        f"{continuation_action or 'After a brief continuity hold, perform only the new action described in this chunk and move the story forward.'}\n\n"
        "Forbidden repetition:\n"
        f"{forbidden_repetition or 'Do not repeat, rewind, restart, or re-stage the previous chunk action. If the wording seems to repeat a prior beat, prioritize forward progression.'}\n\n"
        f"Scene description:\n{scene_description}\n\n"
        f"Script, narration, or dialogue for this segment:\n{script}\n\n"
        f"Ending continuity and final-frame handoff:\n"
        f"{ending_continuity or 'End on a stable visual handoff for the next segment.'}\n\n"
        f"End transition that must align with the next segment:\n{transition}"
        f"{score_note}{feedback_note}\n\n"
        "Keep everything else consistent unless the script explicitly changes it. "
        "Keep the extracted environment details, character details, camera motion, "
        "lighting, character position, gaze direction, object focus, and sound "
        "design continuous so all generated chunks can be stitched into one short "
        "film. Hold the opening state briefly, then move forward; never replay "
        "the completed action that led to the opening state. End this segment on "
        "a stable, readable final frame that the next segment can inherit cleanly."
    )


def _spoken_audio_instruction(language: str, story_mode: str) -> str:
    """Return prompt text that keeps generated speech aligned with the script."""
    language_instruction = (
        f"All spoken words, narration, dialogue, and voice audio must be in {language}."
        if language
        else (
            "Use one consistent spoken language matching the chunk script. Do not "
            "switch languages unless explicitly requested by the script."
        )
    )
    if story_mode == "narrative":
        mode_instruction = (
            "This is a narrative story: generate narrator voiceover only. Do not "
            "create character conversation or improvised character dialogue."
        )
    elif story_mode == "dialogue":
        mode_instruction = (
            "This is a dialogue-based story: generate character conversation only. "
            "Do not create narrator voiceover."
        )
    elif story_mode == "mixed":
        mode_instruction = (
            "This is a mixed story: generate both narrator voiceover and character "
            "dialogue where the script includes those speakers."
        )
    else:
        mode_instruction = (
            "Follow the speaker labels in the script exactly, preserving whether "
            "each line is narrator voiceover or character dialogue."
        )
    return f"{language_instruction} {mode_instruction}"


def _chunk_duration_seconds(chunk: dict[str, Any]) -> float:
    """Return the requested chunk duration, capped at the Omni maximum.

    Args:
        chunk: Storyboard chunk data that may include ``duration_seconds``.

    Returns:
        Positive duration in seconds, capped at ``CHUNK_VIDEO_SECONDS``.
    """
    duration = chunk.get("duration_seconds", CHUNK_VIDEO_SECONDS)
    try:
        duration_value = float(duration)
    except (TypeError, ValueError):
        duration_value = CHUNK_VIDEO_SECONDS
    if duration_value <= 0:
        duration_value = CHUNK_VIDEO_SECONDS
    return min(duration_value, CHUNK_VIDEO_SECONDS)


def _format_character_reference(character_reference: Any) -> str:
    """Format per-chunk character references for the Omni prompt.

    Args:
        character_reference: Per-chunk character reference objects.

    Returns:
        Human-readable character identity lines for the Omni prompt.
    """
    if not isinstance(character_reference, list) or not character_reference:
        return (
            "Use the initial reference image to preserve all visible character "
            "details exactly."
        )

    lines: list[str] = []
    for reference in character_reference:
        if not isinstance(reference, dict):
            continue
        name = reference.get("name", "Unnamed character")
        visual_identity = reference.get("visual_identity") or (
            "Preserve this character exactly from the initial reference image."
        )
        lines.append(f"- {name}: {visual_identity}")

    return "\n".join(lines) or (
        "Use the initial reference image to preserve all visible character "
        "details exactly."
    )


def _character_aliases(characters: Any) -> dict[str, str]:
    """Map storyboard character names to neutral Omni-safe labels.

    Args:
        characters: Storyboard character list from a chunk.

    Returns:
        Mapping from original storyboard names to neutral character labels.
    """
    if not isinstance(characters, list):
        return {}

    aliases: dict[str, str] = {}
    for character in characters:
        name = str(character).strip()
        if not name or name in aliases:
            continue
        aliases[name] = f"Character {len(aliases) + 1}"
    return aliases


def _alias_character_references(
    character_reference: Any,
    character_aliases: dict[str, str],
) -> list[dict[str, str]]:
    """Replace character reference names with neutral aliases for video prompts."""
    if not isinstance(character_reference, list):
        return []

    aliased: list[dict[str, str]] = []
    for index, reference in enumerate(character_reference, start=1):
        if not isinstance(reference, dict):
            continue
        original_name = str(reference.get("name", "")).strip()
        alias = character_aliases.get(original_name, f"Character {index}")
        visual_identity = _replace_character_names(
            reference.get("visual_identity", ""),
            character_aliases,
        )
        aliased.append({"name": alias, "visual_identity": visual_identity})
    return aliased


def _replace_character_names(
    text: Any,
    character_aliases: dict[str, str],
) -> str:
    """Replace known storyboard character names with neutral aliases in text."""
    safe_text = str(text or "")
    for original_name, alias in sorted(
        character_aliases.items(),
        key=lambda item: len(item[0]),
        reverse=True,
    ):
        safe_text = re.sub(
            rf"\b{re.escape(original_name)}\b",
            alias,
            safe_text,
        )
    return safe_text


def safe_output_folder_name(title: str) -> str:
    """Convert a title into a filesystem-safe folder name.

    Args:
        title: Human-readable movie title.

    Returns:
        Lowercase slug safe for local folder names.
    """
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", title.strip()).strip("-")
    return slug.lower() or "generated-video"
