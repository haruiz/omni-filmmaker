"""Atomic project input replacement without modifying production history."""

from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ImageDetails, ProjectSnapshot
from omni_filmmaker.domain.projects.revision import project_revision
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
)
from omni_filmmaker.infrastructure.persistence.models.projects import (
    AttemptRecord,
    ProjectRecord,
    ReferenceRecord,
)
from omni_filmmaker.infrastructure.persistence.repositories.projects import (
    ProjectRepository,
)


class ProjectEdits(ProjectRepository):
    """Check ownership, optimistic revision, and production exclusion under the project lock."""

    async def save(
        self,
        owner: UUID,
        identifier: UUID,
        revision: str,
        description: str,
        duration: str,
        language: str,
        video_type: str,
        now: datetime,
        image: ImageDetails | None = None,
        filename: str | None = None,
        key: str | None = None,
        generation: int | None = None,
        check_only: bool = False,
    ) -> ProjectSnapshot:
        """Validate revision and save inputs atomically; check_only performs preflight without mutation."""
        async with transaction(self.engine) as db:
            project = await db.get(ProjectRecord, identifier, with_for_update=True)
            if not project or project.owner_id != owner or project.state != "draft":
                raise ApplicationError("not_found", "Project not found.")
            creation = (
                await db.scalars(
                    select(AttemptRecord).where(AttemptRecord.project_id == identifier)
                )
            ).one()
            snapshot = await self._snapshot(db, creation)
            if project_revision(snapshot) != revision:
                raise ApplicationError(
                    "conflict",
                    "This project changed in another window. Refresh before saving your edits.",
                )
            blocked = await db.scalar(
                select(ProductionAttempt.id).where(
                    ProductionAttempt.project_id == identifier,
                    (
                        ProductionAttempt.status.in_(
                            ["queued", "processing", "needs_approval"]
                        )
                    )
                    | ProductionAttempt.outcome_unresolved.is_(True),
                )
            )
            if blocked:
                raise ApplicationError(
                    "conflict",
                    "Wait until video creation and recovery checks finish before editing the project.",
                )
            if check_only:
                return snapshot
            reference = (
                await db.scalars(
                    select(ReferenceRecord).where(
                        ReferenceRecord.project_id == identifier
                    )
                )
            ).one()
            changed = (
                project.description != description
                or project.duration_seconds != Decimal(duration)
                or project.language != language
                or project.video_type != video_type
            )
            if image and image.sha256 != reference.sha256:
                assert key and generation is not None and filename
                reference.original_filename = filename
                reference.content_type = image.content_type
                reference.size_bytes = image.size_bytes
                reference.sha256 = image.sha256
                reference.object_key = key
                reference.object_generation = generation
                reference.uploaded_at = now
                changed = True
            if changed:
                project.description = description
                project.duration_seconds = Decimal(duration)
                project.language = language
                project.video_type = video_type
                project.updated_at = max(
                    now, project.updated_at + timedelta(microseconds=1)
                )
                project.latest_production_attempt_id = None
            await db.flush()
            return await self._snapshot(db, creation)
