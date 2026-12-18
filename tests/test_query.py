"""run_query: relevance gate + LLM rerank wiring (issue #5)."""

from __future__ import annotations

from price_compare.query import Intent, parse_intent, run_query
from price_compare.sources.base import Hit, ParsedOffer


class _FakeAdapter:
    name = "fake"

    def __init__(self, hits: list[Hit]) -> None:
        self._hits = hits
        self.fetched: list[str] = []

    def search(self, query: str) -> list[Hit]:
        return list(self._hits)

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        self.fetched.append(hit.url)
        return [
            ParsedOffer(
                source=self.name,
                retailer="Shop",
                url=hit.url,
                price_minor=1000 + len(self.fetched),
                currency="GBP",
                in_stock=True,
                evidence_url=hit.url,
                payload_excerpt="fixture",
            )
        ]


SERUM = Hit(
    source="fake",
    product_name="The Ordinary Multi-Peptide Serum for Hair Density 60ml",
    url="https://example.com/serum",
)
FITBIT = Hit(
    source="fake",
    product_name="Fitbit Air Fitness Tracker",
    url="https://example.com/fitbit",
)


class _ZeroPriceAdapter:
    """One £0 app-store-style listing (issue #12 noise class)."""

    name = "zero"

    def search(self, query: str) -> list[Hit]:
        return [Hit(source=self.name, product_name="Free App", url="https://example.com/app")]

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        return [
            ParsedOffer(
                source=self.name,
                retailer="Play",
                url=hit.url,
                price_minor=0,
                currency="GBP",
                in_stock=True,
                evidence_url=hit.url,
                payload_excerpt="free",
            )
        ]


def test_zero_price_offer_dropped_unless_query_asks_free() -> None:
    adapter = _ZeroPriceAdapter()
    outcome = run_query([adapter], Intent(query_text="fc 27"))
    assert outcome.results == []
    outcome = run_query([adapter], Intent(query_text="free app"))
    assert len(outcome.results) == 1


class _MultiOfferAdapter:
    """Marketplace-style source: several sellers on one product page."""

    name = "multi"

    def search(self, query: str) -> list[Hit]:
        return [
            Hit(
                source=self.name,
                product_name="Ninja Foodi Max Dual Zone Air Fryer 9.5L",
                url="https://example.com/ninja-foodi",
            )
        ]

    def offers_for(self, hit: Hit) -> list[ParsedOffer]:
        def offer(url: str, price: int, in_stock: bool) -> ParsedOffer:
            return ParsedOffer(
                source=self.name,
                retailer="Shop",
                url=url,
                price_minor=price,
                currency="GBP",
                in_stock=in_stock,
                evidence_url=hit.url,
                payload_excerpt="fixture",
            )

        return [
            offer("https://shop.example/a", 2500, True),
            offer("https://shop.example/b", 1500, True),
            offer("https://shop.example/c", 900, False),
        ]


def test_duplicate_seller_offers_collapse_to_cheapest_in_stock() -> None:
    outcome = run_query([_MultiOfferAdapter()], Intent(query_text="ninja foodi air fryer"))
    assert len(outcome.results) == 1
    # cheapest in-stock wins over both the dearer in-stock offer and the
    # cheaper out-of-stock one (the old behaviour flooded identical rows).
    assert outcome.results[0].price_minor == 1500
    assert outcome.results[0].in_stock is True


def test_gate_filters_irrelevant_hits_before_offer_fetch() -> None:
    adapter = _FakeAdapter([SERUM, FITBIT])
    outcome = run_query([adapter], parse_intent("google fitbit air"))
    assert [r.url for r in outcome.results] == ["https://example.com/fitbit"]
    # No offer-fetch budget spent on the irrelevant hit.
    assert adapter.fetched == ["https://example.com/fitbit"]


def test_gate_is_noop_for_stopword_only_query() -> None:
    adapter = _FakeAdapter([SERUM])
    outcome = run_query([adapter], Intent(query_text="the best"))
    assert [r.url for r in outcome.results] == ["https://example.com/serum"]


def test_reranker_filters_and_orders_results() -> None:
    fc = Hit(
        source="fake",
        product_name="EA Sports FC 27 Ultimate Edition Xbox Live Key",
        url="https://example.com/fc27",
    )
    monitor = Hit(
        source="fake", product_name="27 inch 4K IPS Monitor", url="https://example.com/mon"
    )
    adapter = _FakeAdapter([fc, monitor])

    def rerank(query: str, names: list[str]) -> list[int]:
        # Strict filter (best match first): only the game key names the query.
        return [i for i, n in enumerate(names) if "fc 27" in n.lower()]

    outcome = run_query([adapter], parse_intent("fc 27"), reranker=rerank)
    assert [r.url for r in outcome.results] == ["https://example.com/fc27"]


def test_reranker_none_keeps_all_results() -> None:
    # LLM unavailable → gate-only results stand (ADR 0004: never a hard dependency).
    fc = Hit(
        source="fake",
        product_name="EA Sports FC 27 Ultimate Edition Xbox Live Key",
        url="https://example.com/fc27",
    )
    monitor = Hit(
        source="fake", product_name="27 inch 4K IPS Monitor", url="https://example.com/mon"
    )
    adapter = _FakeAdapter([fc, monitor])
    outcome = run_query([adapter], parse_intent("fc 27"), reranker=lambda q, n: None)
    assert {r.url for r in outcome.results} == {
        "https://example.com/fc27",
        "https://example.com/mon",
    }


def test_price_cap_still_applies() -> None:
    cheap = Hit(source="fake", product_name="Stray Xbox Key", url="https://example.com/cheap")
    adapter = _FakeAdapter([cheap])
    outcome = run_query(
        [adapter],
        Intent(query_text="stray xbox", max_price_minor=500),
    )
    # Fixture offer prices start at £10.00+ → within the £5 cap? No: 1000+ > 500.
    assert outcome.results == []


def test_relevance_sort_beats_source_order_under_per_source_cap() -> None:
    weak = Hit(source="fake", product_name="Monitor Stand 27", url="https://example.com/stand")
    strong = Hit(source="fake", product_name="27 Inch 4K IPS Monitor", url="https://example.com/m")
    adapter = _FakeAdapter([weak, strong])
    outcome = run_query([adapter], Intent(query_text="27 inch 4k ips monitor"), per_source=1)
    # Scan-style sources lead with merely-related hits; the strongest-overlap
    # product must be the one whose offers get fetched.
    assert [r.product_name for r in outcome.results] == ["27 Inch 4K IPS Monitor"]
