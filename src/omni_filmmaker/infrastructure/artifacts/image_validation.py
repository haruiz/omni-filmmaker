"""Bounded original-image validation in an isolated process with a supervised deadline."""

import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from omni_filmmaker.domain.exceptions import ApplicationError
from omni_filmmaker.domain.projects.entities import ImageDetails

WORKER = Path(__file__).resolve().parents[2] / "workers/image_validation.py"


def validate_image(data: bytes) -> ImageDetails:
    """Validate original data within 20 MiB, 40M pixels, 512 MiB worker memory and ten seconds."""
    if not data:
        raise ApplicationError(
            "validation", "Choose a nonempty image.", {"image": "Image is empty."}
        )
    if len(data) > 20971520:
        raise ApplicationError(
            "too_large", "Image exceeds 20 MiB.", {"image": "Choose a smaller image."}
        )
    with tempfile.NamedTemporaryFile(suffix=".image") as source:
        source.write(data)
        source.flush()
        try:
            process = subprocess.Popen(
                [sys.executable, str(WORKER), source.name],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise ApplicationError(
                "validation_unavailable",
                "Image validation is unavailable. Please retry.",
            ) from exc
        start = time.monotonic()
        try:
            while process.poll() is None:
                if time.monotonic() - start >= 10:
                    process.kill()
                    process.wait()
                    raise ApplicationError(
                        "image_validation_limit",
                        "Image validation exceeded its resource limit.",
                        {"image": "Choose a smaller image."},
                    )
                if sys.platform == "darwin":
                    # macOS does not enforce RLIMIT_AS reliably; supervise resident memory as well.
                    sample = subprocess.run(
                        ["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
                        capture_output=True,
                        text=True,
                        timeout=1,
                        check=False,
                    )
                    if sample.stdout.strip().isdigit() and int(sample.stdout) > 524288:
                        process.kill()
                        process.wait()
                        raise ApplicationError(
                            "image_validation_limit",
                            "Image validation exceeded its memory limit.",
                            {"image": "Choose a smaller image."},
                        )
                time.sleep(0.01)
            output, _ = process.communicate()
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ApplicationError(
                "validation_unavailable",
                "Image validation is unavailable. Please retry.",
            ) from exc
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        if process.returncode != 0:
            code = {
                11: "image_dimensions_exceeded",
                12: "unsupported_type",
                13: "validation",
                14: "image_validation_limit",
            }.get(process.returncode, "validation_unavailable")
            raise ApplicationError(
                code,
                "Image could not be accepted.",
                {
                    "image": "Use a static JPEG, PNG or WebP up to 40 million pixels; try a smaller image."
                },
            )
    detected = json.loads(output)["format"]
    content, extension = {
        "JPEG": ("image/jpeg", "jpg"),
        "PNG": ("image/png", "png"),
        "WEBP": ("image/webp", "webp"),
    }[detected]
    return ImageDetails(content, extension, hashlib.sha256(data).hexdigest(), len(data))
