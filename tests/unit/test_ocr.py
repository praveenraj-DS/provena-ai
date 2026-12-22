"""OCR: PDF pages that are pictures, image uploads, and the owner notice.

Tesseract itself is not needed here: `ocr.available` and `ocr.read_text` are
replaced, while image handling (Pillow, pypdf) runs for real.
"""

import io

import pytest
from PIL import Image

from app.core.errors import IngestionError
from app.services.ingestion import loaders, ocr
from app.services.ingestion.loaders import Line, file_type, load_image, load_pdf
from app.services.ingestion.pipeline import LOW_TEXT_NOTICE, OCR_NOTICE, notice_for
from tests.factories import make_pdf

TICKET_TEXT = "DOCTOR DOOM — THE KING\nDATE\n19/12/2026\nCINEMA\nCineVerse\nTIME\n2:30 pm\n"


def image_pdf(size=(400, 600), color="black") -> bytes:
    """A real PDF whose only page is a picture, like a poster or ticket."""
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PDF")
    return buf.getvalue()


def png(size=(300, 200), color="white") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def tesseract(monkeypatch):
    """OCR available; records the images it was asked to read."""
    seen = []

    def read_text(img):
        seen.append(img.size)
        return TICKET_TEXT

    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "read_text", read_text)
    return seen


@pytest.fixture
def no_tesseract(monkeypatch):
    monkeypatch.setattr(ocr, "available", lambda: False)


# ---------- PDF ----------

def test_picture_page_is_read_with_ocr(tesseract):
    lines = load_pdf(image_pdf(), "ticket.pdf")
    assert len(tesseract) == 1
    texts = [line.text for line in lines]
    assert "19/12/2026" in texts and "2:30 pm" in texts
    assert all(line.ocr and line.page == 1 for line in lines)
    assert [line.number for line in lines] == list(range(1, len(lines) + 1))


def test_text_heavy_page_skips_ocr(tesseract):
    long_lines = [f"Line {i} with plenty of ordinary words in it" for i in range(10)]
    lines = load_pdf(make_pdf([long_lines]), "doc.pdf")
    assert tesseract == []
    assert not any(line.ocr for line in lines)


def test_without_tesseract_picture_pdf_has_no_text(no_tesseract):
    with pytest.raises(IngestionError, match="No readable text"):
        load_pdf(image_pdf(), "ticket.pdf")


def test_small_pictures_like_logos_are_skipped(tesseract):
    with pytest.raises(IngestionError, match="No readable text"):
        load_pdf(image_pdf(size=(60, 60)), "logo.pdf")
    assert tesseract == []


# ---------- Image files ----------

def test_image_upload_is_read(tesseract):
    lines = load_image(png(), "ticket.png")
    assert "CineVerse" in [line.text for line in lines]
    assert all(line.ocr and line.page is None for line in lines)


def test_image_upload_without_tesseract_fails_clearly(no_tesseract):
    with pytest.raises(IngestionError, match="images isn't set up"):
        load_image(png(), "ticket.png")


def test_broken_image_fails_clearly(tesseract):
    with pytest.raises(IngestionError, match="could not be opened"):
        load_image(b"not an image", "x.png")


@pytest.mark.parametrize("name", ["a.png", "b.JPG", "c.jpeg", "d.webp"])
def test_image_extensions_are_supported(name):
    assert file_type(name) == "image"


# ---------- Cleaning and preparing ----------

def test_noise_from_artwork_is_dropped():
    raw = "DOOMSDAY\n|| ~~ //\n=_=\nSeat F18\n a\n"
    assert loaders._ocr_lines(raw) == ["DOOMSDAY", "Seat F18"]


def test_dark_designs_are_flipped_to_dark_text_on_light():
    out = ocr.prepare(Image.new("RGB", (2000, 2000), (10, 10, 10)))
    assert out.mode == "L" and out.getpixel((0, 0)) > 200


def test_small_images_are_enlarged_and_huge_ones_shrunk():
    assert max(ocr.prepare(Image.new("RGB", (500, 300), "white")).size) == ocr.MIN_SIDE
    assert max(ocr.prepare(Image.new("RGB", (100, 50), "white")).size) == 300  # at most 3x
    assert max(ocr.prepare(Image.new("RGB", (6000, 1000), "white")).size) == ocr.MAX_SIDE


# ---------- Notice for the owner ----------

def test_notice_when_text_came_from_ocr():
    assert notice_for([Line("x", 1, ocr=True)], "pdf") == OCR_NOTICE


def test_notice_when_pdf_has_very_little_text():
    assert notice_for([Line("Print at 100%", 1, page=1)], "pdf") == LOW_TEXT_NOTICE


def test_no_notice_for_normal_documents():
    assert notice_for([Line("word " * 100, 1, page=1)], "pdf") is None
    assert notice_for([Line("a: 1", 2, row_id=1)], "csv") is None


def test_prepared_image_is_pure_black_and_white():
    img = Image.new("RGB", (1200, 400), (200, 200, 200))
    img.paste((60, 60, 60), (100, 100, 600, 200))  # grey "ink" block
    colours = {c for _, c in ocr.prepare(img).getcolors()}
    assert colours == {0, 255}


def test_upscaling_uses_whole_number_factors():
    assert ocr.prepare(Image.new("RGB", (900, 260), "white")).size == (1800, 520)


def test_huge_images_are_refused_but_big_photos_are_halved(monkeypatch):
    monkeypatch.setattr(ocr, "MAX_PIXELS", 100_000)
    with pytest.raises(ocr.OcrError, match="too large"):
        ocr.open_image(png((400, 300)))
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), "white").save(buf, "JPEG")
    assert ocr.open_image(buf.getvalue()).size == (200, 150)


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
def test_transparent_areas_become_white(mode):
    img = Image.new("RGBA", (1000, 10), (0, 0, 0, 0))
    img.paste((0, 0, 0, 255), (0, 0, 300, 10))
    out = ocr.prepare(img.convert(mode))
    assert out.getpixel((10, 5)) == 0 and out.getpixel((900, 5)) == 255


def test_tesseract_failure_is_not_reported_as_a_timeout(monkeypatch):
    import pytesseract

    def fail(*a, **k):
        raise pytesseract.TesseractError(1, "bad")
    monkeypatch.setattr(pytesseract, "image_to_string", fail)
    with pytest.raises(ocr.OcrError, match="could not be read"):
        ocr.read_text(Image.new("L", (10, 10)))
