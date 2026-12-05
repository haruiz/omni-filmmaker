"""Async HTTP test client that runs FastAPI lifespan on the test's event loop."""

from contextlib import AsyncExitStack
from types import TracebackType
from typing import Self

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient


class AsyncTestClient(AsyncClient):
    """Manage app startup and shutdown alongside an in-process HTTP client.

    Args:
        app: Test application with its production lifespan.
        headers: Optional default request headers.
    """

    def __init__(self, app: FastAPI, headers: dict[str, str] | None = None) -> None:
        self.app = app
        self.stack = AsyncExitStack()
        super().__init__(
            transport=ASGITransport(app=app),
            base_url="http://testserver",
            headers=headers,
        )

    async def __aenter__(self) -> Self:
        """Start the application and return this client on the current event loop."""
        await self.stack.enter_async_context(self.app.router.lifespan_context(self.app))
        try:
            await super().__aenter__()
        except BaseException:
            await self.stack.aclose()
            raise
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_value: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        """Close HTTP resources and lifespan, forwarding the context's exception details."""
        try:
            await super().__aexit__(exc_type, exc_value, traceback)
        finally:
            await self.stack.__aexit__(exc_type, exc_value, traceback)
