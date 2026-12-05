"""Thin account registration and verification transport adapters."""

from fastapi import APIRouter, Depends, Response
from fastapi_utils.cbv import cbv

from omni_filmmaker.api.dependencies import (
    lifecycle,
    resources,
    service_auth,
)
from omni_filmmaker.api.schemas.accounts import (
    Acknowledgment,
    EmailInput,
    RegisterInput,
    ResetInput,
    VerifyInput,
)
from omni_filmmaker.application.use_cases.register import Registration
from omni_filmmaker.application.use_cases.reset_password import PasswordRecovery
from omni_filmmaker.application.use_cases.verify_email import verify_email
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.infrastructure.persistence.repositories.challenges import (
    LifecycleRepository,
)

router = APIRouter(
    prefix="/v1/account", tags=["accounts"], dependencies=[Depends(service_auth)]
)


@cbv(router)
class AccountsRouter:
    """Expose accounts endpoints with request-scoped dependencies."""

    repo: LifecycleRepository = Depends(lifecycle)
    res: Resources = Depends(resources)

    @router.post(
        "/register",
        status_code=202,
        name="register",
        operation_id="register_v1_account_register_post",
    )
    async def register(self, body: RegisterInput) -> Acknowledgment:
        """Register body credentials through repo/res and acknowledge without exposing account existence."""
        await Registration(
            self.repo, self.res.tokens, self.res.passwords, self.res.clock
        ).execute(str(body.email), body.password)
        return Acknowledgment()

    @router.post(
        "/verification/resend",
        status_code=202,
        name="resend",
        operation_id="resend_v1_account_verification_resend_post",
    )
    async def resend(self, body: EmailInput) -> Acknowledgment:
        """Request verification delivery for body email using repo/res and generic acknowledgment."""
        await Registration(
            self.repo, self.res.tokens, self.res.passwords, self.res.clock
        ).execute(str(body.email))
        return Acknowledgment()

    @router.post(
        "/verify",
        status_code=204,
        name="verify",
        operation_id="verify_v1_account_verify_post",
    )
    async def verify(self, body: VerifyInput) -> Response:
        """Consume body token through repo/res and return empty success."""
        await verify_email(self.repo, self.res.tokens, self.res.clock, body.token)
        return Response(status_code=204)

    @router.post(
        "/password/forgot",
        status_code=202,
        name="forgot",
        operation_id="forgot_v1_account_password_forgot_post",
    )
    async def forgot(self, body: EmailInput) -> Acknowledgment:
        """Acknowledge recovery requests without exposing account existence or provider."""
        await PasswordRecovery(
            self.repo, self.res.tokens, self.res.passwords, self.res.clock
        ).request(str(body.email))
        return Acknowledgment()

    @router.post(
        "/password/reset",
        status_code=204,
        name="reset",
        operation_id="reset_v1_account_password_reset_post",
    )
    async def reset(self, body: ResetInput) -> Response:
        """Atomically replace credentials and revoke sessions after proof consumption."""
        await PasswordRecovery(
            self.repo, self.res.tokens, self.res.passwords, self.res.clock
        ).reset(body.token, body.password)
        return Response(status_code=204)
