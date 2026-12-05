"""Verify fault-test primitives before relying on them."""

import pytest

from tests.fixtures.adapters import FakeStorage


def test_generation_delete_cannot_remove_replacement(storage: FakeStorage) -> None:
    """A stale generation delete leaves replacement bytes intact."""
    first = storage.create("bucket", "key", b"first", {})
    with pytest.raises(FileExistsError):
        storage.create("bucket", "key", b"duplicate", {})
    storage.delete("bucket", "key", first.generation)
    second = storage.create("bucket", "key", b"second", {})
    storage.delete("bucket", "key", first.generation)
    assert storage.get("bucket", "key") == second
