import asyncio
import gzip

import httpx
import pytest

from app.core.errors import IngestionError
from app.schemas.sources import MAX_SITE_PAGES
from app.services.ingestion.site import find_pages, parse_robots

ROOT = "https://shop.test"


def sitemap(*urls, kind="urlset"):
    return f"<{kind}>" + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + f"</{kind}>"


def find(pages, url=ROOT + "/", addresses=("93.184.216.34",)):
    asked = []

    def handler(request):
        asked.append(str(request.url))
        body = pages.get(str(request.url))
        if body is None:
            return httpx.Response(404)
        if isinstance(body, httpx.Response):
            return body
        kind = "text/plain" if str(request.url).endswith("robots.txt") else "text/html"
        return httpx.Response(200, content=body, headers={"content-type": kind})

    async def resolve(host):
        return ["10.0.0.5"] if host == "inside.test" else list(addresses)

    found = asyncio.run(find_pages(url, transport=httpx.MockTransport(handler), resolve=resolve))
    return found, asked


def test_pages_come_from_the_sitemaps_named_in_robots():
    found, _ = find({
        ROOT + "/": "<p>Home</p>",
        ROOT + "/robots.txt": f"User-agent: *\nDisallow: /private/\nSitemap: {ROOT}/index.xml",
        ROOT + "/index.xml": sitemap(ROOT + "/a.xml", ROOT + "/b.xml.gz", kind="sitemapindex"),
        ROOT + "/a.xml": sitemap(ROOT + "/product/tea/", ROOT + "/shipping/", ROOT + "/"),
        ROOT + "/b.xml.gz": gzip.compress(sitemap(
            ROOT + "/private/x", ROOT + "/my-account/orders", ROOT + "/cart/",
            ROOT + "/photo.jpg", ROOT + "/?add-to-cart=1", "https://other.test/x",
            "https://www.shop.test/about", ROOT + "/shipping#top").encode()),
    })
    assert found.host == "shop.test"
    assert found.pages == [ROOT + "/", ROOT + "/shipping/", "https://www.shop.test/about",
                           ROOT + "/product/tea/"]
    assert found.total == 4


def test_without_a_sitemap_the_links_on_the_page_are_used():
    found, _ = find({ROOT + "/": '<a href="/prices">P</a><a href="mailto:a@b.c">M</a>'
                                 '<a href="https://other.test/">O</a><a href="http://[bad">B</a>'})
    assert found.pages == [ROOT + "/", ROOT + "/prices"]


def test_long_lists_are_cut_and_the_total_is_told():
    found, _ = find({ROOT + "/": "x", ROOT + "/sitemap.xml": sitemap(
        *[f"{ROOT}/p{n}" for n in range(MAX_SITE_PAGES + 50)])})
    assert (len(found.pages), found.total) == (MAX_SITE_PAGES, MAX_SITE_PAGES + 51)


def test_a_sitemap_on_a_private_address_is_never_requested():
    found, asked = find({ROOT + "/": "x",
                         ROOT + "/robots.txt": "Sitemap: http://inside.test/s.xml"})
    assert found.pages == [ROOT + "/"]
    assert not any("inside.test" in url for url in asked)


def test_a_site_that_cannot_be_opened_gives_the_reason():
    with pytest.raises(IngestionError, match="HTTP 404"):
        find({})
    with pytest.raises(IngestionError, match="private network"):
        find({}, addresses=("127.0.0.1",))


def test_sitemaps_that_name_each_other_stop():
    loop = sitemap(ROOT + "/sitemap.xml", kind="sitemapindex")
    assert find({ROOT + "/": "x", ROOT + "/sitemap.xml": loop})[0].total == 1


@pytest.mark.parametrize("path, ok", [
    ("/", True), ("/admin/x", False), ("/admin/help", True), ("/a/b.php", False),
    ("/a/b.php5", True), ("/shop?sort=price", False), ("/shop", True),
])
def test_robots_rules(path, ok):
    allowed, _ = parse_robots("User-agent: *\nDisallow: /admin/ # no\nAllow: /admin/help\n"
                              "Disallow: /*.php$\nDisallow: /*?sort=\nDisallow:\n")
    assert allowed(ROOT + path) is ok


def test_rules_for_us_replace_the_general_ones():
    text = "User-agent: Other\nUser-agent: ProvenaBot\nDisallow: /b\n\nUser-agent: *\nDisallow: /a"
    allowed, _ = parse_robots(text)
    assert allowed(ROOT + "/a") and not allowed(ROOT + "/b")
