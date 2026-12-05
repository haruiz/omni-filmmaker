"""Repeatable local 50-owner acceptance workload with explicit timing evidence."""

import asyncio
import hashlib
import json
import time
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_fifty_owners_list_and_draft_visibility(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Measure post-confirmation visibility for fifty owners; report all failures."""
    client = account_client
    client.app.state.resources.storage = FakeStorage()
    data = Path("tests/fixtures/reference.png").read_bytes()

    async def visit(index: int) -> float:
        """Create one owner's draft and time its list/detail visibility."""
        token = await owner_token(client, initialized_database)
        headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
        body = {
            "title": f"Movie {index}",
            "description": "Load fixture",
            "duration_seconds": "60",
            "language": "English",
            "video_type": "narrative",
            "image": {
                "filename": "reference.png",
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            },
        }
        response = await client.post("/v1/project-attempts", headers=headers, json=body)
        assert response.status_code == 201, response.text
        attempt = response.json()
        response = await client.put(
            "/v1/project-attempts/" + attempt["attempt_id"] + "/reference",
            headers=headers,
            files={"file": ("reference.png", data, "image/png")},
        )
        assert response.status_code == 201, response.text
        started = time.perf_counter()
        items = (await client.get("/v1/projects", headers=headers)).json()["items"]
        assert len(items) == 1 and items[0]["id"] == attempt["project_id"]
        assert (
            await client.get("/v1/projects/" + attempt["project_id"], headers=headers)
        ).status_code == 200
        return time.perf_counter() - started

    durations = list(await asyncio.gather(*(visit(_item) for _item in range(50))))
    p95 = sorted(durations)[47]
    report = {
        "users": 50,
        "concurrency": 50,
        "failures": 0,
        "p95_seconds": round(p95, 4),
        "max_seconds": round(max(durations), 4),
        "storage": "in-memory generation fake",
        "database": "PostgreSQL localhost",
    }
    Path("/private/tmp/omni-auth-load.json").write_text(json.dumps(report, indent=2))
    assert p95 <= 2, report
