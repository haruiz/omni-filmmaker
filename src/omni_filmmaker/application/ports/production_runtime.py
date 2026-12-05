"""Runtime boundary; domain logic does not import ADK or HTTP clients."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol

from omni_filmmaker.domain.production.entities import (
    ExecutionContext,
    ProductionSnapshot,
)


@dataclass(frozen=True)
class RuntimeEvent:
    """Decoded event carrying stable deduplication and interrupt identifiers."""

    event_id: str
    invocation_id: str
    stage: str
    interrupt_id: str | None = None
    screenplay: str | None = None
    error: str | None = None


class ProductionRuntime(Protocol):
    """Private durable execution transport; iterators must close streams on cancellation."""

    async def ready(self) -> None:
        """Verify availability without starting or resuming execution."""
        ...

    async def session(self, owner: str, identifier: str) -> None:
        """Create or verify a session with immutable owner and attempt identity."""
        ...

    @staticmethod
    def initial(
        owner: str, session: str, snapshot: ProductionSnapshot, image: bytes, mime: str
    ) -> dict:
        """Build canonical saved inputs and actual original image bytes."""
        ...

    @staticmethod
    def continuation(context: ExecutionContext, interrupt: str, response: str) -> dict:
        """Build an exact recorded invocation/interrupt response."""
        ...

    def run(
        self, context: ExecutionContext, payload: dict
    ) -> AsyncIterator[RuntimeEvent]:
        """Send an already journaled dispatch and close its stream on cancellation."""
        ...

    @staticmethod
    def digest(payload: dict) -> str:
        """Hash the canonical request before dispatch persistence."""
        ...
