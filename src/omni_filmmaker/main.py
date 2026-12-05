"""FastAPI composition with lazy startup and sanitized request logging."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from time import monotonic
from uuid import uuid4

from asyncer import asyncify
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.base import RequestResponseEndpoint

from omni_filmmaker.api.exception_handlers import (
    application_error,
    database_error,
    validation_error,
)
from omni_filmmaker.api.routers import accounts, internal_auth, projects
from omni_filmmaker.api.routers.sessions import router
from omni_filmmaker.api.upload_boundary import UploadBoundary
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.settings import Settings, get_settings

logger = logging.getLogger("omni_filmmaker.api")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API; settings override is reserved for isolated integration tests."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Initialize app resources on startup and close them on shutdown."""
        app.state.resources = await asyncify(Resources)(settings or get_settings())
        try:
            yield
        finally:
            await app.state.resources.close()

    app = FastAPI(title="Omni Filmmaker", lifespan=lifespan)
    app.add_exception_handler(ApplicationError, application_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(SQLAlchemyError, database_error)
    app.include_router(router)
    app.include_router(accounts.router)
    app.include_router(internal_auth.router)
    app.include_router(projects.router)
    from omni_filmmaker.api.routers import production
    app.include_router(production.router)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        """Assign request correlation, prevent caching, and log only route/status/timing."""
        request.state.request_id = str(uuid4())
        start = monotonic()
        response = await call_next(request)
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        route = request.scope.get("route")
        logger.info(
            "request id=%s route=%s status=%s duration=%.3f",
            request.state.request_id,
            getattr(route, "path", "unmatched"),
            response.status_code,
            monotonic() - start,
        )
        return response

    app.add_middleware(UploadBoundary)
    return app


app = create_app()
