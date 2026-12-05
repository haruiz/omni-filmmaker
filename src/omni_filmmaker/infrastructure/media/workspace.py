"""Private attempt workspaces independent of movie title and the standalone CLI folder."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID


@contextmanager
def attempt_workspace(attempt: UUID) -> Iterator[Path]:
    """Yield an isolated temporary directory and remove only its own files on exit."""
    with TemporaryDirectory(prefix=f"production-{attempt}-") as directory:
        yield Path(directory)
