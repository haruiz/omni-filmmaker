"""Framework-independent account/session records."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class User:
    """Persistent identity; optional password and verification are private domain state."""

    id: UUID
    email: str
    display_name: str | None
    email_verified_at: datetime | None
    password_hash: str | None = None


@dataclass(frozen=True)
class Session:
    """Revocable bearer digest with an absolute UTC expiration."""

    id: UUID
    user_id: UUID
    token_hash: str
    issued_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None
