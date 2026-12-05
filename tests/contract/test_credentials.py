"""Account lifecycle contracts backed by disposable PostgreSQL."""

import asyncio
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from tests.fixtures.adapters import FakeClock
from tests.fixtures.client import AsyncTestClient

PASSWORD = "a long test password"


async def captured_token(
    client: AsyncTestClient, engine: Engine, email: str | None = None
) -> str:
    """Decrypt the test-only outbox record to extract a verification token."""
    async with engine.connect() as connection:
        encrypted = await connection.scalar(
            text(
                "SELECT o.encrypted_payload FROM mail_outbox o JOIN account_challenges c ON c.id=o.challenge_id JOIN users u ON u.id=c.user_id WHERE (CAST(:email AS text) IS NULL OR u.email_normalized=:email) ORDER BY o.created_at DESC LIMIT 1"
            ),
            {"email": email},
        )
    key = client.app.state.resources.settings.outbox_encryption_key.get_secret_value().encode()
    payload = json.loads(Fernet(key).decrypt(encrypted.encode()))
    return parse_qs(urlsplit(payload["url"]).query)["token"][0]


@pytest.mark.anyio
async def test_register_verify_login_single_use(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Registration is generic, verification gates login, and consumed tokens cannot replay."""
    client = account_client
    payload = {"email": "  Movie@Example.com  ", "password": PASSWORD}
    response = await client.post("/v1/account/register", json=payload)
    assert response.status_code == 202
    duplicate = await client.post("/v1/account/register", json=payload)
    assert duplicate.status_code == 202 and duplicate.json() == response.json()
    credentials = {
        "email": "movie@example.com",
        "password": PASSWORD,
        "source_id": "fixture",
    }
    assert (
        await client.post("/internal/auth/credentials", json=credentials)
    ).status_code == 401
    token = await captured_token(client, initialized_database)
    assert (
        await client.post("/v1/account/verify", json={"token": token})
    ).status_code == 204
    assert (
        await client.post("/v1/account/verify", json={"token": token})
    ).status_code == 400
    response = await client.post("/internal/auth/credentials", json=credentials)
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "movie@example.com"
    assert "password" not in response.text
    assert (
        await client.get(
            "/v1/me",
            headers={"Authorization": "Bearer " + response.json()["session_token"]},
        )
    ).status_code == 200


@pytest.mark.anyio
async def test_expired_challenge_and_persistent_throttle(
    account_client: AsyncTestClient, initialized_database: Engine, clock: FakeClock
) -> None:
    """Expired verification is refused and five failures lock the pair until the window ends."""
    client = account_client
    assert (
        await client.post(
            "/v1/account/register",
            json={"email": "one@example.com", "password": PASSWORD},
        )
    ).status_code == 202
    token = await captured_token(client, initialized_database)
    clock.advance(24 * 3600)
    assert (
        await client.post("/v1/account/verify", json={"token": token})
    ).status_code == 400
    credentials = {
        "email": "unknown@example.com",
        "password": PASSWORD,
        "source_id": "fixture",
    }
    for _ in range(5):
        assert (
            await client.post("/internal/auth/credentials", json=credentials)
        ).status_code == 401
    response = await client.post("/internal/auth/credentials", json=credentials)
    assert response.status_code == 429 and "Retry-After" in response.headers
    clock.advance(15 * 60)
    assert (
        await client.post("/internal/auth/credentials", json=credentials)
    ).status_code == 401


@pytest.mark.anyio
async def test_concurrent_registration_and_mail_budget(
    account_client: AsyncTestClient, initialized_database: Engine
) -> None:
    """Concurrent same-email registration creates one identity and bounded email delivery."""

    async def register(_: int) -> int:
        """Submit one parallel request and return its HTTP status."""
        return (
            await account_client.post(
                "/v1/account/register",
                json={"email": "same@example.com", "password": PASSWORD},
            )
        ).status_code

    assert list(await asyncio.gather(*(register(_item) for _item in range(2)))) == [
        202,
        202,
    ]
    async with initialized_database.connect() as connection:
        assert await connection.scalar(text("SELECT count(*) FROM users")) == 1
        assert (
            await connection.scalar(text("SELECT count(*) FROM sign_in_identities"))
            == 1
        )
    for _ in range(3):
        await account_client.post(
            "/v1/account/verification/resend", json={"email": "same@example.com"}
        )
    assert (
        await account_client.post(
            "/v1/account/verification/resend", json={"email": "same@example.com"}
        )
    ).status_code == 429


@pytest.mark.anyio
async def test_outbox_capture_and_erasure(
    account_client: AsyncTestClient, initialized_database: Engine, clock: FakeClock
) -> None:
    """The worker delivers captured mail once and erases its transient encrypted payload."""
    from omni_filmmaker.infrastructure.mail.outbox import deliver_one
    from tests.fixtures.adapters import FakeMail

    await account_client.post(
        "/v1/account/register", json={"email": "mail@example.com", "password": PASSWORD}
    )
    key = account_client.app.state.resources.settings.outbox_encryption_key.get_secret_value().encode()
    mail = FakeMail()
    assert await deliver_one(initialized_database, Fernet(key), mail, clock)
    assert len(mail.messages) == 1
    assert not await deliver_one(initialized_database, Fernet(key), mail, clock)
    async with initialized_database.connect() as connection:
        assert (
            await connection.scalar(text("SELECT encrypted_payload FROM mail_outbox"))
            is None
        )
        assert await connection.scalar(text("SELECT state FROM mail_outbox")) == "sent"
