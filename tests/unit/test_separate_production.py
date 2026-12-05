"""Separate-video completion never invokes automatic movie assembly."""

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from omni_filmmaker.application.use_cases.assemble_production import assemble_production


@pytest.mark.anyio
async def test_separate_completion_publishes_manifest_without_combining(tmp_path: Path) -> None:
    """A separate production records its clips and becomes Ready without a movie."""
    repo, media, storage = AsyncMock(), AsyncMock(), AsyncMock()
    context = Mock(attempt_id="attempt")
    await assemble_production(repo, media, storage, context, (), tmp_path, Decimal(9),
                              "bucket", "root/", [{"duration_text": "4"}, {"duration_text": "5"}], [], combine=False)
    media.assemble.assert_not_called()
    storage.upload.assert_awaited_once_with(tmp_path / "manifest.json", "bucket", "root/manifest.json", "application/json")
    manifest = json.loads((tmp_path / "manifest.json").read_text())
    assert manifest["movie"] is None
    assert manifest["duration_text"] == "9"
    repo.finalize.assert_awaited_once_with(context)
