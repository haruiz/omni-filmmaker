"""Class-based async endpoint registration and public dependency contracts."""

import inspect

from omni_filmmaker.api.routers.accounts import AccountsRouter
from omni_filmmaker.api.routers.internal_auth import InternalAuthRouter
from omni_filmmaker.api.routers.production import ProductionRouter
from omni_filmmaker.api.routers.projects import ProjectsRouter
from omni_filmmaker.api.routers.sessions import SessionsRouter
from omni_filmmaker.main import create_app


def test_async_cbv_endpoints_keep_dependencies_private() -> None:
    """Every CBV endpoint is async and dependency fields never become public parameters."""
    for router in (AccountsRouter, InternalAuthRouter, ProjectsRouter, SessionsRouter, ProductionRouter):
        endpoints = [
            method
            for name, method in vars(router).items()
            if not name.startswith("_") and inspect.isfunction(method)
        ]
        assert endpoints
        assert all(inspect.iscoroutinefunction(method) for method in endpoints)
    schema = create_app().openapi()
    assert len(schema["paths"]) == 28
    for operations in schema["paths"].values():
        for operation in operations.values():
            assert not {"self", "repo", "res", "db", "sessions", "user", "store"} & {
                parameter["name"] for parameter in operation.get("parameters", [])
            }
