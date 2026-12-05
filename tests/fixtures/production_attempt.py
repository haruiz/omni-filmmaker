"""Approved fenced execution fixtures over the real application database."""

from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.domain.production.entities import ExecutionContext
from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    now_utc,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from tests.integration.test_production_jobs import seed


async def approved_execution(
    engine: AsyncEngine,
) -> tuple[UUID, UUID, ExecutionContext]:
    """Persist an explicitly approved screenplay and claim its downstream resume job."""
    owner, attempt, _, _ = await seed(engine)
    repo, queue = ProductionResults(engine), ProductionQueue(engine)
    lease = await queue.claim("worker", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "initial")
    await repo.claim_dispatch(context.dispatch_id, "initial", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    await repo.capture_review(context, "approval", "Approved fixture screenplay")
    async with transaction(engine) as db:
        row = await db.get(ProductionAttempt, attempt)
        assert row
        project = row.project_id
    review = await repo.review(owner, project, attempt)
    await repo.decide(
        owner,
        project,
        attempt,
        uuid4(),
        review["id"],
        review["version"],
        "approved",
        None,
    )
    lease = await queue.claim("worker", now_utc())
    assert lease
    context = await repo.prepare_dispatch(lease, now_utc(), "resume")
    await repo.claim_dispatch(context.dispatch_id, "resume", now_utc())
    return owner, project, await repo.bind_invocation(context, "invocation")
