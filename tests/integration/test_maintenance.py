"""Worker entrypoint and sanitized deadline monitoring contracts."""

from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

from omni_filmmaker.infrastructure.observability import maintenance_metrics
from omni_filmmaker.workers import maintenance
from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeClock, FakeStorage
from tests.fixtures.client import AsyncTestClient


@pytest.mark.anyio
async def test_once_worker_erases_consumed_mail_without_delivery(
    account_client: AsyncTestClient,
    initialized_database: Engine,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The actual --once entrypoint processes consumed proofs and emits no personal data."""
    await owner_token(account_client, initialized_database)
    resources = account_client.app.state.resources
    resources.storage = FakeStorage()
    monkeypatch.setattr(maintenance, "Resources", lambda settings: resources)
    monkeypatch.setattr(maintenance, "get_settings", lambda: resources.settings)
    monkeypatch.setattr("sys.argv", ["maintenance", "--once"])
    await maintenance.run()
    async with initialized_database.connect() as connection:
        assert (
            await connection.scalar(
                text(
                    "SELECT count(*) FROM mail_outbox WHERE encrypted_payload IS NOT NULL"
                )
            )
            == 0
        )
    assert "@example.com" not in caplog.text
    assert (
        await maintenance_metrics(initialized_database, clock.now() + timedelta(days=1))
    )["orphan_age_seconds"] == 0
