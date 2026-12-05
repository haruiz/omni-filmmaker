"""Authorize uploads before parsing bodies and bound ingress bytes/time."""

import hmac
from uuid import UUID, uuid4

from anyio import fail_after
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from omni_filmmaker.application.use_cases.sessions import SessionService
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.repositories.accounts import (
    AccountRepository,
)
from omni_filmmaker.infrastructure.persistence.repositories.projects import (
    ProjectRepository,
)


class BodyLimit(Exception):
    """An ingress limit was exceeded before multipart parsing completed."""


class UploadBoundary:
    """Enforce service/session/owner checks and a 22 MiB envelope before upload parsing.

    Args:
        app: Next ASGI application in the middleware stack.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def authorize(
        self, resources: Resources, headers: dict[bytes, bytes], identifier: str
    ) -> None:
        """Authorize header credentials and attempt identifier against resources before reading bytes."""
        expected = resources.settings.internal_api_secret.get_secret_value().encode()
        if not hmac.compare_digest(headers.get(b"x-service-token", b""), expected):
            raise ApplicationError("unauthorized", "Unauthorized.")
        header = headers.get(b"authorization", b"").decode("latin1")
        token = header[7:] if header.startswith("Bearer ") else None
        async with transaction(resources.engine) as db:
            user = await SessionService(
                AccountRepository(db), resources.tokens, resources.clock
            ).validate(token)
        try:
            attempt_id = UUID(identifier)
        except ValueError:
            raise ApplicationError("not_found", "Project not found.") from None
        await ProjectRepository(resources.engine).attempt(user.id, attempt_id)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Wrap upload scope with guarded receive/send; pass other requests unchanged."""
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or scope.get("method") != "PUT"
            or not path.startswith("/v1/project-attempts/")
            or not path.endswith("/reference")
        ):
            await self.app(scope, receive, send)
            return
        size = 0
        started = False

        async def bounded_receive() -> Message:
            """Count every incoming body byte, regardless of declared Content-Length."""
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > 22 * 1024 * 1024:
                raise BodyLimit
            return message

        async def observed_send(message: Message) -> None:
            """Track response start so a timeout cannot emit a second set of headers."""
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        status, code, message = (
            503,
            "unavailable",
            "Upload is unavailable. Please retry.",
        )
        try:
            await self.authorize(
                scope["app"].state.resources,
                dict(scope["headers"]),
                path.split("/")[-2],
            )
            with fail_after(600):
                await self.app(scope, bounded_receive, observed_send)
            return
        except ApplicationError as exc:
            status = 401 if exc.code == "unauthorized" else 404
            code, message = exc.code, exc.message
        except BodyLimit:
            status, code, message = 413, "too_large", "Upload envelope exceeds 22 MiB."
        except TimeoutError:
            status, code, message = (
                408,
                "upload_timeout",
                "Upload timed out. Retry with the same image.",
            )
        if not started:
            await JSONResponse(
                status_code=status,
                content={
                    "error": {
                        "code": code,
                        "message": message,
                        "request_id": str(uuid4()),
                    }
                },
                headers={"Cache-Control": "private, no-store"},
            )(scope, receive, send)
