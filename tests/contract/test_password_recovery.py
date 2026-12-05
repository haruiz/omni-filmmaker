"""Password recovery atomicity and challenge contracts."""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from tests.contract.test_credentials import PASSWORD, captured_token
from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeClock
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_reset_revokes_all_sessions_and_single_consumption(
    account_client: AsyncTestClient, initialized_database: Engine, clock: FakeClock
) -> None:
    """Only one concurrent reset succeeds; prior sessions and password stop working."""
    client = account_client
    old = await owner_token(client, initialized_database)
    email = (
        await client.get("/v1/me", headers={"Authorization": "Bearer " + old})
    ).json()["email"]
    clock.advance(1)
    assert (
        await client.post("/v1/account/password/forgot", json={"email": email})
    ).status_code == 202
    proof = await captured_token(client, initialized_database, email)
    payload = {"token": proof, "password": "a replacement long password"}
    assert (
        await client.post(
            "/v1/account/password/reset", json={**payload, "password": "short"}
        )
    ).status_code == 422

    async def reset_once(_: int) -> int:
        """Run one concurrent request and return its result."""
        return (
            await client.post("/v1/account/password/reset", json=payload)
        ).status_code

    statuses = list(await asyncio.gather(*(reset_once(_item) for _item in range(2))))
    assert sorted(statuses) == [204, 400]
    assert (
        await client.get("/v1/me", headers={"Authorization": "Bearer " + old})
    ).status_code == 401
    login = {"email": email, "password": PASSWORD, "source_id": "reset-test"}
    assert (
        await client.post("/internal/auth/credentials", json=login)
    ).status_code == 401
    assert (
        await client.post(
            "/internal/auth/credentials",
            json={**login, "password": payload["password"]},
        )
    ).status_code == 200


@pytest.mark.anyio
async def test_reset_expiry_and_generic_unknown(
    account_client: AsyncTestClient, initialized_database: Engine, clock: FakeClock
) -> None:
    """Unknown requests stay generic and the reset deadline is exactly thirty minutes."""
    client = account_client
    old = await owner_token(client, initialized_database)
    email = (
        await client.get("/v1/me", headers={"Authorization": "Bearer " + old})
    ).json()["email"]
    clock.advance(1)
    known = await client.post("/v1/account/password/forgot", json={"email": email})
    unknown = await client.post(
        "/v1/account/password/forgot", json={"email": "nobody@example.com"}
    )
    assert (
        known.status_code == unknown.status_code == 202
        and known.json() == unknown.json()
    )
    token = await captured_token(client, initialized_database, email)
    clock.advance(1800)
    assert (
        await client.post(
            "/v1/account/password/reset", json={"token": token, "password": PASSWORD}
        )
    ).status_code == 400


@pytest.mark.anyio
async def test_provider_only_reset_queues_no_mail_and_shared_budget(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Provider-only recovery stays generic and shares the verification delivery budget."""
    from sqlalchemy import text

    client = account_client
    email = "provider-recovery@example.com"
    assert (
        await client.post(
            "/internal/auth/provider",
            json={
                "provider": "google",
                "subject": "recovery-fixture",
                "email": email,
                "email_verified": True,
            },
        )
    ).status_code == 200
    for _ in range(3):
        assert (
            await client.post("/v1/account/password/forgot", json={"email": email})
        ).status_code == 202
    limited = await client.post(
        "/v1/account/verification/resend", json={"email": email}
    )
    assert limited.status_code == 429 and int(limited.headers["Retry-After"]) <= 3600
    async with initialized_database.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM mail_outbox")) == 0
