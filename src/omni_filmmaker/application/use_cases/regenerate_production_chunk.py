"""Replace one published clip's media without touching the rest of the sequence."""

import asyncio
import hashlib
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from omni_filmmaker.application.use_cases.generate_production_chunk import check_duration


class DurationDrift(ValueError):
    """The replacement clip would move every later clip on the timeline."""


async def regenerate_production_chunk(
    repository: Any, provider: Any, media: Any, storage: Any, blobs: Any,
    attempt_id: UUID, job_id: UUID, workspace: Path,
) -> Decimal:
    """Generate one replacement clip and publish it in place.

    The replacement is anchored on the preceding clip's final frame so its
    opening still matches, and it is rejected unless it lands within one frame
    of the planned duration; otherwise every later clip's offsets would shift.

    Args:
        repository: ProductionRegeneration adapter.
        provider: Generation provider exposing submit/write_output.
        media: Media adapter for probing and frame extraction.
        storage: Raw object storage used to read the pinned inputs.
        blobs: Verified upload adapter for the replacement.
        attempt_id: Attempt owning the clip.
        job_id: Leased regeneration job.
        workspace: Scratch directory for this attempt.

    Returns:
        The verified duration of the published replacement.

    Raises:
        DurationDrift: When the replacement does not match the planned length.
    """
    from omni_filmmaker.agents.cinematography import tools as legacy

    plan = await repository.inputs(attempt_id, job_id)
    chunk_id, sequence = plan["chunk_id"], plan["sequence"]
    duration = Decimal(plan["planned_duration_text"])
    snapshot = plan["snapshot"]

    original = workspace / "reference-image"
    await _download(storage, snapshot["bucket"], snapshot["object_key"],
                    snapshot["generation"], snapshot["sha256"], original)
    instruction = str(plan.get("instruction") or "").strip()

    if instruction:
        # Editing modifies this clip's own media, so the source is the clip itself.
        source = workspace / f"editing-{chunk_id}.mp4"
        await _download(storage, plan["current"]["bucket"], plan["current"]["key"],
                        plan["current"]["generation"], plan["current"]["sha256"], source)
        strategy, prompt = "edit_video", edit_prompt(instruction, duration)
    else:
        source = None
        if plan["previous"]:
            source = workspace / f"previous-{sequence:03d}.mp4"
            await _download(storage, plan["previous"]["bucket"], plan["previous"]["key"],
                            plan["previous"]["generation"], plan["previous"]["sha256"], source)
        prompt = legacy._build_video_prompt(
            {**plan["storyboard"], "chunk_id": sequence, "duration_seconds": str(duration)},
            sequence,
        )
        # Anchor on the previous clip's last frame; clip one has no predecessor.
        strategy = "reference_to_video" if source else "image_to_video"

    reference = await provider.register_reference(
        f"gs://{snapshot['bucket']}/{snapshot['object_key']}",
        plan.get("reference_content_type") or "image/png",
    )
    interaction = await provider.submit(
        strategy, reference, prompt, source, original, workspace,
        sequence, duration, plan["aspect_ratio"], _granted,
    )
    interaction = await provider.wait_completed(interaction)

    replacement = workspace / f"regenerated-{chunk_id}.mp4"
    await provider.write_output(interaction, replacement, sequence)
    probed = await media.probe(replacement)
    try:
        check_duration(probed, duration)
    except ValueError as error:
        raise DurationDrift(
            f"The regenerated clip is {probed.duration}s but the timeline expects "
            f"{duration}s, so it was discarded."
        ) from error

    artifact = await blobs.upload(
        replacement, plan["bucket"],
        plan["root"] + f"chunks/{chunk_id}-{uuid4().hex[:8]}.mp4", "video/mp4",
    )
    await repository.publish(attempt_id, chunk_id, artifact, probed)
    return probed.duration


def edit_prompt(instruction: str, duration: Decimal) -> str:
    """Wrap an owner's edit so the result still fits the clip it replaces.

    The clip's slot on the timeline is fixed, so the instruction is paired with
    an explicit hold on length, framing and identity.

    Args:
        instruction: Free-form edit the owner typed.
        duration: Exact seconds this clip must still occupy.

    Returns:
        Prompt text for the Gemini Omni edit task.
    """
    return (
        f"Edit this {duration:g}-second video segment. {instruction.strip()}\n\n"
        f"Keep the result exactly {duration:g} seconds long as a single continuous shot. "
        "Preserve the existing characters, costumes, environment, lighting and rendering "
        "style, and keep the opening and closing frames compatible with the surrounding "
        "shots. Change only what the instruction asks for."
    )


async def _granted() -> None:
    """Authorize the single submission this owner-initiated job already approved."""


async def _download(storage: Any, bucket: str, key: str, generation: int,
                    digest: str, destination: Path) -> None:
    """Read one pinned object and verify its digest before local use.

    Args:
        storage: Raw object storage.
        bucket: Bucket holding the object.
        key: Object key.
        generation: Pinned object generation.
        digest: Expected sha256 of the bytes.
        destination: Local path to write.

    Raises:
        ValueError: When the stored bytes do not match the pinned digest.
    """
    content = await asyncio.to_thread(storage.read, bucket, key, generation)
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError("Pinned media digest mismatch")
    await asyncio.to_thread(destination.write_bytes, content)
