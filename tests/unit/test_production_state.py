"""Production state and timestamp rules do not require provider dependencies."""

from datetime import UTC, datetime, timedelta

import pytest

from omni_filmmaker.domain.production.state import (
    requires_approval,
    validate_times,
    validate_transition,
)


def test_terminal_states_do_not_resume() -> None:
    """Reconciliation must not resurrect failed output as a successful attempt."""
    for current in ["failed", "ready"]:
        with pytest.raises(ValueError):
            validate_transition(current, "processing")


def test_approval_is_stage_specific() -> None:
    """Preparation can obtain approval before downstream work needs it."""
    assert not requires_approval("screenplay")
    assert requires_approval("generating")


def test_failure_before_start_and_invalid_times() -> None:
    """Queued failure has no invented start, and nonterminal state has no finish."""
    now = datetime.now(UTC)
    validate_times(now, now, None, now, "failed")
    validate_times(now, now, now, None, "needs_approval")
    with pytest.raises(ValueError):
        validate_times(now, now, None, now, "queued")
    with pytest.raises(ValueError):
        validate_times(now, now - timedelta(seconds=1), None, None, "queued")
