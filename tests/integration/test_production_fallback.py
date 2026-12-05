"""Fallback provenance persists independently of successful finalization."""

from decimal import Decimal

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.infrastructure.jobs.production_queue import ProductionQueue
from omni_filmmaker.infrastructure.persistence.repositories.production_results import (
    ProductionResults,
)
from tests.integration.test_production_jobs import seed


@pytest.mark.anyio
async def test_fallback_is_durable_deduplicated_and_attributed(
    initialized_database: AsyncEngine,
) -> None:
    """Repeated notices deduplicate; changed replays fail; notices survive later failure."""
    owner, attempt, _, now = await seed(initialized_database)
    repo = ProductionResults(initialized_database)
    queue = ProductionQueue(initialized_database)
    lease = await queue.claim("worker", now)
    assert lease
    context = await repo.prepare_dispatch(lease, now, "body")
    await repo.claim_dispatch(context.dispatch_id, "body", now)
    context = await repo.bind_invocation(context, "invocation")
    await repo.capture_review(context, "interrupt", "Screenplay")
    # Resolve the owned project through persisted seed metadata, not a runtime prompt.
    from uuid import uuid4

    from omni_filmmaker.infrastructure.persistence.database import transaction
    from omni_filmmaker.infrastructure.persistence.models.production import (
        ProductionAttempt,
    )

    async with transaction(initialized_database) as db:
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
    lease = await queue.claim("worker", now)
    # Available time was written using the real current clock.
    if lease is None:
        from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
            now_utc,
        )

        lease = await queue.claim("worker", now_utc())
    assert lease
    from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
        now_utc,
    )

    context = await repo.prepare_dispatch(lease, now_utc(), "approved")
    await repo.claim_dispatch(context.dispatch_id, "approved", now_utc())
    context = await repo.bind_invocation(context, "invocation")
    chunk = (await repo.plan(context, [Decimal(9)]))[0]
    checkpoint = await repo.checkpoint(
        context, now_utc(), "generation", "prepared", "digest"
    )
    first = await repo.fallback(
        context, chunk, checkpoint, "extension", "reference", "Known length limit"
    )
    repeated = await repo.fallback(
        context, chunk, checkpoint, "extension", "reference", "Known length limit"
    )
    assert first == repeated
    await repo.fallback(
        context,
        chunk,
        checkpoint,
        "reference",
        "other",
        "A second supported strategy",
        ordinal=2,
    )
    with pytest.raises(ValueError):
        await repo.fallback(
            context, chunk, checkpoint, "extension", "different", "Known length limit"
        )
    await repo.fail(context, True, "Checking outcome")
    detail = await ProductionResults(initialized_database).detail(
        owner, project, attempt
    )
    assert len(detail["fallbacks"]) == 2
    assert all(
        f["chunk_id"] == chunk and f["chunk_sequence"] == 1 for f in detail["fallbacks"]
    )
