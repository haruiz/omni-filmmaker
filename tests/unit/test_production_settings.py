"""Validate production configuration independently of external runtime services."""

import pytest
from pydantic import ValidationError

from omni_filmmaker.infrastructure.settings import ProductionSettings


def configuration(**overrides: object) -> ProductionSettings:
    """Return fixture settings with optional invalid values for boundary checks."""
    return ProductionSettings(
        _env_file=None,
        **{
            "adk_session_database_url": "postgresql+psycopg://test@localhost/runtime_test",
            "production_runtime_service_token": "r" * 32,
            **overrides,
        },
    )


def test_defaults_and_redaction() -> None:
    """Default deadlines match the runtime contract and secret values stay redacted."""
    settings = configuration()
    assert settings.production_lease_seconds == 60
    assert settings.production_reconciliation_interval_seconds == 30
    assert settings.production_reconciliation_pass_seconds == 20
    assert "r" * 32 not in repr(settings)


def test_private_compose_runtime_origin() -> None:
    """The unpublished Compose runtime can use its exact internal HTTP endpoint."""
    settings = configuration(production_runtime_url="http://runtime:8001")
    assert settings.production_runtime_url == "http://runtime:8001"


@pytest.mark.parametrize(
    "overrides",
    [
        {"production_runtime_url": "http://external.example"},
        {"production_runtime_url": "http://runtime:8001/path"},
        {"production_runtime_url": "http://runtime:8002"},
        {"production_runtime_url": "https://example.com/path"},
        {"production_lease_seconds": 0},
        {"adk_session_database_url": "sqlite:///test.db"},
        {"production_runtime_service_token": "short"},
    ],
)
def test_reject_invalid_configuration(overrides: dict[str, object]) -> None:
    """Invalid runtime origins, credentials, drivers and bounds fail before dispatch."""
    with pytest.raises(ValidationError):
        configuration(**overrides)
