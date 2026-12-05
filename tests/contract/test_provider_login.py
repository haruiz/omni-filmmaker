"""Provider-subject stability and identity collision contracts."""

import asyncio

import pytest

from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_provider_identity_stable_and_email_collision_denied(
    account_client: AsyncTestClient,
) -> None:
    """Subject identifies returning users, while matching email never links a new identity."""
    payload = {
        "provider": "google",
        "subject": "google-one",
        "email": "one@example.com",
        "email_verified": True,
        "name": "One",
    }
    first = await account_client.post("/internal/auth/provider", json=payload)
    assert first.status_code == 200
    repeat = await account_client.post(
        "/internal/auth/provider",
        json={**payload, "email": None, "email_verified": False},
    )
    assert repeat.status_code == 200
    assert repeat.json()["user"]["id"] == first.json()["user"]["id"]
    collision = await account_client.post(
        "/internal/auth/provider",
        json={**payload, "provider": "github", "subject": "github-one"},
    )
    assert collision.status_code == 409
    assert (
        await account_client.post(
            "/internal/auth/provider",
            json={
                **payload,
                "subject": "new",
                "email": "new@example.com",
                "email_verified": False,
            },
        )
    ).status_code == 403
    assert (
        await account_client.post(
            "/internal/auth/provider",
            json=payload,
            headers={"X-Service-Token": "forged"},
        )
    ).status_code == 401


@pytest.mark.anyio
async def test_concurrent_provider_callbacks_resolve_one_identity(
    account_client: AsyncTestClient,
) -> None:
    """Parallel callbacks for the same provider subject issue sessions for the same account."""

    async def callback(_: int) -> str:
        """Send a trusted fixture callback and return its resolved user ID."""
        response = await account_client.post(
            "/internal/auth/provider",
            json={
                "provider": "github",
                "subject": "same",
                "email": "same@example.com",
                "email_verified": True,
                "name": None,
            },
        )
        assert response.status_code == 200
        return response.json()["user"]["id"]

    ids = list(await asyncio.gather(*(callback(_item) for _item in range(2))))
    assert ids[0] == ids[1]
