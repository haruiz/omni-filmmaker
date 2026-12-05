"""Authenticated production HTTP contracts using real PostgreSQL and pinned fixture storage."""

import hashlib
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
    now_utc,
)
from omni_filmmaker.infrastructure.providers.adk_runtime import ADKRuntime
from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_start_status_review_owner_and_replay(
    account_client: AsyncTestClient,
    initialized_database: AsyncEngine,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preserve saved inputs; start once; protect ownership and versioned review over HTTP."""
    client = account_client
    token = await owner_token(client, initialized_database)
    client.app.state.resources.storage = storage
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
    upload = (
        await client.post("/v1/project-attempts", headers=headers, json=body)
    ).json()
    complete = await client.put(
        f"/v1/project-attempts/{upload['attempt_id']}/reference",
        headers=headers,
        files={"file": ("original.png", original, "image/png")},
    )
    assert complete.status_code == 201
    project = complete.json()["project"]["id"]
    base = f"/v1/projects/{project}"
    not_started = (await client.get(base + "/production", headers=headers)).json()
    assert not_started["status"] == "not_started" and "created_at" not in not_started
    monkeypatch.setenv("PRODUCTION_RUNTIME_SERVICE_TOKEN", "r" * 32)
    monkeypatch.setenv(
        "ADK_SESSION_DATABASE_URL", "postgresql+psycopg://fixture@localhost/adk"
    )

    async def ready(self: ADKRuntime) -> None:
        """Controlled health response; no real runtime or paid model is contacted."""

    monkeypatch.setattr(ADKRuntime, "ready", ready)
    from omni_filmmaker.infrastructure.persistence.database import transaction
    from omni_filmmaker.infrastructure.persistence.models.projects import (
        ProjectRecord,
    )

    async with transaction(initialized_database) as db:
        saved_project = await db.get(ProjectRecord, UUID(project))
        assert saved_project
        saved_project.language = ""
    invalid_saved = await client.post(base + "/productions", headers=headers, json={})
    assert invalid_saved.status_code == 422
    async with transaction(initialized_database) as db:
        saved_project = await db.get(ProjectRecord, UUID(project))
        assert saved_project
        saved_project.language = "Spanish"
    with monkeypatch.context() as altered:
        altered.setattr(storage, "read", lambda *args: b"replaced reference")
        rejected_reference = await client.post(
            base + "/productions", headers=headers, json={}
        )
        assert rejected_reference.status_code == 503
        assert (await client.get(base + "/production", headers=headers)).json()[
            "status"
        ] == "not_started"
    invalid = await client.post(
        base + "/productions", headers=headers, json={"language": "Changed"}
    )
    assert invalid.status_code == 422
    response = await client.post(base + "/productions", headers=headers, json={})
    assert response.status_code == 202, response.text
    value = response.json()
    attempt = UUID(value["attempt_id"])
    assert (
        value["created_at"]
        and value["updated_at"]
        and value["started_at"] is None
        and value["finished_at"] is None
    )
    assert (
        not {"snapshot", "runtime_session_id", "lease_token", "dispatch_id"}
        & value.keys()
    )
    replay = await client.post(base + "/productions", headers=headers, json={})
    assert replay.status_code == 200 and replay.json()["attempt_id"] == str(attempt)
    detail = (await client.get(base, headers=headers)).json()
    assert detail["production"]["attempt_id"] == str(attempt)
    listed = (await client.get("/v1/projects", headers=headers)).json()["items"][0]
    assert listed["production"] == detail["production"]
    foreign = await owner_token(client, initialized_database)
    assert (
        await client.get(
            base + "/production", headers={"Authorization": "Bearer " + foreign}
        )
    ).status_code == 404
    assert (await client.get(base + "/production")).status_code == 401
    repo = ProductionLifecycle(initialized_database)
    lease = await ProductionQueue(initialized_database).claim("fixture", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    inputs = await repo.execution_inputs(context)
    assert inputs["snapshot"]["duration_text"] == body["duration_seconds"]
    assert inputs["snapshot"]["sha256"] == hashlib.sha256(original).hexdigest()
    await repo.capture_review(context, "approval", "A screenplay")
    review_path = f"{base}/productions/{attempt}/review"
    review = (await client.get(review_path, headers=headers)).json()
    decision = {
        "review_id": review["id"],
        "version": review["version"],
        "decision": "revise",
        "feedback": "  ",
    }
    assert (
        await client.post(review_path, headers=headers, json=decision)
    ).status_code == 422
    decision = {**decision, "feedback": "  Shorter opening  "}
    assert (
        await client.post(
            review_path, headers=headers, json={**decision, "version": 99}
        )
    ).status_code == 409

    assert (
        await client.post(review_path, headers=headers, json=decision)
    ).status_code == 202
    assert (
        await client.post(review_path, headers=headers, json=decision)
    ).status_code == 200
    assert (
        await client.post(
            review_path, headers=headers, json={**decision, "feedback": "Other"}
        )
    ).status_code == 409

    # After a remote submission becomes uncertain, neither command route may create work.
    lease = await ProductionQueue(initialized_database).claim(
        "fixture-resume", now_utc()
    )
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "resume")
    await repo.claim_dispatch(context.dispatch_id, "resume", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    await repo.checkpoint(context, now_utc(), "unknown", "prepared", "digest")
    await repo.fail(context, True, "Checking outcome")
    fresh_headers = {**headers, "Idempotency-Key": str(uuid4())}
    assert (
        await client.post(base + "/productions", headers=fresh_headers, json={})
    ).status_code == 409
    assert (
        await client.post(
            f"{base}/productions/{attempt}/retry", headers=fresh_headers, json={}
        )
    ).status_code == 409
