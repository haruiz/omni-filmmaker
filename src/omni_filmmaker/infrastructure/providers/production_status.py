"""Read-only provider reconciliation; errors and missing IDs never establish safety."""

import logging
import os
from datetime import UTC, datetime

from google import genai

from omni_filmmaker.domain.production.results import ProviderObservation


class ProductionStatus:
    """Look up persisted interaction IDs with a short per-read deadline."""

    def __init__(self, api_key: str | None = None) -> None:
        """Use explicit settings credentials before SDK environment fallbacks."""
        self.api_key = api_key or os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            logging.getLogger(__name__).warning(
                "production_reconciliation_unavailable reason=missing_google_api_key"
            )

    async def observe(self, identifier: str) -> ProviderObservation | None:
        """Return terminal or pending status without submitting, cancelling or retrying work."""
        if not self.api_key:
            return None
        try:
            async with genai.Client(api_key=self.api_key, vertexai=False, http_options={"timeout": 5000}).aio as client:
                result = await client.interactions.get(identifier, timeout=5)
                if result.id != identifier:
                    return None
                return ProviderObservation(
                    identifier, str(result.status), datetime.now(UTC)
                )
        except Exception:  # noqa: BLE001 -- absent evidence is safe; provider details remain private
            return None
