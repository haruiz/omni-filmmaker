"""Check entry-point metadata in fresh processes without fixture model imports."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    "module",
    ["omni_filmmaker.workers.production", "omni_filmmaker.runtime.production"],
)
def test_production_entrypoint_resolves_foreign_keys(module: str) -> None:
    """Verify module registers all foreign-key targets without database initialization."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import {module}\n"
            "from omni_filmmaker.infrastructure.persistence.models import Base\n"
            "assert 'production_dispatches' in Base.metadata.tables\n"
            "for table in Base.metadata.tables.values():\n"
            "    for foreign_key in table.foreign_keys:\n"
            "        assert foreign_key.column is not None\n",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr
