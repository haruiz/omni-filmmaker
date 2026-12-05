"""Owner-authorized async production commands and status reads."""

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi_utils.cbv import cbv
from pydantic import ValidationError
from starlette.responses import StreamingResponse

from omni_filmmaker.api.dependencies import current_user, resources, service_auth
from omni_filmmaker.api.schemas.production import (
    AcceptedCommand,
    ChunkScriptEdit,
    EmptyCommand,
    NoProduction,
    ProductionView,
    RegenerateCommand,
    RetryCommand,
    ReviewCommand,
    ReviewView,
    TimelineView,
)
from omni_filmmaker.application.use_cases.start_production import start_production
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.accounts.entities import User
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.persistence.repositories.production_playback import (
    ProductionPlayback,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_recovery import (
    ProductionRecovery as ProductionLifecycle,
)
from omni_filmmaker.infrastructure.persistence.repositories.projects import (
    ProjectRepository,
)
from omni_filmmaker.infrastructure.providers.adk_runtime import ADKRuntime
from omni_filmmaker.infrastructure.settings import ProductionSettings

router = APIRouter(
    prefix="/v1/projects", tags=["production"], dependencies=[Depends(service_auth)]
)


def production_repository(
    res: Annotated[Resources, Depends(resources)],
) -> ProductionLifecycle:
    """Construct an operation-scoped facade over short owned transactions."""
    return ProductionLifecycle(res.engine)


async def production_runtime_ready() -> None:
    """Compose a bounded runtime health check with sanitized configuration failures."""
    try:
        settings = ProductionSettings()
        await ADKRuntime(settings.production_runtime_url,
            settings.production_runtime_service_token.get_secret_value()).ready()
    except (ValidationError, httpx.HTTPError):
        raise ApplicationError("production_unavailable", "Video production is currently unavailable. Please try again later.") from None


@cbv(router)
class ProductionRouter:
    """Expose owner-only start, persisted review and current production state."""

    user: User = Depends(current_user)
    res: Resources = Depends(resources)
    repo: ProductionLifecycle = Depends(production_repository)

    @router.post("/{project_id}/productions")
    async def start(
        self,
        project_id: UUID,
        body: EmptyCommand,
        key: Annotated[UUID, Header(alias="Idempotency-Key")],
        response: Response,
    ) -> ProductionView:
        """Verify the original reference and durably enqueue one saved project attempt."""
        value, created = await start_production(
            self.repo, self.user.id, project_id, key, self.res.clock.now(),
            projects=ProjectRepository(self.res.engine), storage=self.res.storage,
            ready=production_runtime_ready,
        )
        response.status_code = 202 if created else 200
        data = asdict(value)
        data["attempt_id"] = data.pop("id")
        return ProductionView.model_validate(data)

    @router.get("/{project_id}/production")
    async def current(self, project_id: UUID) -> ProductionView | NoProduction:
        """Read persisted current status without causing generation or reconciliation."""
        value = await self.repo.read(self.user.id, project_id)
        if value is None:
            return NoProduction()
        return ProductionView.model_validate(
            await self.repo.detail(self.user.id, project_id, value.id)
        )

    @router.get("/{project_id}/productions/{attempt_id}")
    async def detail(self, project_id: UUID, attempt_id: UUID) -> ProductionView:
        """Read a specific owned attempt, including durable fallback provenance."""
        return ProductionView.model_validate(
            await self.repo.detail(self.user.id, project_id, attempt_id)
        )

    @router.get("/{project_id}/productions/{attempt_id}/review")
    async def review(self, project_id: UUID, attempt_id: UUID) -> ReviewView:
        """Return the current immutable screenplay revision for this owner."""
        return ReviewView.model_validate(
            await self.repo.review(self.user.id, project_id, attempt_id)
        )

    @router.post("/{project_id}/productions/{attempt_id}/review", status_code=202)
    async def decide(
        self,
        project_id: UUID,
        attempt_id: UUID,
        body: ReviewCommand,
        response: Response,
        key: Annotated[UUID, Header(alias="Idempotency-Key")],
    ) -> AcceptedCommand:
        """Accept approval/revision against the displayed version and enqueue its turn."""
        created = await self.repo.decide(
            self.user.id,
            project_id,
            attempt_id,
            key,
            body.review_id,
            body.version,
            "approved" if body.decision == "approve" else "revise",
            body.feedback,
        )
        response.status_code = 202 if created else 200
        return AcceptedCommand()

    @router.post("/{project_id}/productions/{attempt_id}/clear")
    async def clear_retry(
        self, project_id: UUID, attempt_id: UUID, body: EmptyCommand
    ) -> NoProduction:
        """Delete saved generated outputs and clear a resolved failed selection."""
        await self.repo.clear_retry(self.user.id, project_id, attempt_id, self.res.storage)
        return NoProduction()

    @router.post("/{project_id}/productions/{attempt_id}/retry")
    async def retry(
        self,
        project_id: UUID,
        attempt_id: UUID,
        body: RetryCommand,
        key: Annotated[UUID, Header(alias="Idempotency-Key")],
        response: Response,
    ) -> ProductionView:
        """Enqueue one successor only when the predecessor is safe to retry."""
        value, created = await self.repo.retry(
            self.user.id, project_id, attempt_id, key, body.acknowledge_duplicate_risk
        )
        response.status_code = 202 if created else 200
        data = asdict(value)
        data["attempt_id"] = data.pop("id")
        return ProductionView.model_validate(data)

    @router.get("/{project_id}/productions/{attempt_id}/timeline")
    async def timeline(self, project_id: UUID, attempt_id: UUID) -> TimelineView:
        """Read a Ready manifest with exact offsets and owner-scoped URLs."""
        return TimelineView.model_validate(
            await ProductionPlayback(self.res.engine).timeline(
                self.user.id, project_id, attempt_id
            )
        )

    @router.put("/{project_id}/productions/{attempt_id}/chunks/{chunk_id}/script")
    async def edit_chunk_script(
        self, project_id: UUID, attempt_id: UUID, chunk_id: UUID, body: ChunkScriptEdit
    ) -> TimelineView:
        """Save an owner's edited clip script without generating anything."""
        from omni_filmmaker.infrastructure.persistence.repositories.production_regeneration import (
            ProductionRegeneration,
        )

        repo = ProductionRegeneration(self.res.engine)
        await repo.edit_script(
            self.user.id, project_id, attempt_id, chunk_id, body.model_dump()
        )
        return TimelineView.model_validate(
            await ProductionPlayback(self.res.engine).timeline(
                self.user.id, project_id, attempt_id
            )
        )

    @router.post("/{project_id}/productions/{attempt_id}/chunks/{chunk_id}/regenerate")
    async def regenerate_chunk(
        self,
        project_id: UUID,
        attempt_id: UUID,
        chunk_id: UUID,
        body: RegenerateCommand,
        key: Annotated[UUID, Header(alias="Idempotency-Key")],
        response: Response,
    ) -> TimelineView:
        """Queue one paid replacement generation for a single published clip."""
        from omni_filmmaker.infrastructure.persistence.repositories.production_regeneration import (
            ProductionRegeneration,
        )

        repo = ProductionRegeneration(self.res.engine)
        created = await repo.request(
            self.user.id, project_id, attempt_id, chunk_id, key,
            body.aspect_ratio, body.instruction.strip(),
        )
        response.status_code = 202 if created else 200
        return TimelineView.model_validate(
            await ProductionPlayback(self.res.engine).timeline(
                self.user.id, project_id, attempt_id
            )
        )

    @router.post("/{project_id}/productions/{attempt_id}/combine")
    async def combine(self, project_id: UUID, attempt_id: UUID) -> TimelineView:
        """Combine owned saved clips on demand without generating new videos."""
        from omni_filmmaker.infrastructure.media.production_combination import combine_saved_videos
        from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia

        return TimelineView.model_validate(await combine_saved_videos(
            self.res.engine, self.res.storage,
            FFmpegMedia(ProductionSettings().production_media_deadline_seconds),
            self.user.id, project_id, attempt_id,
        ))

    @router.get("/{project_id}/productions/{attempt_id}/assets/{asset_id}")
    async def asset(
        self, project_id: UUID, attempt_id: UUID, asset_id: UUID, request: Request
    ) -> Response:
        """Stream owned immutable media with private caching and byte-range support."""
        from omni_filmmaker.infrastructure.artifacts.production_streams import (
            InvalidRange,
            UnsatisfiableRange,
            byte_range,
            stream_bytes,
        )

        data = await ProductionPlayback(self.res.engine).asset(
            self.user.id, project_id, attempt_id, asset_id
        )
        etag = f'"{data["sha256"]}-{data["generation"]}"'
        headers = {
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Accept-Ranges": "bytes",
            "ETag": etag,
            "Content-Type": data["content_type"],
        }
        requested = request.headers.get("range")
        if request.headers.get("if-range") not in {None, etag}:
            requested = None
        try:
            start, end, partial = byte_range(requested, data["size"])
        except InvalidRange:
            return Response(status_code=400, headers=headers)
        except UnsatisfiableRange:
            headers["Content-Range"] = f"bytes */{data['size']}"
            return Response(status_code=416, headers=headers)
        headers["Content-Length"] = str(end - start + 1)
        if partial:
            headers["Content-Range"] = f"bytes {start}-{end}/{data['size']}"
        status = 206 if partial else 200
        if request.method == "HEAD":
            return Response(status_code=status, headers=headers)
        return StreamingResponse(
            stream_bytes(
                self.res.storage,
                data["bucket"],
                data["key"],
                data["generation"],
                start,
                end,
            ),
            status_code=status,
            headers=headers,
        )

    @router.head("/{project_id}/productions/{attempt_id}/assets/{asset_id}")
    async def asset_head(
        self, project_id: UUID, attempt_id: UUID, asset_id: UUID, request: Request
    ) -> Response:
        """Return the same authorized media headers without reading object bytes."""
        return await self.asset(project_id, attempt_id, asset_id, request)
