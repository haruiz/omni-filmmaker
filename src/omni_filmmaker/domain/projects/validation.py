"""Explicit movie settings; never infer, round or silently replace creative input."""

import re
from dataclasses import replace
from decimal import Decimal, InvalidOperation

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ProjectInput


def validate_project(value: ProjectInput) -> ProjectInput:
    """Return trimmed value with exact decimal value preserved, or field-specific validation errors."""
    fields: dict[str, str] = {}
    for name, maximum in [("title", 120), ("description", 2000)]:
        if not 1 <= len(getattr(value, name).strip()) <= maximum:
            fields[name] = f"Use 1–{maximum} characters."
    if not value.language.strip():
        fields["language"] = "Specify the video language."
    if value.video_type not in {"narrative", "dialogue", "mixed"}:
        fields["video_type"] = "Select a supported video type."
    try:
        duration = Decimal(value.duration_seconds)
        if not duration.is_finite() or duration <= 0:
            raise ValueError
    except (InvalidOperation, ValueError):
        fields["duration_seconds"] = "Enter a finite positive duration."
    if not 1 <= value.size_bytes <= 20971520:
        fields["image"] = "Choose a nonempty image up to 20 MiB."
    if not re.fullmatch(r"[a-f0-9]{64}", value.sha256):
        fields["image"] = "Image checksum is invalid."
    if not value.filename or len(value.filename) > 255:
        fields["image"] = "Choose an image with a filename up to 255 characters."
    if fields:
        raise ApplicationError("validation", "Check the project settings.", fields)
    return replace(
        value,
        title=value.title.strip(),
        description=value.description.strip(),
        language=value.language.strip(),
    )
