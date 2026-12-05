"""Async SQLAlchemy lifecycle and schema creation for disposable PostgreSQL databases."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from omni_filmmaker.infrastructure.persistence.models import Base
# Register every mapping in each process, including workers that never create schema.
from omni_filmmaker.infrastructure.persistence.models import (  # noqa: F401
    accounts,
    challenges,
    production,
    projects,
)
from omni_filmmaker.infrastructure.settings import Settings, get_settings


def build_engine(settings: Settings) -> AsyncEngine:
    """Return an async engine for settings without connecting or creating tables."""
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
    )


@asynccontextmanager
async def transaction(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """Yield a new session on engine; commit success, roll back failure, and close it."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory.begin() as session:
        yield session


async def create_schema(engine: AsyncEngine) -> None:
    """Create missing model tables in engine's database; recreate it after model changes.

    Existing tables and data are never dropped or altered by this initializer.
    """
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)


async def initialize() -> None:
    """Initialize the configured database and dispose its engine on success or failure."""
    engine = build_engine(get_settings())
    try:
        await create_schema(engine)
    finally:
        await engine.dispose()


def main() -> None:
    """Run schema initialization in the CLI's event loop."""
    asyncio.run(initialize())


if __name__ == "__main__":
    main()
