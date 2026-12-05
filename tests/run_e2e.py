"""Launch isolated API/Next.js services and run the real NextAuth browser tests."""

import asyncio
import os
import secrets
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import create_async_engine

from omni_filmmaker.infrastructure.persistence.database import create_schema

ROOT = Path(__file__).resolve().parents[1]


async def run() -> int:
    """Run browser checks against a unique disposable schema and clean up every owned process."""
    url = os.environ["TEST_DATABASE_URL"]
    admin = create_async_engine(url)
    schema = "e2e_" + uuid4().hex
    async with admin.begin() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped = (
        make_url(url)
        .update_query_dict({"options": f"-csearch_path={schema}"})
        .render_as_string(hide_password=False)
    )
    env = dict(
        os.environ,
        DATABASE_URL=scoped,
        TEST_DATABASE_URL=scoped,
        GCS_BUCKET_NAME="omni-e2e-fixture",
        APP_ORIGIN="http://localhost:3107",
        NEXTAUTH_URL="http://localhost:3107",
        INTERNAL_API_URL="http://127.0.0.1:8107",
        INTERNAL_API_SECRET=secrets.token_urlsafe(32),
        NEXTAUTH_SECRET=secrets.token_urlsafe(32),
        TOKEN_HASH_KEY=secrets.token_urlsafe(32),
        OUTBOX_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        SMTP_HOST="localhost",
        SMTP_PORT="1025",
        SMTP_FROM="test@example.com",
        SMTP_USER="",
        SMTP_PASSWORD="",
        SMTP_STARTTLS="false",
        GOOGLE_CLIENT_ID="fixture",
        GOOGLE_CLIENT_SECRET="fixture",
        GITHUB_CLIENT_ID="fixture",
        GITHUB_CLIENT_SECRET="fixture",
        E2E_BASE_URL="http://localhost:3107",
        TRUST_INGRESS_CLIENT_IP="false",
        PRODUCTION_RUNTIME_SERVICE_TOKEN=secrets.token_urlsafe(32),
        ADK_SESSION_DATABASE_URL="postgresql+psycopg://fixture@localhost/unused_controlled_runtime",
    )
    processes: list[subprocess.Popen] = []
    log_path = Path("/private/tmp/omni-auth-e2e.log")
    try:
        engine = create_async_engine(scoped)
        try:
            await create_schema(engine)
        finally:
            await engine.dispose()
        with await asyncio.to_thread(log_path.open, "w") as log:
            processes.append(
                await asyncio.to_thread(
                    subprocess.Popen,
                    [
                        str(ROOT / ".venv/bin/python"),
                        "-m",
                        "uvicorn",
                        "tests.e2e_api:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        "8107",
                        "--no-access-log",
                    ],
                    cwd=ROOT,
                    env=env,
                    stdout=log,
                    stderr=log,
                )
            )
            processes.append(
                await asyncio.to_thread(
                    subprocess.Popen,
                    [
                        "node",
                        str(ROOT / "ui/node_modules/next/dist/bin/next"),
                        "start",
                        "-p",
                        "3107",
                    ],
                    cwd=ROOT / "ui",
                    env=env,
                    stdout=log,
                    stderr=log,
                )
            )
            for _ in range(100):
                try:
                    if (
                        await asyncio.to_thread(
                            httpx.get, "http://localhost:3107/login", timeout=2
                        )
                    ).status_code == 200 and (
                        await asyncio.to_thread(
                            httpx.get, "http://127.0.0.1:8107/v1/me", timeout=2
                        )
                    ).status_code == 401:
                        break
                except httpx.HTTPError:
                    pass
                if any(process.poll() is not None for process in processes):
                    raise RuntimeError(f"Test service exited; inspect {log_path}")
                await asyncio.sleep(0.2)
            else:
                raise RuntimeError(
                    f"Test services did not become ready; inspect {log_path}"
                )
            return await asyncio.to_thread(
                subprocess.call,
                [
                    "node",
                    str(ROOT / "ui/node_modules/@playwright/test/cli.js"),
                    "test",
                    *sys.argv[1:],
                ],
                cwd=ROOT / "ui",
                env=env,
            )
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            try:
                await asyncio.to_thread(process.wait, timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                await asyncio.to_thread(process.wait)
        async with admin.begin() as connection:
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        await admin.dispose()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
