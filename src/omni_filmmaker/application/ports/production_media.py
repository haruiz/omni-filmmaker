"""Local media processing boundary, isolated from provider and storage types."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ProbedMedia:
    """Verified stream timing used for one-frame duration acceptance."""

    duration: Decimal
    frame_rate_numerator: int
    frame_rate_denominator: int
    has_audio: bool
    has_video: bool


class ProductionMedia(Protocol):
    """Bounded subprocess media operations with cancellation cleanup."""

    async def probe(self, source: Path) -> ProbedMedia:
        """Decode and inspect source; raise on unreadable or missing streams."""
        ...

    async def assemble(
        self, ordered_segments: tuple[Path, ...], destination: Path
    ) -> ProbedMedia:
        """Assemble the explicit ordered segment inventory and verify the result."""
        ...

    async def tail(
        self, source: Path, destination: Path, duration: Decimal
    ) -> ProbedMedia:
        """Extract only the new segment of a cumulative extension and validate it."""
        ...
