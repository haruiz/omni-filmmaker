"""Resolve trusted provider callbacks without automatic email linking."""

from omni_filmmaker.application.ports.lifecycle import Lifecycle
from omni_filmmaker.application.ports.providers import ProviderIdentities
from omni_filmmaker.application.ports.resources import Clock, Tokens
from omni_filmmaker.application.use_cases.credential_login import CredentialResult
from omni_filmmaker.application.use_cases.sessions import SessionService
from omni_filmmaker.domain.exceptions import ApplicationError


async def provider_login(
    provider: str,
    subject: str,
    email: str | None,
    verified: bool,
    name: str | None,
    identities: ProviderIdentities,
    lifecycle: Lifecycle,
    tokens: Tokens,
    clock: Clock,
    sessions: SessionService,
) -> CredentialResult:
    """Resolve provider/subject through identities; lifecycle locks email and sessions issues a bearer.

    Email/name are trusted callback metadata, not lookup identity. Tokens hashes lock keys;
    clock supplies UTC creation time. New accounts require verified email and no collision.
    """
    if provider not in {"google", "github"}:
        raise ApplicationError("validation", "Unsupported provider.")
    await lifecycle.lock(tokens.digest("provider:" + provider + ":" + subject))
    user = await identities.find(provider, subject)
    if user is None:
        if not verified or not email:
            raise ApplicationError(
                "verified_email_required", "A verified provider email is required."
            )
        email = email.strip().casefold()
        await lifecycle.lock(tokens.digest("email:" + email))
        if await lifecycle.by_email(email) is not None:
            raise ApplicationError(
                "sign_in_method_conflict",
                "Use the sign-in method originally used for this account.",
            )
        user = await identities.create(provider, subject, email, name, clock.now())
    return CredentialResult(user, await sessions.issue(user.id))
