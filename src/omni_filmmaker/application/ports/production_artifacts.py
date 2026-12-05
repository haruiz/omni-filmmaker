"""Project-scoped immutable artifact storage interface."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ProductionArtifact:
    """Generation-pinned private object; filenames never determine production order."""

    bucket: str
    key: str
    generation: int
    sha256: str
    size_bytes: int
    content_type: str


class ProductionArtifacts(Protocol):
    """Create-only storage; uploads must preserve the existing project's root prefix."""

    async def upload(
        self,
        source: Path,
        bucket: str,
        key: str,
        mime: str,
    ) -> ProductionArtifact:
        """Upload a verified file and return immutable metadata, never overwrite."""
        ...

    async def verify(self, artifact: ProductionArtifact) -> bool:
        """Return whether exact object generation/digest/size remain readable."""
        ...
