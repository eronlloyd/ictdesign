"""Cable assemblies as products, and what they do in a planned hall (#1041)."""

import doctest
import json
from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from ictdesign.cabling import products as products_module
from ictdesign.cabling.products import CableProduct, SoldLength
from ictdesign.planning.floor import cable_products as module
from ictdesign.planning.floor.cable_bom import NOT_COVERED, ROUTED, STOCK, BillLine, CableBill
from ictdesign.planning.floor.cable_products import (
    compare_products,
    differences,
    price_cables,
    with_products,
)
from ictdesign.planning.floor.hall_file import example, load
from ictdesign.planning.floor.pod_cables import cabling
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.problems import errors
from ictdesign.serialize import SerializationError

TRUNK = "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 60 m"
DAY = "2026-12-01"


def trunk(od_mm=10.7, lengths=(20, 40), **more):
    sold = tuple(SoldLength(m, price=10 * m, priced_on=DAY) for m in lengths)
    return CableProduct("Trunk", TRUNK, sold, od_mm=od_mm, **more)


@pytest.fixture(scope="module")
def laid():
    hall, rules = example(), example().ruleset()
    ask = hall.request(rules)
    plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
    return cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])


@pytest.mark.parametrize("m", [module, products_module])
def test_the_examples_run(m):
    r = doctest.testmod(m)
    assert r.attempted and not r.failed


# --- a product --------------------------------------------------------------------------------


def test_a_product_survives_json():
    p = CableProduct("Trunk", TRUNK, (SoldLength(50, "ft", "Maker", "M-50", 12.5, "EUR", DAY, 14),
                                      SoldLength(5)), 10.7, 107, "Riser")  # fmt: skip
    data = json.loads(json.dumps(p.to_dict()))
    assert data["format"] == "ictdesign.cable-product"
    assert CableProduct.from_dict(data) == p
    with pytest.raises(SerializationError, match=r"lengths\[0\].price"):
        CableProduct.from_dict({**data, "lengths": [{"length_value": 5, "price": "12"}]})


def test_a_length_in_feet_keeps_its_unit_and_counts_in_meters():
    p = CableProduct("Cord", "RJ45 -> RJ45, Cat6A, 3 m", (SoldLength(10, "ft"), SoldLength(1)))
    assert p.assembly(p.lengths[0]).part_number.count("10FT") == 1
    assert p.lengths_m() == pytest.approx((1, 3.048))
    assert p.of_length(3.048) is p.lengths[0] and p.of_length(3) is None


def test_a_length_is_named_after_the_product_and_not_its_line():
    p = trunk()
    assert p.assembly(p.lengths[0]).name == "Trunk, 20 m"
    assert p.assembly().od_mm == p.assembly(p.lengths[0]).od_mm == 10.7  # for its bend radius


def test_a_hybrid_cable_is_a_product_too():
    line = "2 x LC/UPC -> 2 x LC/UPC, OS2 + 2 x 12 AWG Cu stranded, 30 m"
    p = CableProduct("Hybrid", line, (SoldLength(20),), 9.5)
    assert not p.problems()
    hall = with_products(example(), {"MPO trunk": p})
    assert hall.cables()[-1].assembly.cable.od_mm == 9.5


def test_the_vendors_part_number_wins():
    p = CableProduct("T", TRUNK, (SoldLength(5, vendor_part="M-5"), SoldLength(10)), 3)
    assert [p.part(s) for s in p.lengths] == ["M-5", "MPO12AF-MPO12AF-OS2-10M-A"]


@pytest.mark.parametrize(
    ("change", "kind"),
    [
        ({"name": " "}, "name"),
        ({"build": "LC -> nothing"}, "build"),
        ({"build": "LC/APC -> LC/APC, OM4, 3 m"}, "build"),
        ({"od_mm": 0}, "size"),
        ({"min_bend_radius_mm": -1}, "size"),
        ({"lengths": (SoldLength(0),)}, "length"),
        ({"lengths": (SoldLength(5, "yd"),)}, "length"),
        ({"lengths": (SoldLength(1), SoldLength(100, "cm"))}, "length"),
        ({"lengths": (SoldLength(1, vendor_part="A"), SoldLength(2, vendor_part="A"))}, "part"),
        ({"lengths": (SoldLength(1, price=-1, priced_on=DAY),)}, "price"),
        ({"lengths": (SoldLength(1, price=1, currency="", priced_on=DAY),)}, "price"),
        ({"lengths": (SoldLength(1, price=1),)}, "price-date"),
        ({"lengths": (SoldLength(1, price=1, priced_on="Dec 1"),)}, "price-date"),
        ({"lengths": (SoldLength(1, lead_time_days=-1),)}, "lead-time"),
    ],
)
def test_what_is_wrong_is_said(change, kind):
    assert not trunk().problems()
    assert [p.kind for p in errors(replace(trunk(), **change).problems())] == [kind]


def test_a_fiber_cord_needs_its_diameter_for_a_hall():
    [p] = trunk(od_mm=None).problems()
    assert p.kind == "diameter" and p.warning
    copper = CableProduct("Cord", "RJ45 -> RJ45, Cat6A, 3 m")  # its type has a typical one
    assert not copper.problems()


# --- in a hall --------------------------------------------------------------------------------


def test_a_hall_takes_products_and_the_one_given_stays_as_it_was():
    hall = example()
    got = with_products(hall, {"MPO trunk": trunk(8, min_bend_radius_mm=80)})
    cord, new = got.assembly
    assert cord == hall.assembly[0] and hall == example()
    assert (new.name, new.od_mm, new.min_bend_radius_mm) == ("MPO trunk", 8, 80)
    assert new.lengths_m == (20, 40) and "40 m" in new.build
    assert got.stock_lengths() == {"MPO trunk": (20, 40)}


def test_a_product_that_does_not_fit_is_refused():
    with pytest.raises(RuleError, match="no assembly called Trunk; there are: MPO cord, MPO trunk"):
        with_products(example(), {"Trunk": trunk()})
    with pytest.raises(RuleError, match="MPO trunk: Trunk: The cable's diameter must be over 0"):
        with_products(example(), {"MPO trunk": trunk(-1)})


def test_the_assemblies_of_fabric_maps_are_replaced_too(tmp_path):
    from ictdesign.planning.floor.hall_file import example_texts

    hall, rules = example_texts()
    top, rest = hall.split("[[assembly]]", 1)
    text = top.replace(
        'rules = "rules.toml"', 'rules = "rules.toml"\nfabric_maps = ["prod.toml"]', 1
    )
    body, tail = rest.split("# Several fabrics", 1)
    (tmp_path / "hall.toml").write_text(text + "# Several fabrics" + tail)
    (tmp_path / "rules.toml").write_text(rules)
    (tmp_path / "prod.toml").write_text(
        'format = "ictdesign.fabric-map"\nschema = 1\nname = "Production"\n[[assembly]]' + body
    )
    before = load(tmp_path / "hall.toml")
    got = with_products(before, {"MPO trunk": trunk(8)})
    assert not got.fabric_maps and got.fabrics() == ("Production",)
    was, now = before.cables(), got.cables()
    assert [(c.a, c.b, c.quantity, c.fabric) for c in was] == [
        (c.a, c.b, c.quantity, c.fabric) for c in now]  # fmt: skip
    assert {c.assembly.cable.od_mm for c in now} == {3.0, 8.0}


def test_another_kind_of_cable_is_pointed_out():
    other = replace(trunk(), build="MPO-12/PC/unpinned -> 12 x LC/UPC, OM4, 5 m, legs 0.5 m")
    found = differences(example(), {"MPO trunk": other, "Nothing": other})
    assert all(p.warning and p.refs == ("MPO trunk",) for p in found)
    assert "mmf-om4 cable, and the hall asks for smf-os2 cable" in found[0].message
    assert not differences(example(), {"MPO trunk": trunk(8)})


# --- what it costs ----------------------------------------------------------------------------


def test_the_price_of_a_bill_by_hand():
    bill = CableBill((BillLine("A", "T", STOCK, 20.0, 3, 18, 10),
                      BillLine("B", "T", STOCK, 20.0, 3, 19, 5),
                      BillLine("A", "T", NOT_COVERED, None, 45, 45, 2),
                      BillLine("A", "Cord", ROUTED, None, 2, 2, 7)))  # fmt: skip
    got = price_cables(bill, {"T": trunk()})
    rows = [(r.line.part, r.line.quantity, r.amount) for r in got.rows]
    assert rows == [("MPO12AF-MPO12AF-OS2-20M-A", 15, Decimal("3000.00")),  # 15 at 200
                    ("T, not covered", 2, None), ("Cord, cut to length", 7, None)]  # fmt: skip
    assert got.totals == {"USD": Decimal("3000.00")} and not got.complete
    assert [p.kind for p in got.problems] == ["no-price", "no-price"]
    old = price_cables(bill, {"T": trunk()}, on=date(2027, 12, 1), max_age_days=90)
    assert "old-price" in [p.kind for p in old.problems]


def test_options_share_the_layout_and_differ_by_their_cables(laid):
    hall = example()
    own, thick, short = compare_products(
        hall, laid, {"As planned": {}, "Thick": {"MPO trunk": trunk(30)},
                     "Short": {"MPO trunk": trunk(lengths=(20,))}})  # fmt: skip
    assert own.cables == thick.cables == short.cables == sum(r.quantity for r in laid.runs)
    worst = max(laid.fills(), key=lambda f: f.fill_pct / (f.limit_pct or 100))
    assert own.at.fill_pct == pytest.approx(worst.fill_pct) and own.keeps
    assert not thick.keeps and thick.at.fill_pct > own.at.fill_pct
    # by hand: how many trunks run past 20 m
    far = sum(r.quantity for r in laid.runs
              if r.assembly == "MPO trunk" and laid.routes[r.route].length_mm > 20_000)  # fmt: skip
    assert sum(x.quantity for x in short.not_covered) == far > 0
    assert not own.priced.totals
    # the same length and count at every price, so only the ones that reach are in the total
    assert short.priced.totals == {"USD": Decimal(200 * (768 - far)).quantize(Decimal("0.01"))}


def test_an_option_with_a_wrong_name_says_which(laid):
    with pytest.raises(RuleError, match=r"^B: The hall has no assembly"):
        compare_products(example(), laid, {"A": {}, "B": {"X": trunk()}})
