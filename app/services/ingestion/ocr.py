"""Read text out of pictures (OCR) with Tesseract.

Used for PDF pages that are mostly images (posters, tickets, scans) and for
uploaded PNG/JPG/WEBP files. Tesseract is a separate program: the Docker image
installs it. Without it, `available()` is False and callers skip OCR.
"""

import io
import logging
import math
import shutil
from functools import lru_cache

from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger(__name__)

# Bounds so one upload can't eat the small server's memory or minutes.
MAX_PIXELS = 30_000_000        # refuse bigger images (big JPEG photos are halved first)
MAX_SIDE = 5000                # shrink longer sides to this before OCR
MIN_SIDE = 1000                # enlarge small images: tiny text reads badly
TIMEOUT_SECONDS = 60

Image.MAX_IMAGE_PIXELS = MAX_PIXELS

_TOO_LARGE = "The image is too large. Please use one with fewer than 30 million pixels."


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
        # Pillow itself only refuses images above twice MAX_IMAGE_PIXELS.
        # JPEGs can be decoded at half size, so large phone photos still work.
        if img.width * img.height > MAX_PIXELS:
            img.draft(None, (img.width // 2, img.height // 2))
        if img.width * img.height > MAX_PIXELS:
            raise OcrError(_TOO_LARGE)
        img.load()
    except Image.DecompressionBombError as exc:
        raise OcrError(_TOO_LARGE) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise OcrError("The image could not be opened.") from exc
    return img


def _otsu_threshold(gray: Image.Image) -> int:
    """The grey level that best splits the image into ink and background."""
    hist = gray.histogram()
    total = sum(hist)
    weighted_total = sum(i * n for i, n in enumerate(hist))
    best_t, best_var, below, weighted_below = 127, -1.0, 0, 0
    for t, n in enumerate(hist):
        below += n
        weighted_below += t * n
        above = total - below
        if below == 0 or above == 0:
            continue
        diff = weighted_below / below - (weighted_total - weighted_below) / above
        var = below * above * diff * diff
        if var > best_var:
            best_t, best_var = t, var
    return best_t


def prepare(img: Image.Image) -> Image.Image:
    """Dark text on white, pure black-and-white, at a size Tesseract reads well."""
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        # Transparent areas become white instead of black. Done in greyscale:
        # colour copies of a big image would not fit in a small server's memory.
        if img.mode == "P":
            img = img.convert("RGBA")
        gray = Image.new("L", img.size, 255)
        gray.paste(img.convert("L"), mask=img.getchannel("A"))
    else:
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
        # Whole-number factors only: odd ones leave jagged edges after thresholding.
        scale = float(min(3, math.ceil(MIN_SIDE / longest)))
    else:
        scale = 1.0
    if scale != 1.0:
        gray = gray.resize((max(1, int(w * scale)), max(1, int(h * scale))),
                           Image.Resampling.LANCZOS)
    # Pure black and white: on designed images (tickets, posters) this stops
    # anti-aliased digits being misread, e.g. "2:30" as "2:50".
    threshold = _otsu_threshold(gray)
    return gray.point(lambda p: 255 if p > threshold else 0)


def read_text(img: Image.Image) -> str:
    """All text Tesseract finds in the image, line by line."""
    import pytesseract  # imported here so the app starts without it

    try:
        return pytesseract.image_to_string(prepare(img), timeout=TIMEOUT_SECONDS)
    except pytesseract.TesseractError as exc:  # a RuntimeError too, so catch it first
        raise OcrError("The image text could not be read.") from exc
    except RuntimeError as exc:  # pytesseract's timeout
        raise OcrError("Reading text from the image took too long.") from exc
