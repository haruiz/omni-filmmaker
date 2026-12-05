"""Persist ordered media manifests with current execution fencing."""

from dataclasses import asdict
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.domain.production.planning import chunk_script
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAsset,
    ProductionCheckpoint,
    ProductionChunk,
    ProductionFallback,
)
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    locked_execution,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
    now_utc,
)


class ProductionResults(ProductionLifecycle):
    """Write verified chunk inventory and finalize Ready only from complete manifests."""

    async def progress(
        self, context: ExecutionContext, stage: str, chunk_id: UUID | None = None
    ) -> None:
        """Persist truthful stage and affected chunk under the current execution fence."""
        if stage not in {"generating", "saving", "assembling", "validating"}:
            raise ValueError("Invalid media stage")
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            if chunk_id:
                chunk = await db.get(ProductionChunk, chunk_id, with_for_update=True)
                if not chunk or chunk.attempt_id != attempt.id:
                    raise ValueError("Chunk does not belong to this attempt")
                if stage in {"generating", "saving"}:
                    chunk.status = stage
            attempt.stage = stage
            attempt.failure_chunk_id = chunk_id
            attempt.updated_at = now_utc()
            attempt.version += 1

    async def plan(
        self,
        context: ExecutionContext,
        durations: list[Decimal],
        storyboard: list[dict] | None = None,
    ) -> list[UUID]:
        """Persist deterministic ordered chunks once, matching the exact saved total.

        The optional storyboard supplies each chunk's authored script fields, so
        the finished timeline can show how every segment was generated.
        """
        await self.require_approval(context)
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            if sum(durations) != Decimal(attempt.snapshot["duration_text"]) or any(
                d <= 0 or d > 9 for d in durations
            ):
                raise ValueError("Storyboard timing does not match the saved duration")
            if (
                await db.scalars(
                    select(ProductionChunk).where(
                        ProductionChunk.attempt_id == attempt.id
                    )
                )
            ).first():
                raise ValueError("This attempt already has a production plan")
            if storyboard is not None and len(storyboard) != len(durations):
                raise ValueError("Storyboard does not cover every planned chunk")
            ids = [uuid4() for _ in durations]
            for sequence, (identifier, duration) in enumerate(
                zip(ids, durations, strict=True), 1
            ):
                script = chunk_script(storyboard[sequence - 1]) if storyboard else {}
                db.add(
                    ProductionChunk(
                        id=identifier,
                        attempt_id=attempt.id,
                        sequence=sequence,
                        planned_duration_text=str(duration),
                        storyboard=script or None,
                    )
                )
            attempt.total_chunks = len(ids)
            attempt.stage = "generating"
            attempt.version += 1
            attempt.updated_at = now_utc()
            return ids

    async def fallback(
        self,
        context: ExecutionContext,
        chunk: UUID,
        checkpoint: UUID,
        original: str,
        actual: str,
        reason: str,
        ordinal: int = 1,
    ) -> dict:
        """Persist a strategy notice before the associated fallback submits work."""
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            point = await db.get(ProductionCheckpoint, checkpoint)
            item = await db.get(ProductionChunk, chunk)
            if (
                not point
                or point.attempt_id != attempt.id
                or not item
                or item.attempt_id != attempt.id
            ):
                raise ValueError("Fallback context mismatch")
            existing = (
                await db.scalars(
                    select(ProductionFallback).where(
                        ProductionFallback.checkpoint_id == checkpoint,
                        ProductionFallback.ordinal == ordinal,
                    )
                )
            ).first()
            if existing:
                if (
                    existing.chunk_id != chunk
                    or existing.original_generation_path != original
                    or existing.fallback_generation_path != actual
                    or existing.reason != reason
                ):
                    raise ValueError(
                        "Fallback replay differs from persisted provenance"
                    )
                return {
                    "id": str(existing.id),
                    "chunk_id": str(chunk),
                    "original_generation_path": original,
                    "fallback_generation_path": actual,
                    "reason": reason,
                }
            if (
                point.state != "prepared"
                or ordinal <= 0
                or not all((original.strip(), actual.strip(), reason.strip()))
            ):
                raise ValueError("Fallback must be recorded before submission")
            row = ProductionFallback(
                id=uuid4(),
                attempt_id=attempt.id,
                chunk_id=chunk,
                checkpoint_id=checkpoint,
                ordinal=ordinal,
                original_generation_path=original,
                fallback_generation_path=actual,
                reason_code="extension_limit",
                reason=reason,
                created_at=now_utc(),
            )
            db.add(row)
            attempt.version += 1
            attempt.updated_at = now_utc()
            return {
                "id": str(row.id),
                "chunk_id": str(chunk),
                "original_generation_path": original,
                "fallback_generation_path": actual,
                "reason": reason,
            }

    async def asset(
        self,
        context: ExecutionContext,
        artifact: ProductionArtifact,
        media: ProbedMedia | None,
        kind: str,
        chunk_id: UUID | None = None,
    ) -> UUID:
        """Record a verified immutable asset, and count only completed uploaded chunks."""
        if artifact.generation <= 0 or artifact.size_bytes <= 0:
            raise ValueError("Verified artifact identity required")
        if kind in {"chunk", "movie"} and (media is None or not media.has_audio or not media.has_video
            or media.duration <= 0 or not media.duration.is_finite()
            or media.frame_rate_numerator <= 0 or media.frame_rate_denominator <= 0
            or artifact.content_type != "video/mp4"):
            raise ValueError("Readable verified audio/video is required")
        if kind == "manifest" and artifact.content_type != "application/json":
            raise ValueError("Manifest must be JSON")
        async with transaction(self.engine) as db:
            attempt, _ = await locked_execution(db, context, now_utc())
            from omni_filmmaker.infrastructure.persistence.models.projects import (
                ProjectRecord,
            )

            project = await db.get(ProjectRecord, attempt.project_id)
            if (
                not project
                or artifact.bucket != project.bucket_name
                or not artifact.key.startswith(
                    f"{project.prefix}productions/{attempt.id}/"
                )
            ):
                raise ValueError("Output is outside the project attempt")
            identifier = uuid4()
            db.add(
                ProductionAsset(
                    id=identifier,
                    attempt_id=attempt.id,
                    chunk_id=chunk_id,
                    kind=kind,
                    bucket=artifact.bucket,
                    object_key=artifact.key,
                    object_generation=artifact.generation,
                    sha256=artifact.sha256,
                    size_bytes=artifact.size_bytes,
                    content_type=artifact.content_type,
                    actual_duration_text=str(media.duration) if media else None,
                    frame_rate_numerator=media.frame_rate_numerator if media else None,
                    frame_rate_denominator=media.frame_rate_denominator
                    if media
                    else None,
                    verified_at=now_utc(),
                    stream_metadata=asdict(media) | {"duration": str(media.duration)}
                    if media
                    else {},
                )
            )
            if chunk_id:
                chunk = await db.get(ProductionChunk, chunk_id, with_for_update=True)
                if (
                    not chunk
                    or chunk.attempt_id != attempt.id
                    or chunk.asset_id is not None
                ):
                    raise ValueError("Chunk already saved or foreign")
                chunk.asset_id = identifier
                chunk.actual_duration_text = str(media.duration) if media else None
                chunk.status = "ready"
                attempt.completed_chunks += 1
            attempt.version += 1
            attempt.updated_at = now_utc()
            return identifier

    async def finalize(self, context: ExecutionContext) -> None:
        """Commit Ready from verified ordered clips and manifest, with an optional movie."""
        async with transaction(self.engine) as db:
            attempt, dispatch = await locked_execution(db, context, now_utc())
            chunks = (
                await db.scalars(
                    select(ProductionChunk)
                    .where(ProductionChunk.attempt_id == attempt.id)
                    .order_by(ProductionChunk.sequence)
                )
            ).all()
            assets = (
                await db.scalars(
                    select(ProductionAsset).where(
                        ProductionAsset.attempt_id == attempt.id
                    )
                )
            ).all()
            if (
                not chunks
                or len(chunks) != attempt.total_chunks
                or any(c.status != "ready" for c in chunks)
                or {a.kind for a in assets} not in ({"chunk", "manifest"}, {"chunk", "movie", "manifest"})
            ):
                raise ValueError("Production inventory is incomplete")
            if [c.sequence for c in chunks] != list(range(1, len(chunks) + 1)):
                raise ValueError("Production order is incomplete")
            chunk_assets = {a.id: a for a in assets if a.kind == "chunk"}
            if len(chunk_assets) != len(chunks) or any(
                c.asset_id is None
                or c.asset_id not in chunk_assets
                or chunk_assets[c.asset_id].chunk_id != c.id
                or chunk_assets[c.asset_id].actual_duration_text
                != c.actual_duration_text
                for c in chunks
            ):
                raise ValueError("Chunk asset inventory is mismatched")
            movie = next((a for a in assets if a.kind == "movie"), None)
            actual_total = sum(Decimal(c.actual_duration_text or "0") for c in chunks)
            tolerance = sum((Decimal(a.frame_rate_denominator or 1) / Decimal(
                a.frame_rate_numerator or 30
            ) for a in chunk_assets.values()), Decimal(0))
            if movie is not None:
                tolerance = Decimal(movie.frame_rate_denominator or 1) / Decimal(movie.frame_rate_numerator or 30)
                if abs(Decimal(movie.actual_duration_text or "0") - Decimal(attempt.snapshot["duration_text"])) > tolerance:
                    raise ValueError("Movie duration does not match saved target")
            if (
                abs(
                    actual_total
                    - Decimal(attempt.snapshot["duration_text"])
                )
                > tolerance
            ):
                raise ValueError("Video duration does not match saved target")
            if (
                movie is not None and abs(actual_total - Decimal(movie.actual_duration_text or "0"))
                > tolerance
            ):
                raise ValueError("Chunk and movie timing differ")
            attempt.status = "ready"
            attempt.stage = None
            attempt.finished_at = now_utc()
            attempt.updated_at = now_utc()
            attempt.version += 1
            dispatch.state = "closed"
