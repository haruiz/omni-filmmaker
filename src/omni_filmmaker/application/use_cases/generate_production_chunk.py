"""Journal and validate one generation effect without provider or ADK dependencies."""

import hashlib
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

from omni_filmmaker.application.ports.production_artifacts import (
    ProductionArtifact,
    ProductionArtifacts,
)
from omni_filmmaker.application.ports.production_generation import (
    GenerationJournal,
    GenerationProvider,
)
from omni_filmmaker.application.ports.production_media import (
    ProbedMedia,
    ProductionMedia,
)
from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.domain.production.failures import GenerationRejected


def check_duration(media: ProbedMedia, expected: Decimal) -> None:
    """Reject timing differences greater than one output frame using exact arithmetic."""
    tolerance = Decimal(media.frame_rate_denominator) / Decimal(
        media.frame_rate_numerator
    )
    if abs(media.duration - expected) > tolerance:
        raise ValueError("Generated duration differs from approved duration")


async def generate_production_chunk(
    repository: GenerationJournal,
    provider: GenerationProvider,
    media: ProductionMedia,
    storage: ProductionArtifacts,
    context: ExecutionContext,
    identifier: UUID,
    sequence: int,
    prompt: str,
    duration: Decimal,
    strategy: str,
    reference: dict,
    previous: Path | None,
    original: Path,
    workspace: Path,
    aspect_ratio: str,
    bucket: str,
    root: str,
    rejected: Callable[[Exception], bool],
) -> tuple[Path, Path, ProbedMedia, ProductionArtifact, dict[str, Any] | None]:
    """Persist intent before effects; uncertain failures never trigger a fallback or replay."""
    await repository.require_approval(context)
    await repository.progress(context, "generating", identifier)
    key, digest = f"{identifier}/generate", hashlib.sha256(prompt.encode()).hexdigest()
    point = await repository.checkpoint(
        context, datetime.now(UTC), key, "prepared", digest
    )
    fallback = None
    if strategy == "reference_to_video":
        fallback = await repository.fallback(
            context,
            identifier,
            point,
            "extend_generated_video",
            strategy,
            "The planned sequence exceeds the supported extension length.",
        )
    try:
        interaction = await provider.submit(
            strategy,
            reference,
            prompt,
            previous,
            original,
            workspace,
            sequence,
            duration,
            aspect_ratio,
            lambda: repository.require_approval(context),
        )
    except Exception as error:
        if rejected(error):
            await repository.rejected_submission(
                context,
                key,
                error.code if isinstance(error, GenerationRejected) else None,
            )
        raise
    provider_id = getattr(interaction, "id", None)
    await repository.checkpoint(
        context, datetime.now(UTC), key, "submitted", digest, provider_id
    )
    return await save_production_chunk(
        repository, provider, media, storage, context, identifier, sequence,
        duration, strategy, interaction, workspace, bucket, root, digest, fallback,
    )


async def save_production_chunk(
    repository: GenerationJournal, provider: GenerationProvider,
    media: ProductionMedia, storage: ProductionArtifacts, context: ExecutionContext,
    identifier: UUID, sequence: int, duration: Decimal, strategy: str,
    interaction: object, workspace: Path, bucket: str, root: str, digest: str,
    fallback: dict[str, Any] | None = None, operation_key: str | None = None,
) -> tuple[Path, Path, ProbedMedia, ProductionArtifact, dict[str, Any] | None]:
    """Materialize a previously submitted chunk without issuing another generation.

    The operation_key names the journal entry this output belongs to. A
    replacement generation carries its own key, so its outcome is journaled
    separately from the submission whose output was lost.
    """
    key = operation_key or f"{identifier}/generate"
    provider_id = getattr(interaction, "id", None)
    await repository.require_approval(context)
    target = workspace / f"{identifier}.mp4"
    extension = strategy in {"extend_uploaded_video", "extend_generated_video"}
    raw = workspace / f"{identifier}-cumulative.mp4" if extension else target
    await provider.write_output(interaction, raw, sequence)
    await repository.checkpoint(
        context, datetime.now(UTC), key, "observed", digest, provider_id
    )
    probed = (
        await media.tail(raw, target, duration)
        if extension
        else await media.probe(target)
    )
    check_duration(probed, duration)
    await repository.require_approval(context)
    await repository.progress(context, "saving", identifier)
    artifact = await storage.upload(
        target, bucket, root + f"chunks/{identifier}.mp4", "video/mp4"
    )
    await repository.asset(context, artifact, probed, "chunk", identifier)
    await repository.checkpoint(
        context, datetime.now(UTC), key, "completed", digest, provider_id
    )
    return target, raw, probed, artifact, fallback
