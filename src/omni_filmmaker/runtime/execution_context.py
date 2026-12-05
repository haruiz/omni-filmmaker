"""Per-request authority isolated from prompts, agent state and model tool arguments."""

from contextvars import ContextVar
from dataclasses import dataclass

from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
)


@dataclass(frozen=True)
class RuntimeAuthority:
    """Server-owned execution binding and persistence adapter for an active request."""

    context: ExecutionContext
    repository: ProductionLifecycle


authority: ContextVar[RuntimeAuthority | None] = ContextVar(
    "production_authority", default=None
)
