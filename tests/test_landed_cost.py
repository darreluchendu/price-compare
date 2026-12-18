from __future__ import annotations

from price_compare.landed_cost import landed_cost


def test_under_threshold_seller_vat() -> None:
    lc = landed_cost(10000, shipping_minor=2000)  # £120 taxable <= £135
    assert lc.seller_vat_collected is True
    assert lc.import_vat_minor == 0
    assert lc.duty_minor == 0
    assert lc.total_minor == 12000


def test_exactly_at_threshold_still_seller_vat() -> None:
    lc = landed_cost(13500)
    assert lc.seller_vat_collected is True
    assert lc.total_minor == 13500


def test_over_threshold_monitor_no_duty() -> None:
    """£200 monitor + £10 shipping: import VAT on value+shipping, HS 8528 duty 0%."""
    lc = landed_cost(20000, shipping_minor=1000, duty_rate=0.0)
    assert lc.seller_vat_collected is False
    assert lc.taxable_minor == 21000
    assert lc.import_vat_minor == 4200  # 20% of £210
    assert lc.duty_minor == 0
    assert lc.total_minor == 25200


def test_over_threshold_tv_with_duty() -> None:
    """£200 TV: import VAT £40 + duty 14% of goods £28."""
    lc = landed_cost(20000, duty_rate=0.14)
    assert lc.import_vat_minor == 4000
    assert lc.duty_minor == 2800
    assert lc.total_minor == 26800


def test_evidence_payload_complete() -> None:
    lc = landed_cost(20000, shipping_minor=1000)
    ev = lc.evidence
    assert ev["kind"] == "landed_cost"
    assert ev["goods_minor"] == 20000
    assert ev["import_vat_minor"] == 4200
    assert ev["total_minor"] == 25200
    assert "252.00" in str(ev["summary"])
