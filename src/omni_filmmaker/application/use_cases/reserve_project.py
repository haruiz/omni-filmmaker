"""Reserve one movie with normalized settings and an owner-scoped retry fingerprint."""

import hashlib
import json
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from omni_filmmaker.application.ports.project_repository import ProjectPersistence
from omni_filmmaker.domain.projects.entities import ProjectInput, ProjectSnapshot
from omni_filmmaker.domain.projects.validation import validate_project


async def reserve_project(
    repo: ProjectPersistence,
    owner: UUID,
    key: UUID,
    value: ProjectInput,
    bucket: str,
    now: datetime,
) -> tuple[ProjectSnapshot, bool]:
    """Validate value and reserve owner/key under bucket through repo at UTC now."""
    value = validate_project(value)
    canonical = asdict(value)
    duration = Decimal(value.duration_seconds)
    sign, digits, exponent = duration.as_tuple()
    assert isinstance(exponent, int)
    digits = list(digits)
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exponent += 1
    canonical["duration_seconds"] = f"{sign}:{''.join(map(str, digits))}:{exponent}"
    digest = hashlib.sha256(
        json.dumps(
            canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode()
    ).hexdigest()
    return await repo.reserve(owner, key, digest, value, bucket, now)
