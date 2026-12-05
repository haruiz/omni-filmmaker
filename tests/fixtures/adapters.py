"""Deterministic clocks and storage/mail doubles; never contact live services."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import BinaryIO

from omni_filmmaker.application.ports.projects import ObjectMetadata
from omni_filmmaker.domain.exceptions import ApplicationError


@dataclass
class FakeClock:
    """UTC clock whose now value advances only when requested."""

    value: datetime = field(default_factory=lambda: datetime(2026, 9, 8, tzinfo=UTC))

    def now(self) -> datetime:
        """Return the current fixture UTC time."""
        return self.value

    def advance(self, seconds: float) -> None:
        """Advance the clock by seconds without waiting."""
        self.value += timedelta(seconds=seconds)


@dataclass
class FakeMail:
    """Capture destination/subject/body tuples without SMTP delivery."""

    messages: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, destination: str, subject: str, body: str) -> None:
        """Append one message addressed to destination with subject and body."""
        self.messages.append((destination, subject, body))


@dataclass(frozen=True)
class StoredObject:
    """Original bytes and immutable generation with ownership metadata."""

    body: bytes
    generation: int
    metadata: dict[str, str]


@dataclass
class FakeStorage:
    """Model create-only storage and generation-specific deletion in memory."""

    objects: dict[tuple[str, str], StoredObject] = field(default_factory=dict)
    next_generation: int = 1

    def create(
        self, bucket: str, key: str, body: bytes, metadata: dict[str, str]
    ) -> StoredObject:
        """Create body at bucket/key with metadata; raise FileExistsError on collision."""
        if (bucket, key) in self.objects:
            raise FileExistsError(key)
        obj = StoredObject(body, self.next_generation, dict(metadata))
        self.next_generation += 1
        self.objects[bucket, key] = obj
        return obj

    def get(self, bucket: str, key: str) -> StoredObject | None:
        """Return the current object at bucket/key or None when missing."""
        return self.objects.get((bucket, key))

    def delete(self, bucket: str, key: str, generation: int) -> None:
        """Delete only generation at bucket/key; missing generations are successful no-ops."""
        obj = self.objects.get((bucket, key))
        if obj and obj.generation == generation:
            del self.objects[bucket, key]

    def upload(
        self,
        bucket: str,
        key: str,
        stream: BinaryIO,
        content_type: str,
        metadata: dict[str, str],
    ) -> ObjectMetadata:
        """Create original stream bytes at bucket/key with validated metadata/type."""
        obj = self.create(bucket, key, stream.read(), metadata)
        return ObjectMetadata(obj.generation, len(obj.body), obj.metadata)

    def metadata(self, bucket: str, key: str) -> ObjectMetadata | None:
        """Return immutable metadata for bucket/key or None."""
        obj = self.get(bucket, key)
        return (
            ObjectMetadata(obj.generation, len(obj.body), obj.metadata) if obj else None
        )

    def read(self, bucket: str, key: str, generation: int) -> bytes:
        """Read only generation at bucket/key; fail instead of returning a replacement."""
        obj = self.get(bucket, key)
        if obj is None or obj.generation != generation:
            raise ApplicationError(
                "image_unavailable", "Reference image is unavailable."
            )
        return obj.body
