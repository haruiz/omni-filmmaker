"""Identity exchange callable only by the authenticated NextAuth server."""

from fastapi import APIRouter, Depends
from fastapi_utils.cbv import cbv
from sqlalchemy.ext.asyncio import AsyncSession

from omni_filmmaker.api.dependencies import (
    database,
    lifecycle,
    resources,
    service_auth,
    sessions,
)
from omni_filmmaker.api.schemas.accounts import (
    CredentialInput,
    ProviderInput,
    SessionExchange,
    UserView,
)
from omni_filmmaker.application.use_cases.credential_login import CredentialLogin
from omni_filmmaker.application.use_cases.provider_login import provider_login
from omni_filmmaker.application.use_cases.sessions import SessionService
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.persistence.repositories.challenges import (
    LifecycleRepository,
)
from omni_filmmaker.infrastructure.persistence.repositories.providers import (
    ProviderRepository,
)

router = APIRouter(
    prefix="/internal/auth",
    tags=["internal identity"],
    dependencies=[Depends(service_auth)],
)


@cbv(router)
class InternalAuthRouter:
    """Expose internal auth endpoints with request-scoped dependencies."""

    repo: LifecycleRepository = Depends(lifecycle)
    res: Resources = Depends(resources)
    sessions: SessionService = Depends(sessions)
    db: AsyncSession = Depends(database)

    @router.post(
        "/credentials",
        name="credentials",
        operation_id="credentials_internal_auth_credentials_post",
    )
    async def credentials(self, body: CredentialInput) -> SessionExchange:
        """Exchange trusted body credentials through repo/res/sessions; persist failures in db before denial."""
        result = await CredentialLogin(
            self.repo,
            self.res.tokens,
            self.res.passwords,
            self.res.clock,
            self.sessions,
        ).execute(str(body.email), body.password, body.source_id)
        if result is None:
            await self.db.commit()
            raise ApplicationError(
                "unauthorized", "Invalid credentials or unverified email."
            )
        return SessionExchange(
            user=UserView(
                id=result.user.id,
                email=result.user.email,
                name=result.user.display_name,
            ),
            session_token=result.session.token,
            expires_at=result.session.expires_at,
        )

    @router.post(
        "/provider",
        name="provider",
        operation_id="provider_internal_auth_provider_post",
    )
    async def provider(self, body: ProviderInput) -> SessionExchange:
        """Resolve body identity using repository/res adapters and atomically issue a session in db."""
        result = await provider_login(
            body.provider,
            body.subject,
            str(body.email) if body.email else None,
            body.email_verified,
            body.name,
            ProviderRepository(self.db),
            self.repo,
            self.res.tokens,
            self.res.clock,
            self.sessions,
        )
        return SessionExchange(
            user=UserView(
                id=result.user.id,
                email=result.user.email,
                name=result.user.display_name,
            ),
            session_token=result.session.token,
            expires_at=result.session.expires_at,
        )
