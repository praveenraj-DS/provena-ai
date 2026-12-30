"""Turn a file or web page into lines of text that remember where they came from.

Every loader returns a list of Line. The position fields are what citations
show later, so each loader keeps the most precise position its format has:

    PDF   page + line on that page (text read from images follows the page text)
    Image line in the text read from the picture
    DOCX  paragraph number (Word files have no fixed pages or lines)
    CSV   line in the file, plus the data row number
    XLSX  sheet name + row number, as Excel shows them
    PPTX  slide number + line on that slide
    TXT   line in the file
    Web   line number in the cleaned page text
"""

import asyncio
import codecs
import csv
import io
import ipaddress
import re
import socket
import zipfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, time
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup, Tag
from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from pptx import Presentation
from pypdf import PdfReader

from app.core.errors import IngestionError
from app.services.ingestion import ocr, shop

MAX_PAGE_BYTES = 5 * 1024 * 1024
FETCH_TIMEOUT_SECONDS = 15.0
USER_AGENT = "ProvenaBot/0.1 (+document ingestion)"
MAX_REDIRECTS = 5
_REDIRECT_CODES = {301, 302, 303, 307, 308}

Resolver = Callable[[str], Awaitable[list[str]]]

_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class Line:
    text: str
    number: int               # 1-based position within its page / document
    page: int | None = None   # PDF page or PowerPoint slide
    row_id: int | None = None  # CSV and Excel tables: 1 = first data row
    ocr: bool = False          # read from a picture, so it may contain mistakes
    sheet: str | None = None   # Excel only


def _clean(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def _require_text(lines: list[Line], name: str) -> list[Line]:
    if not lines:
        raise IngestionError("No readable text found.", doc_name=name)
    return lines


# ---------- Text in pictures (OCR) ----------

# A PDF page with less text than this, and pictures on it, gets OCR.
OCR_PAGE_MIN_CHARS = 200
OCR_MAX_PAGES = 20             # per document, to bound processing time
OCR_MAX_IMAGES_PER_PAGE = 5
OCR_MIN_IMAGE_SIDE = 120       # skip icons and logos

_ALNUM = re.compile(r"[^\W_]", re.UNICODE)


def _ocr_lines(text: str) -> list[str]:
    """Clean OCR output, dropping lines that are mostly noise from artwork."""
    kept = []
    for raw in text.splitlines():
        cleaned = _clean(raw)
        letters = len(_ALNUM.findall(cleaned))
        if letters >= 2 and letters >= 0.5 * len(cleaned.replace(" ", "")):
            kept.append(cleaned)
    return kept


def _pdf_page_images(page) -> list:
    """The page's pictures big enough to hold text; unreadable ones skipped."""
    images = []
    try:
        for image_file in page.images:
            if len(images) >= OCR_MAX_IMAGES_PER_PAGE:
                break
            try:
                img = image_file.image
            except Exception:  # odd encodings (JBIG2, CMYK masks...) just skip
                continue
            if img is not None and min(img.size) >= OCR_MIN_IMAGE_SIDE:
                images.append(img)
    except Exception:
        return []
    return images


# ---------- PDF ----------

def load_pdf(data: bytes, name: str) -> list[Line]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError("The PDF is password-protected.", doc_name=name)
        lines: list[Line] = []
        ocr_pages = 0
        for page_no, page in enumerate(reader.pages, start=1):
            raw_lines = (page.extract_text() or "").splitlines()
            page_chars = 0
            for line_no, raw in enumerate(raw_lines, start=1):
                cleaned = _clean(raw)
                if cleaned:
                    lines.append(Line(cleaned, line_no, page=page_no))
                    page_chars += len(cleaned)

            # Mostly a picture (poster, ticket, scan): read the text in it.
            short = page_chars < OCR_PAGE_MIN_CHARS
            if short and ocr_pages < OCR_MAX_PAGES and ocr.available():
                images = _pdf_page_images(page)
                if images:
                    ocr_pages += 1
                    line_no = len(raw_lines)
                    for img in images:
                        try:
                            found = _ocr_lines(ocr.read_text(img))
                        except ocr.OcrError:
                            continue
                        for cleaned in found:
                            line_no += 1
                            lines.append(Line(cleaned, line_no, page=page_no, ocr=True))
    except IngestionError:
        raise
    except Exception as exc:  # damaged files make pypdf raise many unrelated types
        raise IngestionError("The PDF could not be read.", doc_name=name) from exc
    return _require_text(lines, name)


# ---------- Image ----------

def load_image(data: bytes, name: str) -> list[Line]:
    if not ocr.available():
        raise IngestionError("Reading text from images isn't set up on this server.",
                             doc_name=name)
    try:
        text = ocr.read_text(ocr.open_image(data))
    except ocr.OcrError as exc:
        raise IngestionError(str(exc), doc_name=name) from exc
    lines = [Line(t, n, ocr=True) for n, t in enumerate(_ocr_lines(text), start=1)]
    return _require_text(lines, name)


# ---------- DOCX ----------

def load_docx(data: bytes, name: str) -> list[Line]:
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises several unrelated types
        raise IngestionError("The Word file could not be read.", doc_name=name) from exc

    texts: list[str] = []
    # Paragraphs and tables in the order they appear in the document.
    for block in doc.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                cells = [_clean(c.text) for c in row.cells]
                # Merged cells repeat their text; keep each value once.
                unique = list(dict.fromkeys(c for c in cells if c))
                if unique:
                    texts.append(" | ".join(unique))
        else:
            cleaned = _clean(block.text)
            if cleaned:
                texts.append(cleaned)

    lines = [Line(t, n) for n, t in enumerate(texts, start=1)]
    return _require_text(lines, name)


# ---------- CSV ----------

def _decode(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")  # Excel's "Unicode Text"
    # cp1252 is what Excel on Windows writes: it has the euro sign and curly quotes.
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            pass
    return data.decode("latin-1")


def _delimiter(text: str) -> str:
    """The separator used in the header: Excel writes ';' in many countries."""
    header = next((ln for ln in text.splitlines() if ln.strip()), "")
    header = re.sub(r'"[^"]*"', "", header)  # separators inside quotes don't count
    return max(",;\t|", key=header.count)     # a tie keeps the comma


def _column_names(header: list[str]) -> list[str]:
    """Every column gets its own name, so repeated or blank headers lose nothing."""
    names: list[str] = []
    for n, raw in enumerate(header, start=1):
        base = _clean(raw) or f"column {n}"
        name, copy = base, 2
        while name in names:
            name, copy = f"{base} ({copy})", copy + 1
        names.append(name)
    return names


def load_csv(data: bytes, name: str) -> list[Line]:
    text = _decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    lines: list[Line] = []
    try:
        header = next((row for row in reader if any(c.strip() for c in row)), None)
        if header is None:
            raise IngestionError("The CSV file has no header row.", doc_name=name)
        names = _column_names(header)
        row_id = 0
        for row in reader:
            if not row:  # blank line
                continue
            row_id += 1
            parts = [f"{names[i] if i < len(names) else f'column {i + 1}'}: {_clean(v)}"
                     for i, v in enumerate(row) if _clean(v)]
            if parts:
                # reader.line_num = the file line where this row ended.
                lines.append(Line("; ".join(parts), reader.line_num, row_id=row_id))
    except csv.Error as exc:
        raise IngestionError("The CSV file is malformed.", doc_name=name) from exc
    return _require_text(lines, name)


# ---------- XLSX ----------

# Office files are zips, and a small one can unpack to gigabytes.
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_SHEET_ROWS = 20_000  # per file


def _check_unpacked_size(data: bytes, name: str) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
            raise IngestionError("The file is too large once opened. Please split it.",
                                 doc_name=name)


def _currency(number_format: str) -> str:
    """The currency a cell is shown with: "$", "₹", "AED"..., or nothing."""
    coded = re.search(r"\[\$([^\]-]+)", number_format)  # [$₹-4009]
    if coded:
        return coded.group(1).strip()
    plain = re.search(r"[$€£¥₹]", re.sub(r"\[[^\]]*\]", "", number_format))
    return plain.group(0) if plain else ""


def _cell_text(cell) -> str:
    """The value as the sheet shows it: 0.2 as "20%", a price with its currency."""
    value = cell.value
    if value is None or cell.data_type == "e":  # e: an error such as #N/A
        return ""
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d" if value.time() == time() else "%Y-%m-%d %H:%M")
    if isinstance(value, time):
        return value.strftime("%H:%M")
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        shown = cell.number_format or ""
        percent = "%" in shown
        text = f"{round(value * 100 if percent else value, 6):f}"
        text = text.rstrip("0").rstrip(".") if "." in text else text
        if percent:
            return f"{text}%"
        currency = _currency(shown)
        return f"{currency}{' ' if currency.isalpha() else ''}{text}"
    return _clean(str(value))


def load_xlsx(data: bytes, name: str) -> list[Line]:
    """Every visible sheet. The first row with two or more values holds the
    column names; rows above it (a title, a note) are kept as plain text."""
    lines: list[Line] = []
    book = None
    try:
        _check_unpacked_size(data, name)
        # read_only: the file is streamed, or a big sheet would fill the memory.
        # data_only: the results of formulas, not the formulas.
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        rows_read = 0
        for sheet in book.worksheets:
            if sheet.sheet_state != "visible":
                continue  # hidden on purpose: visitors must not see it
            # "Sheet1" says nothing; "Prices" helps search.
            prefix = "" if re.fullmatch(r"Sheet ?\d*", sheet.title) else f"{_clean(sheet.title)} – "
            sheet.reset_dimensions()  # some programs save a wrong size
            names: list[str] | None = None
            row_id = 0
            for number, row in enumerate(sheet.iter_rows(), start=1):
                values = [_cell_text(cell) for cell in row]
                filled = [v for v in values if v]
                if not filled:
                    continue
                rows_read += 1
                if rows_read > MAX_SHEET_ROWS:
                    raise IngestionError(
                        f"The file has more than {MAX_SHEET_ROWS:,} rows. Please split it.",
                        doc_name=name)
                if names is None:
                    if len(filled) >= 2:
                        names = _column_names(values)
                    else:
                        lines.append(Line(prefix + filled[0], number, sheet=sheet.title))
                    continue
                row_id += 1
                parts = [f"{names[i] if i < len(names) else f'column {i + 1}'}: {v}"
                         for i, v in enumerate(values) if v]
                lines.append(Line(prefix + "; ".join(parts), number, row_id=row_id,
                                  sheet=sheet.title))
    except IngestionError:
        raise
    except Exception as exc:  # damaged files raise many unrelated types
        raise IngestionError("The Excel file could not be read. If it has a password, "
                             "remove it and try again.", doc_name=name) from exc
    finally:
        if book is not None:
            book.close()
    return _require_text(lines, name)


# ---------- PPTX ----------

def _shape_texts(shapes) -> list[str]:
    texts: list[str] = []
    for shape in shapes:
        if hasattr(shape, "shapes"):  # a group
            texts += _shape_texts(shape.shapes)
        elif getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                cells = [_clean(cell.text) for cell in row.cells]
                if any(cells):
                    texts.append(" | ".join(c for c in cells if c))
        elif shape.has_text_frame:
            texts += [t for t in (_clean(p.text) for p in shape.text_frame.paragraphs) if t]
    return texts


def load_pptx(data: bytes, name: str) -> list[Line]:
    """The text on each slide. Hidden slides and speaker notes are left out:
    they are the presenter's own."""
    lines: list[Line] = []
    try:
        _check_unpacked_size(data, name)
        for number, slide in enumerate(Presentation(io.BytesIO(data)).slides, start=1):
            if slide.element.get("show") in ("0", "false"):
                continue
            lines += [Line(text, n, page=number)
                      for n, text in enumerate(_shape_texts(slide.shapes), start=1)]
    except IngestionError:
        raise
    except Exception as exc:  # damaged files raise many unrelated types
        raise IngestionError("The PowerPoint file could not be read. If it has a password, "
                             "remove it and try again.", doc_name=name) from exc
    return _require_text(lines, name)


# ---------- TXT ----------

def load_txt(data: bytes, name: str) -> list[Line]:
    text = _decode(data)
    if "\x00" in text:
        raise IngestionError("This does not look like a text file.", doc_name=name)
    cleaned = ((n, _clean(raw)) for n, raw in enumerate(text.splitlines(), start=1))
    return _require_text([Line(t, n) for n, t in cleaned if t], name)


# ---------- Web page ----------

# Not <form>: some sites wrap the whole page in one, so only its controls go.
_NOISE_TAGS = ["script", "style", "noscript", "template", "nav", "footer", "aside",
               "svg", "iframe", "button", "select", "textarea"]

# Tags that sit inside a sentence. Every other tag starts a new line.
_INLINE_TAGS = {"a", "abbr", "acronym", "b", "bdi", "bdo", "big", "cite", "code", "data",
                "del", "dfn", "em", "font", "i", "ins", "kbd", "label", "mark", "q", "s",
                "samp", "small", "span", "strike", "strong", "sub", "sup", "time", "tt",
                "u", "var", "wbr"}
_BREAK = "\ue000"  # marks a line break; a private character no page uses


def html_to_lines(html: str | bytes, encoding: str | None = None) -> tuple[str | None, list[Line]]:
    """Return the page title and its readable text as lines.

    Given bytes, the encoding comes from `encoding` (the HTTP header), else
    from the page's own <meta charset>.
    """
    if isinstance(html, bytes):
        soup = BeautifulSoup(html, "lxml", from_encoding=encoding)
    else:
        soup = BeautifulSoup(html, "lxml")
    title = _clean(soup.title.get_text()) if soup.title else None
    prices = shop.price_lines(soup, title)  # they are in the scripts removed next
    for tag in [*soup(_NOISE_TAGS), *soup.select(shop.SHOP_NOISE)]:
        tag.decompose()
    for tag in soup("header"):
        # The site's banner is noise; an article's header holds its heading.
        if not tag.find_parent(["article", "main", "section"]):
            tag.decompose()
    shop.drop_empty_reviews(soup)
    shop.mark_old_prices(soup)
    shop.join_cards(soup)

    for tag in soup.find_all(True):
        if tag.name == "br":
            tag.replace_with(_BREAK)
        elif tag.name == "pre":
            for text in tag.find_all(string=True):
                text.replace_with(text.replace("\n", _BREAK))
            tag.insert(0, _BREAK)
            tag.append(_BREAK)
        elif tag.name in ("td", "th"):
            if tag.find_next_sibling(["td", "th"]):
                tag.append(" | ")  # keep a table row on one line
        elif tag.name not in _INLINE_TAGS:
            tag.insert(0, _BREAK)
            tag.append(_BREAK)
        elif isinstance(tag.previous_sibling, Tag):
            tag.insert_before(" ")  # <span>Pro</span><span>$49</span>
    texts = [t for t in (_clean(t).strip("| ") for t in soup.get_text().split(_BREAK)) if t]
    at = 1 if title and texts and texts[0] == title else 0
    texts[at:at] = prices
    lines = [Line(t, n) for n, t in enumerate(texts, start=1)]
    return title or None, lines


def _plain_lines(body: bytes, encoding: str | None) -> list[Line]:
    try:
        text = body.decode(encoding or "utf-8", errors="replace")
    except LookupError:  # the server named an encoding that doesn't exist
        text = body.decode("utf-8", errors="replace")
    texts = (_clean(t) for t in text.splitlines())
    return [Line(t, n) for n, t in enumerate((t for t in texts if t), start=1)]


async def resolve_host(host: str) -> list[str]:
    """All IP addresses a host name points to."""
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


async def check_public_url(url: str, resolve: Resolver = resolve_host) -> None:
    """Refuse URLs the server must never fetch for a user (SSRF protection).

    Only http(s) on hosts whose every address is public internet: no
    localhost, private networks (10.x, 192.168.x...), link-local cloud
    metadata (169.254.169.254) or other reserved ranges.
    """
    try:
        parts = urlsplit(url)
    except ValueError as exc:
        raise IngestionError("The web address is not valid.", url=url) from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise IngestionError("Only http and https web addresses are allowed.", url=url)
    host = parts.hostname
    try:
        addresses = [host] if _is_ip(host) else await resolve(host)
    except (OSError, UnicodeError) as exc:  # UnicodeError: not a possible host name
        raise IngestionError("The web address could not be found.", url=url) from exc
    for addr in addresses:
        ip = ipaddress.ip_address(addr.split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise IngestionError("That address is on a private network and cannot be fetched.",
                                 url=url)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


@dataclass(frozen=True)
class Download:
    url: str  # after redirects
    content_type: str
    body: bytes
    encoding: str | None


async def download(
    url: str, *, only: tuple[str, ...] = (), transport: httpx.AsyncBaseTransport | None = None,
    resolve: Resolver = resolve_host,
) -> Download:
    """Download one address; `only`: the content types to accept (empty: any).

    Redirects are followed by hand (up to MAX_REDIRECTS) so every hop is
    checked by check_public_url, not just the first address.
    `transport` and `resolve` are for tests; production leaves them as is.
    """
    try:
        async with httpx.AsyncClient(
            follow_redirects=False,
            timeout=FETCH_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            transport=transport,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                await check_public_url(url, resolve)
                async with client.stream("GET", url) as resp:
                    if resp.status_code in _REDIRECT_CODES and "location" in resp.headers:
                        url = urljoin(url, resp.headers["location"])
                        continue
                    if resp.status_code >= 400:
                        raise IngestionError(f"The page returned HTTP {resp.status_code}.", url=url,
                                             status=resp.status_code)
                    ctype = resp.headers.get("content-type", "")
                    if only and not any(kind in ctype for kind in only):
                        raise IngestionError("The URL is not a web page.", url=url, content_type=ctype)
                    body = bytearray()
                    async for part in resp.aiter_bytes():
                        body.extend(part)
                        if len(body) > MAX_PAGE_BYTES:
                            raise IngestionError("The page is larger than 5 MB.", url=url)
                    return Download(url, ctype, bytes(body), resp.charset_encoding)
            raise IngestionError("The page redirects too many times.", url=url)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        raise IngestionError("The page could not be fetched.", url=url) from exc


async def fetch_url(
    url: str, *, transport: httpx.AsyncBaseTransport | None = None,
    resolve: Resolver = resolve_host,
) -> tuple[str | None, list[Line]]:
    """Download one page (no crawling) and return its title and lines."""
    page = await download(url, only=("html", "text/plain"), transport=transport, resolve=resolve)
    if "html" in page.content_type:
        # Parsing is CPU work; keep it off the event loop.
        title, lines = await asyncio.to_thread(html_to_lines, page.body, page.encoding)
    else:
        title, lines = None, _plain_lines(page.body, page.encoding)
    return title, _require_text(lines, page.url)


# ---------- dispatch by file extension ----------

FILE_LOADERS = {
    "pdf": load_pdf,
    "docx": load_docx,
    "csv": load_csv,
    "image": load_image,
    "xlsx": load_xlsx,
    "pptx": load_pptx,
    "txt": load_txt,
}

_EXTENSIONS = {
    "pdf": "pdf", "docx": "docx", "csv": "csv",
    "xlsx": "xlsx", "pptx": "pptx", "txt": "txt", "md": "txt",
    "png": "image", "jpg": "image", "jpeg": "image", "webp": "image",
}

_OLD_OFFICE = {"doc": "docx", "xls": "xlsx", "ppt": "pptx"}


def file_type(filename: str) -> str:
    """The source type from the file name; IngestionError if unsupported."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext in _OLD_OFFICE:
        raise IngestionError(
            f"Old Office files (.{ext}) can't be read. Open it, choose Save As, "
            f"pick .{_OLD_OFFICE[ext]} and upload that.", doc_name=filename)
    if ext not in _EXTENSIONS:
        raise IngestionError(
            "Supported files: PDF, Word (DOCX), Excel (XLSX), PowerPoint (PPTX), CSV, "
            "text (TXT, MD) and images (PNG, JPG, WEBP).",
            doc_name=filename)
    return _EXTENSIONS[ext]
