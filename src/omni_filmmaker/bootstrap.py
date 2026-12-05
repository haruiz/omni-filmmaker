"""Composition root for infrastructure lifetime and dependency injection."""

from omni_filmmaker.infrastructure.artifacts.gcs import GCSStorage
from omni_filmmaker.infrastructure.identity.passwords import ArgonPasswords
from omni_filmmaker.infrastructure.identity.tokens import SecureTokens, UTCClock
from omni_filmmaker.infrastructure.persistence.database import build_engine
from omni_filmmaker.infrastructure.providers.description_generation import DescriptionGeneration
from omni_filmmaker.infrastructure.providers.image_generation import ImageGeneration
from omni_filmmaker.infrastructure.settings import Settings


class Resources:
    """Process-owned adapters, initialized from validated settings.

    Args:
        settings: Backend configuration with required secrets.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.engine = build_engine(settings)
        self.tokens = SecureTokens(settings.token_hash_key.get_secret_value().encode())
        self.clock = UTCClock()
        self.passwords = ArgonPasswords()
        self.storage = GCSStorage()
        self.description_generator = DescriptionGeneration(
            settings.description_generation_model,
            settings.google_api_key.get_secret_value() if settings.google_api_key else None,
        )
        self.image_generator = ImageGeneration(
            settings.image_generation_model,
            settings.google_api_key.get_secret_value()
            if settings.google_api_key
            else None,
        )

    async def close(self) -> None:
        """Release pooled database resources."""
        await self.engine.dispose()
