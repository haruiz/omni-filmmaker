"""Supervised media processing with rational duration validation and explicit ordering."""

import asyncio
import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from omni_filmmaker.application.ports.production_media import ProbedMedia


class FFmpegMedia:
    """Execute bounded subprocesses; cancellation kills and reaps owned children."""

    def __init__(self, deadline: int = 600) -> None:
        """Set maximum subprocess runtime in seconds."""
        self.deadline = deadline

    async def command(self, *args: str) -> bytes:
        """Return stdout on success, with safe errors and mandatory child cleanup."""
        process = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )
        try:
            output, _ = await asyncio.wait_for(
                process.communicate(), timeout=self.deadline
            )
        except BaseException:
            if process.returncode is None:
                process.kill()
            await process.wait()
            raise
        if process.returncode:
            raise ValueError(f"{args[0]} media validation failed")
        return output

    async def probe(self, source: Path) -> ProbedMedia:
        """Decode media and require readable audio/video with finite positive timing."""
        data = json.loads(
            await self.command(
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                str(source),
            )
        )
        video = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
        audio = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
        if not video or not audio:
            raise ValueError("Video and audio streams are required")
        rate = Fraction(video["avg_frame_rate"])
        duration = Decimal(data["format"]["duration"])
        if rate <= 0 or not duration.is_finite() or duration <= 0:
            raise ValueError("Invalid media timing")
        await self.command(
            "ffmpeg", "-v", "error", "-xerror", "-i", str(source), "-f", "null", "-"
        )
        return ProbedMedia(duration, rate.numerator, rate.denominator, True, True)

    async def tail(
        self, source: Path, destination: Path, duration: Decimal
    ) -> ProbedMedia:
        """Extract only the novel tail of a cumulative provider extension."""
        await self.command(
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-sseof",
            f"-{duration}",
            "-i",
            str(source),
            "-t",
            str(duration),
            "-map",
            "0:v:0",
            "-map",
            "0:a:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(destination),
        )
        return await self.probe(destination)

    async def assemble(
        self, ordered_segments: tuple[Path, ...], destination: Path
    ) -> ProbedMedia:
        """Assemble explicit verified segments in order without directory discovery."""
        if not ordered_segments:
            raise ValueError("Empty movie inventory")
        listing = destination.parent / "concat.txt"
        if any("'" in str(path) or "\n" in str(path) for path in ordered_segments):
            raise ValueError("Unsafe media filename")
        listing.write_text(
            "".join(f"file '{path.resolve()}'\n" for path in ordered_segments)
        )
        await self.command(
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(listing),
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(destination),
        )
        return await self.probe(destination)


def check_duration(media: ProbedMedia, expected: Decimal) -> None:
    """Reject differences greater than one output frame using exact decimal arithmetic."""
    tolerance = Decimal(media.frame_rate_denominator) / Decimal(
        media.frame_rate_numerator
    )
    if abs(media.duration - expected) > tolerance:
        raise ValueError("Generated duration differs from approved duration")
