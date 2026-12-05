"""Range and exact storyboard validation without external services."""

from decimal import Decimal

import pytest

from omni_filmmaker.domain.production.planning import validate_plan
from omni_filmmaker.infrastructure.artifacts.production_streams import (
    InvalidRange,
    UnsatisfiableRange,
    byte_range,
)


@pytest.mark.parametrize(
    "header,expected",
    [
        (None, (0, 99, False)),
        ("bytes=0-9", (0, 9, True)),
        ("bytes=90-", (90, 99, True)),
        ("bytes=-10", (90, 99, True)),
        ("bytes=0-999", (0, 99, True)),
        ("bytes=1-2,4-5", (0, 99, False)),
    ],
)
def test_ranges(header: str | None, expected: tuple[int, int, bool]) -> None:
    """Range forms produce exact inclusive boundaries."""
    assert byte_range(header, 100) == expected


@pytest.mark.parametrize("header", ["bytes=100-", "bytes=-0", "bytes=9-2"])
def test_unsatisfiable(header: str) -> None:
    """Valid but unsatisfiable ranges map to 416."""
    with pytest.raises(UnsatisfiableRange):
        byte_range(header, 100)


@pytest.mark.parametrize("header", ["bytes=-", "items=1-2", "bytes=nan-2"])
def test_malformed(header: str) -> None:
    """Malformed headers are not silently treated as valid ranges."""
    with pytest.raises(InvalidRange):
        byte_range(header, 100)


def test_exact_decimal_plan() -> None:
    """Fractional durations are preserved and overlaps or changed constraints fail."""
    chunks = [
        {
            "chunk_id": 1,
            "duration_seconds": "1.25",
            "start_time_seconds": 0,
            "end_time_seconds": "1.25",
            "language": "Spanish",
            "story_mode": "dialogue",
        }
    ]
    assert validate_plan(chunks, "1.25", "Spanish", "dialogue") == [Decimal("1.25")]
    with pytest.raises(ValueError):
        validate_plan(chunks, "1.2", "Spanish", "dialogue")
    with pytest.raises(ValueError):
        validate_plan(chunks, "1.25", "English", "dialogue")


def test_chunk_script_keeps_only_authored_storyboard_fields() -> None:
    """Timeline provenance shows authored text, never unreviewed generator output."""
    from omni_filmmaker.domain.production.planning import chunk_script

    assert chunk_script(
        {
            "chunk_id": 1,
            "duration_seconds": "9",
            "characters": ["Ana", "  ", "Beto"],
            "scene_description": "  A quiet hall  ",
            "script": "Hola",
            "completed_action": "",
            "language": "Spanish",
            "internal_debug": "must not be stored",
        }
    ) == {
        "characters": ["Ana", "Beto"],
        "scene_description": "A quiet hall",
        "script": "Hola",
        "language": "Spanish",
    }
    assert chunk_script({"chunk_id": 2, "characters": []}) == {}
