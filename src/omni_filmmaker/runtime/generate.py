"""Production-aware ADK tool bridge; all paid requests are journaled before dispatch."""

import asyncio
import json
from dataclasses import asdict
from decimal import Decimal

from google.adk.tools import ToolContext

from omni_filmmaker.application.use_cases.assemble_production import (
    assemble_production,
)
from omni_filmmaker.application.use_cases.generate_production_chunk import (
    save_production_chunk,
)
from omni_filmmaker.application.use_cases.generate_remote_sequence import generate_remote_sequence
from omni_filmmaker.domain.production.planning import validate_plan
from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage
from omni_filmmaker.infrastructure.artifacts.production_gcs import ProductionGCS
from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia
from omni_filmmaker.infrastructure.media.workspace import attempt_workspace
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from omni_filmmaker.infrastructure.providers.video_generation import (
    VideoGeneration,
    conclusively_rejected,
)
from omni_filmmaker.infrastructure.settings import ProductionSettings
from omni_filmmaker.runtime.tool_context import validated_authority


async def generate_project_video(tool_context: ToolContext, aspect_ratio: str) -> dict:
    """Generate verified isolated project chunks through the existing production workflow."""
    from omni_filmmaker.agents.cinematography import tools as legacy

    bound = await validated_authority(tool_context)
    if bound is None:
        raise ValueError("Production authority required")
    context = bound.context
    repo = ProductionResults(bound.repository.engine)
    await repo.require_approval(context)
    inputs = await repo.execution_inputs(context)
    settings = ProductionSettings()
    state = legacy._session_state(tool_context)
    chunks = legacy._extract_chunks(
        json.dumps(
            {"producer_chunk_plan": legacy._jsonable(state.get("producer_chunk_plan"))},
            default=str,
        )
    )
    saved = inputs["snapshot"]
    durations = validate_plan(
        chunks, saved["duration_text"], saved["language"], saved["video_type"]
    )
    if not chunks:
        raise ValueError("Missing production storyboard")
    identifiers = await repo.plan(context, durations, chunks)
    metadata = await asyncio.to_thread(GCSStorage().metadata, saved["bucket"], saved["object_key"])
    if metadata is None or metadata.generation != saved["generation"] or metadata.metadata.get("sha256") != saved["sha256"]:
        raise ValueError("Saved GCS reference changed or is unavailable")
    media, storage = (
        FFmpegMedia(settings.production_media_deadline_seconds),
        ProductionGCS(),
    )
    provider = VideoGeneration(settings.production_provider_deadline_seconds)
    videos = []
    inventory = []
    fallbacks = []
    try:
        with attempt_workspace(context.attempt_id) as workspace:
            reference = await provider.register_reference(
                f"gs://{saved['bucket']}/{saved['object_key']}", inputs["reference_content_type"]
            )
            async def save_output(sequence: int, interaction: object, digest: str,
                                  is_extension: bool, operation_key: str) -> None:
                """Validate and persist this one-based output before the next submission.

                The interaction and digest identify the completed provider turn;
                is_extension selects cumulative-tail extraction for that turn and
                operation_key names the journal entry that submission belongs to.
                Download, validation or storage errors stop the sequence.
                """
                identifier, duration = identifiers[sequence - 1], durations[sequence - 1]
                target, _, probed, artifact, _ = await save_production_chunk(
                    repo, provider, media, storage, context, identifier, sequence, duration,
                    "extend_generated_video" if is_extension else "image_to_video",
                    interaction, workspace, inputs["bucket"],
                    f"{inputs['prefix']}productions/{context.attempt_id}/", digest,
                    operation_key=operation_key,
                )
                inventory.append({"id": str(identifier), "sequence": sequence,
                                  "duration_text": str(probed.duration), "artifact": asdict(artifact)})
                videos.append(target)
            await generate_remote_sequence(
                repo, provider, context,
                [(identifier, legacy._build_video_prompt(chunk, sequence), duration)
                 for sequence, (chunk, duration, identifier) in enumerate(zip(chunks, durations, identifiers, strict=True), 1)],
                reference, aspect_ratio, conclusively_rejected, save_output=save_output,
            )
            await assemble_production(
                repo,
                media,
                storage,
                context,
                tuple(videos),
                workspace,
                Decimal(saved["duration_text"]),
                inputs["bucket"],
                f"{inputs['prefix']}productions/{context.attempt_id}/",
                inventory,
                fallbacks,
                combine=False,
            )
            return {
                "status": "success",
                "attempt_id": str(context.attempt_id),
                "chunks": [str(i) for i in identifiers],
                "fallbacks": fallbacks,
            }
    finally:
        await provider.close()
