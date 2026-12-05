"""Real FFmpeg controlled audiovisual fixtures; no provider calls."""

from decimal import Decimal
from pathlib import Path

import pytest

from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia, check_duration


@pytest.mark.anyio
@pytest.mark.parametrize("count", [1, 2, 10])
async def test_assemble_and_trim(tmp_path: Path, count: int) -> None:
    """Two distinct audiovisual chunks remain readable and within one frame of timing."""
    media = FFmpegMedia(30)
    paths = []
    for index in range(count):
        color = "red" if index % 2 == 0 else "blue"
        path = tmp_path / f"{index}.mp4"
        await media.command(
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color={color}:s=160x90:r=30:d=1",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={440 + index * 220}:duration=1",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "-t",
            "1",
            "-movflags",
            "+faststart",
            str(path),
        )
        check_duration(await media.probe(path), Decimal(1))
        paths.append(path)
    movie = tmp_path / "movie.mp4"
    check_duration(await media.assemble(tuple(paths), movie), Decimal(count))
    check_duration(
        await media.tail(movie, tmp_path / "tail.mp4", Decimal(1)), Decimal(1)
    )
