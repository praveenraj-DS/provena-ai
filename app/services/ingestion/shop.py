"""Products and prices on a shop's web page.

Shops often show prices with JavaScript, so they are missing from the page's
visible text. The same facts are in data blocks inside the page, which this
module turns into plain lines:

    Prices for Coconut Oil: 200ml ₹149 (regular price ₹170); 500ml ₹340

Everything here comes from someone else's page, so nothing about its shape is
trusted: a value of the wrong type is skipped, never an error.
"""

import json
import re
from typing import Any

from bs4 import BeautifulSoup, Tag

MAX_PRODUCTS = 100  # per page
MAX_OPTIONS = 100   # sizes, colours... per product
MAX_CARD_CHARS = 800  # longer: it is a whole page, not one product in a list

# Menus and messages of common shop systems.
SHOP_NOISE = (
    '.skip-link, a[href*="add-to-cart="], .woocommerce-mini-cart, .widget_shopping_cart, '
    ".woofc-area, .jet-compare-message, .cr-search-no-reviews, .cr-ajax-search, "
    ".custom-close-modal-btn"
)

_SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
_SPACES = re.compile(r"\s+")
_HAS_DIGIT = re.compile(r"\d")


def _text(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return ""
    return _SPACES.sub(" ", str(value)).strip()[:200]


def _list(value: Any) -> list:
    return value if isinstance(value, list) else [] if value is None else [value]


def _amount(value: Any) -> float | None:
    try:
        number = float(_text(value).replace(",", ""))
    except ValueError:
        return None
    return number if 0 < number < 1e12 else None


def _money(number: float, currency: str) -> str:
    shown = f"{number:,.2f}".removesuffix(".00")
    symbol = _SYMBOLS.get(currency.upper(), currency)
    return f"{symbol}{' ' if symbol.isalpha() else ''}{shown}"


def _price(now: float, regular: float | None, currency: str, sold_out: bool) -> str:
    text = _money(now, currency)
    if regular is not None and regular > now:
        text += f" (regular price {_money(regular, currency)})"
    return text + (", out of stock" if sold_out else "")


# ---------- WooCommerce: every size with its price ----------

def _variation_lines(soup: BeautifulSoup, name: str) -> list[str]:
    lines = []
    for form in soup.select("[data-product_variations]")[:MAX_PRODUCTS]:
        try:
            variations = json.loads(form["data-product_variations"])
        except (ValueError, RecursionError):
            continue
        # The data may hold a short code ("1-ltr"); the menu has what is shown.
        shown = {o.get("value"): _text(o.get_text()) for o in form.select("option") if o.get("value")}
        parts = []
        for item in _list(variations)[:MAX_OPTIONS]:
            if not isinstance(item, dict):
                continue
            now = _amount(item.get("display_price"))
            if now is None:
                continue
            attributes = item.get("attributes")
            values = attributes.values() if isinstance(attributes, dict) else []
            option = " ".join(shown.get(v) or _text(v) for v in values if isinstance(v, str) and v)
            symbol = BeautifulSoup(_html(item.get("price_html")), "lxml").select_one(
                ".woocommerce-Price-currencySymbol")
            price = _price(now, _amount(item.get("display_regular_price")),
                           _text(symbol.get_text()) if symbol else "",
                           item.get("is_in_stock") is False)
            parts.append(f"{option} {price}".strip())
        if parts:
            lines.append(f"Prices for {name}: {'; '.join(parts)}")
    return lines


def _html(value: Any) -> str:
    return value if isinstance(value, str) else ""


# ---------- schema.org data: what most shops publish for Google ----------

def _products(node: Any, depth: int = 0) -> list[dict]:
    """Every product in a JSON-LD block, wherever it is nested."""
    if depth > 6:
        return []
    if isinstance(node, list):
        return [p for item in node[:500] for p in _products(item, depth + 1)]
    if not isinstance(node, dict):
        return []
    if {"Product", "ProductGroup"} & {t for t in _list(node.get("@type")) if isinstance(t, str)}:
        return [node]
    return [p for key in ("@graph", "mainEntity", "itemListElement", "item")
            for p in _products(node.get(key), depth + 1)]


def _offer_price(offer: Any) -> str:
    if not isinstance(offer, dict):
        return ""
    specs = [s for s in _list(offer.get("priceSpecification")) if isinstance(s, dict)]
    regular = next((_amount(s.get("price")) for s in specs
                    if "ListPrice" in _text(s.get("priceType"))), None)
    current = next((s for s in specs if "ListPrice" not in _text(s.get("priceType"))), {})
    currency = _text(offer.get("priceCurrency")) or _text(current.get("priceCurrency"))
    low, high = _amount(offer.get("lowPrice")), _amount(offer.get("highPrice"))
    sold_out = _text(offer.get("availability")).endswith(("OutOfStock", "SoldOut"))
    if low is not None and high is not None and high > low:
        return (f"{_money(low, currency)} to {_money(high, currency)}"
                + (", out of stock" if sold_out else ""))
    now = _amount(offer.get("price")) or _amount(current.get("price")) or low
    return _price(now, regular, currency, sold_out) if now is not None else ""


def _structured_lines(soup: BeautifulSoup) -> list[str]:
    lines = []
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.get_text())
        except (ValueError, RecursionError):
            continue
        for product in _products(data)[:MAX_PRODUCTS]:
            name = _text(product.get("name"))
            parts = []
            for item in [product, *_list(product.get("hasVariant"))][:MAX_OPTIONS]:
                if not isinstance(item, dict):
                    continue
                for offer in _list(item.get("offers"))[:MAX_OPTIONS]:
                    price = _offer_price(offer)
                    label = _text(offer.get("name")) if isinstance(offer, dict) else ""
                    if item is not product:
                        label = label or _text(item.get("name"))
                    if price:
                        parts.append(f"{label} {price}".strip() if label != name else price)
            if name and parts:
                lines.append(f"Prices for {name}: {'; '.join(dict.fromkeys(parts))}")
    return lines


def price_lines(soup: BeautifulSoup, title: str | None) -> list[str]:
    """One line per product with a price. Call it before scripts are removed."""
    heading = soup.find("h1")
    name = _text(heading.get_text(" ")) if heading else ""
    found = _variation_lines(soup, name or title or "this product") or _structured_lines(soup)
    return list(dict.fromkeys(found))[:MAX_PRODUCTS]


# ---------- the visible page ----------

def drop_empty_reviews(soup: BeautifulSoup) -> None:
    """A review box with only zeros says nothing and is on every product page."""
    for box in soup.select('[class*="reviews"]'):
        if not box.decomposed and len(text := box.get_text(" ", strip=True)) < 1000 and re.search(
                r"\b(based on 0 reviews|there are no reviews yet)\b", text, re.IGNORECASE):
            box.decompose()


def mark_old_prices(soup: BeautifulSoup) -> None:
    """Crossed-out prices look like the current price once they are plain text."""
    for tag in soup(["del", "s", "strike"]):
        text = _SPACES.sub(" ", tag.get_text()).strip()
        if _HAS_DIGIT.search(text) and len(text) <= 60 and not tag.find_parent(["del", "s", "strike"]):
            tag.string = f" (was {text}) "


def join_cards(soup: BeautifulSoup) -> None:
    """Make each product in a list one line, so a cut between two chunks never
    separates a size from its price or a price from its product."""
    for card in soup.select("[data-product-id], li.product"):
        if not isinstance(card, Tag) or card.decomposed or card.find("h1"):
            continue
        texts = [_SPACES.sub(" ", t).strip() for t in card.get_text("\n").split("\n")]
        # "₹", "320.00" and "(was ₹380.00)" are separate pieces of one price.
        parts: list[str] = []
        for text in filter(None, texts):
            if parts and (re.fullmatch(r"[$€£¥₹]|[A-Z]{3}", parts[-1]) or text.startswith("(was ")):
                parts[-1] += ("" if len(parts[-1]) == 1 else " ") + text
            elif _HAS_DIGIT.search(text) or text not in parts:  # the name is often repeated
                parts.append(text)
        line = " | ".join(parts)
        if line and len(line) <= MAX_CARD_CHARS and _HAS_DIGIT.search(line):
            card.clear()
            card.string = line
            card.name = "p"  # a list item inside a sentence tag still gets its own line
