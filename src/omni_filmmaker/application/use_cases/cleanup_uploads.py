"""Recoverable generation-specific cleanup of abandoned creation attempts."""

import asyncio

from omni_filmmaker.application.ports.project_repository import ProjectPersistence
from omni_filmmaker.application.ports.projects import ObjectStorage
from omni_filmmaker.application.ports.resources import Clock
from omni_filmmaker.application.use_cases.upload_reference import matches
from omni_filmmaker.domain.exceptions import ApplicationError


async def cleanup_one(
    repo: ProjectPersistence, store: ObjectStorage, clock: Clock
) -> bool:
    """Clean one expired attempt via repo/store/clock; a failed/crashed lease is reclaimable after five minutes."""
    snapshot = await repo.claim_cleanup(clock.now())
    if snapshot is None:
        return False
    lease = snapshot.lease_token
    assert lease is not None
    generation = snapshot.generation
    if snapshot.object_key:
        if generation is None:
            metadata = await asyncio.to_thread(
                store.metadata, snapshot.bucket_name, snapshot.object_key
            )
            if metadata:
                if not matches(snapshot, metadata):
                    raise ApplicationError(
                        "conflict", "Cleanup object ownership could not be verified."
                    )
                generation = metadata.generation
                await repo.cleaning_generation(
                    snapshot.owner_id,
                    snapshot.attempt_id,
                    lease,
                    generation,
                    clock.now(),
                )
        if generation is not None:
            await asyncio.to_thread(
                store.delete, snapshot.bucket_name, snapshot.object_key, generation
            )
    await repo.finish_cleanup(
        snapshot.owner_id, snapshot.attempt_id, lease, clock.now()
    )
    return True
