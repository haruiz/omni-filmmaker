"""Opaque stable pagination for owner-scoped movie listing."""

import base64
import json
from datetime import datetime
from uuid import UUID

from omni_filmmaker.application.ports.project_repository import ProjectPersistence
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ProjectSnapshot


async def list_projects(
    repo: ProjectPersistence, owner: UUID, limit: int, cursor: str | None
) -> tuple[list[ProjectSnapshot], str | None]:
    """Return limit owned snapshots via repo and a continuation cursor; reject malformed cursors."""
    after = None
    if cursor:
        try:
            raw = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            when = datetime.fromisoformat(raw[0])
            identifier = UUID(raw[1])
            if when.tzinfo is None:
                raise ValueError
            after = (when, identifier)
        except (ValueError, TypeError, IndexError, KeyError):
            raise ApplicationError("validation", "Invalid pagination cursor.") from None
    values = await repo.list(owner, limit + 1, after)
    next_cursor = None
    if len(values) > limit:
        last = values[limit - 1]
        next_cursor = base64.urlsafe_b64encode(
            json.dumps([last.created_at.isoformat(), str(last.id)]).encode()
        ).decode()
    return (values[:limit], next_cursor)
