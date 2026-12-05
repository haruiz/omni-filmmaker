"""Project reservation and owner-only storage contract."""

import hashlib
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from tests.contract.test_credentials import PASSWORD, captured_token
from tests.fixtures.client import AsyncTestClient


async def owner_token(client: AsyncTestClient, engine: Engine) -> str:
    """Create/verify a test owner through the public lifecycle and return its private bearer."""
    email = f"owner-{uuid4().hex}@example.com"
    await client.post(
        "/v1/account/register", json={"email": email, "password": PASSWORD}
    )
    await client.post(
        "/v1/account/verify",
        json={"token": await captured_token(client, engine, email)},
    )
    return (
        await client.post(
            "/internal/auth/credentials",
            json={"email": email, "password": PASSWORD, "source_id": "fixture"},
        )
    ).json()["session_token"]


@pytest.mark.anyio
async def test_reservation_is_idempotent_and_not_a_draft(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Required metadata is exact, retry keys are stable, and incomplete projects stay hidden."""
    token = await owner_token(account_client, initialized_database)
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": str(uuid4())}
    payload = {
        "title": "The Age of Empires",
        "description": "A story",
        "duration_seconds": "123.4567890123456789",
        "language": "Spanish",
        "video_type": "mixed",
        "image": {
            "filename": "reference.png",
            "size_bytes": 4,
            "sha256": hashlib.sha256(b"data").hexdigest(),
        },
    }
    first = await account_client.post(
        "/v1/project-attempts", headers=headers, json=payload
    )
    assert first.status_code == 201
    retry = await account_client.post(
        "/v1/project-attempts", headers=headers, json=payload
    )
    assert (
        retry.status_code == 200
        and retry.json()["project_id"] == first.json()["project_id"]
    )
    assert (await account_client.get("/v1/projects", headers=headers)).json()[
        "items"
    ] == []
    assert (
        await account_client.post(
            "/v1/project-attempts",
            headers=headers,
            json={**payload, "title": "Changed"},
        )
    ).status_code == 409
    assert (
        await account_client.post(
            "/v1/project-attempts",
            headers=headers,
            json={**payload, "bucket_name": "other"},
        )
    ).status_code == 422
    for invalid in ["0", "-1", "NaN", "Infinity"]:
        assert (
            await account_client.post(
                "/v1/project-attempts",
                headers=headers,
                json={**payload, "duration_seconds": invalid},
            )
        ).status_code == 422
    other = await owner_token(account_client, initialized_database)
    assert (
        await account_client.get(
            "/v1/project-attempts/" + first.json()["attempt_id"],
            headers={"Authorization": "Bearer " + other},
        )
    ).status_code == 404
