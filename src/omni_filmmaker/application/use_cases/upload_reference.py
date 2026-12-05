"""Validate, reconcile and attach one original image without duplicate writes."""

import asyncio
from collections.abc import Callable
from io import BytesIO
from uuid import UUID

from omni_filmmaker.application.ports.project_repository import ProjectPersistence
from omni_filmmaker.application.ports.projects import ObjectMetadata, ObjectStorage
from omni_filmmaker.application.ports.resources import Clock, Tokens
from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ImageDetails, ProjectSnapshot


def matches(snapshot: ProjectSnapshot, metadata: ObjectMetadata) -> bool:
    """Check metadata ownership, digest and size against snapshot before reusing/deleting an object."""
    return (
        metadata.size_bytes == snapshot.size_bytes
        and metadata.metadata.get("sha256") == snapshot.expected_sha256
        and (metadata.metadata.get("project_id") == str(snapshot.id))
        and (metadata.metadata.get("attempt_id") == str(snapshot.attempt_id))
    )


async def upload_reference(
    repo: ProjectPersistence,
    store: ObjectStorage,
    validate: Callable[[bytes], ImageDetails],
    clock: Clock,
    tokens: Tokens,
    owner: UUID,
    identifier: UUID,
    token: str,
    data: bytes,
) -> ProjectSnapshot:
    """Upload data for owner/identifier through injected repo/store/validate, then revalidate token at commit."""
    snapshot = await repo.claim(owner, identifier, clock.now())
    if snapshot.attempt_state == "completed":
        return snapshot
    lease = snapshot.lease_token
    assert lease is not None
    try:
        details = await asyncio.to_thread(validate, data)
        if (
            details.sha256 != snapshot.expected_sha256
            or details.size_bytes != snapshot.size_bytes
        ):
            raise ApplicationError(
                "conflict",
                "Reselect the original image used for this creation attempt.",
            )
        snapshot = await repo.prepare(owner, identifier, lease, details, clock.now())
        assert snapshot.object_key is not None
        metadata = await asyncio.to_thread(
            store.metadata, snapshot.bucket_name, snapshot.object_key
        )
        if metadata is None:
            try:
                metadata = await asyncio.to_thread(
                    store.upload,
                    snapshot.bucket_name,
                    snapshot.object_key,
                    BytesIO(data),
                    details.content_type,
                    {
                        "project_id": str(snapshot.id),
                        "attempt_id": str(identifier),
                        "sha256": details.sha256,
                    },
                )
            except (FileExistsError, ApplicationError):
                metadata = await asyncio.to_thread(
                    store.metadata, snapshot.bucket_name, snapshot.object_key
                )
                if metadata is None:
                    raise ApplicationError(
                        "storage_unavailable",
                        "Unable to confirm image storage. Retry this upload.",
                    )
        if not matches(snapshot, metadata):
            raise ApplicationError(
                "conflict",
                "Stored image metadata does not match this creation attempt.",
            )
        return await repo.finalize(
            owner,
            identifier,
            lease,
            metadata.generation,
            tokens.digest(token),
            clock.now(),
        )
    except ApplicationError as exc:
        await repo.fail(owner, identifier, lease, exc.code)
        raise
