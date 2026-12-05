"""Private backend session endpoints."""

from fastapi import APIRouter, Depends, Response
from fastapi_utils.cbv import cbv

from omni_filmmaker.api.dependencies import (
    BearerDep,
    CurrentUserDep,
    SessionsDep,
    service_auth,
)
from omni_filmmaker.api.schemas.accounts import UserView

router = APIRouter(
    prefix="/v1", tags=["sessions"], dependencies=[Depends(service_auth)]
)


@cbv(router)
class SessionsRouter:
    """Expose sessions endpoints with request-scoped dependencies."""

    @router.get("/me", name="me", operation_id="me_v1_me_get")
    async def me(self, user: CurrentUserDep) -> UserView:
        """Return public identity for the authenticated user."""
        return UserView(id=user.id, email=user.email, name=user.display_name)

    @router.post(
        "/session/revoke",
        status_code=204,
        name="revoke",
        operation_id="revoke_v1_session_revoke_post",
    )
    async def revoke(self, service: SessionsDep, token: BearerDep) -> Response:
        """Revoke token through service without requiring it to still be active."""
        await service.revoke(token)
        return Response(status_code=204)
