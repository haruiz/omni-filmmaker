"""Immutable reconciliation facts supplied by read-only infrastructure adapters."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ProviderObservation:
    """Provider observation bound to an operation; unavailable observations prove nothing."""

    operation_id: str
    status: str
    observed_at: datetime

    @property
    def terminal(self) -> bool:
        """Cancellation requests and unknown/missing operations are never terminal proof."""
        return self.status in {"completed", "failed", "cancelled"}
