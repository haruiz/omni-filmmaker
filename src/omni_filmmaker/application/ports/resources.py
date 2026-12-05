"""External resource contracts owned by application use cases."""

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Source of aware UTC time."""

    def now(self) -> datetime:
        """Return current UTC time."""
        ...


class Tokens(Protocol):
    """Cryptographic bearer generation and keyed digest boundary."""

    def generate(self) -> str:
        """Return a fresh random bearer."""
        ...

    def digest(self, value: str) -> str:
        """Return a keyed digest of value for storage/lookup."""
        ...


class Passwords(Protocol):
    """Password hashing and constant-work verification adapter."""

    def hash(self, password: str) -> str:
        """Return a salted hash for password."""
        ...

    def verify(self, password: str, encoded: str | None) -> bool:
        """Check password against encoded, doing dummy work if absent."""
        ...


class Mail(Protocol):
    """Delivery adapter used only by the transactional outbox worker."""

    def send(self, destination: str, subject: str, body: str) -> None:
        """Deliver body with subject to destination or raise on delivery failure."""
        ...
