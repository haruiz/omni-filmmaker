"""Disposable PostgreSQL fixtures; no production schema is created or dropped."""

import os
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine as Engine
from sqlalchemy.ext.asyncio import create_async_engine

from tests.fixtures.adapters import FakeClock, FakeMail, FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.fixture
def clock() -> FakeClock:
    """Return a fresh controllable clock."""
    return FakeClock()


@pytest.fixture
def mail() -> FakeMail:
    """Return a fresh capture-only mail adapter."""
    return FakeMail()


@pytest.fixture
def storage() -> FakeStorage:
    """Return an empty generation-aware storage adapter."""
    return FakeStorage()


@pytest.fixture
async def database_engine(anyio_backend: str) -> AsyncIterator[Engine]:
    """Yield an isolated PostgreSQL schema and drop only that schema afterward.

    Requires explicit TEST_DATABASE_URL pointing to a disposable database. Never falls back
    to DATABASE_URL, never prints credentials, and never substitutes SQLite.
    """
    url = os.environ.get("TEST_DATABASE_URL")
    if not url or not url.startswith("postgresql+psycopg://"):
        pytest.fail("Set TEST_DATABASE_URL to a disposable PostgreSQL Psycopg database")
    schema = "test_" + uuid4().hex
    admin = create_async_engine(url)
    async with admin.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    engine = create_async_engine(
        url, connect_args={"options": f"-csearch_path={schema}"}
    )
    try:
        yield engine
    finally:
        await engine.dispose()
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


@pytest.fixture
async def initialized_database(database_engine: Engine) -> Engine:
    """Return database_engine after creating current model tables in its isolated schema."""
    from omni_filmmaker.infrastructure.persistence.database import create_schema

    await create_schema(database_engine)
    return database_engine


@pytest.fixture
async def account_client(
    initialized_database: Engine, clock: FakeClock
) -> AsyncIterator[AsyncTestClient]:
    """Yield an app client using the initialized database and injected deterministic clock."""
    from cryptography.fernet import Fernet

    from omni_filmmaker.infrastructure.settings import Settings
    from omni_filmmaker.main import create_app

    settings = Settings(
        _env_file=None,
        database_url="postgresql+psycopg://test@localhost/test",
        gcs_bucket_name="omni-test",
        app_origin="http://localhost:3000",
        internal_api_secret="s" * 32,
        token_hash_key="k" * 32,
        outbox_encryption_key=Fernet.generate_key().decode(),
        smtp_host="localhost",
        smtp_from="test@example.com",
    )
    async with AsyncTestClient(
        create_app(settings), headers={"X-Service-Token": "s" * 32}
    ) as client:
        resources = client.app.state.resources
        await resources.engine.dispose()
        resources.engine, resources.clock = (initialized_database, clock)
        yield client


@pytest.fixture
def anyio_backend() -> str:
    """Run async fixtures and HTTP requests on the asyncio PostgreSQL driver backend."""
    return "asyncio"
