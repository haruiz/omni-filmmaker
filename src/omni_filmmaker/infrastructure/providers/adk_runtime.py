"""Authenticated HTTPX ADK transport with bounded connection and stream cleanup."""

import base64
import json
import logging
from collections.abc import AsyncIterator

import httpx

from omni_filmmaker.application.ports.production_runtime import RuntimeEvent
from omni_filmmaker.domain.production.entities import (
    ExecutionContext,
    ProductionSnapshot,
)
from omni_filmmaker.runtime.production import request_digest


class ADKRuntime:
    """Private runtime adapter; callers own dispatch persistence before run()."""

    def __init__(self, url: str, secret: str, deadline: int = 7200) -> None:
        """Configure private URL/credential and bounded read timeout without connecting."""
        self.url, self.secret, self.deadline = url, secret, deadline

    def client(self) -> httpx.AsyncClient:
        """Return a separately owned client whose lifetime cannot outlive a worker turn."""
        return httpx.AsyncClient(
            base_url=self.url,
            headers={"X-Production-Service-Token": self.secret},
            timeout=httpx.Timeout(self.deadline, connect=10),
            follow_redirects=False,
        )

    async def ready(self) -> None:
        """Verify private runtime availability before accepting a new production command."""
        async with self.client() as client:
            response = await client.get("/health", timeout=2)
            response.raise_for_status()

    async def session(self, owner: str, identifier: str) -> None:
        """Create the exact persisted attempt session or verify its existing identity."""
        path = f"/apps/production_workflow/users/{owner}/sessions/{identifier}"
        async with self.client() as client:
            response = await client.post(path, json={})
            if response.status_code == 409:
                response = await client.get(path)
            response.raise_for_status()

    async def pending_interrupt(self, context: ExecutionContext) -> RuntimeEvent | None:
        """Inspect persisted session events after stream loss without starting a new invocation."""
        path = f"/apps/production_workflow/users/{context.owner_id}/sessions/{context.session_id}"
        async with self.client() as client:
            response = await client.get(path, timeout=3)
            response.raise_for_status()
            value = response.json()
        if value.get("id") != context.session_id or value.get("userId") != str(
            context.owner_id
        ):
            raise ValueError("Recovered session identity mismatch")
        answered: set[str] = set()
        for event in reversed(value.get("events", [])):
            if (
                context.invocation_id
                and event.get("invocationId") != context.invocation_id
            ):
                continue
            parts = (event.get("content") or {}).get("parts", [])
            for part in parts:
                result = part.get("functionResponse")
                if result and result.get("id"):
                    answered.add(result["id"])
            for part in parts:
                call = part.get("functionCall")
                if (
                    not call
                    or call.get("name") != "adk_request_input"
                    or call.get("id") in answered
                ):
                    continue
                node = (
                    (event.get("nodeInfo") or {})
                    .get("path", "")
                    .split("/")[-1]
                    .split("@")[0]
                )
                if node in {"request_user_approval", "get_user_feedback"}:
                    return RuntimeEvent(
                        event["id"],
                        event["invocationId"],
                        "review" if node == "request_user_approval" else "feedback",
                        call["id"],
                        call.get("args", {}).get("message", ""),
                    )
        return None

    @staticmethod
    def initial(
        owner: str, session: str, snapshot: ProductionSnapshot, image: bytes, mime: str
    ) -> dict:
        """Build canonical saved creative inputs plus actual original image bytes."""
        return {
            "appName": "production_workflow",
            "userId": owner,
            "sessionId": session,
            "newMessage": {
                "role": "user",
                "parts": [
                    {
                        "text": json.dumps(
                            {
                                "title": snapshot.title,
                                "short_description": snapshot.description,
                                "duration_seconds": snapshot.duration_text,
                                "language": snapshot.language,
                                "video_type": snapshot.video_type,
                            }
                        )
                    },
                    {
                        "inlineData": {
                            "mimeType": mime,
                            "data": base64.b64encode(image).decode(),
                        }
                    },
                ],
            },
        }

    @staticmethod
    def continuation(context: ExecutionContext, interrupt: str, response: str) -> dict:
        """Build a response to the exact persisted Workflow interrupt and invocation."""
        return {
            "appName": "production_workflow",
            "userId": str(context.owner_id),
            "sessionId": context.session_id,
            "invocationId": context.invocation_id,
            "newMessage": {
                "role": "user",
                "parts": [
                    {
                        "functionResponse": {
                            "name": "adk_request_input",
                            "id": interrupt,
                            "response": {"result": response},
                        }
                    }
                ],
            },
        }

    async def run(
        self, context: ExecutionContext, payload: dict
    ) -> AsyncIterator[RuntimeEvent]:
        """Yield typed, structurally classified events and close SSE on cancellation."""
        async with (
            self.client() as client,
            client.stream(
                "POST",
                "/run_sse",
                json=payload,
                headers={"X-Production-Dispatch-ID": str(context.dispatch_id)},
            ) as stream,
        ):
            stream.raise_for_status()
            async for line in stream.aiter_lines():
                if not line.startswith("data:"):
                    continue
                value = json.loads(line[5:].strip())
                if "error" in value:
                    # The runtime's own explanation is the only record of why a
                    # creation failed; the raised error stays payload-free.
                    logging.getLogger(__name__).error(
                        "adk_runtime_error dispatch=%s error=%s",
                        context.dispatch_id, value["error"],
                    )
                    raise RuntimeError("Runtime execution failed")
                invocation = value.get("invocationId")
                if not invocation:
                    continue
                path = (value.get("nodeInfo") or {}).get("path", "")
                node = path.split("/")[-1].split("@")[0]
                for part in (value.get("content") or {}).get("parts", []):
                    call = part.get("functionCall")
                    if call and call.get("name") == "adk_request_input":
                        if node not in {
                            "request_user_approval",
                            "get_user_feedback",
                        }:
                            raise RuntimeError("Unsupported workflow interrupt")
                        yield RuntimeEvent(
                            value["id"],
                            invocation,
                            "review" if node == "request_user_approval" else "feedback",
                            call["id"],
                            call.get("args", {}).get("message", ""),
                        )
                        break
                else:
                    yield RuntimeEvent(
                        value["id"],
                        invocation,
                        "storyboard"
                        if node == "storyboard"
                        else "screenplay"
                        if node == "screenwriter"
                        else "progress",
                    )

    @staticmethod
    def digest(payload: dict) -> str:
        """Return the exact digest expected by the trusted runtime boundary."""
        return request_digest(payload)
