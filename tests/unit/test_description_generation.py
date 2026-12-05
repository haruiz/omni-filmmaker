"""Validate description drafts without paid Google calls."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.providers import description_generation


@pytest.mark.anyio
@pytest.mark.parametrize("draft", [" A robot plants a garden. ", "", "x" * 2001])
async def test_description_output_is_bounded(
    monkeypatch: pytest.MonkeyPatch, draft: str
) -> None:
    """Accept useful text but reject empty and oversized output without retries."""
    client = MagicMock()
    client.__enter__.return_value = client
    client.models.generate_content.return_value = SimpleNamespace(text=draft)
    factory = MagicMock(return_value=client)
    monkeypatch.setattr(description_generation.genai, "Client", factory)
    provider = description_generation.DescriptionGeneration("gemini-flash-latest", "test")
    if draft.strip() and len(draft.strip()) <= 2000:
        assert await provider.generate("robot garden") == draft.strip()
    else:
        with pytest.raises(ApplicationError, match="usable description"):
            await provider.generate("robot garden")
    client.models.generate_content.assert_called_once()
    assert client.models.generate_content.call_args.kwargs["contents"] == "robot garden"
    assert factory.call_args.kwargs["http_options"]["retry_options"]["attempts"] == 1


@pytest.mark.anyio
async def test_provider_failure_hides_payload(monkeypatch: pytest.MonkeyPatch) -> None:
    """Errors preserve the user's text and never expose provider internals."""
    client = MagicMock()
    client.__enter__.return_value = client
    client.models.generate_content.side_effect = RuntimeError("secret provider payload")
    monkeypatch.setattr(description_generation.genai, "Client", lambda **_: client)
    with pytest.raises(ApplicationError, match="Your description has not changed") as caught:
        await description_generation.DescriptionGeneration("flash", "test").generate("idea")
    assert "secret" not in str(caught.value)
