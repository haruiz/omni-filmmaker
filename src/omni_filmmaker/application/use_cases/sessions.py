"""Issue, validate and revoke authoritative backend sessions."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from omni_filmmaker.application.ports.accounts import Accounts
from omni_filmmaker.application.ports.resources import Clock, Tokens
from omni_filmmaker.domain.accounts.entities import Session, User
from omni_filmmaker.domain.exceptions import ApplicationError


@dataclass(frozen=True)
class IssuedSession:
    """Raw token returned once to the trusted NextAuth server, never to browser JSON."""

    token: str
    expires_at: datetime


class SessionService:
    """Account session policy with injected persistence, token and clock ports.

    Args:
        accounts: Transaction-bound account repository.
        tokens: Secure generation and keyed hashing adapter.
        clock: UTC time source.
    """

    def __init__(self, accounts: Accounts, tokens: Tokens, clock: Clock) -> None:
        self.accounts, self.tokens, self.clock = (accounts, tokens, clock)

    async def issue(self, user_id: UUID) -> IssuedSession:
        """Issue a seven-day session for verified user_id; reject unknown/unverified users."""
        user = await self.accounts.user(user_id)
        if user is None or user.email_verified_at is None:
            raise ApplicationError("unauthorized", "Sign in with a verified account.")
        now, token = (self.clock.now(), self.tokens.generate())
        expiry = now + timedelta(days=7)
        await self.accounts.add_session(
            Session(uuid4(), user_id, self.tokens.digest(token), now, expiry)
        )
        return IssuedSession(token, expiry)

    async def validate(self, token: str | None) -> User:
        """Return the active verified owner of token; raise unauthorized for any invalid session."""
        if not token:
            raise ApplicationError("unauthorized", "Please sign in again.")
        session = await self.accounts.session(self.tokens.digest(token))
        if (
            session is None
            or session.revoked_at is not None
            or session.expires_at <= self.clock.now()
        ):
            raise ApplicationError("unauthorized", "Please sign in again.")
        user = await self.accounts.user(session.user_id)
        if user is None or user.email_verified_at is None:
            raise ApplicationError("unauthorized", "Please sign in again.")
        return user

    async def revoke(self, token: str | None) -> None:
        """Revoke token idempotently; absent or unknown tokens grant no access."""
        if token:
            await self.accounts.revoke(self.tokens.digest(token), self.clock.now())
