"""Explicitly opted-in isolated live storage and approved-recipient SMTP checks."""

import hashlib
import os
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage
from omni_filmmaker.infrastructure.mail.smtp import SMTPMail
from omni_filmmaker.infrastructure.settings import get_settings

pytestmark = pytest.mark.live


def require_live(name: str) -> str:
    """Require explicit opt-in and a dedicated test destination; never reuse production defaults."""
    value = os.environ.get(name)
    if os.environ.get("OMNI_RUN_LIVE_TESTS") != "yes" or not value:
        pytest.skip(f"Explicit live opt-in and {name} required")
    return value


def test_private_gcs_original_roundtrip() -> None:
    """Write and remove only a newly allocated test prefix, checking bytes and anonymous denial."""
    bucket = require_live("LIVE_TEST_GCS_BUCKET")
    storage = GCSStorage()
    identifier = str(uuid4())
    key = identifier + "/reference.png"
    data = Path("tests/fixtures/reference.png").read_bytes()
    metadata = storage.upload(
        bucket,
        key,
        BytesIO(data),
        "image/png",
        {
            "project_id": identifier,
            "attempt_id": identifier,
            "sha256": hashlib.sha256(data).hexdigest(),
        },
    )
    try:
        assert storage.read(bucket, key, metadata.generation) == data
        response = httpx.get(
            f"https://storage.googleapis.com/{bucket}/{key}", timeout=20
        )
        assert response.status_code in (401, 403, 404)
    finally:
        storage.delete(bucket, key, metadata.generation)
    assert storage.metadata(bucket, key) is None


def test_smtp_to_explicitly_approved_recipient() -> None:
    """Send only when the operator supplies an approved test recipient and explicit opt-in."""
    recipient = require_live("LIVE_TEST_SMTP_RECIPIENT")
    SMTPMail(get_settings()).send(
        recipient,
        "Omni Filmmaker delivery test",
        "This is the explicitly requested test message; it contains no account proof.",
    )
