"""One isolated Pillow decode; stdout carries only validated format metadata."""

import json
import resource
import sys
import warnings

from PIL import Image, UnidentifiedImageError


def main() -> int:
    """Validate the file in argv under pixel/memory bounds; return a stable exit category."""
    if sys.platform.startswith("linux"):
        resource.setrlimit(resource.RLIMIT_AS, (536870912, 536870912))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(sys.argv[1]) as image:
                if image.width * image.height > 40000000:
                    return 11
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    return 12
                if (
                    getattr(image, "is_animated", False)
                    or getattr(image, "n_frames", 1) != 1
                ):
                    return 13
                detected = image.format
                image.verify()
            with Image.open(sys.argv[1]) as image:
                image.load()
        print(json.dumps({"format": detected}))
        return 0
    except MemoryError:
        return 14
    except (Image.DecompressionBombWarning, Image.DecompressionBombError):
        return 11
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError):
        return 13


if __name__ == "__main__":
    raise SystemExit(main())
