"""Generate a complete remote sequence with durable pre-submission checkpoints."""

import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from omni_filmmaker.application.ports.production_generation import GenerationJournal, RemoteGenerationProvider
from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.domain.production.failures import (
    GenerationRejected,
    OutputUnavailable,
)

# A proven output loss is the only failure that may be generated again.
MAX_OUTPUT_REPLACEMENTS = 2


async def generate_remote_sequence(
    repository: GenerationJournal, provider: RemoteGenerationProvider,
    context: ExecutionContext, chunks: list[tuple[UUID, str, Decimal]],
    reference: dict, aspect_ratio: str, rejected: Callable[[Exception], bool],
    *, save_output: Callable[[int, object, str, bool, str], Awaitable[None]],
    replacements: int = MAX_OUTPUT_REPLACEMENTS,
) -> list[tuple[object, str, bool]]:
    """Return completed outputs, prompt digests and extension flags for bounded chains.

    Each provider turn generates at most ten seconds. Reset after three turns,
    so an extension input contains at most two turns (twenty seconds). New
    sequences use the original reference; visual continuity is not guaranteed.
    Await save_output with the one-based sequence, interaction, digest,
    extension flag and journal operation key before authorizing any successor.
    Saving errors propagate without resubmission; the callback must validate
    and persist the output. The sole exception is OutputUnavailable, a proven
    loss of a completed paid output, which authorizes up to `replacements`
    further submissions of that same chunk, each journaled under its own key.
    """
    outputs = []
    previous_id = None
    for index, (identifier, prompt, duration) in enumerate(chunks):
        if index % 3 == 0:
            previous_id = None
        is_extension = previous_id is not None
        digest = hashlib.sha256(prompt.encode()).hexdigest()
        for replacement in range(replacements + 1):
            key = operation_key(identifier, replacement)
            await repository.require_approval(context)
            await repository.progress(context, "generating", identifier)
            await repository.checkpoint(context, datetime.now(UTC), key, "prepared", digest)
            try:
                result = await provider.submit_remote(
                    reference, prompt, duration, aspect_ratio, previous_id,
                    lambda: repository.require_approval(context),
                )
            except Exception as error:
                if rejected(error):
                    await repository.rejected_submission(
                        context, key, error.code if isinstance(error, GenerationRejected) else None
                    )
                raise
            provider_id = getattr(result, "id", None)
            await repository.checkpoint(context, datetime.now(UTC), key, "submitted", digest, provider_id)
            result = await provider.wait_completed(result)
            completed_id = getattr(result, "id", None)
            if not completed_id:
                raise ValueError("Completed interaction has no ID")
            try:
                await save_output(index + 1, result, digest, is_extension, key)
            except OutputUnavailable:
                # Proven loss only: generate this chunk again under a fresh key,
                # still anchored to the predecessor this chunk was planned from.
                if replacement == replacements:
                    raise
                continue
            break
        previous_id = completed_id
        outputs.append((result, digest, is_extension))
    return outputs


def operation_key(identifier: UUID, replacement: int) -> str:
    """Name the journal entry for one submission of a chunk.

    Args:
        identifier: Planned chunk identifier.
        replacement: Zero for the first submission, then one per replacement.

    Returns:
        Journal operation key unique to this submission of the chunk.
    """
    if not replacement:
        return f"{identifier}/generate"
    return f"{identifier}/generate/replacement-{replacement}"
