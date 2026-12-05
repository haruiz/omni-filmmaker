"""Exercise provider preview validation without external image generation."""

import base64
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.providers import image_generation


@pytest.mark.anyio
async def test_generated_preview_uses_documented_model_and_validates_bytes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One user request yields one validated preview with no SDK retry policy."""
    data = Path("tests/fixtures/reference.png").read_bytes()
    create = Mock(
        return_value=SimpleNamespace(
            output_image=SimpleNamespace(data=base64.b64encode(data).decode())
        )
    )
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    client.interactions = SimpleNamespace(
        create=create, sdk_configuration=SimpleNamespace(retry_config="default")
    )
    monkeypatch.setattr(image_generation.genai, "Client", lambda **_: client)
    result = await image_generation.ImageGeneration(
        "gemini-3.1-flash-image", "fixture"
    ).generate("A blue garden")
    create.assert_called_once_with(
        model="gemini-3.1-flash-image", input="A blue garden"
    )
    assert base64.b64decode(result["data"]) == data
    assert result["content_type"] == "image/png"
    assert client.interactions.sdk_configuration.retry_config is None


@pytest.mark.anyio
async def test_missing_image_is_actionable_without_raw_provider_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A text-only/refused response is not mistaken for a usable image."""
    client = Mock()
    client.__enter__ = Mock(return_value=client)
    client.__exit__ = Mock(return_value=False)
    client.interactions = SimpleNamespace(
        create=Mock(return_value=SimpleNamespace(output_image=None)),
        sdk_configuration=SimpleNamespace(retry_config=None),
    )
    monkeypatch.setattr(image_generation.genai, "Client", lambda **_: client)
    with pytest.raises(ApplicationError, match="did not return an image"):
        await image_generation.ImageGeneration("fixture", "fixture").generate(
            "A garden"
        )
