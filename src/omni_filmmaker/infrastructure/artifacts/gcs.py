"""Private GCS access with create-only writes and generation-specific reads/deletes."""

from functools import cached_property
from typing import BinaryIO

from google.api_core.exceptions import GoogleAPICallError, NotFound, PreconditionFailed
from google.auth.exceptions import DefaultCredentialsError
from google.cloud import storage
from google.cloud.storage.retry import DEFAULT_RETRY

from omni_filmmaker.application.ports.projects import ObjectMetadata
from omni_filmmaker.domain.exceptions import ApplicationError


class GCSStorage:
    """Use application-default credentials; never create buckets or issue public URLs."""

    @cached_property
    def client(self) -> storage.Client:
        """Resolve ADC only when storage is first used, reporting a retryable configuration error."""
        try:
            return storage.Client()
        except DefaultCredentialsError as exc:
            raise ApplicationError(
                "storage_unavailable", "Image storage is not configured."
            ) from exc

    def upload(
        self,
        bucket: str,
        key: str,
        stream: BinaryIO,
        content_type: str,
        metadata: dict[str, str],
    ) -> ObjectMetadata:
        """Create stream at bucket/key with validated type/metadata; never overwrite an object."""
        blob = self.client.bucket(bucket).blob(key)
        blob.metadata = metadata
        try:
            blob.upload_from_file(
                stream,
                content_type=content_type,
                if_generation_match=0,
                timeout=30,
                retry=DEFAULT_RETRY.with_deadline(90),
            )
        except PreconditionFailed as exc:
            raise FileExistsError(key) from exc
        except GoogleAPICallError as exc:
            raise ApplicationError(
                "storage_unavailable", "Image storage is unavailable. Please retry."
            ) from exc
        return ObjectMetadata(
            int(blob.generation), int(blob.size), dict(blob.metadata or {})
        )

    def metadata(self, bucket: str, key: str) -> ObjectMetadata | None:
        """Return current bucket/key metadata; distinguish missing objects from storage failures."""
        blob = self.client.bucket(bucket).blob(key)
        try:
            blob.reload(timeout=20, retry=DEFAULT_RETRY.with_deadline(60))
        except NotFound:
            return None
        except GoogleAPICallError as exc:
            raise ApplicationError(
                "storage_unavailable", "Image storage is unavailable."
            ) from exc
        return ObjectMetadata(
            int(blob.generation), int(blob.size), dict(blob.metadata or {})
        )

    def delete(self, bucket: str, key: str, generation: int) -> None:
        """Delete only generation at bucket/key, treating an already-missing generation as success."""
        blob = self.client.bucket(bucket).blob(key, generation=generation)
        try:
            blob.delete(
                if_generation_match=generation,
                timeout=20,
                retry=DEFAULT_RETRY.with_deadline(60),
            )
        except NotFound:
            return
        except GoogleAPICallError as exc:
            raise ApplicationError(
                "storage_unavailable", "Image cleanup is unavailable."
            ) from exc

    def read(self, bucket: str, key: str, generation: int) -> bytes:
        """Read the exact attached generation at bucket/key or report unavailable preview."""
        blob = self.client.bucket(bucket).blob(key, generation=generation)
        try:
            return blob.download_as_bytes(
                if_generation_match=generation,
                timeout=30,
                retry=DEFAULT_RETRY.with_deadline(60),
            )
        except GoogleAPICallError as exc:
            raise ApplicationError(
                "image_unavailable", "Reference image is temporarily unavailable."
            ) from exc

    def read_range(self, bucket: str, key: str, generation: int, start: int, end: int) -> bytes:
        """Read a bounded inclusive range pinned to an immutable object generation."""
        blob = self.client.bucket(bucket).blob(key, generation=generation)
        return blob.download_as_bytes(start=start, end=end, if_generation_match=generation,
                                      timeout=20, retry=None)
