"""Verify real PostgreSQL semantics in the isolated test schema."""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine as Engine


@pytest.mark.anyio
async def test_postgres_fixture(database_engine: Engine) -> None:
    """The disposable connection uses PostgreSQL 17+ and an isolated schema."""
    async with database_engine.connect() as connection:
        assert int(await connection.scalar(text("SHOW server_version_num"))) >= 170000
        assert (await connection.scalar(text("SELECT current_schema() "))).startswith(
            "test_"
        )
