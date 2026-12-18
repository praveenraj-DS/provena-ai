"""Turn a file or web page into lines of text that remember where they came from.

Every loader returns a list of Line. The position fields are what citations
show later, so each loader keeps the most precise position its format has:

    PDF   page + line on that page
    DOCX  paragraph number (Word files have no fixed pages or lines)
    CSV   line in the file, plus the data row number
    Web   line number in the cleaned page text
"""

import asyncio
import csv
import io
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from docx import Document
from docx.table import Table
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.errors import IngestionError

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
    page: int | None = None   # PDF only
    row_id: int | None = None  # CSV only: 1 = first data row


def _clean(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def _require_text(lines: list[Line], name: str) -> list[Line]:
    if not lines:
        raise IngestionError("No extractable text found.", doc_name=name)
    return lines


# ---------- PDF ----------

def load_pdf(data: bytes, name: str) -> list[Line]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise IngestionError("The PDF is password-protected.", doc_name=name)
        lines: list[Line] = []
        for page_no, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            for line_no, raw in enumerate(text.splitlines(), start=1):
                cleaned = _clean(raw)
                if cleaned:
                    lines.append(Line(cleaned, line_no, page=page_no))
    except IngestionError:
        raise
    except (PdfReadError, ValueError, KeyError) as exc:
        raise IngestionError("The PDF could not be read.", doc_name=name) from exc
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
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def load_csv(data: bytes, name: str) -> list[Line]:
    reader = csv.DictReader(io.StringIO(_decode(data)))
    if not reader.fieldnames:
        raise IngestionError("The CSV file has no header row.", doc_name=name)
    lines: list[Line] = []
    try:
        for row_id, row in enumerate(reader, start=1):
            parts = [f"{_clean(k)}: {_clean(v)}" for k, v in row.items()
                     if k and isinstance(v, str) and _clean(v)]
            if parts:
                # reader.line_num = the file line where this row ended.
                lines.append(Line("; ".join(parts), reader.line_num, row_id=row_id))
    except csv.Error as exc:
        raise IngestionError("The CSV file is malformed.", doc_name=name) from exc
    return _require_text(lines, name)


# ---------- Web page ----------

_NOISE_TAGS = ["script", "style", "noscript", "nav", "footer", "header",
               "aside", "form", "svg", "iframe"]


def html_to_lines(html: str) -> tuple[str | None, list[Line]]:
    """Return the page title and its readable text as lines."""
    soup = BeautifulSoup(html, "lxml")
    title = _clean(soup.title.get_text()) if soup.title else None
    for tag in soup(_NOISE_TAGS):
        tag.decompose()
    texts = [_clean(t) for t in soup.get_text("\n").splitlines()]
    lines = [Line(t, n) for n, t in enumerate((t for t in texts if t), start=1)]
    return title or None, lines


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
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise IngestionError("Only http and https web addresses are allowed.", url=url)
    host = parts.hostname
    try:
        addresses = [host] if _is_ip(host) else await resolve(host)
    except OSError as exc:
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


async def fetch_url(
    url: str, *, transport: httpx.AsyncBaseTransport | None = None,
    resolve: Resolver = resolve_host,
) -> tuple[str | None, list[Line]]:
    """Download one page (no crawling) and return its title and lines.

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
                        raise IngestionError(f"The page returned HTTP {resp.status_code}.", url=url)
                    ctype = resp.headers.get("content-type", "")
                    if "html" not in ctype and "text/plain" not in ctype:
                        raise IngestionError("The URL is not a web page.", url=url, content_type=ctype)
                    body = bytearray()
                    async for part in resp.aiter_bytes():
                        body.extend(part)
                        if len(body) > MAX_PAGE_BYTES:
                            raise IngestionError("The page is larger than 5 MB.", url=url)
                    encoding = resp.encoding or "utf-8"
                    break
            else:
                raise IngestionError("The page redirects too many times.", url=url)
    except httpx.HTTPError as exc:
        raise IngestionError("The page could not be fetched.", url=url) from exc

    html = bytes(body).decode(encoding, errors="replace")
    title, lines = html_to_lines(html)
    return title, _require_text(lines, url)


# ---------- dispatch by file extension ----------

FILE_LOADERS = {
    "pdf": load_pdf,
    "docx": load_docx,
    "csv": load_csv,
}


def file_type(filename: str) -> str:
    """'pdf', 'docx' or 'csv' from the file name; IngestionError otherwise."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in FILE_LOADERS:
        raise IngestionError("Only PDF, DOCX and CSV files are supported.", doc_name=filename)
    return ext
