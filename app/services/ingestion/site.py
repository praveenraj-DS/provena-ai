"""Find the pages of a website, so the person can choose which ones to add.

Most sites publish a list of their pages for search engines (a sitemap). It is
used when there is one; otherwise the links on the given page. Nothing is
stored here, and pages the site asks bots to stay away from (robots.txt) are
left out. Every address goes through `download`, which refuses private ones.
"""

import asyncio
import html
import re
import zlib
from collections.abc import Callable
from urllib.parse import unquote, urldefrag, urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup
from pydantic import HttpUrl, TypeAdapter, ValidationError

from app.core.errors import IngestionError
from app.schemas.sources import MAX_SITE_PAGES, SitePages
from app.services.ingestion.loaders import Resolver, download, resolve_host

BOT_NAME = "provenabot"  # what robots.txt calls us; see USER_AGENT
MAX_SITEMAPS = 30         # files read; big sites split theirs
MAX_FOUND = 5000          # addresses looked at
MAX_RULES = 500           # robots.txt lines that are followed
MAX_UNZIPPED = 10 * 1024 * 1024
TIMEOUT_SECONDS = 60

# First part of the path: pages about the visitor, not about the business.
_SKIP = {"account", "add-to-cart", "author", "basket", "cart", "checkout", "compare",
         "delete-account", "feed", "log-in", "login", "logout", "lost-password", "manage-profile",
         "my-account", "register", "sign-in", "sign-up", "signin", "signup", "tag", "wishlist",
         "wp-admin", "wp-content", "wp-json", "wp-login.php"}
_NOT_PAGES = re.compile(
    r"\.(jpe?g|png|gif|webp|avif|svg|ico|pdf|docx?|xlsx?|pptx?|csv|zip|gz|rar|mp[34]|mov|avi|"
    r"webm|css|js|json|xml|rss|txt|woff2?|ttf|exe|dmg|apk)$", re.IGNORECASE)
_LOC = re.compile(r"<loc>([^<]{1,4000}|\s*<!\[CDATA\[.{1,4000}?\]\]>\s*)</loc>", re.IGNORECASE)
_URL = TypeAdapter(HttpUrl)


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")


# ---------- robots.txt ----------

def _rule_matches(pattern: str, path: str) -> bool:
    """robots.txt patterns: * is any text, $ at the end means "ends here".
    Plain searching, not a regex: a hostile pattern could make a regex hang."""
    ends = pattern.endswith("$")
    first, *rest = pattern.removesuffix("$").split("*")
    if not path.startswith(first):
        return False
    at = len(first)
    if not rest:
        return not ends or at == len(path)
    last = rest.pop() if ends else ""
    for part in rest:
        found = path.find(part, at)
        if found < 0:
            return False
        at = found + len(part)
    return not ends or (path.endswith(last) and len(path) - len(last) >= at)


def parse_robots(text: str) -> tuple[Callable[[str], bool], list[str]]:
    """Which addresses we may read, and the sitemaps it names."""
    groups: dict[str, list[tuple[bool, str]]] = {}
    sitemaps: list[str] = []
    agents: list[str] = []
    in_rules = False
    count = 0
    for raw in text.splitlines():
        key, _, value = raw.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            in_rules = True
            if value and count < MAX_RULES and {BOT_NAME, "*"} & set(agents):
                count += 1
                for agent in agents:
                    groups[agent].append((key == "allow", value))
        elif key == "sitemap" and value:
            sitemaps.append(value)
    rules = groups[BOT_NAME] if BOT_NAME in groups else groups.get("*", [])

    def allowed(url: str) -> bool:
        parts = urlsplit(url)
        path = unquote(parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        # The longest matching rule wins; on a tie, allow.
        matching = [(len(p), ok) for ok, p in rules if _rule_matches(unquote(p), path)]
        return max(matching)[1] if matching else True

    return allowed, sitemaps[:MAX_SITEMAPS]


# ---------- sitemaps ----------

def _unzip(body: bytes) -> bytes:
    if not body.startswith(b"\x1f\x8b"):
        return body
    try:
        return zlib.decompressobj(wbits=31).decompress(body, MAX_UNZIPPED)
    except zlib.error:
        return b""


def parse_sitemap(body: bytes) -> tuple[bool, list[str]]:
    """(is it a list of sitemaps?, the addresses in it). Not an XML parser:
    those can be tricked into reading other files or filling the memory."""
    text = _unzip(body).decode("utf-8", errors="replace")
    found = [html.unescape(re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$", "", loc)).strip()
             for loc in _LOC.findall(text)]
    return "<sitemapindex" in text[:5000].lower(), found


def _links(body: bytes, encoding: str | None, base: str) -> list[str]:
    soup = BeautifulSoup(body, "lxml", from_encoding=encoding)
    found = []
    for tag in soup.find_all("a", href=True):
        try:
            found.append(urljoin(base, tag["href"].strip()))
        except ValueError:
            continue
    return found


# ---------- choosing ----------

def choose(start: str, found: list[str], allowed: Callable[[str], bool]) -> list[str]:
    """The site's own readable pages, each once: the given page, then the rest
    with the shortest paths (usually the most important) first."""
    host = _host(start)
    seen: set[str] = set()
    pages: list[str] = []
    for raw in [start, *found[:MAX_FOUND]]:
        try:
            url = str(_URL.validate_python(urldefrag(raw).url))
            parts = urlsplit(url)
        except (ValidationError, ValueError):
            continue
        first = parts.path.strip("/").split("/")[0].lower()
        key = unquote(parts.path).rstrip("/")
        if key in seen or _host(url) != host:
            continue
        if raw is not start and (parts.query or first in _SKIP or _NOT_PAGES.search(parts.path)
                                 or not allowed(url)):
            continue
        seen.add(key)
        pages.append(url)
    first_page, rest = pages[:1], pages[1:]
    return first_page + sorted(rest, key=lambda u: urlsplit(u).path.strip("/").count("/"))


async def find_pages(url: str, *, transport: httpx.AsyncBaseTransport | None = None,
                     resolve: Resolver = resolve_host) -> SitePages:
    async def get(address: str, only: tuple[str, ...] = ()):
        return await download(address, only=only, transport=transport, resolve=resolve)

    async def search() -> SitePages:
        home = await get(url, ("html", "text/plain"))
        parts = urlsplit(home.url)
        root = f"{parts.scheme}://{parts.netloc}"

        allowed, waiting = parse_robots("")
        try:
            robots = await get(f"{root}/robots.txt", ("text/plain",))
            allowed, waiting = parse_robots(robots.body.decode("utf-8", errors="replace"))
        except IngestionError:
            pass  # no rules
        waiting = waiting or [f"{root}/sitemap.xml", f"{root}/sitemap_index.xml",
                              f"{root}/wp-sitemap.xml"]

        found: list[str] = []
        read: set[str] = set()
        while waiting and len(read) < MAX_SITEMAPS and len(found) < MAX_FOUND:
            address = waiting.pop(0)
            if address in read:
                continue
            read.add(address)
            try:
                sitemap = await get(address)
            except IngestionError:
                continue
            is_index, listed = await asyncio.to_thread(parse_sitemap, sitemap.body)
            if is_index:
                waiting += listed[:MAX_SITEMAPS]
            else:
                found += listed
        pages = await asyncio.to_thread(choose, home.url, found, allowed)
        if len(pages) <= 1 and "html" in home.content_type:
            links = await asyncio.to_thread(_links, home.body, home.encoding, home.url)
            pages = await asyncio.to_thread(choose, home.url, links, allowed)
        return SitePages(host=_host(home.url), pages=pages[:MAX_SITE_PAGES], total=len(pages))

    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            return await search()
    except TimeoutError as exc:
        raise IngestionError("The website took too long to answer. Please try again.",
                             url=url) from exc
