"""Generic PON parts with your own SKU fields, and a plan's order list (#374, step 16)."""

import pytest

from ictdesign.network.pon import PonError, centralized, system
from ictdesign.network.pon.parts import KINDS, order, order_table, part, parts
from ictdesign.network.pon.schedules import bom


def plan(ports: int = 3, onts: int = 20):
    return {f"OLT-1/{n}": centralized(32, 2000, drop_m=40, onts=onts) for n in range(ports)}


def test_every_kind_has_parts_with_a_source_and_no_sku_fields():
    assert {p.kind for p in parts()} == set(KINDS)
    for p in parts():
        assert p.source and p.ports > 0
        assert not p.part_number and p.vendor is None
        assert p.spec()[0] == ("Kind", KINDS[p.kind])
        if p.system:
            assert system(p.system)


def test_sku_fields_are_the_callers():
    p = part("ont-gpon-1", part_number="X-1", vendor="V", vendor_part="V9", price=10,
             lead_time_days=5)  # fmt: skip
    assert p.item == "X-1"
    assert p.spec()[-4:] == [("Vendor", "V"), ("Vendor part number", "V9"),
                             ("Unit price", "10.00 USD"), ("Lead time", "5 days")]  # fmt: skip
    assert part("ont-gpon-1").vendor is None  # the generic row is untouched


@pytest.mark.parametrize(("ports", "cards"), [(1, 1), (8, 1), (9, 2), (16, 2), (17, 3)])
def test_line_cards_hold_every_port(ports, cards):
    [line, *_] = order(plan(ports, 4), [part("olt-card-xgs-pon-8", price=100)])
    assert (line.quantity, line.cost) == (cards, 100 * cards)


def test_an_order_with_no_parts_is_the_bill_of_materials():
    assert [(ln.item, ln.quantity, ln.unit) for ln in order(plan())] == bom(plan())


def test_a_free_part_costs_nothing_and_an_unpriced_one_is_unknown():
    free, unknown = part("ont-gpon-1", price=0), part("ont-gpon-1", vendor="V")
    costs = [next(ln.cost for ln in order(plan(), [p]) if ln.part) for p in (free, unknown)]
    assert costs == [0, None]


def test_parts_the_plan_cannot_count_need_a_quantity():
    with pytest.raises(PonError, match="how many"):
        order(plan(), [part("terminal-8")])
    line = order(plan(), [part("terminal-8")], quantities={"terminal-8": 6})[-1]
    assert (line.item, line.quantity) == ("Drop terminal, 8 ports", 6)


def test_input_it_cannot_use():
    with pytest.raises(PonError, match="both chosen for ONT"):
        order(plan(), [part("ont-gpon-1"), part("ont-gpon-4")])
    with pytest.raises(PonError, match="Unknown PON part"):
        part("ont-99")
    with pytest.raises(PonError, match="Unknown kind"):
        parts("onts")
    with pytest.raises(PonError, match="negative"):
        part("ont-gpon-1", price=-1)


def test_the_table_carries_the_purchasing_fields():
    table = order_table(order(plan(), [part("ont-gpon-1", part_number="X-1", price=2.5)]))
    assert "X-1,60,each,,,2.50 USD,,150.00 USD" in table.csv().splitlines()
