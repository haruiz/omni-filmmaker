"""Private ADK API with authenticated, one-time persisted dispatch authority."""

import hashlib
import hmac
import json
import os
from pathlib import Path
from uuid import UUID

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from omni_filmmaker.infrastructure.persistence.repositories.production import (
    StaleExecution,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
    now_utc,
)
from omni_filmmaker.runtime.execution_context import RuntimeAuthority, authority


def request_digest(body: dict) -> str:
    """Return deterministic digest of the entire run request including supplied media."""
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


class ProductionBoundary:
    """Authenticate private requests and keep context alive through the SSE response."""

    def __init__(
        self, app: ASGIApp, repository: ProductionLifecycle, secret: str
    ) -> None:
        """Wrap app with repository-backed execution identity and a dedicated secret."""
        self.app, self.repository, self.secret = app, repository, secret

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Validate execution before ADK receives bytes; reset authority on every exit."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if scope["path"] == "/health" and scope["method"] == "GET":
            await JSONResponse({"status": "ready"})(scope, receive, send)
            return
        headers = dict(scope["headers"])
        if not hmac.compare_digest(
            headers.get(b"x-production-service-token", b""), self.secret.encode()
        ):
            await JSONResponse({"error": "Unauthorized"}, status_code=401)(
                scope, receive, send
            )
            return
        if scope["path"] != "/run_sse":
            import re

            match = re.fullmatch(
                r"/apps/production_workflow/users/([0-9a-f-]+)/sessions/([0-9a-f-]+)",
                scope["path"],
            )
            if not match or scope["method"] not in {"GET", "POST"}:
                await JSONResponse({"error": "Unavailable route"}, status_code=404)(
                    scope, receive, send
                )
                return
            from omni_filmmaker.infrastructure.persistence.database import transaction
            from omni_filmmaker.infrastructure.persistence.models.production import (
                ProductionAttempt,
            )

            async with transaction(self.repository.engine) as db:
                row = await db.get(ProductionAttempt, UUID(match[2]))
                valid = (
                    row is not None
                    and row.owner_id == UUID(match[1])
                    and row.runtime_session_id == match[2]
                )
            if not valid:
                await JSONResponse({"error": "Unavailable session"}, status_code=404)(
                    scope, receive, send
                )
                return
            await self.app(scope, receive, send)
            return
        if scope["method"] != "POST":
            await JSONResponse({"error": "Method not allowed"}, status_code=405)(
                scope, receive, send
            )
            return
        data = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            data.extend(message.get("body", b""))
            if len(data) > 30 * 1024 * 1024:
                await JSONResponse({"error": "Request too large"}, status_code=413)(
                    scope, receive, send
                )
                return
            if not message.get("more_body"):
                break
        try:
            payload = json.loads(data)
            if not isinstance(payload, dict) or any(
                k in payload
                for k in (
                    "stateDelta",
                    "state_delta",
                    "customMetadata",
                    "custom_metadata",
                )
            ):
                raise ValueError("Invalid runtime request")
            dispatch = UUID(headers.get(b"x-production-dispatch-id", b"").decode())
            context = await self.repository.claim_dispatch(
                dispatch, request_digest(payload), now_utc()
            )
            if (
                payload.get("appName") != "production_workflow"
                or payload.get("userId") != str(context.owner_id)
                or payload.get("sessionId") != context.session_id
                or payload.get("invocationId") != context.invocation_id
            ):
                raise StaleExecution("Runtime identity mismatch")
        except (ValueError, KeyError, TypeError, StaleExecution):
            await JSONResponse(
                {"error": "Invalid or already used dispatch"}, status_code=409
            )(scope, receive, send)
            return
        delivered = False

        async def replay() -> Message:
            """Replay verified body once, then preserve disconnect notifications."""
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": bytes(data), "more_body": False}
            return await receive()

        token = authority.set(RuntimeAuthority(context, self.repository))
        try:
            await self.app(scope, replay, send)
        finally:
            authority.reset(token)


def main() -> None:
    """Run the private runtime; PRODUCTION_RUNTIME_HOST overrides the loopback bind."""
    import uvicorn
    from google.adk.cli.fast_api import get_fast_api_app

    from omni_filmmaker.infrastructure.persistence.database import build_engine
    from omni_filmmaker.infrastructure.settings import (
        ProductionSettings,
        get_settings,
    )

    settings, production = get_settings(), ProductionSettings()
    if (
        production.production_runtime_service_token.get_secret_value()
        == settings.internal_api_secret.get_secret_value()
    ):
        raise ValueError("Production runtime requires a distinct service token")
    if production.adk_session_database_url.get_secret_value() == settings.database_url:
        raise ValueError("Runtime session database must be separate")
    engine = build_engine(settings)
    app = get_fast_api_app(
        agents_dir=str(Path(__file__).resolve().parents[1] / "agents"),
        session_service_uri=production.adk_session_database_url.get_secret_value(),
        web=False,
        use_local_storage=False,
    )
    uvicorn.run(
        ProductionBoundary(
            app,
            ProductionLifecycle(engine),
            production.production_runtime_service_token.get_secret_value(),
        ),
        host=os.environ.get("PRODUCTION_RUNTIME_HOST", "127.0.0.1"),
        port=8001,
    )


if __name__ == "__main__":
    main()
