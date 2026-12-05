"""Create-only project output uploads and generation-pinned verification."""

import asyncio
import hashlib
from pathlib import Path

from omni_filmmaker.application.ports.production_artifacts import ProductionArtifact
from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage


class ProductionGCS:
    """Offload synchronous object storage without sharing database sessions."""

    def __init__(self, storage: GCSStorage | None = None) -> None:
        """Use existing GCS adapter or an injected fixture adapter."""
        self.storage = storage or GCSStorage()

    async def upload(
        self, source: Path, bucket: str, key: str, mime: str
    ) -> ProductionArtifact:
        """Upload to an exact server-selected key and verify size/digest/generation."""

        def write() -> ProductionArtifact:
            """Hash and stream a file using a generation-safe create-only upload."""
            with source.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                stream.seek(0)
                try:
                    result = self.storage.upload(
                        bucket, key, stream, mime, {"sha256": digest}
                    )
                except FileExistsError:
                    # Reconcile an acknowledged create whose database commit was interrupted.
                    result = self.storage.metadata(bucket, key)
                    if (
                        result is None
                        or result.metadata.get("sha256") != digest
                        or result.size_bytes != source.stat().st_size
                    ):
                        raise ValueError(
                            "Existing output differs from this immutable artifact"
                        ) from None
            metadata = self.storage.metadata(bucket, key)
            if (
                metadata is None
                or metadata.generation != result.generation
                or metadata.size_bytes != source.stat().st_size
                or metadata.metadata.get("sha256") != digest
            ):
                raise ValueError("Uploaded artifact verification failed")
            return ProductionArtifact(
                bucket, key, result.generation, digest, result.size_bytes, mime
            )

        return await asyncio.to_thread(write)

    async def verify(self, artifact: ProductionArtifact) -> bool:
        """Verify the saved object identity without changing or replacing stored media."""
        metadata = await asyncio.to_thread(
            self.storage.metadata, artifact.bucket, artifact.key
        )
        return (
            metadata is not None
            and metadata.generation == artifact.generation
            and metadata.size_bytes == artifact.size_bytes
            and metadata.metadata.get("sha256") == artifact.sha256
        )
