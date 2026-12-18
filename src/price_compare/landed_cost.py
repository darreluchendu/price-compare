"""UK landed-cost maths (ticket 03 rules).

At or below the VAT threshold (<= £135 of goods+shipping+insurance) an overseas
seller collects UK VAT at the point of sale, so no extra import charge applies.
Above it, import VAT (20%) applies to goods+shipping+insurance and customs duty
applies to the goods value (monitors HS 8528 = 0% UKGT; TV reception = 14%).

Every computation returns an `evidence` dict so callers can store an Evidence
row (ADR 0002): inputs plus computed outputs, nothing else.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LandedCost:
    goods_minor: int
    shipping_minor: int
    insurance_minor: int
    vat_threshold_minor: int
    seller_vat_collected: bool
    import_vat_rate: float
    duty_rate: float
    import_vat_minor: int
    duty_minor: int
    total_minor: int

    @property
    def taxable_minor(self) -> int:
        return self.goods_minor + self.shipping_minor + self.insurance_minor

    @property
    def evidence(self) -> dict[str, object]:
        """Evidence payload (kind=landed_cost): the full computation, reproducible."""
        summary = (
            f"goods {self.goods_minor / 100:.2f} + shipping "
            f"{self.shipping_minor / 100:.2f} + insurance "
            f"{self.insurance_minor / 100:.2f} = {self.taxable_minor / 100:.2f}; "
            + (
                "seller VAT collected at sale, no import charge"
                if self.seller_vat_collected
                else (
                    f"import VAT {self.import_vat_minor / 100:.2f} "
                    f"({self.import_vat_rate:.0%}); duty {self.duty_minor / 100:.2f} "
                    f"({self.duty_rate:.0%}); total {self.total_minor / 100:.2f}"
                )
            )
        )
        return {
            "kind": "landed_cost",
            "goods_minor": self.goods_minor,
            "shipping_minor": self.shipping_minor,
            "insurance_minor": self.insurance_minor,
            "vat_threshold_minor": self.vat_threshold_minor,
            "seller_vat_collected": self.seller_vat_collected,
            "import_vat_rate": self.import_vat_rate,
            "duty_rate": self.duty_rate,
            "import_vat_minor": self.import_vat_minor,
            "duty_minor": self.duty_minor,
            "total_minor": self.total_minor,
            "summary": summary,
        }


def landed_cost(
    goods_minor: int,
    *,
    shipping_minor: int = 0,
    insurance_minor: int = 0,
    import_vat_rate: float = 0.20,
    duty_rate: float = 0.0,
    vat_threshold_minor: int = 13500,
) -> LandedCost:
    taxable = goods_minor + shipping_minor + insurance_minor
    if taxable <= vat_threshold_minor:
        return LandedCost(
            goods_minor=goods_minor,
            shipping_minor=shipping_minor,
            insurance_minor=insurance_minor,
            vat_threshold_minor=vat_threshold_minor,
            seller_vat_collected=True,
            import_vat_rate=import_vat_rate,
            duty_rate=duty_rate,
            import_vat_minor=0,
            duty_minor=0,
            total_minor=taxable,
        )
    import_vat = round(taxable * import_vat_rate)
    duty = round(goods_minor * duty_rate)
    return LandedCost(
        goods_minor=goods_minor,
        shipping_minor=shipping_minor,
        insurance_minor=insurance_minor,
        vat_threshold_minor=vat_threshold_minor,
        seller_vat_collected=False,
        import_vat_rate=import_vat_rate,
        duty_rate=duty_rate,
        import_vat_minor=import_vat,
        duty_minor=duty,
        total_minor=taxable + import_vat + duty,
    )
