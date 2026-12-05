"""Integrated start/review/worker/finalization with controlled runtime and real persistence."""

import base64
import hashlib
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.application.ports.production_media import ProbedMedia
from omni_filmmaker.application.ports.production_runtime import RuntimeEvent
from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    now_utc,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from omni_filmmaker.infrastructure.providers.adk_runtime import ADKRuntime
from omni_filmmaker.infrastructure.settings import ProductionSettings
from omni_filmmaker.workers import production as worker
from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_worker_review_then_complete_from_saved_inputs(
    account_client: AsyncTestClient,
    initialized_database: AsyncEngine,
    storage: FakeStorage,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An accepted browser command survives independently and only approved output becomes Ready."""
    client = account_client
    token = await owner_token(client, initialized_database)
    client.app.state.resources.storage = storage
    original = Path("tests/fixtures/reference.png").read_bytes()
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    payload = {
        "title": "Saved exact title",
        "description": "An exact story",
        "duration_seconds": "9",
        "language": "Spanish",
        "video_type": "mixed",
        "image": {
            "filename": "reference.png",
            "size_bytes": len(original),
            "sha256": hashlib.sha256(original).hexdigest(),
        },
    }
    upload = (
        await client.post("/v1/project-attempts", headers=headers, json=payload)
    ).json()
    created = await client.put(
        f"/v1/project-attempts/{upload['attempt_id']}/reference",
        headers=headers,
        files={"file": ("reference.png", original, "image/png")},
    )
    assert created.status_code == 201
    project = created.json()["project"]["id"]
    repo = ProductionResults(initialized_database)
    requests = []

    class ControlledRuntime(ADKRuntime):
        """Observe real worker payloads and supply deterministic structural runtime events."""

        async def ready(self) -> None:
            """Controlled availability; no external service is required."""

        async def session(self, owner: str, identifier: str) -> None:
            """A controlled persistent session identity, tested against ADK separately."""

        async def run(self, context: ExecutionContext, body: dict):
            """Claim exactly the worker's stored dispatch before any fixture effect."""
            requests.append(body)
            context = await repo.claim_dispatch(
                context.dispatch_id, self.digest(body), now_utc()
            )
            invocation = context.invocation_id or "controlled-invocation"
            yield RuntimeEvent(str(uuid4()), invocation, "screenplay")
            if "invocationId" not in body:
                yield RuntimeEvent(
                    str(uuid4()),
                    invocation,
                    "review",
                    "approve-1",
                    "The exact screenplay",
                )
                return
            assert body["newMessage"]["parts"][0]["functionResponse"]["response"] == {
                "result": "yes"
            }
            context = await repo.bind_invocation(context, invocation)
            await repo.require_approval(context)
            inputs = await repo.execution_inputs(context)
            chunk = (await repo.plan(context, [Decimal(9)]))[0]
            root = f"{inputs['prefix']}productions/{context.attempt_id}/"
            media = ProbedMedia(Decimal(9), 30, 1, True, True)
            await repo.asset(
                context,
                ProductionArtifact(
                    inputs["bucket"],
                    root + f"chunks/{chunk}.mp4",
                    1,
                    "chunk",
                    100,
                    "video/mp4",
                ),
                media,
                "chunk",
                chunk,
            )
            await repo.asset(
                context,
                ProductionArtifact(
                    inputs["bucket"], root + "movie.mp4", 1, "movie", 100, "video/mp4"
                ),
                media,
                "movie",
            )
            await repo.asset(
                context,
                ProductionArtifact(
                    inputs["bucket"],
                    root + "manifest.json",
                    1,
                    "manifest",
                    100,
                    "application/json",
                ),
                None,
                "manifest",
            )
            await repo.finalize(context)
            yield RuntimeEvent(str(uuid4()), invocation, "progress")

    from omni_filmmaker.api.routers import production as routes

    monkeypatch.setattr(routes, "ADKRuntime", ControlledRuntime)
    monkeypatch.setattr(worker, "ADKRuntime", ControlledRuntime)
    monkeypatch.setenv("PRODUCTION_RUNTIME_SERVICE_TOKEN", "r" * 32)
    monkeypatch.setenv(
        "ADK_SESSION_DATABASE_URL", "postgresql+psycopg://fixture@localhost/adk"
    )
    settings = ProductionSettings()
    base = f"/v1/projects/{project}"
    response = await client.post(base + "/productions", headers=headers, json={})
    assert response.status_code == 202
    attempt = response.json()["attempt_id"]
    assert (
        await client.post(base + "/productions", headers=headers, json={})
    ).status_code == 200
    queue = ProductionQueue(initialized_database)
    lease = await queue.claim("worker", now_utc())
    assert lease
    await worker.execute(client.app.state.resources, settings, lease)
    current = (await client.get(base + "/production", headers=headers)).json()
    assert current["status"] == "needs_approval" and current["finished_at"] is None
    text = requests[0]["newMessage"]["parts"][0]["text"]
    assert "An exact story" in text and "Spanish" in text and "mixed" in text
    assert (
        base64.b64decode(requests[0]["newMessage"]["parts"][1]["inlineData"]["data"])
        == original
    )
    review_path = f"{base}/productions/{attempt}/review"
    review = (await client.get(review_path, headers=headers)).json()
    decision = await client.post(
        review_path,
        headers=headers,
        json={
            "review_id": review["id"],
            "version": review["version"],
            "decision": "approve",
        },
    )
    assert decision.status_code == 202
    lease = await queue.claim("worker", now_utc())
    assert lease
    await worker.execute(client.app.state.resources, settings, lease)
    final = (await client.get(base + "/production", headers=headers)).json()
    assert final["status"] == "ready", final
    assert (
        final["completed_chunks"] == 1
        and final["finished_at"]
        and final["started_at"] == current["started_at"]
    )
    assert requests[1]["invocationId"] == "controlled-invocation"
    assert await queue.claim("other", now_utc()) is None
    assert (
        await client.get(
            f"{base}/productions/{UUID(attempt)}/timeline", headers=headers
        )
    ).status_code == 200

    assert (
        await client.post(
            base + "/productions",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={},
        )
    ).status_code == 409
