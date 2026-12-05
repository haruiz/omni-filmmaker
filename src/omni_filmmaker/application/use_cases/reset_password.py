"""Single-use password recovery using the shared transactional mail budget."""

import asyncio
from datetime import timedelta

from omni_filmmaker.application.use_cases.register import Registration
from omni_filmmaker.domain.exceptions import ApplicationError


class PasswordRecovery(Registration):
    """Reuse lifecycle dependencies for reset requests and atomic consumption."""

    async def request(self, email: str) -> None:
        """Queue an encrypted thirty-minute proof only for credentials accounts."""
        email = email.strip().casefold()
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
        if user is None or user.password_hash is None:
            return
        token = self.tokens.generate()
        expiry = now + timedelta(minutes=30)
        challenge = await self.repo.challenge(
            user.id, "reset_password", self.tokens.digest(token), now, expiry
        )
        await self.repo.enqueue(challenge, email, token, "reset_password", now, expiry)

    async def reset(self, token: str, password: str) -> None:
        """Consume proof, replace password, and revoke all sessions in one transaction."""
        if not 15 <= len(password) <= 128:
            raise ApplicationError(
                "validation",
                "Password must contain 15–128 characters.",
                {"password": "Use 15–128 characters."},
            )
        hashed = await asyncio.to_thread(self.passwords.hash, password)
        now = self.clock.now()
        owner = await self.repo.consume(
            self.tokens.digest(token), "reset_password", now
        )
        if owner is None:
            raise ApplicationError("invalid_token", "This link is invalid or expired.")
        await self.repo.replace_password(owner, hashed, now)
