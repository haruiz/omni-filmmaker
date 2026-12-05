"""Pure lifecycle rules; external effects never live in this module."""

from datetime import datetime

from omni_filmmaker.domain.production.entities import ProductionStatus

_ALLOWED = {
    "queued": {"processing", "failed"},
    "processing": {"needs_approval", "ready", "failed"},
    "needs_approval": {"queued", "failed"},
    "ready": set(),
    "failed": set(),
}


def validate_transition(current: ProductionStatus, target: ProductionStatus) -> None:
    """Raise ValueError for illegal transitions, including terminal resurrection."""
    if target not in _ALLOWED[current]:
        raise ValueError(f"Invalid production transition: {current} -> {target}")


def validate_times(
    created: datetime,
    updated: datetime,
    started: datetime | None,
    finished: datetime | None,
    status: ProductionStatus,
) -> None:
    """Require timezone-aware ordered lifecycle times without invented execution."""
    if any(
        t.tzinfo is None or t.utcoffset() is None
        for t in (created, updated, started, finished)
        if t
    ):
        raise ValueError("Production timestamps must be timezone-aware")
    if (
        updated < created
        or (started and started < created)
        or (finished and finished < (started or created))
    ):
        raise ValueError("Invalid production timestamp order")
    if (status in {"ready", "failed"}) != (finished is not None):
        raise ValueError("Only terminal attempts have a finish time")


def requires_approval(stage: str) -> bool:
    """Return whether the stage performs approved downstream production work."""
    return stage in {"storyboard", "generating", "saving", "assembling", "validating"}
