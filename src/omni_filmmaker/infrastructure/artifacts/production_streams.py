"""Bounded generation-pinned reads and strict single-range semantics."""

import asyncio
import re
from collections.abc import AsyncIterator

from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage


class InvalidRange(ValueError):
    """The Range header is malformed."""


class UnsatisfiableRange(ValueError):
    """The requested byte range has no overlap with the representation."""


def byte_range(value: str | None, size: int) -> tuple[int, int, bool]:
    """Resolve full, single, suffix and open ranges; multiple ranges use full 200."""
    if not value:
        return 0, size - 1, False
    if not value.startswith("bytes="):
        raise InvalidRange("Unsupported range unit")
    if "," in value:
        return 0, size - 1, False
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if not match or not any(match.groups()):
        raise InvalidRange("Malformed byte range")
    left, right = match.groups()
    if not left:
        suffix = int(right)
        if suffix == 0:
            raise UnsatisfiableRange("Empty suffix")
        return max(0, size - suffix), size - 1, True
    start, end = int(left), min(int(right), size - 1) if right else size - 1
    if start >= size or end < start:
        raise UnsatisfiableRange("Range outside media")
    return start, end, True


async def stream_bytes(
    storage: GCSStorage, bucket: str, key: str, generation: int, start: int, end: int
) -> AsyncIterator[bytes]:
    """Fetch at most 1 MiB per request, never downloading or buffering the whole movie."""
    cursor = start
    while cursor <= end:
        stop = min(cursor + 1024 * 1024 - 1, end)
        data = await asyncio.to_thread(
            storage.read_range, bucket, key, generation, cursor, stop
        )
        if len(data) != stop - cursor + 1:
            raise OSError("Incomplete generation-pinned media read")
        yield data
        cursor = stop + 1
