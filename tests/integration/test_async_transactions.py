"""Native async transaction commit, cancellation rollback, and pool cleanup contracts."""

import asyncio

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from omni_filmmaker.infrastructure.persistence.database import (
    create_schema,
    transaction,
)
from omni_filmmaker.infrastructure.persistence.models.accounts import UserRecord
from tests.fixtures.adapters import FakeClock


@pytest.mark.anyio
async def test_cancellation_rolls_back_and_releases_connection(
    initialized_database: AsyncEngine,
    clock: FakeClock,
) -> None:
    """Cancel a flushed write and prove the session rolls back and returns its connection."""
    flushed = asyncio.Event()

    async def pending_write() -> None:
        """Flush an uncommitted account and wait for cancellation inside its transaction."""
        async with transaction(initialized_database) as session:
            session.add(
                UserRecord(
                    email_normalized="cancel@example.test",
                    created_at=clock.now(),
                    updated_at=clock.now(),
                )
            )
            await session.flush()
            flushed.set()
            await asyncio.Event().wait()

    task = asyncio.create_task(pending_write())
    try:
        await asyncio.wait_for(flushed.wait(), timeout=5)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    async with transaction(initialized_database) as session:
        assert (
            await session.scalar(
                select(UserRecord).where(
                    UserRecord.email_normalized == "cancel@example.test"
                )
            )
            is None
        )
        session.add(
            UserRecord(
                email_normalized="commit@example.test",
                created_at=clock.now(),
                updated_at=clock.now(),
            )
        )
    # Reinitialization creates no duplicate tables and preserves committed data.
    await create_schema(initialized_database)
    async with transaction(initialized_database) as session:
        assert (
            await session.scalar(
                select(UserRecord).where(
                    UserRecord.email_normalized == "commit@example.test"
                )
            )
            is not None
        )
    assert isinstance(initialized_database.sync_engine.pool, AsyncAdaptedQueuePool)
    assert initialized_database.sync_engine.pool.checkedout() == 0
