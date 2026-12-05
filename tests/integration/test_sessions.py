"""Prove sessions, schema constraints and public filtering on real PostgreSQL."""

from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine as Engine
from sqlalchemy.ext.asyncio import AsyncSession as Session

from omni_filmmaker.application.use_cases.sessions import SessionService
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.identity.tokens import SecureTokens
from omni_filmmaker.infrastructure.persistence.models.accounts import (
    SessionRecord,
    UserRecord,
)
from omni_filmmaker.infrastructure.persistence.repositories.accounts import (
    AccountRepository,
)
from omni_filmmaker.infrastructure.settings import Settings
from omni_filmmaker.main import create_app
from tests.fixtures.adapters import FakeClock
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_session_expiry_revocation_and_public_projection(
    initialized_database: Engine, clock: FakeClock
) -> None:
    """Valid credentials reveal only public identity; expiry/revoke and forged service are denied."""
    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://test@localhost/test",
        gcs_bucket_name="omni-test",
        app_origin="http://localhost:3000",
        internal_api_secret="s" * 32,
        token_hash_key="k" * 32,
        outbox_encryption_key=Fernet.generate_key().decode(),
        smtp_host="localhost",
        smtp_from="test@example.test",
    )
    tokens = SecureTokens(b"k" * 32)
    user_id = uuid4()
    async with Session(initialized_database) as db, db.begin():
        db.add(
            UserRecord(
                id=user_id,
                email_normalized="owner@example.test",
                display_name="Owner",
                email_verified_at=clock.now(),
                password_hash="never-disclose",
                created_at=clock.now(),
                updated_at=clock.now(),
            )
        )
        await db.flush()
        service = SessionService(AccountRepository(db), tokens, clock)
        issued = await service.issue(user_id)
    async with AsyncTestClient(create_app(settings)) as client:
        res = client.app.state.resources
        await res.engine.dispose()
        res.engine, res.clock = (initialized_database, clock)
        headers = {
            "X-Service-Token": "s" * 32,
            "Authorization": f"Bearer {issued.token}",
        }
        response = await client.get("/v1/me", headers=headers)
        assert response.status_code == 200
        assert response.json() == {
            "id": str(user_id),
            "email": "owner@example.test",
            "name": "Owner",
        }
        assert response.headers["Cache-Control"] == "private, no-store"
        assert (
            "never-disclose" not in response.text and issued.token not in response.text
        )
        assert (
            await client.get("/v1/me", headers={**headers, "X-Service-Token": "forged"})
        ).status_code == 401
        assert (
            await client.get("/v1/me", headers={"X-Service-Token": "s" * 32})
        ).status_code == 401
        clock.advance(7 * 24 * 3600)
        assert (await client.get("/v1/me", headers=headers)).status_code == 401
        clock.advance(-7 * 24 * 3600)
        async with Session(initialized_database) as db, db.begin():
            service = SessionService(AccountRepository(db), tokens, clock)
            await service.revoke(issued.token)
            await service.revoke(issued.token)
        assert (await client.get("/v1/me", headers=headers)).status_code == 401


@pytest.mark.anyio
async def test_database_enforces_unique_email_and_absolute_expiry(
    initialized_database: Engine, clock: FakeClock
) -> None:
    """Bypassing application validation cannot duplicate email or extend expiry beyond seven days."""
    user_id = uuid4()
    async with Session(initialized_database) as db, db.begin():
        db.add(
            UserRecord(
                id=user_id,
                email_normalized="one@example.test",
                created_at=clock.now(),
                updated_at=clock.now(),
            )
        )
    with pytest.raises(IntegrityError):
        async with Session(initialized_database) as db, db.begin():
            db.add(
                UserRecord(
                    email_normalized="one@example.test",
                    created_at=clock.now(),
                    updated_at=clock.now(),
                )
            )
    with pytest.raises(IntegrityError):
        async with Session(initialized_database) as db, db.begin():
            db.add(
                SessionRecord(
                    user_id=user_id,
                    token_hash="digest",
                    issued_at=clock.now(),
                    expires_at=clock.now() + timedelta(days=8),
                )
            )
    with pytest.raises(ApplicationError):
        async with Session(initialized_database) as db:
            await SessionService(
                AccountRepository(db), SecureTokens(b"k" * 32), clock
            ).issue(user_id)
