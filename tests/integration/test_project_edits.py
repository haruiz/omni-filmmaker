"""Editing preserves old production inputs and requires ownership plus current revision."""

import hashlib
import io
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from PIL import Image
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
)
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    ProductionRepository,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    now_utc,
)
from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_edit_replaces_inputs_without_changing_old_attempt(
    account_client: AsyncTestClient,
    initialized_database: AsyncEngine,
    storage: FakeStorage,
) -> None:
    """Old snapshots and image bytes survive replacement; new production uses the saved edits."""
    client = account_client
    client.app.state.resources.storage = storage
    token = await owner_token(client, initialized_database)
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    original = Path("tests/fixtures/reference.png").read_bytes()
    reserve = await client.post(
        "/v1/project-attempts",
        headers=headers,
        json={
            "title": "Editable movie",
            "description": "Original story",
            "duration_seconds": "9",
            "language": "English",
            "video_type": "narrative",
            "image": {
                "filename": "reference.png",
                "size_bytes": len(original),
                "sha256": hashlib.sha256(original).hexdigest(),
            },
        },
    )
    uploaded = await client.put(
        f"/v1/project-attempts/{reserve.json()['attempt_id']}/reference",
        headers=headers,
        files={"file": ("reference.png", original, "image/png")},
    )
    assert uploaded.status_code == 201, uploaded.text
    project = uploaded.json()["project"]
    identifier = UUID(project["id"])
    repo = ProductionRepository(initialized_database)
    async with transaction(initialized_database) as db:
        from omni_filmmaker.infrastructure.persistence.models.projects import (
            ProjectRecord,
        )

        owner = (await db.get(ProjectRecord, identifier)).owner_id
    first, _ = await repo.start(owner, identifier, uuid4(), now_utc())
    changes = {
        "revision": project["revision"],
        "description": "New story",
        "duration_seconds": "12.5",
        "language": "Spanish",
        "video_type": "dialogue",
    }
    blocked = await client.patch(
        f"/v1/projects/{identifier}", headers=headers, data=changes
    )
    assert blocked.status_code == 409
    async with transaction(initialized_database) as db:
        old = await db.get(ProductionAttempt, first.id)
        old_snapshot = dict(old.snapshot)
        old.status = "failed"
        old.finished_at = now_utc()
        old.updated_at = now_utc()
        old.retry_allowed = True
        old.reconciliation_status = "resolved"
    before = dict(storage.objects)
    buffer = io.BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buffer, format="PNG")
    replacement = buffer.getvalue()
    result = await client.patch(
        f"/v1/projects/{identifier}",
        headers=headers,
        data=changes,
        files={"file": ("new.png", replacement, "image/png")},
    )
    assert result.status_code == 200, result.text
    edited = result.json()
    assert edited["description"] == "New story" and edited["duration_seconds"] == "12.5"
    assert edited["language"] == "Spanish" and edited["video_type"] == "dialogue"
    assert edited["production"]["status"] == "not_started"
    assert edited["revision"] != project["revision"]
    assert all(storage.objects[key] == value for key, value in before.items())
    preview = await client.get(f"/v1/projects/{identifier}/reference", headers=headers)
    assert preview.content == replacement
    stale = await client.patch(
        f"/v1/projects/{identifier}", headers=headers, data=changes
    )
    assert stale.status_code == 409
    stranger = await owner_token(client, initialized_database)
    foreign = await client.patch(
        f"/v1/projects/{identifier}",
        headers={"Authorization": "Bearer " + stranger},
        data={**changes, "revision": edited["revision"]},
    )
    assert foreign.status_code == 404
    invalid = await client.patch(
        f"/v1/projects/{identifier}",
        headers=headers,
        data={**changes, "revision": edited["revision"], "duration_seconds": "NaN"},
    )
    assert invalid.status_code == 422
    unsupported = await client.patch(
        f"/v1/projects/{identifier}",
        headers=headers,
        data={**changes, "revision": edited["revision"], "video_type": "musical"},
    )
    assert unsupported.status_code == 422
    second, _ = await repo.start(owner, identifier, uuid4(), now_utc())
    async with transaction(initialized_database) as db:
        old = await db.get(ProductionAttempt, first.id)
        new = await db.get(ProductionAttempt, second.id)
        assert old.snapshot == old_snapshot
        assert new.snapshot["description"] == "New story" and Decimal(
            new.snapshot["duration_text"]
        ) == Decimal("12.5")
        assert new.snapshot["sha256"] == hashlib.sha256(replacement).hexdigest()


@pytest.mark.anyio
async def test_image_generation_requires_auth_and_returns_private_preview(
    account_client: AsyncTestClient,
    initialized_database: AsyncEngine,
) -> None:
    """A paid generator is called only after authentication and prompt validation."""
    client = account_client
    generator = AsyncMock()
    generator.generate.return_value = {
        "data": "aW1hZ2U=",
        "content_type": "image/png",
        "filename": "generated.png",
    }
    client.app.state.resources.image_generator = generator
    assert (
        await client.post("/v1/reference-images/generate", json={"prompt": "A garden"})
    ).status_code == 401
    generator.generate.assert_not_awaited()
    token = await owner_token(client, initialized_database)
    headers = {"Authorization": "Bearer " + token}
    assert (
        await client.post(
            "/v1/reference-images/generate", headers=headers, json={"prompt": "   "}
        )
    ).status_code == 422
    generator.generate.assert_not_awaited()
    result = await client.post(
        "/v1/reference-images/generate", headers=headers, json={"prompt": "A garden"}
    )
    assert (
        result.status_code == 200
        and result.headers["cache-control"] == "private, no-store"
    )
    generator.generate.assert_awaited_once_with("A garden")


@pytest.mark.anyio
async def test_description_generation_auth_and_validation(
    account_client: AsyncTestClient, initialized_database: AsyncEngine
) -> None:
    """Only valid authenticated requests can generate a private description draft."""
    client = account_client
    generator = AsyncMock()
    generator.generate.return_value = "A robot discovers a hidden garden."
    client.app.state.resources.description_generator = generator
    path = "/v1/project-descriptions/generate"
    assert (await client.post(path, json={"prompt": "robot"})).status_code == 401
    generator.generate.assert_not_awaited()
    token = await owner_token(client, initialized_database)
    headers = {"Authorization": "Bearer " + token}
    for prompt in ("   ", "x" * 4001):
        assert (await client.post(path, headers=headers, json={"prompt": prompt})).status_code == 422
    generator.generate.assert_not_awaited()
    response = await client.post(path, headers=headers, json={"prompt": " robot garden "})
    assert response.status_code == 200
    assert response.json() == {"description": generator.generate.return_value}
    assert response.headers["cache-control"] == "private, no-store"
    generator.generate.assert_awaited_once_with("robot garden")
