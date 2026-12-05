"""Argon2id adapter, including dummy verification for unknown accounts."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from argon2.low_level import Type


class ArgonPasswords:
    """Salted Argon2id with the approved initial memory/time configuration."""

    def __init__(self) -> None:
        """Initialize hashing and one process-local dummy hash."""
        self.hasher = PasswordHasher(
            memory_cost=19456, time_cost=2, parallelism=1, type=Type.ID
        )
        self.dummy = self.hasher.hash("dummy-password-never-used-for-sign-in")

    def hash(self, password: str) -> str:
        """Return a fresh salted Argon2id hash of unmodified password."""
        return self.hasher.hash(password)

    def verify(self, password: str, encoded: str | None) -> bool:
        """Check password against encoded; absent hashes do dummy work and always fail."""
        try:
            valid = self.hasher.verify(encoded or self.dummy, password)
            return valid and encoded is not None
        except (VerificationError, InvalidHashError):
            return False
