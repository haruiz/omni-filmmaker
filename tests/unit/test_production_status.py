"""Credential and cleanup regression coverage without contacting Google."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from omni_filmmaker.infrastructure.providers import production_status


@pytest.mark.anyio
async def test_missing_key_does_not_construct_partial_client(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing credentials cannot trigger the SDK partial-initialization destructor."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    factory = MagicMock()
    monkeypatch.setattr(production_status.genai, "Client", factory)
    assert await production_status.ProductionStatus().observe("operation") is None
    factory.assert_not_called()


@pytest.mark.anyio
async def test_explicit_settings_key_and_async_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    """A key read from settings reaches the SDK and owned transports close."""
    client = MagicMock()
    client.interactions.get = AsyncMock(return_value=SimpleNamespace(id="operation", status="completed"))
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=client)
    context.__aexit__ = AsyncMock(return_value=False)
    factory = MagicMock(return_value=SimpleNamespace(aio=context))
    monkeypatch.setattr(production_status.genai, "Client", factory)
    observation = await production_status.ProductionStatus("fixture-key").observe("operation")
    assert observation and observation.status == "completed"
    assert factory.call_args.kwargs["api_key"] == "fixture-key"
    context.__aexit__.assert_awaited_once()
