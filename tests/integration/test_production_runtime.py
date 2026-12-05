"""Verify ADK HTTP approval survives real process replacement on PostgreSQL."""

import asyncio
import base64
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def exchange(
    schema: str, method: str, path: str, body: dict | None = None
) -> dict:
    """Execute an isolated API process; return its response or fail with safe diagnostics."""
    env = dict(os.environ)
    env["FIXTURE_ADK_DATABASE_URL"] = env["TEST_DATABASE_URL"]
    env["FIXTURE_DB_OPTIONS"] = f"-csearch_path={schema}"
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        "tests/fixtures/production_runtime/driver.py",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    try:
        out, err = await asyncio.wait_for(
            process.communicate(
                json.dumps({"method": method, "path": path, "body": body}).encode()
            ),
            timeout=45,
        )
    except TimeoutError:
        process.kill()
        await process.wait()
        pytest.fail("ADK fixture process exceeded 45-second deadline")
    assert process.returncode == 0, err.decode().replace(
        env["TEST_DATABASE_URL"], "<redacted>"
    )
    return json.loads(out.decode().splitlines()[-1])


def interrupt(response: dict) -> tuple[str, str]:
    """Extract persisted invocation and input interrupt IDs from SSE response."""
    assert response["status"] == 200, response
    for line in response["body"].splitlines():
        if not line.startswith("data: "):
            continue
        event = json.loads(line[6:])
        for part in (event.get("content") or {}).get("parts", []):
            call = part.get("functionCall")
            if call and call["name"] == "adk_request_input":
                return event["invocationId"], call["id"]
    pytest.fail(f"Missing persisted review interrupt: {response['body']}")


@pytest.mark.anyio
async def test_persistent_approval_after_process_restart(
    database_engine: AsyncEngine,
) -> None:
    """Resume yes/no and feedback turns across processes with no paid provider calls."""
    async with database_engine.connect() as connection:
        schema = await connection.scalar(text("SELECT current_schema()"))
    path = "/apps/controlled/users/owner/sessions/attempt"
    created = await exchange(schema, "POST", path, {})
    assert created["status"] == 200
    payload: dict[str, Any] = {
        "appName": "controlled",
        "userId": "owner",
        "sessionId": "attempt",
        "newMessage": {
            "role": "user",
            "parts": [
                {"text": "Exact 9 seconds; English; narrative; original fixture story"},
                {
                    "inlineData": {
                        "mimeType": "image/png",
                        "data": base64.b64encode(
                            Path("tests/fixtures/reference.png").read_bytes()
                        ).decode(),
                    }
                },
            ],
        },
    }
    result = await exchange(schema, "POST", "/run_sse", payload)
    invocation, call_id = interrupt(result)
    for answer in ["no", "Keep original image; revise ending", "yes"]:
        payload["invocationId"] = invocation
        payload["newMessage"] = {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "name": "adk_request_input",
                        "id": call_id,
                        "response": {"result": answer},
                    }
                }
            ],
        }
        result = await exchange(schema, "POST", "/run_sse", payload)
        if answer != "yes":
            resumed, call_id = interrupt(result)
            assert resumed == invocation
    restored = await exchange(schema, "GET", path)
    assert restored["status"] == 200
    state = json.loads(restored["body"])["state"]
    assert state["fixture_approved"] is True
    assert "revise ending" in state["fixture_feedback"]
    assert "Exact 9 seconds" in state["fixture_input"]
