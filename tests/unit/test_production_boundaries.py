"""Production layer direction and production/CLI separation regression checks."""

import ast
from pathlib import Path


def test_domain_and_application_do_not_import_outer_adapters() -> None:
    """Pure values and use cases cannot import ADK, HTTP, ORM or concrete infrastructure."""
    root = Path("src/omni_filmmaker")
    paths = (
        list((root / "domain/production").glob("*.py"))
        + list((root / "application/ports").glob("production*.py"))
        + list((root / "application/use_cases").glob("*production*.py"))
    )
    assert paths
    for path in paths:
        for node in ast.walk(ast.parse(path.read_text())):
            names = (
                [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else []
            )
            assert not any(
                name.startswith(
                    (
                        "sqlalchemy",
                        "fastapi",
                        "httpx",
                        "google.adk",
                        "omni_filmmaker.infrastructure",
                        "omni_filmmaker.runtime",
                    )
                )
                for name in names
            ), str(path)


def test_legacy_cli_wrappers_remain_available() -> None:
    """Existing entry functions remain while project generation takes a guarded route."""
    root = Path("src/omni_filmmaker/agents")
    tools = ast.parse((root / "cinematography/tools.py").read_text())
    names = {
        node.name
        for node in tools.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    assert {"generate_videos_from_session", "generate_chunk_videos"} <= names
    source = (root / "production_tools.py").read_text()
    assert (
        "def combine_generated_videos(" in source
        and "authority.get() is not None" in source
    )


def test_attempt_workspaces_do_not_share_outputs() -> None:
    """Same-title projects cannot mix files; cleanup removes only each owned workspace."""
    from uuid import uuid4

    from omni_filmmaker.infrastructure.media.workspace import attempt_workspace

    with attempt_workspace(uuid4()) as first, attempt_workspace(uuid4()) as second:
        assert first != second
        (first / "movie.mp4").write_bytes(b"first")
        (second / "movie.mp4").write_bytes(b"second")
        assert (first / "movie.mp4").read_bytes() != (second / "movie.mp4").read_bytes()
    assert not first.exists() and not second.exists()
