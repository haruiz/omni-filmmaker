"""Command-line helpers for Omni Filmmaker."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

load_dotenv()

app = typer.Typer(
    help="Run Omni Filmmaker agents with the ADK web UI.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """Run the Omni Filmmaker command group."""


@app.command(
    context_settings={
        "allow_extra_args": True,
        "ignore_unknown_options": True,
    }
)
def run(
    ctx: typer.Context,
    host: Annotated[
        str,
        typer.Option("--host", help="Host passed to adk web."),
    ] = "127.0.0.1",
    port: Annotated[
        int | None,
        typer.Option("--port", "-p", help="Port passed to adk web."),
    ] = None,
    reload_agents: Annotated[
        bool,
        typer.Option(
            "--reload-agents/--no-reload-agents",
            help="Enable ADK live reload for agent changes.",
        ),
    ] = True,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Enable verbose ADK logging."),
    ] = False,
    session_service_uri: Annotated[
        str,
        typer.Option(
            "--session-service-uri",
            help="Session service URI passed to adk web.",
        ),
    ] = "memory://session-service",
    reload: Annotated[
        bool,
        typer.Option(
            "--reload/--no-reload",
            help="Enable auto reload for the server.",
        ),
    ] = True,
) -> None:
    """Start ``adk web`` using this project's agents folder.

    Args:
        ctx: Typer context containing any additional ADK web flags.
        host: Host interface for the ADK web server.
        port: Optional port for the ADK web server.
        reload_agents: Whether ADK should live-reload agent code changes.
        verbose: Whether ADK should emit verbose logs.
        session_service_uri: Session service URI passed to adk web.
        reload: Whether to enable auto reload for the server.

    Raises:
        typer.Exit: If the ``adk`` executable is unavailable or exits with a
            non-zero status.
    """
    adk_executable = shutil.which("adk")
    if adk_executable is None:
        typer.echo(
            "Could not find the 'adk' executable. Run this command through "
            "'uv run omni-filmmaker run' or install the project dependencies.",
            err=True,
        )
        raise typer.Exit(code=1)

    command = [
        adk_executable,
        "web",
        "--host",
        host,
    ]
    if port is not None:
        command.extend(["--port", str(port)])
    if reload:
        command.append("--reload")
    if reload_agents:
        command.append("--reload_agents")
    if verbose:
        command.append("--verbose")
    if session_service_uri:
        command.extend(["--session_service_uri", session_service_uri])

    command.extend(ctx.args)
    command.append(str(_agents_dir()))

    typer.echo(f"Running: {' '.join(command)}")
    result = subprocess.run(command, check=False)
    if result.returncode:
        raise typer.Exit(code=result.returncode)


def _agents_dir() -> Path:
    """Return the ADK agents directory for this project.

    Returns:
        Absolute path to ``src/omni_filmmaker/agents``.
    """
    return Path(__file__).resolve().parent / "agents"
