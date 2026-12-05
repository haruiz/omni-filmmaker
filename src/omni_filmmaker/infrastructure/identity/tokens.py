"""Cryptographically random opaque tokens and UTC clock."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime


class SecureTokens:
    """Generate 256-bit tokens and hash them using private key bytes.

    Args:
        key: Stable secret for HMAC digests; changing it invalidates stored tokens.
    """

    def __init__(self, key: bytes) -> None:
        self.key = key

    def generate(self) -> str:
        """Return an independently generated 256-bit URL-safe token."""
        return secrets.token_urlsafe(32)

    def digest(self, value: str) -> str:
        """Return a SHA-256 HMAC for value, never the raw token."""
        return hmac.new(self.key, value.encode(), hashlib.sha256).hexdigest()


class UTCClock:
    """Production UTC time source."""

    def now(self) -> datetime:
        """Return current aware UTC time."""
        return datetime.now(UTC)
