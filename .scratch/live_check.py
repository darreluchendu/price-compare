"""Live spot-check for ticket 08 adapters (throwaway — not part of the test suite)."""

from __future__ import annotations

from price_compare.sources import currys, ocuk, pricespy, scan
from price_compare.sources.base import Hit


def show(label: str, items: list, n: int = 2) -> None:
    print(f"--- {label}: {len(items)}")
    for item in items[:n]:
        print("   ", item)


# OcUK — plain HTTP
ocuk_adapter = ocuk.OcukAdapter()
hits = ocuk_adapter.search("acer ce320qkx")
show("ocuk search 'acer ce320qkx'", hits)
if hits:
    show("ocuk offers_for", ocuk_adapter.offers_for(hits[0]))

# PriceSpy — plain HTTP, known product
ps = pricespy.PriceSpyAdapter()
ps_hits = ps.search("4k monitor")
show("pricespy search '4k monitor' (categories)", ps_hits)
show(
    "pricespy offers_for (Xbox Series S p=5513058)",
    ps.offers_for(Hit(source="pricespy", product_name="Xbox Series S",
                      url="https://pricespy.co.uk/product.php?p=5513058")),
    n=4,
)

# Currys — headless Chromium
currys_adapter = currys.CurrysAdapter()
chits = currys_adapter.search("4K monitor")
show("currys search '4K monitor'", chits)
if chits:
    show("currys offers_for", currys_adapter.offers_for(chits[0]))

# Scan — headless Chromium
scan_adapter = scan.ScanAdapter()
shits = scan_adapter.search("4K monitor")
show("scan search '4K monitor'", shits)
if shits:
    show("scan offers_for", scan_adapter.offers_for(shits[0]))