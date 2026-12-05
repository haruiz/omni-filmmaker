"""Standalone filmmaking functions for notebooks, Python scripts, and ADK tools.

Install google-genai and Pillow, set GEMINI_API_KEY, and install FFmpeg for
assembly. Import any function from this file and call it with explicit inputs.
Script, storyboard, image, and video generation call Gemini. Timing and assembly
run locally.
"""

import base64
import json
import mimetypes
import os
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from google import genai
from PIL import Image


def calculate_video_chunk_count(duration_seconds: int) -> dict[str, Any]:
    """Split a positive duration in whole seconds into shots of up to nine seconds.

    Returns the shot count and ordered timing records. Raises ValueError for a
    nonpositive duration.
    """
    if duration_seconds <= 0:
        raise ValueError("The movie duration must be positive.")
    chunks = [
        {
            "chunk_id": index,
            "start_time_seconds": start,
            "end_time_seconds": min(start + 9, duration_seconds),
            "duration_seconds": min(9, duration_seconds - start),
        }
        for index, start in enumerate(range(0, duration_seconds, 9), 1)
    ]
    return {"chunk_count": len(chunks), "chunks": chunks}


def _generate_text(prompt: str, json_output: bool = False) -> str:
    """Send a text prompt and return its response, optionally requesting JSON."""
    with genai.Client() as client:
        result = client.models.generate_content(
            model=os.getenv("GEMINI_TEXT_MODEL", "gemini-flash-latest"),
            contents=prompt,
            config={"response_mime_type": "application/json"} if json_output else None,
        )
    if not result.text:
        raise RuntimeError("Gemini returned no text.")
    return result.text


def generate_script(
    concept: str,
    duration_seconds: int,
    language: str = "English",
    story_mode: str = "narrative",
    feedback: str = "",
    previous_script: str = "",
) -> dict[str, str]:
    """Write or revise a screenplay for the given concept and duration in seconds.

    The language controls spoken lines. Set story_mode to narrative, dialogue,
    or mixed. Supply the previous draft and human feedback to request a revision.
    Returns a dictionary containing the screenplay.
    """
    timing = calculate_video_chunk_count(duration_seconds)
    if story_mode not in {"narrative", "dialogue", "mixed"}:
        raise ValueError("Story mode must be narrative, dialogue, or mixed.")
    prompt = (
        f"Write a {duration_seconds}-second short film in {language}, in {story_mode} mode.\n"
        f"Concept: {concept}\n"
        f"Use these timed beats: {json.dumps(timing['chunks'])}\n"
        "Describe visual action, label any spoken lines by speaker, and resolve the story.\n"
        f"Previous screenplay: {previous_script or 'None'}\n"
        f"Human review notes: {feedback or 'None'}"
    )
    return {"screenplay": _generate_text(prompt)}


def generate_storyboard(
    screenplay: str, duration_seconds: int, feedback: str = "",
) -> dict[str, Any]:
    """Convert a screenplay into ordered shot prompts for a duration in seconds.

    Supply optional feedback to guide revisions. Returns a chunks array with
    fixed timing, written shot prompts, and opening and ending continuity.
    Raises ValueError if the model response does not cover each requested shot.
    """
    timing = calculate_video_chunk_count(duration_seconds)["chunks"]
    prompt = (
        "Turn this screenplay into a timed storyboard. Return a JSON object with "
        'a "chunks" array. Include exactly one object per requested chunk, in order, '
        "with chunk_id (integer), video_prompt, opening_continuity, and ending_continuity. "
        "Describe camera, lighting, action, and audio in video_prompt. For continuations, "
        "advance from the preceding ending state and name the action to avoid repeating.\n"
        f"Requested chunks: {json.dumps(timing)}\n"
        f"Screenplay: {screenplay}\nHuman review notes: {feedback or 'None'}"
    )
    result = json.loads(_generate_text(prompt, json_output=True))
    shots = result.get("chunks") if isinstance(result, dict) else None
    if not isinstance(shots, list) or len(shots) != len(timing):
        raise ValueError("Gemini returned an unexpected number of storyboard shots.")
    fields = ("video_prompt", "opening_continuity", "ending_continuity")
    chunks = []
    for shot, slot in zip(shots, timing, strict=True):
        if (
            not isinstance(shot, dict)
            or type(shot.get("chunk_id")) is not int
            or shot["chunk_id"] != slot["chunk_id"]
            or any(not isinstance(shot.get(field), str) or not shot[field].strip() for field in fields)
        ):
            raise ValueError(f"Storyboard shot {slot['chunk_id']} is incomplete or out of order.")
        chunks.append({**slot, **{field: shot[field] for field in fields}})
    return {"chunks": chunks}


def create_image(prompt: str, output_path: str, aspect_ratio: str = "16:9") -> dict[str, str]:
    """Generate a reference image from a prompt and save it to a PNG destination.

    The aspect ratio is a model-supported width-to-height string. Returns the
    absolute image path. Raises RuntimeError if Gemini delivers no image.
    """
    destination = Path(output_path).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    with genai.Client() as client:
        result = client.interactions.create(
            model=os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image"),
            input=prompt,
            response_format={"type": "image", "aspect_ratio": aspect_ratio},
        )
    data = getattr(result.output_image, "data", None)
    if not data:
        raise RuntimeError("Gemini returned no image bytes.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with (
        Image.open(BytesIO(base64.b64decode(data, validate=True))) as image,
        destination.open("xb") as output,
    ):
        image.save(output, format="PNG")
    return {"image_path": str(destination)}


def create_video(
    prompt: str,
    reference_image_path: str,
    output_path: str,
    aspect_ratio: str = "16:9",
) -> dict[str, str]:
    """Animate a local reference image into one independent MP4 shot.

    The prompt describes the shot and the aspect ratio sets its frame shape.
    Supply a new output path. Returns the absolute video path and Gemini
    interaction ID. Raises RuntimeError if Gemini delivers no inline video.
    """
    reference = Path(reference_image_path)
    mime_type, _ = mimetypes.guess_type(reference.name)
    if not mime_type or not mime_type.startswith("image/"):
        raise ValueError("The reference path must have a recognized image extension.")
    destination = Path(output_path).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    with genai.Client() as client:
        result = client.interactions.create(
            model=os.getenv("GEMINI_VIDEO_MODEL", "gemini-omni-1.1-flash"),
            input=[
                {
                    "type": "image",
                    "mime_type": mime_type,
                    "data": base64.b64encode(reference.read_bytes()).decode("ascii"),
                },
                {"type": "text", "text": "Use the reference as the first frame. " + prompt},
            ],
            generation_config={"video_config": {"task": "image_to_video"}},
            response_format={"type": "video", "aspect_ratio": aspect_ratio, "delivery": "inline"},
        )
    data = getattr(result.output_video, "data", None)
    if not data:
        raise RuntimeError(f"Interaction {result.id} returned no inline video bytes.")
    video_bytes = base64.b64decode(data, validate=True)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as output:
        output.write(video_bytes)
    return {"video_path": str(destination), "interaction_id": result.id}


def assemble_movie(clip_paths: list[str], output_path: str) -> dict[str, str]:
    """Concatenate local MP4 clips in the exact order supplied.

    All clips must have matching video and audio stream formats for FFmpeg stream
    copy. Supply a new output path. Returns the absolute movie path.
    """
    if not clip_paths:
        raise ValueError("Supply at least one clip.")
    clips = [Path(clip).resolve(strict=True) for clip in clip_paths]
    destination = Path(output_path).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="film-assembly-") as workspace:
        folder = Path(workspace)
        entries = []
        for index, clip in enumerate(clips, 1):
            name = f"clip_{index:04d}.mp4"
            (folder / name).symlink_to(clip)
            entries.append(f"file {name}")
        manifest = folder / "clips.txt"
        manifest.write_text("\n".join(entries) + "\n", encoding="utf-8")
        subprocess.run(
            ["ffmpeg", "-v", "error", "-n", "-f", "concat", "-safe", "1",
             "-i", str(manifest), "-c", "copy", "-movflags", "+faststart", str(destination)],
            check=True,
        )
    return {"movie_path": str(destination)}
