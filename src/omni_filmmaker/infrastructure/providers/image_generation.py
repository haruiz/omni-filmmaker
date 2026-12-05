"""One-shot Gemini image generation with validated, private preview bytes."""

import asyncio
import base64

from google import genai

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.infrastructure.artifacts.image_validation import validate_image


class ImageGeneration:
    """Generate an image preview on explicit request; never automatically replay paid calls."""

    def __init__(self, model: str, api_key: str | None) -> None:
        """Keep model and optional API credential until a user requests an image."""
        self.model, self.api_key = model, api_key

    async def generate(self, prompt: str) -> dict[str, str]:
        """Return validated base64 image data for prompt, or a safe actionable provider error."""
        try:
            with genai.Client(
                api_key=self.api_key,
                http_options={"timeout": 120000, "retry_options": {"attempts": 0}},
            ) as client:
                client.interactions.sdk_configuration.retry_config = None
                result = await asyncio.to_thread(
                    client.interactions.create, model=self.model, input=prompt
                )
                image = result.output_image
                if image is None or not image.data:
                    raise ApplicationError(
                        "validation",
                        "Google did not return an image. Revise the image prompt and try again.",
                    )
                if len(image.data) > 28_000_000:
                    raise ApplicationError(
                        "too_large",
                        "The generated image is too large. Request a smaller image.",
                    )
                data = base64.b64decode(image.data, validate=True)
                details = await asyncio.to_thread(validate_image, data)
                return {
                    "data": base64.b64encode(data).decode(),
                    "content_type": details.content_type,
                    "filename": f"generated-reference.{details.extension}",
                }
        except ApplicationError:
            raise
        except Exception as error:
            body = getattr(error, "body", {})
            detail = body.get("error", body) if isinstance(body, dict) else {}
            if isinstance(detail, dict) and detail.get("code") == "content_blocked":
                message = "Google blocked this image prompt under its content policy. Revise the prompt or upload a different reference image."
            elif getattr(error, "status_code", None) in {401, 403}:
                message = "Image generation credentials or permissions are invalid. Check the server's Google API configuration."
            elif getattr(error, "status_code", None) == 429:
                message = "Google's image generation quota is temporarily exhausted. Wait before trying again, or upload an image."
            else:
                message = "Image generation could not finish. No preview was saved. Check the model configuration or try again later; you can also upload an image."
            raise ApplicationError("unavailable", message) from error
