"""Shared tools for movie production planning agents."""

from __future__ import annotations

import math
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any


def calculate_video_chunk_count(
    total_duration: str,
    duration_unit: str = "",
    max_chunk_duration_seconds: float = 9,
) -> dict[str, Any]:
    """Calculate how many video chunks are needed for a target duration.

    Args:
        total_duration: Total requested movie duration as text or a number. It
            may be a plain seconds value such as ``120``, a phrase such as
            ``2 minutes`` or ``90 seconds``, or a timestamp such as ``01:30``.
        duration_unit: Optional unit for ``total_duration`` when
            ``total_duration`` is only a number. Supported values are
            ``seconds``, ``minutes``, and ``hours``. If omitted, numeric values
            are treated as seconds.
        max_chunk_duration_seconds: Maximum duration allowed for each generated
            video chunk. Defaults to 9 seconds for Gemini Omni chunk generation.

    Returns:
        Dictionary with decoded duration seconds, chunk count, maximum chunk
        duration, and final chunk duration in seconds.

    Raises:
        ValueError: If the duration or maximum chunk duration is invalid.
    """
    if max_chunk_duration_seconds <= 0:
        raise ValueError("max_chunk_duration_seconds must be greater than zero.")

    total_duration_seconds = _decode_duration_seconds(
        total_duration=total_duration,
        duration_unit=duration_unit,
    )

    chunk_count = math.ceil(total_duration_seconds / max_chunk_duration_seconds)
    full_chunk_count = int(total_duration_seconds // max_chunk_duration_seconds)
    remainder = total_duration_seconds % max_chunk_duration_seconds
    final_chunk_duration = (
        max_chunk_duration_seconds
        if remainder == 0
        else remainder
    )

    return {
        "input_duration": total_duration,
        "input_duration_unit": duration_unit.strip().lower(),
        "total_duration_seconds": total_duration_seconds,
        "max_chunk_duration_seconds": max_chunk_duration_seconds,
        "chunk_count": chunk_count,
        "full_chunk_count": full_chunk_count,
        "final_chunk_duration_seconds": final_chunk_duration,
    }


def _decode_duration_seconds(
    total_duration: str,
    duration_unit: str = "",
) -> float:
    """Decode a duration value or phrase into seconds.

    Args:
        total_duration: Duration text, numeric value, or timestamp to decode.
        duration_unit: Optional unit used when ``total_duration`` is numeric.

    Returns:
        Duration represented as seconds.

    Raises:
        ValueError: If no positive numeric duration can be decoded.
    """
    duration_text = str(total_duration).strip().lower()
    if not duration_text:
        raise ValueError("total_duration must include a duration value.")

    timestamp_seconds = _decode_timestamp_duration(duration_text)
    if timestamp_seconds is not None:
        return timestamp_seconds

    number_match = re.search(r"[-+]?\d+(?:\.\d+)?", duration_text)
    if number_match is None:
        raise ValueError(
            "total_duration must include a numeric duration, such as "
            "'120 seconds', '2 minutes', or '01:30'."
        )

    duration_value = float(number_match.group())
    if duration_value <= 0:
        raise ValueError("total_duration must be greater than zero.")

    detected_unit = _detect_duration_unit(duration_text) or duration_unit
    return _duration_value_to_seconds(duration_value, detected_unit)


def _decode_timestamp_duration(duration_text: str) -> float | None:
    """Decode MM:SS or HH:MM:SS duration text.

    Args:
        duration_text: Timestamp-like duration string.

    Returns:
        Duration in seconds when ``duration_text`` is timestamp-like, otherwise
        ``None``.

    Raises:
        ValueError: If timestamp components are negative.
    """
    if not re.fullmatch(r"\d+(?::\d{1,2}){1,2}", duration_text):
        return None

    parts = [int(part) for part in duration_text.split(":")]
    if any(part < 0 for part in parts):
        raise ValueError("timestamp duration values must be non-negative.")
    if len(parts) == 2:
        minutes, seconds = parts
        return minutes * 60 + seconds
    hours, minutes, seconds = parts
    return hours * 3600 + minutes * 60 + seconds


def _detect_duration_unit(duration_text: str) -> str:
    """Detect a duration unit from a text phrase.

    Args:
        duration_text: Lowercase duration phrase to inspect.

    Returns:
        Normalized unit name, or an empty string when no unit is present.
    """
    if re.search(r"\b(hours?|hrs?|h)\b", duration_text):
        return "hours"
    if re.search(r"\b(minutes?|mins?|m)\b", duration_text):
        return "minutes"
    if re.search(r"\b(seconds?|secs?|s)\b", duration_text):
        return "seconds"
    return ""


def _duration_value_to_seconds(duration_value: float, duration_unit: str) -> float:
    """Convert a numeric duration value to seconds.

    Args:
        duration_value: Positive duration value.
        duration_unit: Unit for ``duration_value``.

    Returns:
        Duration represented as seconds.

    Raises:
        ValueError: If ``duration_unit`` is unsupported.
    """
    normalized_unit = duration_unit.strip().lower()
    if not normalized_unit:
        normalized_unit = "seconds"
    if normalized_unit in {"second", "seconds", "sec", "secs", "s"}:
        return duration_value
    if normalized_unit in {"minute", "minutes", "min", "mins", "m"}:
        return duration_value * 60
    if normalized_unit in {"hour", "hours", "hr", "hrs", "h"}:
        return duration_value * 3600
    raise ValueError("duration_unit must be seconds, minutes, or hours.")


def combine_generated_videos(
    input_dir: str,
    output_path: str = "",
    reencode: bool = False,
) -> dict[str, Any]:
    """Combine generated chunk MP4 files into a single movie.

    Args:
        input_dir: Directory containing generated chunk MP4 files.
        output_path: Optional destination MP4 path. Defaults to
            ``<input_dir>/combined_movie.mp4``.
        reencode: Whether to force re-encoding instead of trying stream copy
            first.

    Returns:
        Dictionary with the combined video path and local file URL.

    Raises:
        FileNotFoundError: If ``input_dir`` does not contain MP4 files.
        RuntimeError: If ffmpeg cannot combine or re-encode the videos.
    """
    from omni_filmmaker.runtime.execution_context import authority

    if authority.get() is not None:
        raise ValueError("Project production assembles only its verified attempt manifest")

    input_directory = Path(input_dir).expanduser().resolve()
    destination = (
        Path(output_path).expanduser().resolve()
        if output_path.strip()
        else input_directory / "combined_movie.mp4"
    )
    return _combine_generated_videos_impl(
        input_dir=input_directory,
        output_path=destination,
        reencode=reencode,
    )


def _combine_generated_videos_impl(
    input_dir: Path,
    output_path: Path,
    reencode: bool,
) -> dict[str, Any]:
    """Combine chunk MP4 files with ffmpeg and return a tool-friendly payload.

    Args:
        input_dir: Directory containing chunk MP4 files.
        output_path: Destination MP4 file.
        reencode: Whether to force re-encoding instead of trying stream copy.

    Returns:
        Dictionary containing the combined video path, URL, and re-encode flag.

    Raises:
        FileNotFoundError: If no MP4 files are available to combine.
        RuntimeError: If ffmpeg fails while combining the files.
    """
    video_files = _ordered_chunk_videos(input_dir)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg_concat(
        video_files=video_files,
        output_path=output_path,
        reencode=reencode,
    )
    return {
        "path": str(output_path),
        "url": output_path.as_uri(),
        "reencode": reencode,
    }


def _ordered_chunk_videos(input_dir: Path) -> list[Path]:
    """Return generated chunk MP4 files in playback order.

    Returns:
        Ordered list of chunk MP4 paths.

    Raises:
        FileNotFoundError: If no generated chunk videos exist in ``input_dir``.
    """
    video_files = sorted(
        path
        for path in input_dir.glob("*.mp4")
        if path.name.startswith("chunk_")
    )
    if not video_files:
        raise FileNotFoundError(f"No chunk MP4 files found in {input_dir}")
    return video_files


def _run_ffmpeg_concat(
    video_files: list[Path],
    output_path: Path,
    reencode: bool,
) -> None:
    """Run ffmpeg concat for generated chunk videos.

    Args:
        video_files: Ordered MP4 chunks to combine.
        output_path: Destination MP4 file.
        reencode: Whether to force re-encoding.

    Raises:
        RuntimeError: If ffmpeg cannot create ``output_path``.
    """
    concat_file = _write_concat_file(video_files)
    try:
        command = _ffmpeg_concat_command(
            concat_file=concat_file,
            output_path=output_path,
            reencode=reencode,
        )
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            return

        if not reencode:
            _run_ffmpeg_concat(
                video_files=video_files,
                output_path=output_path,
                reencode=True,
            )
            return

        raise RuntimeError(
            "ffmpeg failed to combine generated videos: "
            f"{result.stderr.strip()}"
        )
    finally:
        concat_file.unlink(missing_ok=True)


def _write_concat_file(video_files: list[Path]) -> Path:
    """Write an ffmpeg concat list file.

    Args:
        video_files: Ordered MP4 chunks to include.

    Returns:
        Path to the temporary concat list file.
    """
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        suffix=".txt",
        delete=False,
    ) as handle:
        for video_file in video_files:
            escaped_path = str(video_file).replace("'", "\\'")
            handle.write(f"file '{escaped_path}'\n")
        return Path(handle.name)


def _ffmpeg_concat_command(
    concat_file: Path,
    output_path: Path,
    reencode: bool,
) -> list[str]:
    """Build the ffmpeg concat command.

    Args:
        concat_file: Temporary concat list file.
        output_path: Destination MP4 file.
        reencode: Whether to re-encode the output.

    Returns:
        Command arguments for ``subprocess.run``.
    """
    command = [
        "ffmpeg",
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
    ]
    if reencode:
        command.extend(
            [
                "-c:v",
                "libx264",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
            ]
        )
    else:
        command.extend(["-c", "copy"])
    command.append(str(output_path))
    return command
