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
    with pytest.raises(IngestionError, match="No readable text"):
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
    with pytest.raises(IngestionError, match="No readable text"):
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
                                                     (3, "Pro costs $20.")]


def web(html):
    return [ln.text for ln in html_to_lines(html)[1]]


def test_html_keeps_sentences_with_links_and_bold_whole():
    assert web("<p>The plan is <b>$5</b> per\n  <a href='/m'>month</a>.</p><p>Next</p>") == [
        "The plan is $5 per month.", "Next"]


def test_html_line_breaks_tables_and_adjacent_spans():
    assert web("<p>a<br>b</p>") == ["a", "b"]
    assert web("<table><tr><td>Pro</td><td>$49</td></tr></table>") == ["Pro | $49"]
    assert web("<div><span>Pro</span><span>$49</span></div>") == ["Pro $49"]
    assert web("<pre>one\ntwo</pre>") == ["one", "two"]


def test_html_page_wrapped_in_a_form_and_article_header_are_kept():
    assert web("<form><h1>Hi</h1><p>All text</p><button>Go</button></form>") == ["Hi", "All text"]
    assert web("<header>Site menu</header><article><header><h1>Refunds</h1></header>"
               "<p>30 days</p></article>") == ["Refunds", "30 days"]


def test_page_encoding_from_its_own_meta_tag():
    body = '<meta charset="windows-1252"><p>café €5</p>'.encode("cp1252")
    _, lines = _fetch(lambda req: httpx.Response(200, content=body,
                                                 headers={"content-type": "text/html"}))
    assert lines[0].text == "café €5"


def test_plain_text_page_is_not_parsed_as_html():
    _, lines = _fetch(lambda req: httpx.Response(200, text="a < b\n\n<c>",
                                                 headers={"content-type": "text/plain"}))
    assert [ln.text for ln in lines] == ["a < b", "<c>"]


@pytest.mark.parametrize("url", ["https://" + "a" * 70 + ".com/", "http://[bad/"])
def test_impossible_addresses_give_a_clear_error(url):
    with pytest.raises(IngestionError, match="web address"):
        asyncio.run(fetch_url(url))


# ---------- CSV variants ----------


@pytest.mark.parametrize("data", [
    "name;price\nPro;€5\n".encode("cp1252"),          # Excel, European settings
    "name\tprice\nPro\t€5\n".encode("utf-16"),        # Excel "Unicode Text"
    "name,price\nPro,€5\n".encode("utf-8-sig"),
    '\n"name","price"\n"Pro","€5"\n'.encode(),
])
def test_csv_separators_and_encodings(data):
    assert [ln.text for ln in load_csv(data, "a.csv")] == ["name: Pro; price: €5"]


def test_csv_repeated_blank_and_missing_headers_keep_their_values():
    [line] = load_csv(b"tag,tag,\nred,blue,x,y\n", "a.csv")
    assert line.text == "tag: red; tag (2): blue; column 3: x; column 4: y"


def test_csv_oversized_header_is_an_ingestion_error():
    with pytest.raises(IngestionError, match="malformed"):
        load_csv(b"a" * 200_000 + b"\n1\n", "a.csv")


async def _public(host):
    return ["93.184.216.34"]


def _fetch(handler, url="https://acme.test/pricing", resolve=_public):
    return asyncio.run(fetch_url(url, transport=httpx.MockTransport(handler), resolve=resolve))


def _page(req):
    return httpx.Response(200, html=HTML, headers={"content-type": "text/html"})


# ---------- SSRF protection ----------


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/admin", "http://localhost:8000/", "http://10.0.0.5/", "http://192.168.1.1/",
    "http://169.254.169.254/latest/meta-data/", "http://[::1]/", "http://0.0.0.0/",
    "ftp://acme.test/file", "file:///etc/passwd",
])
def test_private_or_non_http_urls_are_refused(url):
    async def resolve(host):
        return ["127.0.0.1"]  # localhost resolves locally
    with pytest.raises(IngestionError):
        _fetch(_page, url=url, resolve=resolve)


def test_host_resolving_to_a_private_address_is_refused():
    async def internal(host):
        return ["93.184.216.34", "10.1.2.3"]  # one bad address is enough
    with pytest.raises(IngestionError, match="private network"):
        _fetch(_page, resolve=internal)


def test_redirect_to_a_private_address_is_refused():
    def handler(req):
        if req.url.host == "acme.test":
            return httpx.Response(302, headers={"location": "http://169.254.169.254/"})
        return _page(req)
    with pytest.raises(IngestionError, match="private network"):
        _fetch(handler)


def test_public_redirects_are_followed():
    def handler(req):
        if req.url.path == "/old":
            return httpx.Response(301, headers={"location": "/pricing"})
        return _page(req)
    title, _ = _fetch(handler, url="https://acme.test/old")
    assert title == "Acme Pricing"


def test_endless_redirects_stop():
    with pytest.raises(IngestionError, match="redirects too many"):
        _fetch(lambda req: httpx.Response(302, headers={"location": "/loop"}))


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
    with pytest.raises(IngestionError, match="Supported files: PDF, DOCX, CSV"):
        file_type(name)
