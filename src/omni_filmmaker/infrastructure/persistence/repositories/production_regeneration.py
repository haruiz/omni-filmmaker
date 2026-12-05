"""Owner-requested single-clip regeneration on an already published attempt.

A Ready attempt is otherwise immutable. Regeneration replaces exactly one
chunk's media in place, keeps every other clip untouched, and refuses any
replacement whose duration would shift the movie's offsets.
"""

from datetime import datetime
from mimetypes import guess_type
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.production.planning import chunk_script
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAsset,
    ProductionAttempt,
    ProductionChunk,
    ProductionCommand,
    ProductionJob,
)
from omni_filmmaker.infrastructure.persistence.models.projects import (
    ProjectRecord,
    ReferenceRecord,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
    now_utc,
)

ASPECT_RATIOS = frozenset({"16:9", "9:16", "1:1"})


async def _owned(db: Any, owner: UUID, project_id: UUID, attempt_id: UUID, chunk_id: UUID,
                 lock: bool = False) -> tuple[ProductionAttempt, ProductionChunk, ProjectRecord]:
    """Load an owned Ready attempt and one of its chunks, or refuse.

    Args:
        db: Open session inside a transaction.
        owner: Authenticated owner id.
        project_id: Owning project.
        attempt_id: Published attempt.
        chunk_id: Chunk being edited or regenerated.
        lock: Take a row lock on the attempt for a mutating caller.

    Returns:
        The attempt, chunk and project.

    Raises:
        ApplicationError: When anything is not owned, missing, or not Ready.
    """
    project = await db.get(ProjectRecord, project_id)
    attempt = await db.get(ProductionAttempt, attempt_id, with_for_update=lock)
    if (
        not project or project.owner_id != owner
        or not attempt or attempt.project_id != project_id or attempt.owner_id != owner
    ):
        raise ApplicationError("not_found", "Production unavailable.")
    if attempt.status != "ready":
        raise ApplicationError("conflict", "Clips can be regenerated once creation is ready.")
    chunk = await db.get(ProductionChunk, chunk_id)
    if not chunk or chunk.attempt_id != attempt_id:
        raise ApplicationError("not_found", "Clip unavailable.")
    return attempt, chunk, project


class ProductionRegeneration(ProductionLifecycle):
    """Edit one clip's storyboard and replace only that clip's media."""

    async def edit_script(
        self, owner: UUID, project_id: UUID, attempt_id: UUID, chunk_id: UUID,
        script: dict[str, Any],
    ) -> dict[str, Any]:
        """Save an owner's edited storyboard for one clip without generating.

        Args:
            owner: Authenticated owner id.
            project_id: Owning project.
            attempt_id: Published attempt.
            chunk_id: Clip whose storyboard changes.
            script: Authored storyboard fields; unknown keys are discarded.

        Returns:
            The stored storyboard.

        Raises:
            ApplicationError: When the clip is busy or the script is empty.
        """
        stored = chunk_script(script)
        if not stored:
            raise ApplicationError("validation", "The clip script cannot be empty.")
        async with transaction(self.engine) as db:
            attempt, chunk, _ = await _owned(db, owner, project_id, attempt_id, chunk_id, lock=True)
            if chunk.status != "ready":
                raise ApplicationError("conflict", "This clip is already being regenerated.")
            chunk.storyboard = stored
            attempt.version += 1
            attempt.updated_at = now_utc()
            return stored

    async def request(
        self, owner: UUID, project_id: UUID, attempt_id: UUID, chunk_id: UUID,
        key: UUID, aspect_ratio: str, instruction: str = "",
    ) -> bool:
        """Queue exactly one regeneration or edit of one clip; replays are accepted.

        An instruction edits the clip's existing media, so it needs no stored
        storyboard; regenerating from the script does.

        Args:
            owner: Authenticated owner id.
            project_id: Owning project.
            attempt_id: Published attempt.
            chunk_id: Clip to regenerate.
            key: Owner-supplied idempotency key.
            aspect_ratio: Output ratio for the replacement generation.
            instruction: Free-form edit applied to the clip's existing media;
                empty regenerates from the stored script instead.

        Returns:
            True when this call queued the work, False for an accepted replay.

        Raises:
            ApplicationError: When the clip has no storyboard or work is running.
        """
        if aspect_ratio not in ASPECT_RATIOS:
            raise ApplicationError("validation", "Unsupported aspect ratio.")
        now = now_utc()
        async with transaction(self.engine) as db:
            attempt, chunk, _ = await _owned(db, owner, project_id, attempt_id, chunk_id, lock=True)
            replay = (await db.scalars(select(ProductionCommand).where(
                ProductionCommand.owner_id == owner,
                ProductionCommand.project_id == project_id,
                ProductionCommand.operation == "regenerate",
                ProductionCommand.idempotency_key == key,
            ))).first()
            if replay:
                if replay.request_digest != str(chunk_id):
                    raise ApplicationError("conflict", "Command key was already used.")
                return False
            if not instruction and not chunk.storyboard:
                raise ApplicationError(
                    "conflict",
                    "This clip has no saved script, so it cannot be regenerated. "
                    "Create the video again to record one, or edit this clip instead.",
                )
            if instruction and not chunk.asset_id:
                raise ApplicationError("conflict", "This clip has no media to edit.")
            if chunk.status != "ready":
                raise ApplicationError("conflict", "This clip is already being regenerated.")
            running = (await db.scalars(select(ProductionJob).where(
                ProductionJob.attempt_id == attempt_id,
                ProductionJob.status.in_(("queued", "leased")),
            ))).first()
            if running:
                raise ApplicationError("conflict", "Another clip is already being regenerated.")
            job = uuid4()
            db.add(ProductionJob(
                id=job, attempt_id=attempt_id, kind="regenerate",
                command_key=f"regenerate:{key}", available_at=now,
                payload={"chunk_id": str(chunk_id), "aspect_ratio": aspect_ratio,
                         "instruction": instruction},
            ))
            db.add(ProductionCommand(
                owner_id=owner, project_id=project_id, attempt_id=attempt_id,
                operation="regenerate", idempotency_key=key, request_digest=str(chunk_id),
                response_status=202, response_identifier=job, created_at=now,
            ))
            chunk.status = "generating"
            chunk.error = None
            attempt.version += 1
            attempt.updated_at = now
            return True

    async def inputs(self, attempt_id: UUID, job_id: UUID) -> dict[str, Any]:
        """Collect everything the worker needs to regenerate one clip.

        Args:
            attempt_id: Attempt owning the clip.
            job_id: Leased regeneration job.

        Returns:
            Snapshot, clip plan and the preceding clip's stored media, if any.

        Raises:
            ApplicationError: When the job or clip is no longer regenerable.
        """
        async with transaction(self.engine) as db:
            job = await db.get(ProductionJob, job_id)
            attempt = await db.get(ProductionAttempt, attempt_id)
            if not job or not attempt or job.attempt_id != attempt_id:
                raise ApplicationError("not_found", "Regeneration unavailable.")
            chunk = await db.get(ProductionChunk, UUID(job.payload["chunk_id"]))
            instruction = str(job.payload.get("instruction") or "")
            if not chunk or chunk.attempt_id != attempt_id:
                raise ApplicationError("conflict", "This clip can no longer be regenerated.")
            if not instruction and not chunk.storyboard:
                raise ApplicationError("conflict", "This clip can no longer be regenerated.")
            project = await db.get(ProjectRecord, attempt.project_id)
            assert project
            # The provider compares a declared part MIME against the registered
            # object's own type, so the stored reference decides it; the snapshot
            # never carried the content type.
            reference = await db.get(
                ReferenceRecord, UUID(str(attempt.snapshot["reference_id"]))
            )
            content_type = reference.content_type if reference else None
            current = None
            if chunk.asset_id:
                row = await db.get(ProductionAsset, chunk.asset_id)
                if row:
                    current = {"bucket": row.bucket, "key": row.object_key,
                               "generation": row.object_generation, "sha256": row.sha256,
                               "size": row.size_bytes}
            if instruction and current is None:
                raise ApplicationError("conflict", "This clip has no media to edit.")
            previous = None
            if chunk.sequence > 1:
                earlier = (await db.scalars(select(ProductionChunk).where(
                    ProductionChunk.attempt_id == attempt_id,
                    ProductionChunk.sequence == chunk.sequence - 1,
                ))).first()
                if earlier and earlier.asset_id:
                    row = await db.get(ProductionAsset, earlier.asset_id)
                    if row:
                        previous = {"bucket": row.bucket, "key": row.object_key,
                                    "generation": row.object_generation, "sha256": row.sha256,
                                    "size": row.size_bytes}
            return {
                "chunk_id": chunk.id, "sequence": chunk.sequence,
                "planned_duration_text": chunk.planned_duration_text,
                "storyboard": dict(chunk.storyboard or {}),
                "instruction": instruction, "current": current,
                "aspect_ratio": job.payload.get("aspect_ratio", "16:9"),
                "snapshot": dict(attempt.snapshot), "previous": previous,
                "reference_content_type": content_type
                or guess_type(str(attempt.snapshot.get("object_key") or ""))[0]
                or "image/png",
                "bucket": project.bucket_name,
                "root": f"{project.prefix}productions/{attempt_id}/",
            }

    async def publish(
        self, attempt_id: UUID, chunk_id: UUID, artifact: ProductionArtifact,
        media: ProbedMedia, now: datetime | None = None,
    ) -> None:
        """Swap in the replacement clip and drop media it invalidates.

        The superseded chunk asset and any combined movie are removed, so the
        timeline can never offer media that no longer matches the sequence.

        Args:
            attempt_id: Attempt owning the clip.
            chunk_id: Clip whose media is replaced.
            artifact: Verified uploaded replacement.
            media: Probed timing of the replacement.
            now: Injected clock for tests.

        Raises:
            ValueError: When the replacement is not verified playable media.
        """
        if not media.has_audio or not media.has_video or media.duration <= 0:
            raise ValueError("Readable verified audio/video is required")
        moment = now or now_utc()
        async with transaction(self.engine) as db:
            attempt = await db.get(ProductionAttempt, attempt_id, with_for_update=True)
            chunk = await db.get(ProductionChunk, chunk_id)
            if not attempt or not chunk or chunk.attempt_id != attempt_id:
                raise ApplicationError("not_found", "Regeneration unavailable.")
            superseded = chunk.asset_id
            identifier = uuid4()
            db.add(ProductionAsset(
                id=identifier, attempt_id=attempt_id, chunk_id=chunk_id, kind="chunk",
                bucket=artifact.bucket, object_key=artifact.key,
                object_generation=artifact.generation, sha256=artifact.sha256,
                size_bytes=artifact.size_bytes, content_type=artifact.content_type,
                actual_duration_text=str(media.duration),
                frame_rate_numerator=media.frame_rate_numerator,
                frame_rate_denominator=media.frame_rate_denominator,
                stream_metadata={"duration": str(media.duration)}, verified_at=moment,
            ))
            await db.flush()
            chunk.asset_id = identifier
            chunk.actual_duration_text = str(media.duration)
            chunk.status = "ready"
            chunk.error = None
            if superseded:
                old = await db.get(ProductionAsset, superseded)
                if old:
                    await db.delete(old)
            movie = (await db.scalars(select(ProductionAsset).where(
                ProductionAsset.attempt_id == attempt_id, ProductionAsset.kind == "movie",
            ))).first()
            if movie:
                await db.delete(movie)
            attempt.version += 1
            attempt.updated_at = moment

    async def fail(self, attempt_id: UUID, chunk_id: UUID, message: str) -> None:
        """Return the clip to Ready with its original media and an explanation.

        Args:
            attempt_id: Attempt owning the clip.
            chunk_id: Clip whose regeneration failed.
            message: Owner-safe explanation.
        """
        async with transaction(self.engine) as db:
            attempt = await db.get(ProductionAttempt, attempt_id, with_for_update=True)
            chunk = await db.get(ProductionChunk, chunk_id)
            if not attempt or not chunk:
                return
            # The previous asset was never removed, so the clip stays playable.
            chunk.status = "ready"
            chunk.error = message[:500]
            attempt.version += 1
            attempt.updated_at = now_utc()
