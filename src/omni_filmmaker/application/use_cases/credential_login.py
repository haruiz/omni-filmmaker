"""Credential login with durable per-account/source failure throttling."""

import asyncio
from dataclasses import dataclass

from omni_filmmaker.application.ports.lifecycle import Lifecycle
from omni_filmmaker.application.ports.resources import Clock, Passwords, Tokens
from omni_filmmaker.application.use_cases.sessions import (
    IssuedSession,
    SessionService,
)
from omni_filmmaker.domain.accounts.entities import User
from omni_filmmaker.domain.exceptions import ApplicationError


@dataclass(frozen=True)
class CredentialResult:
    """Verified domain identity and private once-issued session."""

    user: User
    session: IssuedSession


class CredentialLogin:
    """Check credentials using injected persistence and identity adapters.

    Args:
        repo: Lifecycle repository with transaction-scoped locking.
        tokens: Keyed digest adapter.
        passwords: Argon2id verification adapter.
        clock: UTC time source.
        sessions: Authoritative session use case.
    """

    def __init__(
        self,
        repo: Lifecycle,
        tokens: Tokens,
        passwords: Passwords,
        clock: Clock,
        sessions: SessionService,
    ) -> None:
        self.repo, self.tokens, self.passwords, self.clock, self.sessions = (
            repo,
            tokens,
            passwords,
            clock,
            sessions,
        )

    async def execute(
        self, email: str, password: str, source_id: str
    ) -> CredentialResult | None:
        """Return verified identity/session or None; caller must commit failed-attempt counters."""
        email = email.strip().casefold()
        key = self.tokens.digest("login:" + email + "\x00" + source_id)
        await self.repo.lock(key)
        now = self.clock.now()
        if await self.repo.count(key, "login", now, 900) >= 5:
            raise ApplicationError(
                "throttled",
                "Too many requests. Please try later.",
                retry_after=900 - int(now.timestamp()) % 900,
            )
        user = await self.repo.by_email(email)
        verified = await asyncio.to_thread(
            self.passwords.verify, password, user.password_hash if user else None
        )
        if not verified or user is None or user.email_verified_at is None:
            await self.repo.count(key, "login", now, 900, True)
            return None
        return CredentialResult(user, await self.sessions.issue(user.id))
