"""Single-use account challenge domain record."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

ChallengePurpose = Literal["verify_email", "reset_password"]


@dataclass(frozen=True)
class AccountChallenge:
    """Hashed proof with UTC validity and one-time consumption state."""

    id: UUID
    user_id: UUID
    purpose: ChallengePurpose
    token_hash: str
    expires_at: datetime
    consumed_at: datetime | None
    created_at: datetime
