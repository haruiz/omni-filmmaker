"""Allowlisted operational events and cleanup deadline metrics without personal data."""

import logging
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine as Engine

LOGGER = logging.getLogger("omni_filmmaker.operations")


async def maintenance_metrics(engine: Engine, now: datetime) -> dict[str, float]:
    """Report oldest abandoned/upload-mail ages and expire obsolete throttles."""
    async with engine.begin() as connection:
        await connection.execute(
            text("DELETE FROM throttle_windows WHERE blocked_until < :now"),
            {"now": now},
        )
        oldest = await connection.scalar(
            text(
                "SELECT min(p.created_at) FROM movie_projects p JOIN creation_attempts a ON a.project_id=p.id WHERE p.state='pending_upload' AND a.state NOT IN ('completed','expired') AND a.expires_at <= :now"
            ),
            {"now": now},
        )
        mail = await connection.scalar(
            text(
                "SELECT min(created_at) FROM mail_outbox WHERE state IN ('pending','sending')"
            )
        )
    metrics = {
        "orphan_age_seconds": max(0.0, (now - oldest).total_seconds())
        if oldest
        else 0.0,
        "outbox_age_seconds": max(0.0, (now - mail).total_seconds()) if mail else 0.0,
    }
    LOGGER.info(
        "maintenance_metrics orphan_age_seconds=%.0f outbox_age_seconds=%.0f",
        metrics["orphan_age_seconds"],
        metrics["outbox_age_seconds"],
    )
    if metrics["orphan_age_seconds"] >= 23 * 3600:
        LOGGER.error(
            "cleanup_deadline_at_risk age_seconds=%.0f", metrics["orphan_age_seconds"]
        )
    return metrics


def operation_event(event: str, outcome: str) -> None:
    """Log only fixed event/outcome categories; never interpolate operational payloads."""
    if event not in {"outbox", "cleanup"} or outcome not in {
        "succeeded",
        "failed",
        "retry",
    }:
        raise ValueError("Unsupported operational event")
    LOGGER.info("operation event=%s outcome=%s", event, outcome)
