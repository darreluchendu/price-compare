# CONTEXT

Glossary for price-compare. Terms only — no implementation detail.

- **Product** — a canonical model (brand + model) within a category. Offers attach to its variants, never to the product directly.
- **Variant** — a distinct purchasable SKU under a product (storage/colour/region). Variants must stay separate or price comparisons are wrong.
- **Offer** — one retailer's current sale of one variant: price, delivery cost, currency, stock status, link, retrieval time.
- **Landed price** — what the buyer actually pays: item price + delivery + import charges (VAT/duty) for cross-border shipping. Any retailer that ships to the UK is a valid source.
- **Evidence row** — {claim, value, source_url, retrieved_at}. Every claim shown to the user must trace to one; a verifier checks numbers against stored records before rendering.
- **Watchlist** — variants/products tracked over time; scheduled snapshots form price history.
- **Fake discount** — a listed "was-price" contradicted by real price history, rather than taken from the retailer's own claim.
- **Pilot category** — the single category the MVP covers. The architecture is category-agnostic: scoring features and weights live in per-category config.