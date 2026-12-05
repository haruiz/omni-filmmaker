"""Exact saved-constraint storyboard validation independent of ADK and persistence."""

from decimal import Decimal, InvalidOperation
from typing import Any


def validate_plan(
    chunks: list[dict[str, Any]],
    duration_text: str,
    language: str,
    video_type: str,
    maximum: Decimal = Decimal(9),
) -> list[Decimal]:
    """Require ordered contiguous positive segments with unchanged language and mode."""
    offset = Decimal(0)
    durations = []
    if not chunks:
        raise ValueError("Storyboard must include chunks")
    for index, chunk in enumerate(chunks, 1):
        try:
            duration = Decimal(str(chunk["duration_seconds"]))
            start = Decimal(str(chunk["start_time_seconds"]))
            end = Decimal(str(chunk["end_time_seconds"]))
        except (KeyError, InvalidOperation) as exc:
            raise ValueError("Storyboard timing is required") from exc
        if (
            not all(v.is_finite() for v in (duration, start, end))
            or not 0 < duration <= maximum
            or start != offset
            or end != start + duration
            or chunk.get("chunk_id") != index
            or chunk.get("language") != language
            or chunk.get("story_mode") != video_type
        ):
            raise ValueError("Storyboard does not match the saved creative constraints")
        durations.append(duration)
        offset = end
    if offset != Decimal(duration_text):
        raise ValueError("Storyboard total must equal the saved duration")
    return durations


SCRIPT_FIELDS = (
    "characters",
    "scene_description",
    "script",
    "opening_continuity",
    "completed_action",
    "starting_state",
    "continuation_action",
    "forbidden_repetition",
    "ending_continuity",
    "transition_to_next",
    "story_mode",
    "language",
)


def chunk_script(chunk: dict[str, Any]) -> dict[str, Any]:
    """Extract the storyboard fields that explain how one chunk was generated.

    Only known authored fields are kept, so no unreviewed generator output or
    unbounded payload is persisted alongside the production plan.

    Args:
        chunk: One validated storyboard chunk.

    Returns:
        Mapping of present script fields; empty when the chunk carries none.
    """
    script = {}
    for field in SCRIPT_FIELDS:
        value = chunk.get(field)
        if field == "characters":
            names = [str(name) for name in value or [] if str(name).strip()]
            if names:
                script[field] = names
        elif isinstance(value, str) and value.strip():
            script[field] = value.strip()
    return script
