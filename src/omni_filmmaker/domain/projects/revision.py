"""Opaque optimistic concurrency tokens for editable project inputs."""

import hashlib
from datetime import UTC

from omni_filmmaker.domain.projects.entities import ProjectSnapshot


def project_revision(value: ProjectSnapshot) -> str:
    """Return an opaque token for the project's last committed update."""
    timestamp = (value.updated_at or value.created_at).astimezone(UTC).isoformat()
    return hashlib.sha256(f"{value.id}:{timestamp}".encode()).hexdigest()
