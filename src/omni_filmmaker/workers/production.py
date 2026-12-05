"""Durable production worker with independent heartbeat and explicit review resumption."""

import argparse
import asyncio
import contextlib
import hashlib
import logging
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select

from omni_filmmaker.application.use_cases.execute_production import accept_event
from omni_filmmaker.bootstrap import Resources
from omni_filmmaker.domain.production.entities import JobLease, ProductionSnapshot
from omni_filmmaker.infrastructure.jobs.production_queue import (
    ProductionQueue,
    current,
)
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAttempt,
    ProductionChunk,
    ProductionJob,
    RuntimeDispatch,
)
from omni_filmmaker.infrastructure.persistence.models.projects import ReferenceRecord
from omni_filmmaker.infrastructure.persistence.repositories.production import (
    StaleExecution,
)
from omni_filmmaker.infrastructure.persistence.repositories.production_lifecycle import (
    ProductionLifecycle,
    now_utc,
)
from omni_filmmaker.infrastructure.providers.adk_runtime import ADKRuntime
from omni_filmmaker.infrastructure.settings import ProductionSettings, get_settings


async def heartbeat(
    queue: ProductionQueue, lease: JobLease, settings: ProductionSettings
) -> None:
    """Renew execution independently; a lost lease cancels its owning task group."""
    while True:
        await asyncio.sleep(settings.production_heartbeat_seconds)
        if not await queue.heartbeat(
            lease, now_utc(), settings.production_lease_seconds
        ):
            raise StaleExecution("Worker lease expired")


async def regenerate(
    resources: Resources, settings: ProductionSettings, lease: JobLease
) -> None:
    """Replace one published clip in place, leaving the rest of the sequence intact.

    Regeneration needs no agent turn: the clip's storyboard is already stored,
    so the worker drives the provider directly and never reopens an ADK session.
    """
    from omni_filmmaker.application.use_cases.regenerate_production_chunk import (
        DurationDrift,
        regenerate_production_chunk,
    )
    from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage
    from omni_filmmaker.infrastructure.artifacts.production_gcs import ProductionGCS
    from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia
    from omni_filmmaker.infrastructure.media.workspace import attempt_workspace
    from omni_filmmaker.infrastructure.persistence.repositories.production_regeneration import (
        ProductionRegeneration,
    )
    from omni_filmmaker.infrastructure.providers.video_generation import VideoGeneration

    repo = ProductionRegeneration(resources.engine)
    queue = ProductionQueue(resources.engine)
    chunk = None
    provider = None
    try:
        with attempt_workspace(lease.attempt_id) as workspace:
            plan = await repo.inputs(lease.attempt_id, lease.job_id)
            chunk = plan["chunk_id"]
            # Identify the clip before constructing the provider, so a
            # configuration failure still returns that clip to Ready instead of
            # leaving it Regenerating and ending the worker.
            provider = VideoGeneration(
                settings.production_provider_deadline_seconds,
                resources.settings.google_api_key.get_secret_value()
                if resources.settings.google_api_key else None,
            )
            await regenerate_production_chunk(
                repo, provider, FFmpegMedia(settings.production_media_deadline_seconds),
                GCSStorage(), ProductionGCS(), lease.attempt_id, lease.job_id, workspace,
            )
        await queue.release(lease, now_utc())
    except asyncio.CancelledError:
        raise
    except Exception as error:  # worker boundary keeps the published clip playable
        # The owner-facing message stays generic; without the traceback here the
        # cause of a failed regeneration is recorded nowhere at all.
        logging.getLogger(__name__).error(
            "production_regeneration_failed attempt=%s chunk=%s",
            lease.attempt_id, chunk, exc_info=error,
        )
        if chunk:
            reason = (
                str(error) if isinstance(error, DurationDrift)
                else "The clip could not be regenerated. The original clip is unchanged."
            )
            with contextlib.suppress(Exception):
                await repo.fail(lease.attempt_id, chunk, reason)
        with contextlib.suppress(Exception):
            await queue.release(lease, now_utc())
    finally:
        if provider:
            await provider.close()


async def execute(
    resources: Resources, settings: ProductionSettings, lease: JobLease
) -> None:
    """Execute a queued start or resume without repeating an uncertain dispatch."""
    repo = ProductionLifecycle(resources.engine)
    runtime = ADKRuntime(
        settings.production_runtime_url,
        settings.production_runtime_service_token.get_secret_value(),
        settings.production_active_deadline_seconds,
    )
    queue = ProductionQueue(resources.engine)
    async with transaction(resources.engine) as db:
        attempt = await db.get(ProductionAttempt, lease.attempt_id)
        job = await db.get(ProductionJob, lease.job_id)
        assert attempt and job
        saved = dict(attempt.snapshot)
        saved["reference_id"] = UUID(saved["reference_id"])
        snapshot = ProductionSnapshot(**saved)
        owner = attempt.owner_id
        invocation = attempt.invocation_id
        payload = dict(job.payload)
        image = await db.get(ReferenceRecord, snapshot.reference_id)
        mime = image.content_type if image else None
    context = None
    try:
        if lease.kind == "start":
            data = await asyncio.wait_for(
                asyncio.to_thread(
                    resources.storage.read,
                    snapshot.bucket,
                    snapshot.object_key,
                    snapshot.generation,
                ),
                timeout=20,
            )
            if hashlib.sha256(data).hexdigest() != snapshot.sha256:
                raise ValueError("Pinned original reference digest mismatch")
            await runtime.session(str(owner), str(lease.attempt_id))
            body = runtime.initial(
                str(owner), str(lease.attempt_id), snapshot, data, mime or "image/png"
            )
        else:
            from omni_filmmaker.domain.production.entities import ExecutionContext

            temporary = ExecutionContext(
                lease.attempt_id,
                lease.job_id,
                uuid4(),
                owner,
                lease.owner,
                lease.token,
                lease.fence,
                str(lease.attempt_id),
                invocation,
            )
            body = runtime.continuation(
                temporary, payload["interrupt_id"], payload["response"]
            )
        for _ in range(2):
            context = await repo.prepare_dispatch(
                lease, now_utc(), runtime.digest(body)
            )
            interrupt = None
            async for event in runtime.run(context, body):
                try:
                    context = await accept_event(repo, context, event)
                except StaleExecution:
                    async with transaction(resources.engine) as db:
                        row = await db.get(ProductionAttempt, lease.attempt_id)
                        if row and row.status == "ready":
                            continue
                    raise
                if event.interrupt_id:
                    interrupt = event
            if interrupt and interrupt.stage == "review":
                await repo.capture_review(
                    context, interrupt.interrupt_id or "", interrupt.screenplay or ""
                )
                return
            if interrupt and interrupt.stage == "feedback" and payload.get("feedback"):
                await repo.close_turn(context)
                body = runtime.continuation(
                    context, interrupt.interrupt_id or "", payload["feedback"]
                )
                continue
            async with transaction(resources.engine) as db:
                row = await db.get(ProductionAttempt, lease.attempt_id)
                complete = row is not None and row.status == "ready"
            if not complete:
                raise RuntimeError("Runtime ended without verified output or review")
            await queue.release(lease, now_utc())
            return
        raise RuntimeError("Revision flow exceeded its bounded turns")
    except asyncio.CancelledError:
        raise
    except Exception as interruption:  # worker boundary records a safe failure
        logging.getLogger(__name__).error(
            "production_execution_interrupted attempt=%s",
            lease.attempt_id, exc_info=interruption,
        )
        if context:
            # Recover a persisted review interrupt before terminal classification.
            # This is a read; no initial prompt or media submission is replayed.
            try:
                recovered = await runtime.pending_interrupt(context)
                if recovered:
                    context = await repo.bind_invocation(
                        context, recovered.invocation_id
                    )
                    if recovered.stage == "feedback":
                        await repo.recover_feedback(
                            context, recovered.interrupt_id or ""
                        )
                    else:
                        await repo.capture_review(
                            context,
                            recovered.interrupt_id or "",
                            recovered.screenplay or "",
                        )
                    return
            except Exception:  # noqa: BLE001 -- unavailable evidence cannot grant execution or retry
                logging.getLogger(__name__).info(
                    "production_review_recovery_unavailable attempt=%s",
                    lease.attempt_id,
                )
            with contextlib.suppress(StaleExecution):
                await repo.fail(
                    context,
                    True,
                    "Generation outcome is being checked. Retry is disabled until resolved.",
                )
        else:
            async with transaction(resources.engine) as db:
                job = await db.get(ProductionJob, lease.job_id, with_for_update=True)
                row = await db.get(
                    ProductionAttempt, lease.attempt_id, with_for_update=True
                )
                if job and row and current(job, lease, now_utc()):
                    row.status = "failed"
                    row.finished_at = now_utc()
                    row.updated_at = now_utc()
                    row.version += 1
                    row.failure_code = "production_unavailable"
                    row.failure_message = "Production could not start. Check runtime and reference availability."
                    row.retry_allowed = True
                    row.reconciliation_status = "resolved"
                    job.status = "failed"


async def expire_leases(resources: Resources) -> None:
    """Classify expired execution honestly; never reclaim it as a fresh generation start."""
    async with transaction(resources.engine) as db:
        jobs = (
            await db.scalars(
                select(ProductionJob)
                .where(
                    ProductionJob.status == "leased",
                    ProductionJob.lease_expires_at < now_utc(),
                )
                .with_for_update(skip_locked=True)
            )
        ).all()
        for job in jobs:
            row = await db.get(ProductionAttempt, job.attempt_id, with_for_update=True)
            job.status = "failed"
            if row and row.status not in {"ready", "failed", "needs_approval"}:
                row.status = "failed"
                row.finished_at = now_utc()
                row.updated_at = now_utc()
                row.version += 1
                row.outcome_unresolved = True
                row.reconciliation_status = "pending"
                row.retry_allowed = False
                row.failure_code = "outcome_unresolved"
                row.failure_message = (
                    "Worker was interrupted. Checking the previous generation outcome."
                )
                row.reconciliation_next_check_at = now_utc()
        await recover_stranded_chunks(db)


async def recover_stranded_chunks(db: Any) -> None:
    """Return clips left Generating by an interrupted regeneration to Ready.

    A regeneration leaves its attempt Ready, so the attempt-level classification
    above never reaches the clip. Whenever no queued or leased job can still
    finish the work, the clip's original media is intact and playable, and only
    its status is wrong.

    Args:
        db: Open session inside the maintenance transaction.
    """
    unfinished = select(ProductionJob.attempt_id).where(
        ProductionJob.status.in_(("queued", "leased"))
    )
    stranded = (
        await db.scalars(
            select(ProductionChunk)
            .where(
                ProductionChunk.status == "generating",
                ProductionChunk.attempt_id.not_in(unfinished),
            )
            .with_for_update(skip_locked=True)
        )
    ).all()
    for chunk in stranded:
        attempt = await db.get(
            ProductionAttempt, chunk.attempt_id, with_for_update=True
        )
        # A chunk of an unpublished attempt is generating as part of that
        # attempt's own single job, which owns its outcome.
        if not attempt or attempt.status != "ready":
            continue
        chunk.status = "ready"
        chunk.error = (
            "The clip could not be regenerated. The original clip is unchanged."
        )
        attempt.version += 1
        attempt.updated_at = now_utc()


async def maintenance(resources: Resources, settings: ProductionSettings) -> None:
    """Sweep expired leases and refresh unresolved failures independently of generation."""
    from omni_filmmaker.application.use_cases.reconcile_production import (
        reconcile_production,
    )
    from omni_filmmaker.infrastructure.persistence.repositories.production_recovery import (
        ProductionRecovery,
    )
    from omni_filmmaker.infrastructure.providers.production_status import (
        ProductionStatus,
    )

    repo = ProductionRecovery(resources.engine)
    provider = ProductionStatus(
        resources.settings.google_api_key.get_secret_value()
        if resources.settings.google_api_key else None
    )
    queue = ProductionQueue(resources.engine)
    owner = "reconcile-" + str(uuid4())
    while True:
        await expire_leases(resources)
        async with transaction(resources.engine) as db:
            identifiers = list(
                (
                    await db.scalars(
                        select(ProductionAttempt.id)
                        .where(
                            ProductionAttempt.status == "failed",
                            ProductionAttempt.reconciliation_status == "pending",
                        )
                        .limit(100)
                    )
                ).all()
            )
        for identifier in identifiers:
            await repo.enqueue_reconciliation(identifier)
        # Recovery has its own capacity so a long generation cannot starve checks.
        lease = await queue.claim(
            owner, now_utc(), settings.production_lease_seconds, kinds=("reconcile",)
        )
        if lease:
            try:
                await asyncio.wait_for(
                    reconcile_production(
                        repo,
                        provider,
                        lease.attempt_id,
                        lease,
                        interval=settings.production_reconciliation_interval_seconds,
                        notice_seconds=settings.production_reconciliation_notice_seconds,
                    ),
                    settings.production_reconciliation_pass_seconds,
                )
            except TimeoutError:
                pass  # No observation or timeout is proof of provider termination.
            finally:
                await queue.release(lease, now_utc())
        await asyncio.sleep(settings.production_scan_seconds)


async def remaining_execution_seconds(
    resources: Resources, lease: JobLease, limit: int
) -> float:
    """Deduct completed runtime turns from the attempt budget, excluding approval wait."""
    async with transaction(resources.engine) as db:
        turns = (
            await db.execute(
                select(RuntimeDispatch.created_at, RuntimeDispatch.updated_at).where(
                    RuntimeDispatch.attempt_id == lease.attempt_id,
                    RuntimeDispatch.state == "closed",
                )
            )
        ).all()
    spent = sum(max(0.0, (end - start).total_seconds()) for start, end in turns)
    return max(0.0, limit - spent)


async def run(once: bool = False) -> None:
    """Run configured concurrent consumers with independent maintenance and heartbeats."""
    settings = ProductionSettings()
    resources = Resources(get_settings())
    queue = ProductionQueue(resources.engine)

    async def consume() -> None:
        """Claim and supervise one bounded job at a time without replaying expired work."""
        owner = str(uuid4())
        while True:
            lease = await queue.claim(
                owner,
                now_utc(),
                settings.production_lease_seconds,
                kinds=("start", "resume", "regenerate"),
            )
            if lease and lease.kind == "regenerate":
                # A paid generation outlives the lease window, so this renews it
                # for exactly as long as the work actually runs.
                pulse = asyncio.create_task(heartbeat(queue, lease, settings))
                try:
                    await regenerate(resources, settings, lease)
                finally:
                    pulse.cancel()
                    with contextlib.suppress(asyncio.CancelledError, StaleExecution):
                        await pulse
            elif lease:
                remaining = await remaining_execution_seconds(
                    resources, lease, settings.production_active_deadline_seconds
                )
                task = asyncio.create_task(execute(resources, settings, lease))
                pulse = asyncio.create_task(heartbeat(queue, lease, settings))
                try:
                    done, _ = await asyncio.wait(
                        {task, pulse},
                        timeout=remaining,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if task not in done:
                        task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await task
                finally:
                    pulse.cancel()
                    with contextlib.suppress(asyncio.CancelledError, StaleExecution):
                        await pulse
            if once:
                return
            if not lease:
                await asyncio.sleep(settings.production_scan_seconds)

    sweep = asyncio.create_task(maintenance(resources, settings))
    try:
        await asyncio.gather(
            *(consume() for _ in range(settings.production_worker_concurrency))
        )
    finally:
        sweep.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await sweep
        await resources.close()


def main() -> None:
    """Run the production worker; --once is useful for controlled integration fixtures."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    try:
        asyncio.run(run(parser.parse_args().once))
    except KeyboardInterrupt:
        pass  # asyncio.run has already cancelled tasks and run their cleanup.


if __name__ == "__main__":
    main()
