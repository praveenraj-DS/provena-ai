import asyncio

import httpx
import pytest

from app.core.errors import IngestionError
from app.services.ingestion.loaders import (
    fetch_url, file_type, html_to_lines, load_csv, load_docx, load_pdf,
)
from tests.factories import make_docx, make_pdf

# ---------- PDF ----------


def test_pdf_keeps_page_and_line_numbers():
    data = make_pdf([["Pricing", "Annual billing saves 20%"], ["Support hours", "Mon to Fri"]])
    lines = load_pdf(data, "p.pdf")
    assert [(ln.page, ln.number, ln.text) for ln in lines] == [
        (1, 1, "Pricing"), (1, 2, "Annual billing saves 20%"),
        (2, 1, "Support hours"), (2, 2, "Mon to Fri"),
    ]


def test_pdf_without_text_fails():
    with pytest.raises(IngestionError, match="No extractable text"):
        load_pdf(make_pdf([[]]), "scan.pdf")


def test_pdf_garbage_fails():
    with pytest.raises(IngestionError, match="could not be read"):
        load_pdf(b"not a pdf at all", "bad.pdf")


# ---------- DOCX ----------


def test_docx_numbers_paragraphs_and_keeps_table_order():
    data = make_docx(["Intro", "", "Plans"], table=[["Plan", "Price"], ["Pro", "$20"]],
                     after_table=["Contact us"])
    lines = load_docx(data, "n.docx")
    assert [(ln.number, ln.text) for ln in lines] == [
        (1, "Intro"), (2, "Plans"), (3, "Plan | Price"), (4, "Pro | $20"), (5, "Contact us"),
    ]
    assert all(ln.page is None for ln in lines)


def test_docx_garbage_fails():
    with pytest.raises(IngestionError, match="Word file"):
        load_docx(b"PK not really a docx", "bad.docx")


def test_docx_without_text_fails():
    with pytest.raises(IngestionError, match="No extractable text"):
        load_docx(make_docx(["", "  "]), "empty.docx")


# ---------- CSV ----------


def test_csv_one_line_per_row_with_file_line_numbers():
    data = b'name,price,notes\nPro,20,"two\nlines"\nTeam,,\n'
    lines = load_csv(data, "p.csv")
    assert [(ln.row_id, ln.number, ln.text) for ln in lines] == [
        (1, 3, "name: Pro; price: 20; notes: two lines"),  # row spans file lines 2-3
        (2, 4, "name: Team"),                               # empty cells left out
    ]


def test_csv_handles_bom_and_latin1():
    assert load_csv("\ufeffa\nx\n".encode("utf-8"), "b.csv")[0].text == "a: x"
    assert load_csv("a\ncafé\n".encode("latin-1"), "l.csv")[0].text == "a: café"


def test_csv_without_rows_fails():
    with pytest.raises(IngestionError):
        load_csv(b"", "e.csv")
    with pytest.raises(IngestionError):
        load_csv(b"a,b\n", "h.csv")


# ---------- HTML ----------

HTML = """<html><head><title> Acme  Pricing </title><style>p{}</style></head>
<body><nav>Home | About</nav><h1>Plans</h1><p>Pro costs
$20.</p><script>track()</script><footer>(c) Acme</footer></body></html>"""


def test_html_keeps_readable_text_only():
    title, lines = html_to_lines(HTML)
    assert title == "Acme Pricing"
    assert [(ln.number, ln.text) for ln in lines] == [(1, "Acme Pricing"), (2, "Plans"),
                                                     (3, "Pro costs"), (4, "$20.")]


def _fetch(handler):
    return asyncio.run(fetch_url("https://acme.test/pricing",
                                 transport=httpx.MockTransport(handler)))


def test_fetch_url_returns_lines():
    title, lines = _fetch(lambda req: httpx.Response(
        200, html=HTML, headers={"content-type": "text/html; charset=utf-8"}))
    assert title == "Acme Pricing" and lines[1].text == "Plans"


def test_fetch_url_http_error_fails():
    with pytest.raises(IngestionError, match="HTTP 404"):
        _fetch(lambda req: httpx.Response(404))


def test_fetch_url_rejects_non_html():
    with pytest.raises(IngestionError, match="not a web page"):
        _fetch(lambda req: httpx.Response(200, content=b"%PDF",
                                          headers={"content-type": "application/pdf"}))


def test_fetch_url_network_error_fails():
    def boom(req):
        raise httpx.ConnectError("no route")
    with pytest.raises(IngestionError, match="could not be fetched"):
        _fetch(boom)


# ---------- file type ----------


@pytest.mark.parametrize("name,expected", [("a.pdf", "pdf"), ("A.PDF", "pdf"),
                                           ("x.y.docx", "docx"), ("d.csv", "csv")])
def test_file_type_accepts_supported(name, expected):
    assert file_type(name) == expected


@pytest.mark.parametrize("name", ["a.txt", "a.doc", "pdf", "a.xlsx", ""])
def test_file_type_rejects_others(name):
    with pytest.raises(IngestionError, match="Only PDF, DOCX and CSV"):
        file_type(name)
