"""Transactional project persistence and fenced upload/cleanup state transitions."""

import hashlib
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine as Engine
from sqlalchemy.ext.asyncio import AsyncSession as Session

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import (
    ImageDetails,
    ProjectInput,
    ProjectSnapshot,
)
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.accounts import SessionRecord
from omni_filmmaker.infrastructure.persistence.models.projects import (
    AttemptRecord,
    ProjectRecord,
    ReferenceRecord,
)


class ProjectRepository:
    """Open a short transaction per state transition, never hold locks during cloud I/O.

    Args:
        engine: Application-owned PostgreSQL engine.
    """

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    async def _snapshot(self, db: Session, attempt: AttemptRecord) -> ProjectSnapshot:
        """Return detached domain snapshot for attempt using db's current transaction."""
        project = await db.get(ProjectRecord, attempt.project_id)
        assert project is not None
        image = (
            await db.scalars(
                select(ReferenceRecord).where(ReferenceRecord.project_id == project.id)
            )
        ).one()
        return ProjectSnapshot(
            project.id,
            project.owner_id,
            project.title,
            project.description,
            str(project.duration_seconds),
            project.language,
            project.video_type,
            project.bucket_name,
            project.prefix,
            project.state,
            project.created_at,
            attempt.id,
            attempt.state,
            attempt.expires_at,
            image.sha256,
            image.original_filename,
            image.size_bytes,
            image.id,
            image.content_type,
            image.object_key,
            image.object_generation,
            attempt.lease_token,
            attempt.lease_until,
            project.updated_at,
        )

    async def _attempt(
        self, db: Session, owner: UUID, identifier: UUID
    ) -> AttemptRecord:
        """Lock identifier for owner in db, concealing absent and foreign IDs equally."""
        row = (
            await db.scalars(
                select(AttemptRecord)
                .where(AttemptRecord.id == identifier, AttemptRecord.owner_id == owner)
                .with_for_update()
            )
        ).first()
        if row is None:
            raise ApplicationError("not_found", "Project not found.")
        return row

    def _lease(
        self, row: AttemptRecord, lease: UUID, now: datetime, state: str
    ) -> None:
        """Require row's current unexpired lease and state at now."""
        if (
            row.state != state
            or row.lease_token != lease
            or row.lease_until is None
            or (row.lease_until <= now)
        ):
            raise ApplicationError(
                "conflict", "The operation lease has changed. Refresh its status."
            )

    async def reserve(
        self,
        owner: UUID,
        key: UUID,
        digest: str,
        value: ProjectInput,
        bucket: str,
        now: datetime,
    ) -> tuple[ProjectSnapshot, bool]:
        """Reserve value under owner/key in bucket at now; replay only matching digest."""
        lock = (
            int(hashlib.sha256(f"{owner}:{key}".encode()).hexdigest()[:16], 16) - 2**63
        )
        async with transaction(self.engine) as db:
            await db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": lock})
            attempt = (
                await db.scalars(
                    select(AttemptRecord).where(
                        AttemptRecord.owner_id == owner,
                        AttemptRecord.idempotency_key == key,
                    )
                )
            ).first()
            if attempt:
                if attempt.payload_digest != digest:
                    raise ApplicationError(
                        "conflict",
                        "This retry key belongs to different project settings.",
                    )
                if attempt.state in {"cleaning", "expired"} or (
                    attempt.state != "completed" and attempt.expires_at <= now
                ):
                    raise ApplicationError(
                        "expired", "This creation attempt expired. Start a new project."
                    )
                return (await self._snapshot(db, attempt), False)
            identifier = uuid4()
            project = ProjectRecord(
                id=identifier,
                owner_id=owner,
                title=value.title,
                description=value.description,
                duration_seconds=Decimal(value.duration_seconds),
                language=value.language,
                video_type=value.video_type,
                bucket_name=bucket,
                prefix=f"{identifier}/",
                created_at=now,
                updated_at=now,
            )
            db.add(project)
            await db.flush()
            attempt = AttemptRecord(
                project_id=identifier,
                owner_id=owner,
                idempotency_key=key,
                payload_digest=digest,
                expected_image_sha256=value.sha256,
                expires_at=now + timedelta(hours=1),
            )
            db.add(attempt)
            db.add(
                ReferenceRecord(
                    project_id=identifier,
                    original_filename=value.filename,
                    size_bytes=value.size_bytes,
                    sha256=value.sha256,
                    bucket_name=bucket,
                )
            )
            await db.flush()
            return (await self._snapshot(db, attempt), True)

    async def attempt(self, owner: UUID, identifier: UUID) -> ProjectSnapshot:
        """Read owner-only identifier state without exposing another owner's records."""
        async with transaction(self.engine) as db:
            return await self._snapshot(db, await self._attempt(db, owner, identifier))

    async def claim(
        self, owner: UUID, identifier: UUID, now: datetime
    ) -> ProjectSnapshot:
        """Claim a ten-minute upload lease for identifier; completed uploads replay and active ones return processing."""
        async with transaction(self.engine) as db:
            row = await self._attempt(db, owner, identifier)
            if row.state == "completed":
                return await self._snapshot(db, row)
            if row.expires_at <= now or row.state in {"cleaning", "expired"}:
                raise ApplicationError("expired", "This creation attempt expired.")
            if row.lease_until and row.lease_until > now:
                raise ApplicationError("processing", "An upload is already processing.")
            row.state = "uploading"
            row.lease_token = uuid4()
            row.lease_until = min(now + timedelta(minutes=10), row.expires_at)
            row.last_error_code = None
            db.add(row)
            await db.flush()
            return await self._snapshot(db, row)

    async def prepare(
        self,
        owner: UUID,
        identifier: UUID,
        lease: UUID,
        details: ImageDetails,
        now: datetime,
    ) -> ProjectSnapshot:
        """Persist validated details and deterministic object key under the active lease."""
        async with transaction(self.engine) as db:
            row = await self._attempt(db, owner, identifier)
            self._lease(row, lease, now, "uploading")
            image = (
                await db.scalars(
                    select(ReferenceRecord).where(
                        ReferenceRecord.project_id == row.project_id
                    )
                )
            ).one()
            image.content_type = details.content_type
            image.object_key = f"{row.project_id}/reference.{details.extension}"
            db.add(image)
            await db.flush()
            return await self._snapshot(db, row)

    async def finalize(
        self,
        owner: UUID,
        identifier: UUID,
        lease: UUID,
        generation: int,
        token_hash: str,
        now: datetime,
    ) -> ProjectSnapshot:
        """Revalidate session/owner and attach generation in the same transaction as draft completion."""
        async with transaction(self.engine) as db:
            session = (
                await db.scalars(
                    select(SessionRecord)
                    .where(SessionRecord.token_hash == token_hash)
                    .with_for_update()
                )
            ).first()
            if (
                session is None
                or session.user_id != owner
                or session.revoked_at is not None
                or (session.expires_at <= now)
            ):
                raise ApplicationError(
                    "unauthorized",
                    "Please sign in again to finish creating this project.",
                )
            row = await self._attempt(db, owner, identifier)
            self._lease(row, lease, now, "uploading")
            image = (
                await db.scalars(
                    select(ReferenceRecord).where(
                        ReferenceRecord.project_id == row.project_id
                    )
                )
            ).one()
            project = await db.get(ProjectRecord, row.project_id)
            assert project is not None
            image.object_generation = generation
            image.state = "attached"
            image.uploaded_at = now
            project.state = "draft"
            project.updated_at = now
            row.state = "completed"
            row.lease_token = None
            row.lease_until = None
            db.add_all([image, project, row])
            await db.flush()
            return await self._snapshot(db, row)

    async def fail(self, owner: UUID, identifier: UUID, lease: UUID, code: str) -> None:
        """Release only the matching upload lease; never change completed or cleaning states."""
        async with transaction(self.engine) as db:
            row = await self._attempt(db, owner, identifier)
            if row.state == "uploading" and row.lease_token == lease:
                row.state = "retryable_failure"
                row.last_error_code = code
                row.lease_token = None
                row.lease_until = None
                db.add(row)

    async def get(self, owner: UUID, identifier: UUID) -> ProjectSnapshot:
        """Return completed identifier for owner or the same not-found error for any inaccessible record."""
        async with transaction(self.engine) as db:
            project = (
                await db.scalars(
                    select(ProjectRecord).where(
                        ProjectRecord.id == identifier,
                        ProjectRecord.owner_id == owner,
                        ProjectRecord.state == "draft",
                    )
                )
            ).first()
            if project is None:
                raise ApplicationError("not_found", "Project not found.")
            attempt = (
                await db.scalars(
                    select(AttemptRecord).where(AttemptRecord.project_id == identifier)
                )
            ).one()
            return await self._snapshot(db, attempt)

    async def list(
        self, owner: UUID, limit: int, cursor: tuple[datetime, UUID] | None
    ) -> list[ProjectSnapshot]:
        """Return newest completed projects for owner with limit and optional stable cursor."""
        async with transaction(self.engine) as db:
            query = select(ProjectRecord).where(
                ProjectRecord.owner_id == owner, ProjectRecord.state == "draft"
            )
            if cursor:
                when, identifier = cursor
                query = query.where(
                    (ProjectRecord.created_at < when)
                    | (ProjectRecord.created_at == when)
                    & (ProjectRecord.id < identifier)
                )
            projects = (
                await db.scalars(
                    query.order_by(
                        ProjectRecord.created_at.desc(), ProjectRecord.id.desc()
                    ).limit(limit)
                )
            ).all()
            return [
                await self._snapshot(
                    db,
                    (
                        await db.scalars(
                            select(AttemptRecord).where(
                                AttemptRecord.project_id == project.id
                            )
                        )
                    ).one(),
                )
                for project in projects
            ]

    async def claim_cleanup(self, now: datetime) -> ProjectSnapshot | None:
        """Claim an expired inactive attempt or reclaim its expired five-minute cleanup lease."""
        async with transaction(self.engine) as db:
            row = (
                await db.scalars(
                    select(AttemptRecord)
                    .where(
                        AttemptRecord.state.notin_(["completed", "expired"]),
                        AttemptRecord.expires_at <= now,
                        AttemptRecord.lease_until.is_(None)
                        | (AttemptRecord.lease_until <= now),
                    )
                    .with_for_update(skip_locked=True)
                    .limit(1)
                )
            ).first()
            if row is None:
                return None
            row.state = "cleaning"
            row.lease_token = uuid4()
            row.lease_until = now + timedelta(minutes=5)
            db.add(row)
            await db.flush()
            return await self._snapshot(db, row)

    async def cleaning_generation(
        self, owner: UUID, identifier: UUID, lease: UUID, generation: int, now: datetime
    ) -> None:
        """Persist verified generation before deletion, fenced by lease and now."""
        async with transaction(self.engine) as db:
            row = await self._attempt(db, owner, identifier)
            self._lease(row, lease, now, "cleaning")
            image = (
                await db.scalars(
                    select(ReferenceRecord).where(
                        ReferenceRecord.project_id == row.project_id
                    )
                )
            ).one()
            image.object_generation = generation
            image.state = "deleting"
            db.add(image)

    async def finish_cleanup(
        self, owner: UUID, identifier: UUID, lease: UUID, now: datetime
    ) -> None:
        """Mark only the currently leased attempt expired after its known generation is gone."""
        async with transaction(self.engine) as db:
            row = await self._attempt(db, owner, identifier)
            self._lease(row, lease, now, "cleaning")
            project = await db.get(ProjectRecord, row.project_id)
            assert project is not None
            image = (
                await db.scalars(
                    select(ReferenceRecord).where(
                        ReferenceRecord.project_id == row.project_id
                    )
                )
            ).one()
            image.state = "deleted"
            project.state = "abandoned"
            row.state = "expired"
            row.lease_token = None
            row.lease_until = None
            db.add_all([image, project, row])
