"""Read text out of pictures (OCR) with Tesseract.

Used for PDF pages that are mostly images (posters, tickets, scans) and for
uploaded PNG/JPG/WEBP files. Tesseract is a separate program: the Docker image
installs it. Without it, `available()` is False and callers skip OCR.
"""

import io
import logging
import shutil
from functools import lru_cache

from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)

# Bounds so one upload can't eat the small server's memory or minutes.
MAX_PIXELS = 30_000_000        # refuse bigger images outright
MAX_SIDE = 5000                # shrink longer sides to this before OCR
MIN_SIDE = 1000                # enlarge small images: tiny text reads badly
TIMEOUT_SECONDS = 60

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class OcrError(Exception):
    """The image could not be opened or read."""


@lru_cache
def available() -> bool:
    if shutil.which("tesseract") is None:
        log.warning("OCR disabled: the tesseract program is not installed")
        return False
    return True


def open_image(data: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise OcrError("The image could not be opened.") from exc
    return img


def prepare(img: Image.Image) -> Image.Image:
    """Greyscale, dark-on-light, and a size Tesseract reads well."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        # Transparent areas become white instead of black.
        img = img.convert("RGBA")
        bg = Image.new("RGBA", img.size, "white")
        img = Image.alpha_composite(bg, img)
    gray = img.convert("L")

    # Tesseract expects dark text on a light background; flip dark designs.
    histogram = gray.histogram()
    mean = sum(i * n for i, n in enumerate(histogram)) / max(1, sum(histogram))
    if mean < 110:
        gray = ImageOps.invert(gray)

    w, h = gray.size
    longest = max(w, h)
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
    elif longest < MIN_SIDE:
        scale = min(3.0, MIN_SIDE / longest)
    else:
        scale = 1.0
    if scale != 1.0:
        gray = gray.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                           Image.Resampling.LANCZOS)
    return gray


def read_text(img: Image.Image) -> str:
    """All text Tesseract finds in the image, line by line."""
    import pytesseract  # imported here so the app starts without it

    try:
        return pytesseract.image_to_string(prepare(img), timeout=TIMEOUT_SECONDS)
    except RuntimeError as exc:  # pytesseract's timeout
        raise OcrError("Reading text from the image took too long.") from exc
    except pytesseract.TesseractError as exc:
        raise OcrError("The image text could not be read.") from exc
