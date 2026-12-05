"""Prevent inward imports from gaining framework dependencies."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src/omni_filmmaker"


def test_domain_application_import_direction() -> None:
    """Domain/application modules must not import concrete adapters or frameworks."""
    forbidden = {"fastapi", "sqlmodel", "sqlalchemy", "pydantic", "google", "httpx"}
    for layer in ("domain", "application"):
        for path in (ROOT / layer).rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                modules = (
                    [node.module or ""]
                    if isinstance(node, ast.ImportFrom)
                    else [alias.name for alias in node.names]
                    if isinstance(node, ast.Import)
                    else []
                )
                for module in modules:
                    assert module.split(".")[0] not in forbidden, (path, module)
                    assert not any(
                        f"omni_filmmaker.{outer}" in module
                        for outer in ("infrastructure", "api", "bootstrap", "main")
                    ), (path, module)
                    if layer == "domain":
                        assert "omni_filmmaker.application" not in module
