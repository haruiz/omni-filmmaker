"""Generate text using Gemini from a terminal, notebook, or Python script.

Install google-genai>=2.34.0 and set GEMINI_API_KEY before generating text.
"""

import argparse
import os
import sys
from collections.abc import Sequence

from google import genai
from google.genai import errors

DEFAULT_MODEL = "gemini-4-hydrogen"


def generate_text(
    prompt: str,
    model: str = DEFAULT_MODEL,
    system_instruction: str | None = None,
) -> str:
    """Generate a single text response using the Gemini Interactions API.

    Args:
        prompt: The request to send to Gemini.
        model: A Gemini text model ID available to your API key.
        system_instruction: Optional guidance on the model's role, tone, or format.

    Returns:
        The generated text with surrounding whitespace removed.

    Raises:
        ValueError: If the prompt is blank or GEMINI_API_KEY is unset.
        RuntimeError: If Gemini returns no text.
        errors.APIError: If the Gemini API rejects the request.
    """
    if not prompt.strip():
        raise ValueError("Enter a prompt with at least one non-whitespace character.")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("Set the GEMINI_API_KEY environment variable.")

    with genai.Client(api_key=api_key, vertexai=False) as client:
        interaction = client.interactions.create(
            model=model,
            input=prompt,
            **({"system_instruction": system_instruction} if system_instruction else {}),
        )

    text = (interaction.output_text or "").strip()
    if not text:
        raise RuntimeError("Gemini returned no text.")
    return text


def main(argv: Sequence[str] | None = None) -> int:
    """Print generated text for the given CLI arguments, or process arguments if omitted.

    Returns zero on success and one when generation fails. Argument parsing
    follows the standard argparse exit behavior.
    """
    parser = argparse.ArgumentParser(description="Generate text with Gemini.")
    parser.add_argument("prompt", help="Prompt to send to Gemini. Quote multiline text.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini text model ID (default: {DEFAULT_MODEL}).")
    parser.add_argument("--system-instruction", help="Optional role, tone, or format guidance.")
    args = parser.parse_args(argv)
    try:
        text = generate_text(args.prompt, args.model, args.system_instruction)
    except (ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    except errors.APIError as error:
        print(f"Gemini API error ({error.code}): {error.status or 'Request failed'}", file=sys.stderr)
        return 1
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
