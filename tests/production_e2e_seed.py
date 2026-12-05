"""Seed Ready media for a real verified browser owner in the disposable E2E schema."""

import asyncio
import hashlib
import json
import os
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

from omni_filmmaker.infrastructure.media.ffmpeg import FFmpegMedia
from omni_filmmaker.infrastructure.persistence.database import transaction
from omni_filmmaker.infrastructure.persistence.models.accounts import UserRecord
from omni_filmmaker.infrastructure.persistence.models.production import (
    ProductionAsset,
    ProductionAttempt,
    ProductionChunk,
)
from omni_filmmaker.infrastructure.persistence.models.projects import ProjectRecord


async def seed(email: str, count: int = 2) -> dict[str, str]:
    """Create two real one-second segments and a two-second movie without paid generation."""
    if count not in {1, 2, 10}:
        raise ValueError("Unsupported fixture chunk count")
    folder = Path("/private/tmp/omni-production-e2e-media")
    folder.mkdir(exist_ok=True)
    media = FFmpegMedia(30)
    chunk, movie = folder / "chunk.mp4", folder / "movie.mp4"
    await media.command("ffmpeg","-v","error","-y","-f","lavfi","-i","color=teal:s=320x180:r=30:d=1","-f","lavfi","-i","sine=frequency=440:duration=1","-c:v","libx264","-c:a","aac","-t","1","-movflags","+faststart",str(chunk))
    await media.assemble(tuple(chunk for _ in range(count)),movie)
    engine = create_async_engine(os.environ["TEST_DATABASE_URL"])
    try:
        async with transaction(engine) as db:
            owner = (await db.scalars(select(UserRecord).where(UserRecord.email_normalized==email))).one()
            project, attempt = uuid4(), uuid4()
            now = datetime.now(UTC)
            db.add(ProjectRecord(id=project,owner_id=owner.id,title="Timeline fixture",description="Controlled media preview",duration_seconds=Decimal(count),language="English",video_type="narrative",bucket_name="fixture",prefix=f"projects/{project}/",state="draft",created_at=now,updated_at=now))
            await db.flush()
            db.add(ProductionAttempt(id=attempt,project_id=project,owner_id=owner.id,status="ready",snapshot={"duration_text":str(count)},snapshot_digest="fixture",runtime_session_id=str(attempt),created_at=now,updated_at=now,started_at=now,finished_at=now,completed_chunks=count,total_chunks=count))
            await db.flush()
            for sequence in range(1, count + 1):
                identifier, asset = uuid4(),uuid4()
                db.add(ProductionChunk(id=identifier,attempt_id=attempt,sequence=sequence,planned_duration_text="1",actual_duration_text="1",status="ready",asset_id=asset))
                await db.flush()
                db.add(ProductionAsset(id=asset,attempt_id=attempt,chunk_id=identifier,kind="chunk",bucket="fixture",object_key=f"projects/{project}/productions/{attempt}/chunks/{identifier}.mp4",object_generation=1,sha256=hashlib.sha256(chunk.read_bytes()).hexdigest(),size_bytes=chunk.stat().st_size,content_type="video/mp4",actual_duration_text="1",frame_rate_numerator=30,frame_rate_denominator=1,verified_at=now))
            db.add(ProductionAsset(attempt_id=attempt,kind="movie",bucket="fixture",object_key=f"projects/{project}/productions/{attempt}/movie.mp4",object_generation=1,sha256=hashlib.sha256(movie.read_bytes()).hexdigest(),size_bytes=movie.stat().st_size,content_type="video/mp4",actual_duration_text=str(count),frame_rate_numerator=30,frame_rate_denominator=1,verified_at=now))
            row = await db.get(ProjectRecord,project)
            assert row
            row.latest_production_attempt_id=attempt
            return {"project":str(project),"attempt":str(attempt)}
    finally:
        await engine.dispose()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(seed(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 2))))
