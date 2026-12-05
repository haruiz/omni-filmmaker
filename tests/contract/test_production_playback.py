"""Owner-authenticated GET/HEAD and byte-range HTTP contracts."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAsset,
    ProductionAttempt,
    ProductionChunk,
)
from omni_filmmaker.infrastructure.persistence.models.projects import ProjectRecord
from tests.contract.test_projects import owner_token
from tests.fixtures.adapters import FakeStorage
from tests.fixtures.client import AsyncTestClient


class RangeStorage(FakeStorage):
    """Fixture bytes for precise HTTP range semantics; real decoding is tested separately."""

    def read_range(
        self, bucket: str, key: str, generation: int, start: int, end: int
    ) -> bytes:
        """Return only requested pinned fixture bytes."""
        assert generation == 7
        return b"0123456789"[start : end + 1]


@pytest.mark.anyio
async def test_private_media_ranges(
    account_client: AsyncTestClient, initialized_database: AsyncEngine
) -> None:
    """Preserve all media status/header semantics while enforcing owner/attempt/asset identity."""
    client = account_client
    token = await owner_token(client, initialized_database)
    headers = {"Authorization": "Bearer " + token}
    owner = UUID((await client.get("/v1/me", headers=headers)).json()["id"])
    project, attempt, chunk, asset, movie = (uuid4() for _ in range(5))
    now = datetime.now(UTC)
    async with transaction(initialized_database) as db:
        db.add(
            ProjectRecord(
                id=project,
                owner_id=owner,
                title="Fixture",
                description="Media",
                duration_seconds=Decimal(1),
                language="English",
                video_type="narrative",
                bucket_name="fixture",
                prefix=f"projects/{project}/",
                state="draft",
                created_at=now,
                updated_at=now,
            )
        )
        await db.flush()
        db.add(
            ProductionAttempt(
                id=attempt,
                project_id=project,
                owner_id=owner,
                status="ready",
                snapshot={"duration_text": "1"},
                snapshot_digest="fixture",
                runtime_session_id=str(attempt),
                created_at=now,
                updated_at=now,
                started_at=now,
                finished_at=now,
                completed_chunks=1,
                total_chunks=1,
            )
        )
        await db.flush()
        db.add(
            ProductionChunk(
                id=chunk,
                attempt_id=attempt,
                sequence=1,
                planned_duration_text="1",
                actual_duration_text="1",
                status="ready",
                asset_id=asset,
            )
        )
        await db.flush()
        for identifier, kind, chunk_id in [
            (asset, "chunk", chunk),
            (movie, "movie", None),
        ]:
            db.add(
                ProductionAsset(
                    id=identifier,
                    attempt_id=attempt,
                    chunk_id=chunk_id,
                    kind=kind,
                    bucket="fixture",
                    object_key=str(identifier),
                    object_generation=7,
                    sha256="digest",
                    size_bytes=10,
                    content_type="video/mp4",
                    actual_duration_text="1",
                    frame_rate_numerator=30,
                    frame_rate_denominator=1,
                    verified_at=now,
                )
            )
    client.app.state.resources.storage = RangeStorage()
    base = f"/v1/projects/{project}/productions/{attempt}"
    path = f"{base}/assets/{asset}"
    manifest = await client.get(base + "/timeline", headers=headers)
    assert manifest.status_code == 200
    assert manifest.json()["chunks"][0]["url"].endswith(str(asset))
    for range_header, status, expected in [
        (None, 200, b"0123456789"),
        ("bytes=2-4", 206, b"234"),
        ("bytes=7-", 206, b"789"),
        ("bytes=-2", 206, b"89"),
        ("bytes=1-2,4-5", 200, b"0123456789"),
    ]:
        response = await client.get(
            path,
            headers={**headers, **({"Range": range_header} if range_header else {})},
        )
        assert response.status_code == status and response.content == expected
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert int(response.headers["content-length"]) == len(expected)
    head = await client.head(path, headers={**headers, "Range": "bytes=2-4"})
    assert (
        head.status_code == 206
        and head.content == b""
        and head.headers["content-range"] == "bytes 2-4/10"
    )
    mismatch = await client.get(
        path, headers={**headers, "Range": "bytes=2-4", "If-Range": "different"}
    )
    assert mismatch.status_code == 200 and len(mismatch.content) == 10
    assert (
        await client.get(path, headers={**headers, "Range": "bytes=bad"})
    ).status_code == 400
    outside = await client.get(path, headers={**headers, "Range": "bytes=10-"})
    assert (
        outside.status_code == 416 and outside.headers["content-range"] == "bytes */10"
    )
    assert (await client.get(path)).status_code == 401
    other = await owner_token(client, initialized_database)
    assert (
        await client.get(path, headers={"Authorization": "Bearer " + other})
    ).status_code == 404
    assert (
        await client.get(f"{base}/assets/{uuid4()}", headers=headers)
    ).status_code == 404
