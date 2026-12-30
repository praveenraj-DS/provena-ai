import json

import pytest

from app.services.ingestion.chunker import chunk_lines
from app.services.ingestion.loaders import html_to_lines


def texts(html):
    return [line.text for line in html_to_lines(html)[1]]


def ld(data):
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


def variation_form(variations):
    data = json.dumps(variations).replace('"', "&quot;")
    return (f'<form data-product_variations="{data}"><select><option value="">Choose</option>'
            '<option value="1-ltr">1 Litre</option></select></form>')


def variation(size, now, regular=None, **more):
    return {"attributes": {"attribute_size": size}, "display_price": now,
            "display_regular_price": regular or now,
            "price_html": '<span class="woocommerce-Price-currencySymbol">&#8377;</span>', **more}


def test_every_size_is_listed_with_its_price():
    html = "<title>Rose Oil – Shop</title><h1>Rose Oil</h1>" + variation_form([
        variation("200ml", 149, 170), variation("1-ltr", 1690.5, is_in_stock=False)])
    assert texts(html)[:2] == [
        "Rose Oil – Shop",
        "Prices for Rose Oil: 200ml ₹149 (regular price ₹170); 1 Litre ₹1,690.50, out of stock"]


@pytest.mark.parametrize("offers, expected", [
    ({"price": "155.00", "priceCurrency": "INR"}, "₹155"),
    ({"priceSpecification": [
        {"price": "155", "priceCurrency": "INR"},
        {"price": "179", "priceCurrency": "INR", "priceType": "https://schema.org/ListPrice"}]},
     "₹155 (regular price ₹179)"),
    ({"lowPrice": 10, "highPrice": 25.5, "priceCurrency": "USD"}, "$10 to $25.50"),
    ([{"name": "Small", "price": 5, "priceCurrency": "AED"},
      {"name": "Large", "price": 9, "priceCurrency": "AED",
       "availability": "https://schema.org/OutOfStock"}],
     "Small AED 5; Large AED 9, out of stock"),
])
def test_prices_from_the_data_published_for_search_engines(offers, expected):
    html = "<body><p>Text</p>" + ld({"@graph": [{"@type": "Product", "name": "Tea", "offers": offers}]})
    assert texts(html)[0] == f"Prices for Tea: {expected}"


def test_product_group_lists_its_variants():
    html = ld({"@type": "ProductGroup", "name": "Mug", "hasVariant": [
        {"@type": "Product", "name": "Mug red", "offers": {"price": 4, "priceCurrency": "EUR"}}]})
    assert texts(html) == ["Prices for Mug: Mug red €4"]


@pytest.mark.parametrize("block", [
    "not json", "[" * 100_000, "null", '{"@type": 5, "@graph": "x"}',
    '{"@type": "Product", "name": {}, "offers": [3, null]}',
    '{"@type": ["Product", {}], "name": "X", "offers": {"price": "call us"}}',
])
def test_broken_data_is_ignored(block):
    html = (f'<p>Hello</p><script type="application/ld+json">{block}</script>'
            '<form data-product_variations="{&quot;a&quot;: 1}"></form>'
            '<form data-product_variations="[1, {&quot;attributes&quot;: 3}]"></form>')
    assert texts(html) == ["Hello"]


CARD = """<div data-product-id="{n}"><h5>{name}</h5><ins>₹320</ins> <del>₹380</del>
<div><h4>{name}</h4><div><span>200ml</span><div><ins>₹320</ins> <del>₹380</del></div></div>
<div><span>1Ltr</span><div>₹900</div></div><a href="?add-to-cart=1">ADD</a></div></div>"""


def test_a_product_in_a_list_is_one_line():
    html = "<p>Oils</p>" + CARD.format(n=1, name="Rose Oil") + CARD.format(n=2, name="Mint Oil")
    assert texts(html) == [
        "Oils",
        "Rose Oil | ₹320 (was ₹380) | 200ml | ₹320 (was ₹380) | 1Ltr | ₹900",
        "Mint Oil | ₹320 (was ₹380) | 200ml | ₹320 (was ₹380) | 1Ltr | ₹900"]


def test_a_whole_product_page_is_not_squeezed_into_one_line():
    html = '<div data-product-id="1"><h1>Rose Oil</h1><p>₹320</p><p>Made from roses</p></div>'
    assert texts(html) == ["Rose Oil", "₹320", "Made from roses"]


def test_crossed_out_text_without_a_price_is_kept_as_it_is():
    assert texts("<p>We are <del>closed</del> open</p>") == ["We are closed open"]


def test_empty_review_box_is_dropped_and_real_reviews_kept():
    assert texts('<p>A</p><div class="x-reviews"><p>Based on 0 reviews</p><p>5</p></div>') == ["A"]
    assert "Lovely" in texts('<div class="x-reviews"><p>Based on 3 reviews</p><p>Lovely</p></div>')


def test_every_chunk_of_a_web_page_names_the_page():
    title, lines = html_to_lines("<title>Rose Oil</title>" + "".join(
        f"<p>{n} {'word ' * 40}</p>" for n in range(12)))
    chunks = chunk_lines(lines, source_id="s", doc_name="u", source_type="web", url="u", title=title)
    assert len(chunks) > 2
    assert chunks[0].text.startswith("Rose Oil\n")
    assert all(c.text.startswith("Page: Rose Oil\n") for c in chunks[1:])
