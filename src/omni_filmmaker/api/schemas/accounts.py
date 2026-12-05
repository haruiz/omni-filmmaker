"""Public account projections deliberately exclude private credentials."""

from uuid import UUID

from pydantic import BaseModel


class UserView(BaseModel):
    """Public identity used by the authenticated NextAuth session projection."""

    id: UUID
    email: str
    name: str | None


from datetime import datetime

from pydantic import ConfigDict, EmailStr, Field, field_validator


class EmailInput(BaseModel):
    """Normalized email; reject extra fields such as owner identifiers."""

    model_config = ConfigDict(extra="forbid")
    email: EmailStr

    @field_validator("email", mode="before")
    @classmethod
    def normalize(cls, value: object) -> object:
        """Trim and casefold string value before address validation."""
        return value.strip().casefold() if isinstance(value, str) else value


class RegisterInput(EmailInput):
    """New-account credentials, preserving exact Unicode password contents."""

    password: str = Field(min_length=15, max_length=128)


class VerifyInput(BaseModel):
    """Opaque single-use proof supplied by POST, never consumed by GET."""

    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=1, max_length=256)


class CredentialInput(EmailInput):
    """Trusted NextAuth credentials exchange with ingress-owned source identifier."""

    password: str = Field(min_length=1, max_length=128)
    source_id: str = Field(min_length=1, max_length=256)


class Acknowledgment(BaseModel):
    """Generic registration/resend acknowledgment independent of account existence."""

    message: str = "If eligible, check your email for the next step."


class SessionExchange(BaseModel):
    """Private backend-to-NextAuth result; never directly proxied to browser JSON."""

    user: UserView
    session_token: str
    expires_at: datetime


from typing import Literal


class ProviderInput(BaseModel):
    """Trusted NextAuth-validated provider subject, never a public generic BFF payload."""

    model_config = ConfigDict(extra="forbid")
    provider: Literal["google", "github"]
    subject: str = Field(min_length=1, max_length=255)
    email: EmailStr | None = None
    email_verified: bool
    name: str | None = Field(default=None, max_length=255)


class ResetInput(VerifyInput):
    """Single-use reset proof and replacement credentials."""

    password: str = Field(min_length=15, max_length=128)
