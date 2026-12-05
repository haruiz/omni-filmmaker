"""Trusted runtime context through the actual ASGI boundary and PostgreSQL fences."""

from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
)
from omni_filmmaker.runtime.execution_context import authority
from omni_filmmaker.runtime.production import ProductionBoundary, request_digest
from tests.integration.test_production_jobs import seed


@pytest.mark.anyio
async def test_runtime_claim_is_authenticated_bound_and_single_use(
    initialized_database: AsyncEngine,
) -> None:
    """Unauthorized/tampered/replayed requests never reach the runner; context is reset."""
    owner, attempt, _, now = await seed(initialized_database)
    repo = ProductionLifecycle(initialized_database)
    lease = await ProductionQueue(initialized_database).claim("worker", now)
    assert lease
    payload = {
        "appName": "production_workflow",
        "userId": str(owner),
        "sessionId": str(attempt),
        "newMessage": {"role": "user", "parts": [{"text": "saved brief"}]},
    }
    context = await repo.prepare_dispatch(lease, now, request_digest(payload))
    calls = []

    async def runner(scope: Scope, receive: Receive, send: Send) -> None:
        """Capture only the server-issued context while the response executes."""
        calls.append(authority.get())
        await JSONResponse({"accepted": True})(scope, receive, send)

    app = ProductionBoundary(runner, repo, "private-secret")
    headers = {
        "X-Production-Service-Token": "private-secret",
        "X-Production-Dispatch-ID": str(context.dispatch_id),
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://runtime"
    ) as client:
        assert (await client.post("/run_sse", json=payload)).status_code == 401
        assert (
            await client.post(
                "/run_sse", headers=headers, json={**payload, "userId": str(uuid4())}
            )
        ).status_code == 409
        assert (
            await client.post(
                "/run_sse",
                headers=headers,
                json={**payload, "stateDelta": {"fence": 999}},
            )
        ).status_code == 409
        assert (
            await client.post("/run_sse", headers=headers, json=payload)
        ).status_code == 200
        assert (
            await client.post("/run_sse", headers=headers, json=payload)
        ).status_code == 409
        assert (await client.get("/list-apps", headers=headers)).status_code == 404
    assert len(calls) == 1 and calls[0] and calls[0].context == context
    assert authority.get() is None


@pytest.mark.anyio
async def test_concurrent_runtime_contexts_and_offloads_are_isolated(
    initialized_database: AsyncEngine,
) -> None:
    """Concurrent owners retain their own authority across awaits and explicit offloads."""
    import asyncio

    first = await seed(initialized_database)
    second = await seed(initialized_database)
    owners = {first[1]: first[0], second[1]: second[0]}
    repo = ProductionLifecycle(initialized_database)
    queue = ProductionQueue(initialized_database)
    requests = []
    from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
        now_utc,
    )

    for _ in range(2):
        lease = await queue.claim("worker", now_utc())
        assert lease
        payload = {
            "appName": "production_workflow",
            "userId": str(owners[lease.attempt_id]),
            "sessionId": str(lease.attempt_id),
            "newMessage": {"role": "user", "parts": [{"text": "saved"}]},
        }
        context = await repo.prepare_dispatch(lease, now_utc(), request_digest(payload))
        requests.append((context, payload))
    observed = []

    async def runner(scope: Scope, receive: Receive, send: Send) -> None:
        """Inspect task-local authority across streaming-style suspension and thread work."""
        before = authority.get()
        await asyncio.sleep(0.01)
        offloaded = await asyncio.to_thread(authority.get)
        assert before is not None and offloaded == before and authority.get() == before
        observed.append(before.context.attempt_id)
        await JSONResponse({"ok": True})(scope, receive, send)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=ProductionBoundary(runner, repo, "secret")),
        base_url="http://runtime",
    ) as client:
        responses = await asyncio.gather(
            *(
                client.post(
                    "/run_sse",
                    json=payload,
                    headers={
                        "X-Production-Service-Token": "secret",
                        "X-Production-Dispatch-ID": str(context.dispatch_id),
                    },
                )
                for context, payload in requests
            )
        )
    assert all(response.status_code == 200 for response in responses)
    assert set(observed) == set(owners) and authority.get() is None


@pytest.mark.anyio
async def test_cancelled_stream_resets_trusted_context(
    initialized_database: AsyncEngine,
) -> None:
    """A disconnected or cancelled SSE lifetime cannot leak authority into later requests."""
    import asyncio

    owner, attempt, _, now = await seed(initialized_database)
    repo = ProductionLifecycle(initialized_database)
    lease = await ProductionQueue(initialized_database).claim("worker", now)
    assert lease
    payload = {
        "appName": "production_workflow",
        "userId": str(owner),
        "sessionId": str(attempt),
        "newMessage": {"role": "user", "parts": [{"text": "saved"}]},
    }
    context = await repo.prepare_dispatch(lease, now, request_digest(payload))

    async def runner(scope: Scope, receive: Receive, send: Send) -> None:
        """Simulate cancellation after execution authority reached the streaming app."""
        assert authority.get() is not None
        raise asyncio.CancelledError

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=ProductionBoundary(runner, repo, "secret")),
        base_url="http://runtime",
    ) as client:
        with pytest.raises(asyncio.CancelledError):
            await client.post(
                "/run_sse",
                json=payload,
                headers={
                    "X-Production-Service-Token": "secret",
                    "X-Production-Dispatch-ID": str(context.dispatch_id),
                },
            )
    assert authority.get() is None
