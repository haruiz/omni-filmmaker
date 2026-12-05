"""Owner-bound movie reservation, upload, listing and private preview routes."""

import asyncio
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Header, Query, Response, UploadFile
from fastapi_utils.cbv import cbv

from omni_filmmaker.api.dependencies import (
    BearerDep,
    current_user,
    object_storage,
    project_repository,
    resources,
    service_auth,
)
from omni_filmmaker.api.schemas.production import NoProduction, ProductionView
from omni_filmmaker.api.schemas.projects import (
    AttemptView,
    DescriptionGenerationInput,
    GeneratedDescriptionView,
    GeneratedImageView,
    ImageGenerationInput,
    ProjectInputBody,
    ProjectPage,
    ProjectView,
    attempt_view,
    project_view,
)
from omni_filmmaker.application.ports.projects import ObjectStorage
from omni_filmmaker.application.use_cases.edit_project import edit_project
from omni_filmmaker.application.use_cases.read_projects import list_projects
from omni_filmmaker.application.use_cases.reserve_project import reserve_project
from omni_filmmaker.application.use_cases.upload_reference import upload_reference
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.accounts.entities import User
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ProjectInput
from omni_filmmaker.infrastructure.artifacts.image_validation import validate_image
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
)
from omni_filmmaker.infrastructure.persistence.repositories.project_edits import (
    ProjectEdits,
)
from omni_filmmaker.infrastructure.persistence.repositories.projects import (
    ProjectRepository,
)

router = APIRouter(
    prefix="/v1", tags=["projects"], dependencies=[Depends(service_auth)]
)


@cbv(router)
class ProjectsRouter:
    """Expose projects endpoints with request-scoped dependencies."""

    user: User = Depends(current_user)
    repo: ProjectRepository = Depends(project_repository)
    res: Resources = Depends(resources)
    store: ObjectStorage = Depends(object_storage)

    @router.post("/project-descriptions/generate")
    async def generate_description(
        self, body: DescriptionGenerationInput, response: Response
    ) -> GeneratedDescriptionView:
        """Return a private draft without mutating any project or production."""
        response.headers["Cache-Control"] = "private, no-store"
        return GeneratedDescriptionView(
            description=await self.res.description_generator.generate(body.prompt)
        )

    @router.post("/reference-images/generate")
    async def generate_image(
        self, body: ImageGenerationInput, response: Response
    ) -> GeneratedImageView:
        """Generate a private preview for the authenticated user without saving a project."""
        response.headers["Cache-Control"] = "private, no-store"
        return GeneratedImageView.model_validate(
            await self.res.image_generator.generate(body.prompt)
        )

    @router.patch("/projects/{identifier}")
    async def edit(
        self,
        identifier: UUID,
        revision: Annotated[str, Form(min_length=64, max_length=64)],
        description: Annotated[str, Form(min_length=1, max_length=2000)],
        duration_seconds: Annotated[str, Form(min_length=1, max_length=100)],
        language: Annotated[str, Form(min_length=1, max_length=100)],
        video_type: Annotated[str, Form(min_length=1, max_length=40)],
        file: Annotated[UploadFile | None, File()] = None,
    ) -> ProjectView:
        """Save the creative inputs and optional image under ownership and revision guards."""
        value = await edit_project(
            ProjectEdits(self.res.engine),
            self.store,
            validate_image,
            self.user.id,
            identifier,
            revision,
            description,
            duration_seconds,
            language,
            video_type,
            self.res.clock.now(),
            await file.read(20971521) if file else None,
            file.filename if file else None,
        )
        view = project_view(value)
        production = await ProductionLifecycle(self.res.engine).summaries(
            self.user.id, [identifier]
        )
        if identifier in production:
            view.production = ProductionView.model_validate(production[identifier])
        return view

    @router.post(
        "/project-attempts",
        status_code=201,
        name="reserve",
        operation_id="reserve_v1_project_attempts_post",
    )
    async def reserve(
        self,
        body: ProjectInputBody,
        key: Annotated[UUID, Header(alias="Idempotency-Key")],
        response: Response,
    ) -> AttemptView:
        """Reserve body for user/key via repo/res; response distinguishes new reservation from replay."""
        value = ProjectInput(
            body.title,
            body.description,
            body.duration_seconds,
            body.language,
            body.video_type,
            body.image.filename,
            body.image.size_bytes,
            body.image.sha256,
        )
        snapshot, created = await reserve_project(
            self.repo,
            self.user.id,
            key,
            value,
            self.res.settings.gcs_bucket_name,
            self.res.clock.now(),
        )
        response.status_code = 201 if created else 200
        return attempt_view(snapshot)

    @router.get(
        "/project-attempts/{identifier}",
        name="attempt",
        operation_id="attempt_v1_project_attempts__identifier__get",
    )
    async def attempt(self, identifier: UUID) -> AttemptView:
        """Return owner-only identifier progress through repo for user."""
        return attempt_view(await self.repo.attempt(self.user.id, identifier))

    @router.put(
        "/project-attempts/{identifier}/reference",
        status_code=201,
        name="upload",
        operation_id="upload_v1_project_attempts__identifier__reference_put",
    )
    async def upload(
        self,
        identifier: UUID,
        token: BearerDep,
        response: Response,
        file: Annotated[list[UploadFile], File(min_length=1, max_length=1)],
    ) -> AttemptView:
        """Validate file and finalize identifier for user through repo/store with authoritative token checks."""
        assert token is not None
        before = await self.repo.attempt(self.user.id, identifier)
        try:
            value = await upload_reference(
                self.repo,
                self.store,
                validate_image,
                self.res.clock,
                self.res.tokens,
                self.user.id,
                identifier,
                token,
                await file[0].read(20971521),
            )
        except ApplicationError as exc:
            if exc.code != "processing":
                raise
            response.status_code = 202
            response.headers["Retry-After"] = "2"
            return attempt_view(await self.repo.attempt(self.user.id, identifier))
        response.status_code = 200 if before.attempt_state == "completed" else 201
        return attempt_view(value)

    @router.get("/projects", name="projects", operation_id="projects_v1_projects_get")
    async def projects(
        self,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: Annotated[str | None, Query(max_length=1024)] = None,
    ) -> ProjectPage:
        """List user's completed movies from repo with bounded limit and opaque cursor."""
        items, next_cursor = await list_projects(self.repo, self.user.id, limit, cursor)
        production = await ProductionLifecycle(self.res.engine).summaries(
            self.user.id, [item.id for item in items]
        )
        views = [project_view(item) for item in items]
        for view in views:
            view.production = (
                ProductionView.model_validate(production[view.id])
                if view.id in production
                else NoProduction()
            )
        return ProjectPage(items=views, next_cursor=next_cursor)

    @router.get(
        "/projects/{identifier}",
        name="project",
        operation_id="project_v1_projects__identifier__get",
    )
    async def project(self, identifier: UUID) -> ProjectView:
        """Read completed identifier for user through repo, returning indistinguishable ownership failures."""
        view = project_view(await self.repo.get(self.user.id, identifier))
        summary = await ProductionLifecycle(self.res.engine).summaries(
            self.user.id, [identifier]
        )
        if identifier in summary:
            view.production = ProductionView.model_validate(summary[identifier])
        return view

    @router.get(
        "/projects/{identifier}/reference",
        name="preview",
        operation_id="preview_v1_projects__identifier__reference_get",
    )
    async def preview(self, identifier: UUID) -> Response:
        """Return original attached bytes for user's identifier with private/no-store headers."""
        value = await self.repo.get(self.user.id, identifier)
        if value.object_key is None or value.generation is None:
            raise ApplicationError(
                "image_unavailable", "Reference image is unavailable."
            )
        data = await asyncio.to_thread(
            self.store.read, value.bucket_name, value.object_key, value.generation
        )
        return Response(
            data,
            media_type=value.content_type,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
