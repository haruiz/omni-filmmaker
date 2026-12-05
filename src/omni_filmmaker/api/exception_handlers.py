"""Sanitized HTTP errors for domain and infrastructure failures."""

import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from omni_filmmaker.domain.exceptions import ApplicationError

logger = logging.getLogger("omni_filmmaker.api")


def application_error(request: Request, exc: Exception) -> JSONResponse:
    """Map public-safe exc to an HTTP response carrying request's correlation ID."""
    assert isinstance(exc, ApplicationError)
    status = {
        "unauthorized": 401,
        "forbidden": 403,
        "verified_email_required": 403,
        "sign_in_method_conflict": 409,
        "not_found": 404,
        "conflict": 409,
        "production_outcome_unresolved": 409,
        "production_unavailable": 503,
        "unavailable": 503,
        "expired": 410,
        "validation": 422,
        "image_validation_limit": 422,
        "image_dimensions_exceeded": 422,
        "too_large": 413,
        "unsupported_type": 415,
        "storage_unavailable": 503,
        "validation_unavailable": 503,
        "image_unavailable": 503,
        "throttled": 429,
    }.get(exc.code, 400)
    return JSONResponse(
        status_code=status,
        headers={"Retry-After": str(exc.retry_after or 900)} if status == 429 else None,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "fields": exc.fields,
                "request_id": request.state.request_id,
            }
        },
    )


def validation_error(request: Request, exc: Exception) -> JSONResponse:
    """Report invalid fields without echoing rejected secret input from exc."""
    assert isinstance(exc, RequestValidationError)
    fields = {
        str(error["loc"][-1]): "Invalid value."
        for error in exc.errors()
        if error["loc"]
    }
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation",
                "message": "Check the supplied values.",
                "fields": fields,
                "request_id": request.state.request_id,
            }
        },
    )


def database_error(request: Request, exc: Exception) -> JSONResponse:
    """Conceal database exc details from the client, but record them for operators.

    The response stays sanitized; without the server-side record a database
    failure reaches the browser as an opaque 503 that no log can explain.
    """
    logger.exception(
        "database error id=%s route=%s",
        getattr(request.state, "request_id", "unknown"),
        getattr(request.scope.get("route"), "path", "unmatched"),
        exc_info=exc,
    )
    return JSONResponse(
        status_code=503,
        content={
            "error": {
                "code": "unavailable",
                "message": "Service temporarily unavailable. Please retry.",
                "request_id": request.state.request_id,
            }
        },
    )
