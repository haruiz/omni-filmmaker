"""Registration and verification resend policies independent of HTTP/persistence."""

import asyncio
from datetime import timedelta

from omni_filmmaker.application.ports.lifecycle import Lifecycle
from omni_filmmaker.application.ports.resources import Clock, Passwords, Tokens
from omni_filmmaker.domain.exceptions import ApplicationError


class Registration:
    """Create pending accounts and queue bounded verification deliveries.

    Args:
        repo: Transaction-bound lifecycle persistence.
        tokens: Random proof generation and keyed digests.
        passwords: Password hashing adapter.
        clock: UTC time source.
    """

    def __init__(
        self, repo: Lifecycle, tokens: Tokens, passwords: Passwords, clock: Clock
    ) -> None:
        self.repo, self.tokens, self.passwords, self.clock = (
            repo,
            tokens,
            passwords,
            clock,
        )

    async def execute(self, email: str, password: str | None = None) -> None:
        """Register email/password or resend for email; preserve existing accounts and generic results."""
        email = email.strip().casefold()
        if password is not None and (not 15 <= len(password) <= 128):
            raise ApplicationError(
                "validation",
                "Password must contain 15–128 characters.",
                {"password": "Use 15–128 characters."},
            )
        key = self.tokens.digest("email:" + email)
        await self.repo.lock(key)
        now = self.clock.now()
        if await self.repo.count(key, "mail", now, 3600) >= 3:
            raise ApplicationError(
                "throttled",
                "Too many requests. Please try later.",
                retry_after=3600 - int(now.timestamp()) % 3600,
            )
        await self.repo.count(key, "mail", now, 3600, True)
        user = await self.repo.by_email(email)
        if password is not None:
            hashed = await asyncio.to_thread(self.passwords.hash, password)
            if user is not None:
                return
            user = await self.repo.create(email, hashed, now)
        if (
            user is None
            or user.email_verified_at is not None
            or user.password_hash is None
        ):
            return
        token = self.tokens.generate()
        expiry = now + timedelta(hours=24)
        challenge = await self.repo.challenge(
            user.id, "verify_email", self.tokens.digest(token), now, expiry
        )
        await self.repo.enqueue(challenge, email, token, "verify_email", now, expiry)
