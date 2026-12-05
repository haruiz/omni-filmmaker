"""Authoritative session revocation and private project access contracts."""

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from tests.contract.test_projects import owner_token
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_revoke_is_idempotent_and_requires_service_auth(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Revocation denies replay and treats invalid tokens as revoked without weakening service authentication."""
    token = await owner_token(account_client, initialized_database)
    headers = {"Authorization": "Bearer " + token}
    assert (
        await account_client.post("/v1/session/revoke", headers=headers)
    ).status_code == 204
    assert (await account_client.get("/v1/me", headers=headers)).status_code == 401
    assert (
        await account_client.post("/v1/session/revoke", headers=headers)
    ).status_code == 204
    assert (
        await account_client.post(
            "/v1/session/revoke", headers={"Authorization": "Bearer unknown"}
        )
    ).status_code == 204
    assert (await account_client.post("/v1/session/revoke")).status_code == 204
    assert (
        await account_client.post(
            "/v1/session/revoke", headers={"X-Service-Token": "forged"}
        )
    ).status_code == 401


@pytest.mark.anyio
async def test_two_owners_cannot_read_attempt_project_or_original(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Nonowned resources match missing resources and never disclose a private original."""
    import hashlib
    from pathlib import Path
    from uuid import uuid4

    from tests.fixtures.adapters import FakeStorage

    client = account_client
    client.app.state.resources.storage = FakeStorage()
    first = await owner_token(client, initialized_database)
    other = await owner_token(client, initialized_database)
    data = Path("tests/fixtures/reference.png").read_bytes()
    headers = {"Authorization": "Bearer " + first, "Idempotency-Key": str(uuid4())}
    payload = {
        "title": "Private movie",
        "description": "Private scene",
        "duration_seconds": "20",
        "language": "English",
        "video_type": "mixed",
        "image": {
            "filename": "reference.png",
            "size_bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        },
    }
    attempt = (
        await client.post("/v1/project-attempts", headers=headers, json=payload)
    ).json()
    upload = "/v1/project-attempts/" + attempt["attempt_id"] + "/reference"
    assert (
        await client.put(
            upload,
            headers=headers,
            files={"file": ("reference.png", data, "image/png")},
        )
    ).status_code == 201
    intruder = {
        "Authorization": "Bearer " + other,
        "X-User-Id": (await client.get("/v1/me", headers=headers)).json()["id"],
    }
    paths = [
        "/v1/project-attempts/" + attempt["attempt_id"],
        "/v1/projects/" + attempt["project_id"],
        "/v1/projects/" + attempt["project_id"] + "/reference",
    ]
    for path in paths:
        denied = await client.get(path, headers=intruder)
        missing = await client.get(
            path.replace(attempt["attempt_id"], str(uuid4())).replace(
                attempt["project_id"], str(uuid4())
            ),
            headers=intruder,
        )
        assert denied.status_code == missing.status_code == 404
        assert denied.json()["error"]["code"] == missing.json()["error"]["code"]
        assert (
            "Private" not in denied.text
            and "no-store" in denied.headers["cache-control"]
        )
    assert (
        await client.put(
            upload,
            headers=intruder,
            files={"file": ("reference.png", data, "image/png")},
        )
    ).status_code == 404
    assert (await client.get("/v1/projects", headers=intruder)).json()["items"] == []


@pytest.mark.anyio
async def test_expired_revoke_and_database_failure(
    account_client: AsyncTestClient, initialized_database: Engine, clock, monkeypatch
) -> None:
    """Expired sessions stay denied while revoke is idempotent; DB outage cannot claim logout success."""
    from sqlalchemy.exc import OperationalError

    client = account_client
    token = await owner_token(client, initialized_database)
    headers = {"Authorization": "Bearer " + token}
    clock.advance(7 * 24 * 3600)
    assert (await client.get("/v1/me", headers=headers)).status_code == 401
    assert (await client.post("/v1/session/revoke", headers=headers)).status_code == 204

    def unavailable(*args: object, **kwargs: object) -> None:
        """Inject connection failure without changing external database state."""
        raise OperationalError("test", {}, RuntimeError("private diagnostic"))

    monkeypatch.setattr(initialized_database.sync_engine, "connect", unavailable)
    response = await client.post("/v1/session/revoke", headers=headers)
    assert response.status_code == 503 and "private diagnostic" not in response.text
