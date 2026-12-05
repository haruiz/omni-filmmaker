"""Annotated transport dependencies with service authentication before DB access."""

import hmac
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession as Session

from omni_filmmaker.application.ports.projects import ObjectStorage
from omni_filmmaker.application.use_cases.sessions import SessionService
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.accounts.entities import User
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.repositories.accounts import (
    AccountRepository,
)
from omni_filmmaker.infrastructure.persistence.repositories.challenges import (
    LifecycleRepository,
)
from omni_filmmaker.infrastructure.persistence.repositories.projects import (
    ProjectRepository,
)


def resources(request: Request) -> Resources:
    """Return process resources attached to request's application."""
    return request.app.state.resources


ResourcesDep = Annotated[Resources, Depends(resources)]


def service_auth(
    res: ResourcesDep,
    service_token: Annotated[str | None, Header(alias="X-Service-Token")] = None,
) -> None:
    """Reject absent or unequal service_token against res's configured BFF secret."""
    if not service_token or not hmac.compare_digest(
        service_token.encode(),
        res.settings.internal_api_secret.get_secret_value().encode(),
    ):
        raise ApplicationError("unauthorized", "Unauthorized.")


async def database(
    res: ResourcesDep, _: Annotated[None, Depends(service_auth)]
) -> AsyncIterator[Session]:
    """Yield a database transaction from res; commit only successful requests."""
    async with transaction(res.engine) as session:
        yield session


DatabaseDep = Annotated[Session, Depends(database)]


def sessions(db: DatabaseDep, res: ResourcesDep) -> SessionService:
    """Build the session use case from db and process resources res."""
    return SessionService(AccountRepository(db), res.tokens, res.clock)


SessionsDep = Annotated[SessionService, Depends(sessions)]


def bearer(authorization: Annotated[str | None, Header()] = None) -> str | None:
    """Extract a bearer from authorization; return None for missing/invalid syntax."""
    if not authorization or not authorization.startswith("Bearer "):
        return None
    return authorization[7:] or None


BearerDep = Annotated[str | None, Depends(bearer)]


async def current_user(res: ResourcesDep, token: BearerDep) -> User:
    """Validate identity in a short transaction before project/storage work acquires connections."""
    async with transaction(res.engine) as db:
        return await SessionService(
            AccountRepository(db), res.tokens, res.clock
        ).validate(token)


CurrentUserDep = Annotated[User, Depends(current_user)]


def lifecycle(db: DatabaseDep, res: ResourcesDep) -> LifecycleRepository:
    """Construct lifecycle persistence for db using res configuration."""
    return LifecycleRepository(db, res.settings)


LifecycleDep = Annotated[LifecycleRepository, Depends(lifecycle)]


def project_repository(res: ResourcesDep) -> ProjectRepository:
    """Construct short-transaction project persistence from res."""
    return ProjectRepository(res.engine)


ProjectsDep = Annotated[ProjectRepository, Depends(project_repository)]


def object_storage(res: ResourcesDep) -> ObjectStorage:
    """Return private object storage from res; tests may inject a controlled adapter."""
    return res.storage


StorageDep = Annotated[ObjectStorage, Depends(object_storage)]
