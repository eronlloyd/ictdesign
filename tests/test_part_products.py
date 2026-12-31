"""Parts and assemblies of any type as products, and orders in whole packs (#1041)."""

import doctest
import json
from datetime import date
from decimal import Decimal

import pytest

from ictdesign.parts import products as module
from ictdesign.parts.assembly import AssemblyType, Line, Occurrence, PartType, bom
from ictdesign.parts.products import Pack, PartProduct, ProductError, buy, needs
from ictdesign.serialize import SerializationError

DAY = "2026-12-01"
NUT = PartType("a:nut", "Nut", "nut", level="hardware")
ROD = PartType("a:rod", "Rod", "rod", level="accessory", unit="m")
HANGER = AssemblyType("a:hanger", "Hanger", "hanger", (Line(ROD, 1.5), Line(NUT, 4)))
BRIDGE = AssemblyType("a:bridge", "Bridge", "bridge", (Line(HANGER, 2), Line(NUT, 1)))


def pack(n, price=None, **more):
    return Pack(n, price=price, priced_on=DAY if price is not None else "", **more)


def test_the_examples_run():
    r = doctest.testmod(module)
    assert r.attempted and not r.failed


def test_a_product_survives_json():
    p = PartProduct(
        "Nut", "a:nut", "each", (Pack(50, "Maker", "N-50", 9.5, "EUR", DAY, 3),), "Zinc"
    )
    data = json.loads(json.dumps(p.to_dict()))
    assert data["format"] == "ictdesign.part-product" and PartProduct.from_dict(data) == p
    with pytest.raises(SerializationError):
        PartProduct.from_dict({**data, "packs": [{"quantity": "50"}]})


@pytest.mark.parametrize(
    ("changed", "kind"),
    [
        ({"name": " "}, "name"),
        ({"part": ""}, "part"),
        ({"unit": "ft"}, "unit"),
        ({"packs": (Pack(0),)}, "quantity"),
        ({"packs": (Pack(float("nan")),)}, "quantity"),
        ({"packs": (Pack(float("inf")),)}, "quantity"),
        ({"packs": (Pack(2.5),)}, "quantity"),
        ({"packs": (Pack(5), Pack(5))}, "quantity"),
        ({"packs": (Pack(5, vendor_part="X"), Pack(6, vendor_part="X"))}, "part"),
        ({"packs": (Pack(5, price=1),)}, "price-date"),
        ({"packs": (Pack(5, price=1, priced_on="1 May"),)}, "price-date"),
        ({"packs": (Pack(5, price=-1, priced_on=DAY),)}, "price"),
        ({"packs": (Pack(5, price=1, currency="", priced_on=DAY),)}, "price"),
        ({"packs": (Pack(5, lead_time_days=-1),)}, "lead-time"),
    ],
)
def test_what_is_wrong_is_said_and_never_bought(changed, kind):
    p = PartProduct(**{"name": "Nut", "part": "a:nut", **changed})
    assert [x.kind for x in p.problems()] == [kind]
    with pytest.raises(ProductError):
        buy([], [p])


@pytest.mark.parametrize(
    ("needed", "packs", "chosen"),
    [
        (56, (pack(50, 9), pack(1, 0.4)), (50, 2)),  # 18.00 against 22.40
        (3, (pack(50, 9), pack(1, 0.4)), (1, 3)),
        (56, (pack(50, 9), pack(1)), (1, 56)),  # a price is missing, so the least left over
        (56, (pack(50, 9), pack(1, 0.4, currency="EUR")), (1, 56)),
        (100, (pack(1), pack(50)), (50, 2)),  # nothing left over either way, so fewer packs
        (0.3, (pack(0.1),), (0.1, 3)),  # float noise isn't a fourth
    ],
)
def test_the_pack_that_is_chosen(needed, packs, chosen):
    line = PartProduct("X", "a:x", "m", packs).order(needed)
    assert (line.pack.quantity, line.packs) == chosen


def test_a_product_with_no_pack_isnt_ordered():
    p = PartProduct("Nut", "a:nut")
    assert not p.problems() and p.order(5) is None
    order = buy([(5, "each", "a:nut", "Nut", "hardware")], [p])
    assert order.unmatched and not order.lines and not order.priced.complete


def test_an_assembly_with_a_product_is_counted_whole_where_it_sits_in_another():
    placed = [Occurrence("b:1", BRIDGE), Occurrence("b:2", BRIDGE), Occurrence("h:1", HANGER)]
    assert needs(placed) == bom(placed)
    whole = needs(placed, [PartProduct("Built hanger", "a:hanger")])
    assert [(n, slug) for n, _, slug, *_ in whole] == [(5, "a:hanger"), (2, "a:nut")]
    assert [r[:3] for r in needs(placed, [PartProduct("Built", "a:bridge")])] == [
        (2, "each", "a:bridge"), (1.5, "m", "a:rod"), (4, "each", "a:nut")]  # fmt: skip


def test_quantities_multiply_down_to_a_whole_assembly():
    [row] = needs([Occurrence("h", HANGER, quantity=7)], [PartProduct("Built", "a:hanger")])
    assert row[0] == 7


def test_an_order_keeps_every_row_and_prices_what_it_can():
    rows = needs([Occurrence("b:1", BRIDGE)])
    rod = PartProduct("Rod", "a:rod", "m", (pack(3, 10),))
    order = buy(rows, [rod], on=date(2027, 12, 1), max_age_days=90)
    [line] = order.lines
    assert (line.packs, line.quantity, line.left_over) == (1, 3, 0)
    assert [r.line.part for r in order.priced.rows] == ["Rod, 3 m", "a:nut"]
    assert order.priced.totals == {"USD": Decimal("10.00")} and not order.priced.complete
    assert [r[2] for r in order.unmatched] == ["a:nut"]
    assert [p.kind for p in order.priced.problems] == ["old-price", "no-price"]


def test_a_part_sold_by_another_unit_is_said():
    order = buy(
        [(3, "m", "a:rod", "Rod", "accessory")], [PartProduct("Rod", "a:rod", packs=(Pack(1),))]
    )
    assert order.priced.problems[0].kind == "unit" and order.unmatched


def test_two_products_for_one_part_are_refused():
    with pytest.raises(ProductError, match="both for a:nut"):
        buy([], [PartProduct("One", "a:nut"), PartProduct("Two", "a:nut")])


def test_what_a_pack_is_ordered_by():
    p = PartProduct("Nut", "a:nut")
    said = [p.order_by(x) for x in (Pack(1), Pack(50), Pack(50, vendor_part="N"))]
    assert said == ["Nut", "Nut, pack of 50", "N"]
