"""Drive one durable runtime turn; browser connections never own its lifetime."""

from typing import Protocol

from omni_filmmaker.application.ports.production_runtime import RuntimeEvent
from omni_filmmaker.domain.production.entities import ExecutionContext


class ReviewExecution(Protocol):
    """Persistence effects required to consume a structurally classified interrupt."""

    async def bind_invocation(
        self, context: ExecutionContext, invocation: str
    ) -> ExecutionContext:
        """Bind runtime identity and return current trusted context."""
        ...

    async def record_event(
        self, context: ExecutionContext, event_id: str, invocation: str, stage: str
    ) -> ExecutionContext:
        """Persist a structurally decoded event once under current authority."""
        ...

    async def capture_review(
        self, context: ExecutionContext, interrupt_id: str, screenplay: str
    ) -> None:
        """Persist owner review and release execution together."""
        ...


async def accept_event(
    repo: ReviewExecution, context: ExecutionContext, event: RuntimeEvent
) -> ExecutionContext:
    """Bind observed invocation; review capture occurs after the runtime stream closes."""
    return await repo.record_event(
        context, event.event_id, event.invocation_id, event.stage
    )
