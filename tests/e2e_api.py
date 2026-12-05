"""Test-only composition root; never referenced by the production entry point."""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI

from omni_filmmaker.main import create_app
from tests.fixtures.adapters import FakeStorage


class PlaybackFixtureStorage(FakeStorage):
    """Serve only generated local fixture bytes through the actual authorized range API."""

    def read_range(self, bucket: str, key: str, generation: int, start: int, end: int) -> bytes:
        """Read known fixture media for seeded production assets."""
        name = "movie.mp4" if key.endswith("movie.mp4") else "chunk.mp4"
        path = Path("/private/tmp/omni-production-e2e-media") / name
        with path.open("rb") as stream:
            stream.seek(start)
            return stream.read(end - start + 1)


app = create_app()
production_lifespan = app.router.lifespan_context


@asynccontextmanager
async def fixture_lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Use a controlled storage adapter while retaining real auth, API and PostgreSQL behavior."""
    async with production_lifespan(application):
        application.state.resources.storage = PlaybackFixtureStorage()
        from omni_filmmaker.api.routers import production as routes
        from omni_filmmaker.infrastructure.jobs.production_queue import (
            ProductionQueue,
        )
        from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
            now_utc,
        )
        from omni_filmmaker.infrastructure.settings import ProductionSettings
        from omni_filmmaker.workers import production as worker
        from tests.fixtures.production_runtime.browser import browser_runtime

        resources = application.state.resources
        routes.ADKRuntime = worker.ADKRuntime = browser_runtime(resources.engine)
        settings = ProductionSettings()
        queue = ProductionQueue(resources.engine)
        async def consume() -> None:
            """Run controlled browser jobs independently of requests, just like the worker."""
            while True:
                lease = await queue.claim("browser-fixture", now_utc(), kinds=("start", "resume"))
                if lease:
                    await worker.execute(resources, settings, lease)
                await asyncio.sleep(0.1)
        task = asyncio.create_task(consume())
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


app.router.lifespan_context = fixture_lifespan
