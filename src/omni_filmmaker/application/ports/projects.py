"""Object-store boundary for original private reference media."""

from dataclasses import dataclass
from typing import BinaryIO, Protocol


@dataclass(frozen=True)
class ObjectMetadata:
    """Stored generation, byte size and immutable ownership/digest markers."""

    generation: int
    size_bytes: int
    metadata: dict[str, str]


class ObjectStorage(Protocol):
    """Create-only private storage with generation-specific access."""

    def upload(
        self,
        bucket: str,
        key: str,
        stream: BinaryIO,
        content_type: str,
        metadata: dict[str, str],
    ) -> ObjectMetadata:
        """Create stream at bucket/key; return metadata or raise on collision/failure."""
        ...

    def metadata(self, bucket: str, key: str) -> ObjectMetadata | None:
        """Return bucket/key metadata, or None if absent."""
        ...

    def delete(self, bucket: str, key: str, generation: int) -> None:
        """Delete only the selected generation; missing generation is successful."""
        ...

    def read(self, bucket: str, key: str, generation: int) -> bytes:
        """Read only the attached generation at bucket/key, or fail explicitly."""
        ...
