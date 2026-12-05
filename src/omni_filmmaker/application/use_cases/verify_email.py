"""Single-use verification policy."""

from omni_filmmaker.application.ports.lifecycle import Lifecycle
from omni_filmmaker.application.ports.resources import Clock, Tokens
from omni_filmmaker.domain.exceptions import ApplicationError


async def verify_email(
    repo: Lifecycle, tokens: Tokens, clock: Clock, token: str
) -> None:
    """Consume token via repo/tokens/clock and verify its owner, or raise invalid_token."""
    now = clock.now()
    owner = await repo.consume(tokens.digest(token), "verify_email", now)
    if owner is None:
        raise ApplicationError("invalid_token", "This link is invalid or expired.")
    await repo.verify(owner, now)
