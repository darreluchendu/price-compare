"""Shared offline fixtures for Eneba adapter tests (no network).

Mirrors the real eneba.com surfaces probed on 2026-12-18:
robots.txt with checkout/payment/search bans, /sitemap.xml index pointing at
region-sorted products-N.xml files, and product pages embedding their SSR
GraphQL state in <script id="__APOLLO_STATE__">.
"""

from __future__ import annotations

import json
from typing import Any

ENEBA_ROBOTS = """User-agent: *
Disallow: /checkout
Disallow: /payment
Disallow: /search
Disallow: /redeem-keys
Disallow: /user
Sitemap: https://www.eneba.com/sitemap_index.xml
"""

UK_PRODUCT = "https://www.eneba.com/xbox-stray-pc-xbox-live-key-united-kingdom"


def sitemap_index(files: list[int]) -> str:
    rows = "".join(
        f"<sitemap><loc>https://www.eneba.com/sitemap/products{n}.xml</loc></sitemap>"
        for n in files
    )
    return (
        f'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</sitemapindex>'
    )


def urlset(urls: list[str]) -> str:
    rows = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>'


def product_html(
    slug: str,
    *,
    name: str = "Stray PC/XBOX LIVE Key UNITED KINGDOM",
    works_on: list[dict[str, str]] | None = None,
    auctions: list[dict[str, Any]] | None = None,
    regions: list[str] | None = None,
    with_apollo: bool = True,
) -> str:
    state: dict[str, Any] = {"ROOT_QUERY": {}}
    product: dict[str, Any] = {
        "__typename": "Product",
        "slug": slug,
        "name": name,
        "worksOn": works_on
        if works_on is not None
        else [
            {"__typename": "ComputerEnumValue", "label": "Windows"},
            {"__typename": "ComputerEnumValue", "label": "Xbox One"},
        ],
        "regions": [
            {"__typename": "ProductRegion", "code": code, "name": code}
            for code in (regions if regions is not None else ["united_kingdom"])
        ],
    }
    for i, auction in enumerate(
        auctions if auctions is not None else [{"amount": 1068, "in_stock": True}]
    ):
        ref = f"Auction::a{i + 1}"
        product["preferredAuction"] = {"__ref": "Auction::a1"}
        state[ref] = {
            "__typename": "Auction",
            'price({"currency":"GBP"})': {
                "__typename": "Money",
                "amount": auction["amount"],
                "currency": auction.get("currency", "GBP"),
            },
            "isInStock": auction.get("in_stock", True),
        }
    state[f"Product::{slug}"] = product
    body = json.dumps(state) if with_apollo else "<html>no state here</html>"
    return (
        "<html><head>"
        f'<script id="__APOLLO_STATE__" type="application/json">{body}</script>'
        "</head><body></body></html>"
    )
