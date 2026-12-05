"""Validated backend configuration; secrets never have production defaults."""

import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.fernet import Fernet
from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):
    """Read root .env and process environment; invalid configuration raises ValueError.

    Attributes:
        database_url: PostgreSQL Psycopg connection string.
        gcs_bucket_name: Existing private bucket name, never a URI.
        app_origin: Exact browser origin used by account links.
        internal_api_secret: Shared BFF/backend authentication secret.
        token_hash_key: Key for persisted token and throttle digests.
        outbox_encryption_key: Fernet key for pending mail payloads.
    """

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")
    database_url: SecretStr
    gcs_bucket_name: str
    app_origin: str
    internal_api_secret: SecretStr
    token_hash_key: SecretStr
    outbox_encryption_key: SecretStr
    smtp_host: str
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    smtp_from: str
    smtp_starttls: bool = True
    google_api_key: SecretStr | None = None
    description_generation_model: str = "gemini-flash-latest"
    image_generation_model: str = "gemini-3.1-flash-image"

    @field_validator("database_url")
    @classmethod
    def postgres_only(cls, value: SecretStr) -> SecretStr:
        """Return value only for a Psycopg PostgreSQL URL; otherwise raise ValueError."""
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("DATABASE_URL must use postgresql+psycopg")
        return value

    @field_validator("gcs_bucket_name")
    @classmethod
    def bucket_name(cls, value: str) -> str:
        """Return a name-only bucket value; reject paths and invalid names."""
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]", value):
            raise ValueError("GCS_BUCKET_NAME must be a valid bucket name, not a path")
        if any(len(part) > 63 for part in value.split(".")) or re.fullmatch(
            r"\d+\.\d+\.\d+\.\d+", value
        ):
            raise ValueError("Invalid bucket name")
        return value

    @field_validator("app_origin")
    @classmethod
    def origin(cls, value: str) -> str:
        """Return exact HTTP origin; require HTTPS except on loopback."""
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.path
            or url.query
            or url.fragment
            or url.username
        ):
            raise ValueError("APP_ORIGIN must be an exact origin")
        if url.scheme == "http" and url.hostname not in {
            "localhost",
            "127.0.0.1",
            "::1",
        }:
            raise ValueError("HTTPS is required outside localhost")
        return value

    @field_validator("internal_api_secret", "token_hash_key")
    @classmethod
    def secret_length(cls, value: SecretStr) -> SecretStr:
        """Return value when it contains at least 32 characters; reject weak configuration."""
        if len(value.get_secret_value()) < 32:
            raise ValueError("Secret must contain at least 32 characters")
        return value

    @field_validator("outbox_encryption_key")
    @classmethod
    def encryption_key(cls, value: SecretStr) -> SecretStr:
        """Return value if Fernet accepts the key; otherwise raise ValueError."""
        Fernet(value.get_secret_value().encode())
        return value


@lru_cache
def get_settings() -> Settings:
    """Return validated process configuration, cached for the process lifetime."""
    return Settings()


class ProductionSettings(BaseSettings):
    """Validate worker-only settings without requiring production setup for draft projects.

    Secrets are required when starting the worker/runtime and are redacted in repr.
    Deadlines are seconds; approval waiting is excluded from active execution time.
    """

    model_config = SettingsConfigDict(env_file=ROOT_ENV, extra="ignore")
    production_runtime_url: str = "http://127.0.0.1:8001"
    adk_session_database_url: SecretStr
    production_runtime_service_token: SecretStr
    production_worker_concurrency: int = 1
    production_lease_seconds: int = 60
    production_heartbeat_seconds: int = 15
    production_scan_seconds: int = 5
    production_reconciliation_start_seconds: int = 120
    production_reconciliation_window_seconds: int = 120
    production_reconciliation_interval_seconds: int = 30
    production_reconciliation_pass_seconds: int = 20
    production_reconciliation_notice_seconds: int = 1800
    production_provider_deadline_seconds: int = 1800
    production_media_deadline_seconds: int = 600
    production_active_deadline_seconds: int = 7200

    @field_validator("production_runtime_url")
    @classmethod
    def private_runtime_origin(cls, value: str) -> str:
        """Return an HTTPS origin or the loopback/private Compose runtime endpoint."""
        if value == "http://runtime:8001":
            return value
        return Settings.origin(value)

    @field_validator("adk_session_database_url")
    @classmethod
    def runtime_database(cls, value: SecretStr) -> SecretStr:
        """Require the supported async-capable PostgreSQL driver."""
        return Settings.postgres_only(value)

    @field_validator("production_runtime_service_token")
    @classmethod
    def runtime_secret(cls, value: SecretStr) -> SecretStr:
        """Require at least 32 characters of dedicated service authentication material."""
        return Settings.secret_length(value)

    @field_validator(
        "production_worker_concurrency",
        "production_lease_seconds",
        "production_heartbeat_seconds",
        "production_scan_seconds",
        "production_reconciliation_start_seconds",
        "production_reconciliation_window_seconds",
        "production_reconciliation_interval_seconds",
        "production_reconciliation_pass_seconds",
        "production_reconciliation_notice_seconds",
        "production_provider_deadline_seconds",
        "production_media_deadline_seconds",
        "production_active_deadline_seconds",
    )
    @classmethod
    def positive_bound(cls, value: int) -> int:
        """Reject zero or negative concurrency/deadlines instead of unbounded operation."""
        if value <= 0:
            raise ValueError("Production bounds must be positive")
        return value

    @model_validator(mode="after")
    def consistent_deadlines(self) -> "ProductionSettings":
        """Reject schedules that cannot renew leases or finish one reconciliation pass."""
        if self.production_heartbeat_seconds >= self.production_lease_seconds:
            raise ValueError("Heartbeat must be shorter than the lease")
        if (
            self.production_reconciliation_pass_seconds
            >= self.production_reconciliation_interval_seconds
        ):
            raise ValueError("Reconciliation pass must be shorter than its interval")
        return self
