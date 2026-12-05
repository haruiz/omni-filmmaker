"""Typed generation and result journal capabilities, independent of ADK and providers."""

from collections.abc import Awaitable, Callable
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol
from uuid import UUID

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.application.ports.production_repository import (
    ProductionCheckpointRepository,
)
from omni_filmmaker.domain.production.entities import ExecutionContext


class GenerationJournal(ProductionCheckpointRepository, Protocol):
    """Persist current approval, durable fallback intent, and verified output inventory."""

    async def require_approval(self, context: ExecutionContext) -> None:
        """Reject stale execution or missing current screenplay approval."""
        ...

    async def progress(
        self, context: ExecutionContext, stage: str, chunk_id: UUID | None = None
    ) -> None:
        """Persist fenced stage and affected chunk progress."""
        ...

    async def fallback(
        self,
        context: ExecutionContext,
        chunk: UUID,
        checkpoint: UUID,
        original: str,
        actual: str,
        reason: str,
        ordinal: int = 1,
    ) -> dict[str, Any]:
        """Persist a permitted strategy change before submitting its operation."""
        ...

    async def rejected_submission(
        self, context: ExecutionContext, operation: str, failure_code: str | None = None
    ) -> None:
        """Persist conclusive non-submission; ambiguous errors cannot use this method."""
        ...

    async def asset(
        self,
        context: ExecutionContext,
        artifact: ProductionArtifact,
        media: ProbedMedia | None,
        kind: str,
        chunk_id: UUID | None = None,
    ) -> UUID:
        """Record verified media under the current attempt and execution fence."""
        ...

    async def finalize(self, context: ExecutionContext) -> None:
        """Publish Ready atomically only when the complete inventory is valid."""
        ...


class GenerationProvider(Protocol):
    """Submit a single video operation and retrieve only its known output."""

    async def submit(
        self,
        strategy: str,
        reference: dict,
        prompt: str,
        previous: Path | None,
        original: Path,
        workspace: Path,
        sequence: int,
        duration: Decimal,
        aspect_ratio: str,
        authorize: Callable[[], Awaitable[None]],
    ) -> object:
        """Recheck authority immediately before the one permitted submission."""
        ...

    async def write_output(
        self, interaction: object, destination: Path, sequence: int
    ) -> None:
        """Write the accepted interaction output without replacement generation."""
        ...


class RemoteGenerationProvider(Protocol):
    """Generate a server-side sequence before materializing any media."""

    async def submit_remote(
        self, reference: dict, prompt: str, duration: Decimal, aspect_ratio: str,
        previous_id: str | None, authorize: Callable[[], Awaitable[None]],
    ) -> object:
        """Submit one continuation bound to the prior completed interaction."""
        ...

    async def wait_completed(self, interaction: object) -> object:
        """Wait for terminal completion using read-only provider requests."""
        ...
