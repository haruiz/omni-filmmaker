"""Owned Ready manifests and detached generation-pinned playback descriptors."""

from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import select

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAsset,
    ProductionChunk,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
)


class ProductionPlayback(ProductionLifecycle):
    """Authorize before opening storage; no database session survives a read operation."""

    async def timeline(
        self, owner: UUID, project: UUID, attempt: UUID
    ) -> dict[str, Any]:
        """Build ordered decimal offsets from immutable verified asset durations."""
        state = await self.read(owner, project, attempt)
        if not state or state.status != "ready":
            raise ApplicationError(
                "conflict", "The timeline is available when creation is ready."
            )
        async with transaction(self.engine) as db:
            chunks = (
                await db.scalars(
                    select(ProductionChunk)
                    .where(ProductionChunk.attempt_id == attempt)
                    .order_by(ProductionChunk.sequence)
                )
            ).all()
            movie = (
                await db.scalars(
                    select(ProductionAsset).where(
                        ProductionAsset.attempt_id == attempt,
                        ProductionAsset.kind == "movie",
                    )
                )
            ).one_or_none()
            offset = Decimal(0)
            items = []
            base = f"/api/projects/{project}/productions/{attempt}/assets/"
            for chunk in chunks:
                duration = Decimal(chunk.actual_duration_text or "0")
                if not chunk.asset_id or duration <= 0:
                    raise ApplicationError(
                        "conflict", "The media inventory is incomplete."
                    )
                items.append(
                    {
                        "id": chunk.id,
                        "sequence": chunk.sequence,
                        "duration_text": str(duration),
                        "start_text": str(offset),
                        "end_text": str(offset + duration),
                        "url": base + str(chunk.asset_id),
                        "script": chunk.storyboard or None,
                        "status": chunk.status,
                        "error": chunk.error,
                    }
                )
                offset += duration
            return {
                "attempt_id": attempt,
                "project_id": project,
                "chunks": items,
                "duration_text": str(offset),
                "movie_url": base + str(movie.id) if movie else None,
            }

    async def asset(
        self, owner: UUID, project: UUID, attempt: UUID, asset: UUID
    ) -> dict[str, Any]:
        """Return an owned Ready chunk/movie descriptor, never a client-selected key."""
        state = await self.read(owner, project, attempt)
        if not state or state.status != "ready":
            raise ApplicationError("not_found", "Media unavailable.")
        async with transaction(self.engine) as db:
            row = await db.get(ProductionAsset, asset)
            if (
                not row
                or row.attempt_id != attempt
                or row.kind not in {"chunk", "movie"}
            ):
                raise ApplicationError("not_found", "Media unavailable.")
            return {
                "bucket": row.bucket,
                "key": row.object_key,
                "generation": row.object_generation,
                "size": row.size_bytes,
                "sha256": row.sha256,
                "content_type": row.content_type,
            }
