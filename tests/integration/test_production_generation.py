"""Actual application orchestration and PostgreSQL journals under controlled provider failures."""

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.application.ports.production_artifacts import (
    ProductionArtifact,
    ProductionArtifacts,
)
from omni_filmmaker.application.ports.production_generation import GenerationProvider
from omni_filmmaker.application.ports.production_media import (
    ProbedMedia,
    ProductionMedia,
)
from omni_filmmaker.application.use_cases.assemble_production import (
    assemble_production,
)
from omni_filmmaker.application.use_cases.generate_production_chunk import (
    generate_production_chunk,
)
from omni_filmmaker.domain.production.failures import (
    FAILURE_MESSAGES,
    GenerationRejected,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_recovery import (
    ProductionRecovery,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from omni_filmmaker.infrastructure.providers.video_generation import (
    NotSubmitted,
    conclusively_rejected,
)
from tests.fixtures.production_attempt import approved_execution


@pytest.mark.anyio
@pytest.mark.parametrize(
    "failure", ["uncertain", "refused", "blocked", "duration", "upload", "none"]
)
async def test_generation_failure_never_resubmits_or_publishes_incomplete_outputs(
    initialized_database: AsyncEngine,
    tmp_path: Path,
    failure: str,
) -> None:
    """Every failure is journaled once; only conclusive evidence enables explicit retry."""
    owner, project, context = await approved_execution(initialized_database)
    repo = ProductionResults(initialized_database)
    chunk = (await repo.plan(context, [Decimal(9)]))[0]
    provider = AsyncMock(spec=GenerationProvider)
    provider.submit.return_value = SimpleNamespace(id="known-operation")
    if failure in {"uncertain", "refused"}:
        provider.submit.side_effect = (
            TimeoutError() if failure == "uncertain" else NotSubmitted("refused")
        )
    if failure == "blocked":
        provider.submit.side_effect = GenerationRejected("provider_children_blocked")
    media = AsyncMock(spec=ProductionMedia)
    media.probe.return_value = ProbedMedia(
        Decimal(8 if failure == "duration" else 9), 30, 1, True, True
    )
    media.assemble.return_value = ProbedMedia(Decimal(9), 30, 1, True, True)
    storage = AsyncMock(spec=ProductionArtifacts)

    async def upload(
        source: Path, bucket: str, key: str, mime: str
    ) -> ProductionArtifact:
        """Controlled immutable upload; fail before any database asset is committed."""
        if failure == "upload":
            raise OSError("Controlled upload failure")
        return ProductionArtifact(bucket, key, 1, "digest", 100, mime)

    storage.upload.side_effect = upload
    root = f"projects/{project}/productions/{context.attempt_id}/"
    call = generate_production_chunk(
        repo,
        provider,
        media,
        storage,
        context,
        chunk,
        1,
        "saved prompt",
        Decimal(9),
        "image_to_video",
        {"data": "original"},
        None,
        tmp_path / "original.png",
        tmp_path,
        "16:9",
        "fixture",
        root,
        conclusively_rejected,
    )
    if failure != "none":
        with pytest.raises((TimeoutError, NotSubmitted, ValueError, OSError)):
            await call
        assert provider.submit.await_count == 1
        await repo.fail(context, True, "Controlled failure")
        recovery = ProductionRecovery(initialized_database)
        assert await recovery.reconcile(context.attempt_id) is (failure != "uncertain")
        detail = await recovery.detail(owner, project, context.attempt_id)
        if failure == "blocked":
            assert detail["error"]["code"] == "provider_children_blocked"
            assert (
                detail["error"]["message"]
                == FAILURE_MESSAGES["provider_children_blocked"]
            )
        assert detail["status"] == "failed" and detail["completed_chunks"] == 0
        assert detail["retry_allowed"] is (failure != "uncertain")
        assert detail["fallbacks"] == []
        return
    target, _, _, _, _ = await call
    await assemble_production(
        repo,
        media,
        storage,
        context,
        (target,),
        tmp_path,
        Decimal(9),
        "fixture",
        root,
        [],
        [],
    )
    detail = await repo.detail(owner, project, context.attempt_id)
    assert detail["status"] == "ready" and detail["completed_chunks"] == 1
    assert provider.submit.await_count == 1 and storage.upload.await_count == 3


@pytest.mark.anyio
async def test_same_title_projects_remain_isolated_when_one_worker_is_interrupted(
    initialized_database: AsyncEngine,
    tmp_path: Path,
) -> None:
    """Cancellation after provider acceptance cannot corrupt another project's output or permit early retry."""
    import asyncio
    from datetime import timedelta
    from uuid import uuid4

    from omni_filmmaker.domain.production.results import ProviderObservation
    from omni_filmmaker.infrastructure.persistence.database import transaction
    from omni_filmmaker.infrastructure.persistence.models.production import (
        ProductionJob,
    )
    from omni_filmmaker.infrastructure.persistence.models.projects import (
        ProjectRecord,
    )
    from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
        now_utc,
    )
    from omni_filmmaker.workers.production import expire_leases

    first = await approved_execution(initialized_database)
    second = await approved_execution(initialized_database)
    repo = ProductionResults(initialized_database)
    stored: list[str] = []

    async def run(saved: tuple, interrupt: bool) -> None:
        """Use separate provider/workspace capabilities for the two concurrent projects."""
        _, project, context = saved
        workspace = tmp_path / str(context.attempt_id)
        workspace.mkdir()
        chunk = (await repo.plan(context, [Decimal(9)]))[0]
        provider = AsyncMock(spec=GenerationProvider)
        provider.submit.return_value = SimpleNamespace(id=str(context.attempt_id))

        async def write_output(
            interaction: object, destination: Path, sequence: int
        ) -> None:
            """Cancel after accepted identity has been persisted, otherwise emit isolated bytes."""
            if interrupt:
                raise asyncio.CancelledError
            destination.write_bytes(str(project).encode())

        provider.write_output.side_effect = write_output
        media = AsyncMock(spec=ProductionMedia)
        media.probe.return_value = media.assemble.return_value = ProbedMedia(
            Decimal(9), 30, 1, True, True
        )
        storage = AsyncMock(spec=ProductionArtifacts)

        async def upload(
            source: Path, bucket: str, key: str, mime: str
        ) -> ProductionArtifact:
            """Capture immutable destination ownership without a live cloud request."""
            stored.append(key)
            assert f"projects/{project}/productions/{context.attempt_id}/" in key
            return ProductionArtifact(bucket, key, 1, "digest", 100, mime)

        storage.upload.side_effect = upload
        root = f"projects/{project}/productions/{context.attempt_id}/"
        target, _, _, _, _ = await generate_production_chunk(
            repo,
            provider,
            media,
            storage,
            context,
            chunk,
            1,
            "prompt",
            Decimal(9),
            "image_to_video",
            {"data": "original"},
            None,
            workspace / "original.png",
            workspace,
            "16:9",
            "fixture",
            root,
            conclusively_rejected,
        )
        assert target.read_bytes() == str(project).encode()
        await assemble_production(
            repo,
            media,
            storage,
            context,
            (target,),
            workspace,
            Decimal(9),
            "fixture",
            root,
            [],
            [],
        )

    outcomes = await asyncio.gather(
        run(first, True), run(second, False), return_exceptions=True
    )
    assert isinstance(outcomes[0], asyncio.CancelledError) and outcomes[1] is None
    async with transaction(initialized_database) as db:
        job = await db.get(ProductionJob, first[2].job_id)
        assert job
        job.lease_expires_at = now_utc() - timedelta(seconds=1)
        for _, project_id, context in (first, second):
            project = await db.get(ProjectRecord, project_id)
            assert project and project.title == "Fixture"
            project.latest_production_attempt_id = context.attempt_id
    await expire_leases(SimpleNamespace(engine=initialized_database))
    recovery = ProductionRecovery(initialized_database)
    assert not await recovery.reconcile(first[2].attempt_id, interval=0)
    assert (await recovery.detail(first[0], first[1], first[2].attempt_id))[
        "outcome_unresolved"
    ]
    assert (await repo.detail(second[0], second[1], second[2].attempt_id))[
        "status"
    ] == "ready"
    assert len(stored) == 3 and all(str(first[1]) not in key for key in stored)
    assert await recovery.reconcile(
        first[2].attempt_id,
        observations=(
            ProviderObservation(str(first[2].attempt_id), "completed", now_utc()),
        ),
    )
    successor, created = await recovery.retry(
        first[0], first[1], first[2].attempt_id, uuid4()
    )
    assert created and successor.predecessor_id == first[2].attempt_id
