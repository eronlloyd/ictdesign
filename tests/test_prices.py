"""Pricing a bill of materials from a price list."""

from datetime import date
from decimal import Decimal

import pytest

from ictdesign.parts.prices import BomLine, PriceError, PriceList, budget_table, price_bom

HEAD = "part,unit,unit_price,currency,date\n"
LIST = PriceList.from_csv(
    HEAD + "A,each,10.005,USD,2026-01-01\nB,m,0.10,USD,2026-06-01\nC,each,7,CAD,2026-06-01\n"
)


def test_amounts_are_exact_and_round_half_up():
    b = price_bom([BomLine("A", 1), BomLine("B", 0.3, "m")], LIST)
    assert [r.amount for r in b.rows] == [Decimal("10.01"), Decimal("0.03")]


def test_currencies_are_never_added_together():
    b = price_bom([BomLine("A", 2), BomLine("C", 3)], LIST)
    assert b.totals == {"USD": Decimal("20.01"), "CAD": Decimal("21.00")}
    assert b.complete


def test_what_cannot_be_priced_is_kept_and_reported():
    b = price_bom([BomLine("A", 1), BomLine("B", 1, "each"), BomLine("Z", 1)], LIST)
    assert [p.kind for p in b.problems] == ["unit", "no-price"]
    assert not b.complete
    t = budget_table(b)
    assert [r[5] for r in t.rows] == ["10.01", "no price", "no price", "10.01"]
    assert t.notes == ["The total leaves out 2 lines with no price."]


@pytest.mark.parametrize(("days", "old"), [(151, False), (150, True)])
def test_a_price_goes_stale_after_its_last_day(days, old):
    b = price_bom([BomLine("A", 1)], LIST, on=date(2026, 6, 1), max_age_days=days)  # 151 days on
    assert bool(b.problems) is old


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ("part,unit\n", "unit_price, currency, date"),
        (HEAD + "A,each,ten,USD,2026-01-01\n", "Line 2"),
        (HEAD + "A,each,1,USD,1/2/2026\n", "YYYY-MM-DD"),
        (HEAD + "A,each,-1,USD,2026-01-01\n", "not negative"),
        (HEAD + "A,each,NaN,USD,2026-01-01\n", "not negative"),
        (HEAD + "A,each,1,USD,2026-01-01\nA,m,2,USD,2026-01-01\n", "two prices"),
    ],
)
def test_a_bad_list_says_what_is_wrong(text, says):
    with pytest.raises(PriceError, match=says):
        PriceList.from_csv(text)


def test_an_age_needs_a_date():
    with pytest.raises(PriceError):
        price_bom([], LIST, max_age_days=30)
