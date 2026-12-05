"""Original image validation and resource rejection contracts."""

import hashlib
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4

import pytest
from httpx import Response
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from omni_filmmaker.application.ports.projects import ObjectMetadata
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ProjectSnapshot
from omni_filmmaker.infrastructure.artifacts.image_validation import validate_image
from tests.fixtures.adapters import FakeClock, FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.mark.parametrize("format", ["PNG", "JPEG", "WEBP"])
def test_original_formats_are_accepted_without_reencoding(format: str) -> None:
    """Validation of a format preserves source bytes and detects real decoded content."""
    stream = BytesIO()
    Image.new("RGB", (16, 16), "blue").save(stream, format=format)
    original = stream.getvalue()
    result = validate_image(original)
    assert (
        result.content_type
        == {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}[format]
    )
    assert stream.getvalue() == original


@pytest.mark.parametrize("payload", [b"", b"corrupt", b"x" * (20971520 + 1)])
def test_invalid_input_is_rejected(payload: bytes) -> None:
    """Empty, undecodable and oversized files fail before any storage write."""
    with pytest.raises(ApplicationError):
        validate_image(payload)


@pytest.mark.anyio
async def test_upload_replay_preview_and_cleanup_recovery(
    account_client: AsyncTestClient,
    initialized_database: Engine,
    clock: FakeClock,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One original object survives retries; abandoned cleanup recovers after delete-before-commit crash."""
    from omni_filmmaker.application.use_cases.cleanup_uploads import cleanup_one
    from omni_filmmaker.infrastructure.persistence.repositories.projects import (
        ProjectRepository,
    )
    from tests.contract.test_projects import owner_token

    token = await owner_token(account_client, initialized_database)
    account_client.app.state.resources.storage = storage
    original = Path("tests/fixtures/reference.png").read_bytes()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    body = {
        "title": "A movie",
        "description": "A setting",
        "duration_seconds": "12.34567890123456789",
        "language": "Spanish",
        "video_type": "mixed",
        "image": {
            "filename": "original.png",
            "size_bytes": len(original),
            "sha256": hashlib.sha256(original).hexdigest(),
        },
    }
    attempt = (
        await account_client.post("/v1/project-attempts", headers=headers, json=body)
    ).json()
    path = "/v1/project-attempts/" + attempt["attempt_id"] + "/reference"
    uploaded = await account_client.put(
        path, headers=headers, files={"file": ("original.png", original, "image/png")}
    )
    assert uploaded.status_code == 201, uploaded.text
    assert (
        await account_client.put(
            path,
            headers=headers,
            files={"file": ("original.png", original, "image/png")},
        )
    ).status_code == 200
    assert len(storage.objects) == 1
    project = uploaded.json()["project"]
    assert project["duration_seconds"] == body["duration_seconds"]
    assert project["output_uri"].endswith(project["id"] + "/")
    assert (
        await account_client.get(
            "/v1/projects/" + project["id"] + "/reference", headers=headers
        )
    ).content == original
    abandoned = (
        await account_client.post(
            "/v1/project-attempts",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json=body,
        )
    ).json()
    repo = ProjectRepository(initialized_database)
    snapshot = await repo.claim(
        UUID((await account_client.get("/v1/me", headers=headers)).json()["id"]),
        UUID(abandoned["attempt_id"]),
        clock.now(),
    )
    details = validate_image(original)
    assert snapshot.lease_token is not None
    snapshot = await repo.prepare(
        snapshot.owner_id,
        snapshot.attempt_id,
        snapshot.lease_token,
        details,
        clock.now(),
    )
    assert snapshot.object_key is not None
    storage.upload(
        snapshot.bucket_name,
        snapshot.object_key,
        BytesIO(original),
        details.content_type,
        {
            "project_id": str(snapshot.id),
            "attempt_id": str(snapshot.attempt_id),
            "sha256": details.sha256,
        },
    )
    clock.advance(3601)
    finish = repo.finish_cleanup

    def crash(*args: object) -> None:
        """Simulate process loss after GCS deletion but before terminal DB update."""
        raise RuntimeError("simulated crash")

    monkeypatch.setattr(repo, "finish_cleanup", crash)
    with pytest.raises(RuntimeError):
        await cleanup_one(repo, storage, clock)
    assert len(storage.objects) == 1
    clock.advance(301)
    monkeypatch.setattr(repo, "finish_cleanup", finish)
    assert await cleanup_one(repo, storage, clock)
    assert (
        await repo.attempt(snapshot.owner_id, snapshot.attempt_id)
    ).attempt_state == "expired"
    assert len(storage.objects) == 1


def test_image_boundaries_and_animation() -> None:
    """Include exact byte/pixel boundaries and reject animated content by decoded structure."""
    original = Path("tests/fixtures/reference.png").read_bytes()
    assert (
        validate_image(original + b"\x00" * (20971520 - len(original))).size_bytes
        == 20971520
    )
    stream = BytesIO()
    Image.new("L", (8000, 5000)).save(stream, format="PNG")
    assert validate_image(stream.getvalue()).content_type == "image/png"
    stream = BytesIO()
    Image.new("L", (8001, 5000)).save(stream, format="PNG")
    with pytest.raises(ApplicationError) as error:
        validate_image(stream.getvalue())
    assert error.value.code == "image_dimensions_exceeded"
    stream = BytesIO()
    Image.new("RGB", (16, 16), "red").save(
        stream,
        format="WEBP",
        save_all=True,
        append_images=[Image.new("RGB", (16, 16), "blue")],
        duration=100,
    )
    with pytest.raises(ApplicationError):
        validate_image(stream.getvalue())


@pytest.mark.anyio
async def test_revocation_after_cloud_write_can_resume_without_duplicate(
    account_client: AsyncTestClient,
    initialized_database: Engine,
    clock: FakeClock,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Revocation between write and commit denies finalization; reauthentication reuses the original."""
    from sqlalchemy import text

    from tests.contract.test_credentials import PASSWORD
    from tests.contract.test_projects import owner_token

    token = await owner_token(account_client, initialized_database)
    account_client.app.state.resources.storage = storage
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    user = (await account_client.get("/v1/me", headers=headers)).json()
    original = Path("tests/fixtures/reference.png").read_bytes()
    body = {
        "title": "Revocation test",
        "description": "A scene",
        "duration_seconds": "12",
        "language": "English",
        "video_type": "narrative",
        "image": {
            "filename": "reference.png",
            "size_bytes": len(original),
            "sha256": hashlib.sha256(original).hexdigest(),
        },
    }
    attempt = (
        await account_client.post("/v1/project-attempts", headers=headers, json=body)
    ).json()
    from omni_filmmaker.infrastructure.persistence.repositories.projects import (
        ProjectRepository,
    )

    finalize = ProjectRepository.finalize

    async def revoke_after_write(
        self: ProjectRepository,
        owner: UUID,
        identifier: UUID,
        lease: UUID,
        generation: int,
        token_hash: str,
        now: datetime,
    ) -> ProjectSnapshot:
        """Revoke after the cloud write, immediately before finalization."""
        async with initialized_database.begin() as connection:
            await connection.execute(
                text("UPDATE sessions SET revoked_at=:now WHERE user_id=:owner"),
                {"now": clock.now(), "owner": UUID(user["id"])},
            )
        return await finalize(
            self, owner, identifier, lease, generation, token_hash, now
        )

    monkeypatch.setattr(ProjectRepository, "finalize", revoke_after_write)
    path = "/v1/project-attempts/" + attempt["attempt_id"] + "/reference"
    response = await account_client.put(
        path, headers=headers, files={"file": ("reference.png", original, "image/png")}
    )
    monkeypatch.setattr(ProjectRepository, "finalize", finalize)
    assert response.status_code == 401
    assert len(storage.objects) == 1
    replacement = (
        await account_client.post(
            "/internal/auth/credentials",
            json={"email": user["email"], "password": PASSWORD, "source_id": "fixture"},
        )
    ).json()["session_token"]
    response = await account_client.put(
        path,
        headers={**headers, "Authorization": "Bearer " + replacement},
        files={"file": ("reference.png", original, "image/png")},
    )
    assert response.status_code == 201 and response.json()["project"]
    assert len(storage.objects) == 1


@pytest.mark.anyio
async def test_uncertain_cloud_write_reconciles_and_concurrent_retry_is_unique(
    account_client: AsyncTestClient,
    initialized_database: Engine,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A lost write acknowledgment is reconciled by metadata; concurrent retries attach one original."""
    import asyncio

    from tests.contract.test_projects import owner_token

    client = account_client
    client.app.state.resources.storage = storage
    token = await owner_token(client, initialized_database)
    original = Path("tests/fixtures/reference.png").read_bytes()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    body = {
        "title": "Uncertain write",
        "description": "A scene",
        "duration_seconds": "15",
        "language": "English",
        "video_type": "dialogue",
        "image": {
            "filename": "original.png",
            "size_bytes": len(original),
            "sha256": hashlib.sha256(original).hexdigest(),
        },
    }

    async def reserve_once(_: int) -> Response:
        """Run one concurrent request and return its result."""
        return await client.post("/v1/project-attempts", headers=headers, json=body)

    reservations = list(
        await asyncio.gather(*(reserve_once(_item) for _item in range(2)))
    )
    assert sorted(r.status_code for r in reservations) == [200, 201]
    ids = {r.json()["attempt_id"] for r in reservations}
    assert len(ids) == 1
    upload = storage.upload

    def lose_ack(
        bucket: str,
        key: str,
        stream: BinaryIO,
        content_type: str,
        metadata: dict[str, str],
    ) -> ObjectMetadata:
        """Write successfully before simulating an uncertain network outcome."""
        upload(bucket, key, stream, content_type, metadata)
        raise ApplicationError(
            "storage_unavailable", "Storage is temporarily unavailable."
        )

    monkeypatch.setattr(storage, "upload", lose_ack)
    path = "/v1/project-attempts/" + ids.pop() + "/reference"

    async def upload_once(_: int) -> Response:
        """Run one concurrent request and return its result."""
        return await client.put(
            path,
            headers=headers,
            files={"file": ("original.png", original, "image/png")},
        )

    outcomes = list(await asyncio.gather(*(upload_once(_item) for _item in range(2))))
    assert all(r.status_code in (200, 201, 202) for r in outcomes)
    assert any(r.status_code in (200, 201) for r in outcomes)
    assert len(storage.objects) == 1
    assert len((await client.get("/v1/projects", headers=headers)).json()["items"]) == 1


def test_validation_supervisor_enforces_time_and_memory(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Injected hung/oversized child processes are killed and yield field-specific failures."""
    from types import SimpleNamespace

    from omni_filmmaker.infrastructure.artifacts import image_validation as module

    class Child:
        """Controlled worker process for supervisor boundary failures."""

        pid = 123
        returncode: int | None = None

        def poll(self) -> int | None:
            """Stay active until killed."""
            return self.returncode

        def kill(self) -> None:
            """Record supervisor termination."""
            self.returncode = -9

        def wait(self) -> int:
            """Return termination status without blocking."""
            return self.returncode or 0

    child = Child()
    monkeypatch.setattr(module.subprocess, "Popen", lambda *a, **kw: child)
    times = iter([0.0, 10.0])
    monkeypatch.setattr(module.time, "monotonic", lambda: next(times))
    with pytest.raises(ApplicationError) as error:
        validate_image(b"fixture")
    assert error.value.code == "image_validation_limit" and child.returncode == -9
    child.returncode = None
    monkeypatch.setattr(module.time, "monotonic", lambda: 0.0)
    monkeypatch.setattr(module.sys, "platform", "darwin")
    monkeypatch.setattr(
        module.subprocess, "run", lambda *a, **kw: SimpleNamespace(stdout="524289")
    )
    with pytest.raises(ApplicationError) as error:
        validate_image(b"fixture")
    assert error.value.code == "image_validation_limit" and child.returncode == -9


@pytest.mark.anyio
async def test_database_failure_after_write_recovers_after_lease(
    account_client: AsyncTestClient,
    initialized_database: Engine,
    storage: FakeStorage,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed attach transaction leaves no draft; later retry recovers the single stored original."""
    from sqlalchemy.exc import OperationalError

    from omni_filmmaker.infrastructure.persistence.repositories.projects import (
        ProjectRepository,
    )
    from tests.contract.test_projects import owner_token

    client = account_client
    client.app.state.resources.storage = storage
    token = await owner_token(client, initialized_database)
    original = Path("tests/fixtures/reference.png").read_bytes()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    body = {
        "title": "Database recovery",
        "description": "A scene",
        "duration_seconds": "15",
        "language": "English",
        "video_type": "mixed",
        "image": {
            "filename": "original.png",
            "size_bytes": len(original),
            "sha256": hashlib.sha256(original).hexdigest(),
        },
    }
    attempt = (
        await client.post("/v1/project-attempts", headers=headers, json=body)
    ).json()
    finalize = ProjectRepository.finalize

    def fail(*args: object, **kwargs: object) -> None:
        """Fail final persistence after storage was confirmed."""
        raise OperationalError("fixture", {}, RuntimeError("unavailable"))

    monkeypatch.setattr(ProjectRepository, "finalize", fail)
    path = "/v1/project-attempts/" + attempt["attempt_id"] + "/reference"
    response = await client.put(
        path, headers=headers, files={"file": ("original.png", original, "image/png")}
    )
    assert response.status_code == 503
    assert (
        len(storage.objects) == 1
        and (await client.get("/v1/projects", headers=headers)).json()["items"] == []
    )
    monkeypatch.setattr(ProjectRepository, "finalize", finalize)
    clock.advance(601)
    assert (
        await client.put(
            path,
            headers=headers,
            files={"file": ("original.png", original, "image/png")},
        )
    ).status_code == 201
    assert len(storage.objects) == 1
    from omni_filmmaker.main import create_app

    async with AsyncTestClient(
        create_app(client.app.state.resources.settings),
        headers={"X-Service-Token": "s" * 32},
    ) as restarted:
        resources = restarted.app.state.resources
        await resources.engine.dispose()
        resources.engine, resources.clock, resources.storage = (
            initialized_database,
            clock,
            storage,
        )
        assert (
            await restarted.get(
                "/v1/projects/" + attempt["project_id"] + "/reference", headers=headers
            )
        ).content == original
