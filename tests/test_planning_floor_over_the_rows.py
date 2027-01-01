"""Tap boxes, coolant mains and air handlers of a planned hall (U5 to U10 of the test catalog of
#994, #1139)."""

import csv
import doctest
import io
import math
import re
from collections import Counter, defaultdict
from dataclasses import replace

import pytest

from ictdesign.data import by_slug
from ictdesign.draw import svg_file
from ictdesign.geometry.plan import box_inside, boxes_overlap
from ictdesign.pathways import tap_boxes as taps_module
from ictdesign.pathways.services import RowService, column_boxes, over_row, run_of
from ictdesign.pathways.systems import rename_pathways
from ictdesign.pathways.tap_boxes import Tap, tap_boxes, tap_kg_per_m, tap_size
from ictdesign.pathways.trapezes import check_trapezes
from ictdesign.planning.floor import air_handlers as air_module
from ictdesign.planning.floor import mains as mains_module
from ictdesign.planning.floor.air_handlers import capacity, handlers_needed
from ictdesign.planning.floor.hall_parts import materials, model
from ictdesign.planning.floor.hall_results import plan
from ictdesign.planning.floor.hall_services import HallPower
from ictdesign.planning.floor.handoff import handoff_pages, terms
from ictdesign.planning.floor.mains import MainRow, mains, pipe_for
from ictdesign.planning.floor.overhead import check_overhead, over_floor
from ictdesign.planning.floor.phase_sheet import said as phase_said
from ictdesign.planning.floor.power_sheet import notes, power_sheet, said
from ictdesign.planning.floor.quantities import quantities
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.structural_loads import structural_loads
from ictdesign.spaces.floor import Floor, Keepout, Layout, RackGroup, rect
from ictdesign.spaces.floor_move import moved
from ictdesign.spaces.racks import Rack, rack_type

from .test_planning_floor_hall_services import HALL, PIPES, POWER, planned
from .test_planning_floor_handoff import texts

CABINET = rack_type("generic-cabinet-42u-600x1070")
AIR = "air_handler_kw = 50\n"


@pytest.fixture(scope="module")
def whole():
    return planned(HALL + POWER + AIR + PIPES)


@pytest.fixture(scope="module")
def best(whole):
    return whole[3][0]


@pytest.fixture(scope="module")
def phased():
    phases = "\n[buildout]\n[[buildout.phase]]\npods = [1, 2]\n[[buildout.phase]]\nrest = true\n"
    return planned(HALL + POWER + AIR + PIPES + phases)[3][0]


def words(drawing):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", svg_file(drawing).decode()))


def test_the_examples_run():
    for module in (taps_module, mains_module, air_module):
        assert doctest.testmod(module).failed == 0


# --- U5: tap boxes ---


def one_row(n=4, wide=6000):
    """A row of cabinets 600 mm wide from x = 1600, with one busway over it."""
    group = RackGroup("row-1", "Row 1")
    lay = Layout(Floor("Hall", rect(0, 0, wide, 4000), ceiling_mm=4500))
    lay.row([Rack(CABINET, name=f"A{i}") for i in range(1, n + 1)], (1600, 1000), group=group)
    return over_row(lay, "Row 1", [RowService("ac-busway", 500, 3000, name="Row 1 busway A1")])


def test_u5_the_size_is_the_smallest_that_carries_the_circuit():
    assert tap_size(32) == ("tap-32a", 1) and tap_size(33) == ("tap-63a", 1)
    assert tap_size(126) == ("tap-125a", 2)  # more than the largest: two circuits
    assert tap_size(100, "tap-32a") == ("tap-32a", 4)


def test_u5_there_is_a_box_for_each_circuit_and_none_overlap(best):
    boxes, s = best.layout.tap_boxes, best.served
    asked = {(t.rack, t.run): tap_size(t.amperage_a)[1] for t in s.taps()}
    there = Counter((b.rack, b.run) for b in boxes)
    assert not set(there) - set(asked)
    # one with no room for its box is named, with its busway: the largest boxes are nearly as long
    # as a cabinet is wide, and a hanger can be in the way
    named = {(rack, p.refs[0]) for p in s.missing if p.kind == "tap-box" for rack in p.refs[1:]}
    assert {k for k, n in asked.items() if there[k] < n} == named
    assert len(boxes) > 0.8 * sum(asked.values())
    assert len({b.name for b in boxes}) == len(boxes)
    of = defaultdict(list)
    for b in boxes:
        assert max(b.box_mm[2] - b.box_mm[0], b.box_mm[3] - b.box_mm[1]) >= (
            by_slug("busway", "tap_box")[b.size]["length_mm"] - 0.11
        )
        of[b.run].append(b.box_mm)
    for each in of.values():
        for i, a in enumerate(each):
            assert not any(boxes_overlap(a, b) for b in each[i + 1 :])
    # each is under its busway and over its own cabinet
    ways = {w.name: w for w in best.layout.pathways}
    at = {r.rack.name: r.box_mm for r in best.layout.racks}
    for b in boxes:
        assert b.elevation_mm + b.height_mm == pytest.approx(ways[b.run].elevation_mm, abs=0.11)
        assert boxes_overlap(b.box_mm, at[b.rack])


def test_u5_the_current_is_a_hand_calculation(best):
    # 120 kW over three of four paths at 415 V three-phase, loaded to 80 %
    amps = 120_000 / 3 / (math.sqrt(3) * 415) / 0.8
    tap = next(t for t in best.served.taps() if "GPU" in t.rack)
    assert tap.amperage_a == pytest.approx(amps, abs=0.1)
    assert {b.size for b in best.layout.tap_boxes if "GPU" in b.rack} == {"tap-125a"}


def test_u5_a_cabinet_with_no_room_for_one_is_named():
    lay = one_row()
    boxes, problems = tap_boxes(lay, [Tap(f"A{n}", "Row 1 busway A1", 250) for n in range(1, 5)])
    left = Counter(p for p in problems[0].refs if p.startswith("A"))
    assert problems[0].kind == "tap-box" and left
    assert len(boxes) < 8 and all(name in problems[0].message or "more" in problems[0].message
                                  for name in left)  # fmt: skip


def test_u5_boxes_hang_in_no_tray_and_no_hanger(best):
    over = over_floor(best.layout)
    taps = [o for o in over if o.kind == "tap box"]
    assert len(taps) == len(best.layout.tap_boxes)
    for o in over:
        if o.kind in ("tray", "support", "coolant"):
            assert not any(
                boxes_overlap(o.box_mm, t.box_mm) and o.low_mm < t.high_mm and t.low_mm < o.high_mm
                for t in taps
            ), o


def test_u5_the_boxes_go_where_the_layout_goes(best):
    lay = best.layout
    there = moved(lay, (1200, -300))
    for a, b in zip(lay.tap_boxes, there.tap_boxes, strict=True):
        assert b.box_mm == pytest.approx((a.box_mm[0] + 1200, a.box_mm[1] - 300,
                                          a.box_mm[2] + 1200, a.box_mm[3] - 300))  # fmt: skip
        assert b.run == a.run
    first = lay.tap_boxes[0]
    rename_pathways(there, {first.run: "Busway 1"})
    assert there.tap_boxes[0].run == "Busway 1"
    assert {b.run for b in there.tap_boxes[1:]} >= {"Busway 1"}


def test_u5_a_size_can_be_given_and_an_unknown_one_is_refused():
    with pytest.raises(RuleError, match="tap_box"):
        HallPower(it_kw={"*": 10}, tap_box="tap-900a")
    assert HallPower(it_kw={"*": 10}, tap_box="tap-125a").tap_box == "tap-125a"


# --- U6: where the mains run ---


def test_u6_every_row_with_pipes_joins_a_supply_and_a_return(best):
    s = best.served
    by = defaultdict(set)
    for m in s.mains:
        by[m.kind] |= {j.pipe for j in m.joins}
    for kind in ("coolant-supply", "coolant-return"):
        assert by[kind] == {
            r.name for r in best.layout.service_runs if r.kind == kind and r.name in s.row_of
        }
    runs = {r.name: r for r in best.layout.service_runs}
    for m in s.mains:
        for j in m.joins:  # the row's pipe reaches the main, which is over it
            assert boxes_overlap(runs[j.pipe].box_mm, runs[m.name].box_mm)
            assert j.rise_mm == pytest.approx(
                runs[m.name].elevation_mm - runs[j.pipe].elevation_mm - runs[j.pipe].height_mm,
                abs=0.1,
            )
            assert j.rise_mm > 0


def test_u6_the_mains_cross_no_tray_column_or_busway(best):
    assert check_overhead(best.layout) == []
    names = {m.name for m in best.served.mains}
    laid = [r for r in best.layout.service_runs if r.name in names]
    assert len(laid) == len(names)
    assert all(r.drip_pan for r in laid)


def two_rows(*keepouts, ceiling=4000, gap=1800):
    """Two rows that face each other with a pipe of each kind over both."""
    lay = Layout(Floor("Room", rect(0, 0, 9000, 8000), list(keepouts), ceiling_mm=ceiling))
    for n, y in ((1, 1500), (2, 1500 + 1070 + gap)):
        lay.row([Rack(CABINET, name=f"R{n}-{i}") for i in range(1, 7)], (1500, y),
                group=RackGroup(f"row-{n}", f"Row {n}"))  # fmt: skip
        lay = over_row(lay, f"Row {n}", [
            RowService("coolant-supply", 850, 2900, "dn100", name=f"Row {n} coolant supply"),
            RowService("coolant-return", 1050, 2900, "dn100", name=f"Row {n} coolant return"),
        ])  # fmt: skip
    rows = [MainRow(f"Row {n}", (1500.0, 5100.0), 800.0 * (n == 1) + 400, int(n == 2),
                    (f"Row {n} coolant supply",), (f"Row {n} coolant return",))
            for n in (1, 2)]  # fmt: skip
    return lay, {"Pod 1": rows}


def test_u6_a_column_at_the_rows_ends_is_passed_or_the_pod_is_named():
    lay, pods = two_rows()
    _, free, problems = mains(lay, pods)
    assert [m.kind for m in free] == ["coolant-supply", "coolant-return"] and not problems
    # a column where the first one ran
    whole, _, _ = mains(lay, pods)
    at = next(r.box_mm for r in whole.service_runs if r.name == free[0].name)
    lay, pods = two_rows(Keepout("C1", rect(at[0], 3000, 300, 300), "column"))
    moved, again, problems = mains(lay, pods)
    assert again and not problems
    c = column_boxes(lay)[0]
    assert not any(boxes_overlap(r.box_mm, c) for r in moved.service_runs)
    # and no room at all under a low ceiling
    lay, pods = two_rows(ceiling=3080)
    same, none, problems = mains(lay, pods)
    assert not none and [p.kind for p in problems] == ["main-none"]
    assert "Pod 1" in problems[0].message and same.service_runs == lay.service_runs


def test_u6_every_cooling_unit_is_under_its_rows_pipes(best):
    s = best.served
    runs = {r.name: r for r in best.layout.service_runs}
    units = [g for g in s.gear if g.item.kind == "cdu"]
    assert units
    for g in units:
        mine = [runs[n] for n, row in s.row_of.items() if row == g.row and "coolant" in n]
        assert len(mine) == 2, g.name
        k = 0 if mine[0].points[0][1] == mine[0].points[1][1] else 1
        for r in mine:
            assert r.box_mm[k] <= g.box_mm[k] + 1 and r.box_mm[k + 2] >= g.box_mm[k + 2] - 1


# --- U7: how large they are ---


def test_u7_the_flow_adds_up_over_the_rows(best):
    s = best.served
    flows = {f.row: f.flow_lpm for f in s.flows()}
    pod_of = {r.group.name: r.space.name for r in best.layout.racks if r.space and r.group}
    for m in s.mains:
        mine = sum(v for row, v in flows.items() if pod_of[row] == m.pod)
        assert m.flow_lpm == pytest.approx(mine, abs=0.1)
        assert m.size == pipe_for(mine) and m.nominal_lpm >= m.flow_lpm
    for kind in ("coolant-supply", "coolant-return"):
        joins = [j for m in s.mains if m.kind == kind for j in m.joins]
        assert sum(j.flow_lpm for j in joins) == pytest.approx(sum(flows.values()), abs=0.5)


def test_u7_a_small_hall_by_hand():
    # 1,200 L/min in one row and 400 in the other: 1,600 in the main, and a 5 in pipe is
    # not in the table, so 6 in, meant for up to 3,000
    lay, pods = two_rows()
    whole, made, _ = mains(lay, pods)
    assert [(m.flow_lpm, m.size) for m in made] == [(1600.0, "dn150")] * 2
    assert [[j.flow_lpm for j in m.joins] for m in made] == [[1200.0, 400.0]] * 2
    # the same pipe weighs the same over a row or across the rows, full of coolant
    main = next(r for r in whole.service_runs if r.name == made[0].name)
    row = run_of("x", RowService("coolant-supply", 0, 3000, "dn150"), ((0, 0), (1000, 0)))
    assert main.kg_per_m >= row.kg_per_m  # and its drip pan


def test_u7_too_much_flow_is_said():
    lay, pods = two_rows()
    pods["Pod 1"][0] = replace(pods["Pod 1"][0], flow_lpm=20_000.0)
    _, made, problems = mains(lay, pods)
    assert not made and "main-size" in {p.kind for p in problems}
    text = next(p.message for p in problems if p.kind == "main-size")
    assert "run 2 of each" in text


def test_u7_a_row_whose_units_send_out_more_than_its_pipes_take_is_named():
    lay, pods = two_rows()
    pods["Pod 1"][0] = replace(pods["Pod 1"][0], flow_lpm=2000.0)
    _, made, problems = mains(lay, pods)
    assert made and [p.kind for p in problems] == ["pipe-size"]
    assert "Row 2" in problems[0].message and "dn150" in problems[0].message


# --- U8: air handlers ---


def test_u8_how_many_it_takes_by_hand(best):
    air = best.served.air
    heat = sum(kw for _, kw in best.served.power.air_kw)
    assert air.heat_kw == pytest.approx(heat, abs=0.1)
    assert air.needed == math.ceil(heat / 50) and air.spare == 1
    assert handlers_needed(100, 50, 1) == 3 and handlers_needed(101, 50, 0) == 3
    assert handlers_needed(0, 50, 1) == 0


def test_u8_they_stand_along_the_walls_clear_of_doors_and_corridors(best):
    lay, units = best.layout, best.served.air.units
    assert len(units) == best.served.air.needed + 1
    x0, y0, x1, y1 = lay.floor.bounds
    doors = [k for k in lay.floor.keepouts if k.kind == "door"]
    for n, g in enumerate(units):
        b = g.box_mm
        assert box_inside(b, lay.floor.outline)
        assert b[0] == x0 or b[1] == y0 or b[2] == x1 or b[3] == y1
        assert not any(boxes_overlap(b, r.box_mm) for r in lay.racks)
        assert not any(boxes_overlap(b, o.box_mm) for o in units[n + 1 :])
        for d in doors:
            a0, a1 = min(p[0] for p in d.outline), min(p[1] for p in d.outline)
            c0, c1 = max(p[0] for p in d.outline), max(p[1] for p in d.outline)
            deep = 1400  # the floor inside the door
            clear = (a0 - deep, a1, c0 + deep, c1) if c0 - a0 < c1 - a1 else (
                a0, a1 - deep, c0, c1 + deep)  # fmt: skip
            assert not boxes_overlap(b, clear)


def test_u8_none_without_a_capacity_and_too_few_places_are_said(whole, best):
    hall, rules, d = *whole[:2], best.design
    none = replace(hall, power=replace(hall.power, air_handler_kw=None))
    s = none.serve(d.plan, d.layout, d.cabling, rules=rules)
    assert s.air is None and all(g.item.kind != "air-handler" for g in s.gear)
    assert not any(k.name.startswith("Air handler") for k in s.layout.floor.keepouts)
    many = replace(hall, power=replace(hall.power, air_handler_kw=5,
                                       air_handler_mm=(2000, 900, 2000)))  # fmt: skip
    s = many.serve(d.plan, d.layout, d.cabling, rules=rules)
    short = next(p for p in s.missing if p.kind == "air-handler")
    assert short.severity == "error" and f"{s.air.needed} air handlers" in short.message


def test_u8_a_capacity_or_a_size_that_cannot_be_is_refused():
    assert capacity(100).cooling_w >= 100_000
    with pytest.raises(RuleError, match="air_handler_mm"):
        HallPower(it_kw={"*": 10}, air_handler_kw=500)
    own = HallPower(it_kw={"*": 10}, air_handler_kw=500, air_handler_mm=(3000, 1200, 2500),
                    air_handler_kg=2500).air_handler()  # fmt: skip
    assert own.weight_kg == 2500 and own.size_mm() == (3000, 2500, 1200)
    with pytest.raises(RuleError):
        HallPower(it_kw={"*": 10}, air_handler_kw=0)


# --- U9: loads, sheets, model and quantities ---


def test_u9_the_loads_have_the_mains_the_boxes_and_the_units(best):
    lay, s = replace(best.layout, service_fittings=[]), best.served
    names = {m.name for m in s.mains}
    full = structural_loads(lay, gear=s.gear)
    fewer = structural_loads(replace(lay, service_runs=[r for r in lay.service_runs
                                                        if r.name not in names]))  # fmt: skip
    laid = [r for r in lay.service_runs if r.name in names]
    kg = sum(math.dist(*r.points) / 1000 * r.kg_per_m for r in laid)
    assert full.hanging.weight_kg - fewer.hanging.weight_kg == pytest.approx(kg, rel=0.001)
    # a full 6 in pipe weighs about 10 kg/m of steel and 18.5 of coolant, more than when empty
    assert all(r.kg_per_m > 30 for r in laid)
    bare = structural_loads(replace(lay, tap_boxes=[]))
    assert full.hanging.weight_kg - bare.hanging.weight_kg == pytest.approx(
        sum(b.weight_kg for b in lay.tap_boxes), rel=0.02)  # fmt: skip
    on_floor = {r.name: r.weight_kg for r in full.racks}
    unit = s.air.units[0]
    assert on_floor[unit.name] == unit.item.max_weight_kg
    # and what holds a busway up carries its boxes
    way = lay.tap_boxes[0].run
    assert tap_kg_per_m(lay)[way] > 0
    with_, without = (
        sum(a.load_kg for _, r in check_trapezes(x, share=True) for a in r.anchors)
        for x in (lay, replace(lay, tap_boxes=[])))  # fmt: skip
    assert with_ > without


def test_u9_the_parts_and_the_model_have_them(best):
    lines = {part: n for n, _, part, *_ in materials(best)}
    sizes = Counter(b.size for b in best.layout.tap_boxes)
    assert {k: lines[f"busway:{k}"] for k in sizes} == sizes
    slug = best.served.air.item.slug
    assert lines[f"generic:{slug}"] == len(best.served.air.units)
    assert {f"busway:{k}" for k in sizes} <= {x.part for x in quantities(best.layout).lines}
    for schema in ("IFC4", "IFC4X3_ADD2"):
        m = model(best, schema=schema)
        of = Counter((e.ifc_class, e.predefined) for e in m.elements)
        assert of["IfcUnitaryEquipment", "AIRHANDLER"] == len(best.served.air.units)
        assert of["IfcJunctionBox", "POWER"] >= len(best.layout.tap_boxes)
        pipes = {e.name for e in m.elements if e.ifc_class == "IfcPipeSegment"}
        assert {x.name for x in best.served.mains} <= pipes


def test_u9_the_sheets_show_them(whole, best):
    hall, s = whole[0], best.served
    drawn = svg_file(plan(hall, best.design, best)).decode()
    assert "Pod 1 coolant supply" in drawn and "Air handler 1" in drawn
    assert "Tap box under a busway" in drawn
    assert "Air handler" in words(power_sheet(s, best.layout, hall.name))
    told_ = said(s, best.layout)
    assert {m["name"] for m in told_["mains"]} == {m.name for m in s.mains}
    assert sum(told_["tap_boxes"].values()) == len(best.layout.tap_boxes)
    assert told_["air_handlers"]["placed"] == len(s.air.units)
    assert any("air handlers" in n for n in notes(s))


def test_u9_a_phase_has_its_pods_mains_and_its_cabinets_boxes(phased):
    b, whole = phased.buildout, phased.layout
    first = b.layout(1)
    mains_ = {m.name: m.pod for m in phased.served.mains}
    here = {mains_[r.name] for r in first.service_runs if r.name in mains_}
    assert here == {"Pod 1", "Pod 2"}
    racks = {r.rack.name for r in first.racks}
    assert {t.rack for t in first.tap_boxes} <= racks and first.tap_boxes
    assert len(first.tap_boxes) < len(whole.tap_boxes)
    counted = Counter()
    for lines in b.materials:
        for n, _, part, *_ in lines:
            counted[part] += n
    sizes = Counter(t.size for t in whole.tap_boxes)
    assert {k: counted[f"busway:{k}"] for k in sizes} == sizes
    assert any("air handler" in line for line in phase_said(b.ends[0]))


# --- U10: what the engineers confirm ---


def test_u10_every_size_we_assumed_is_listed_with_who_confirms_it(whole, best):
    from ictdesign.planning.floor.assumptions import assumptions

    hall, rules, _, _ = whole
    found = assumptions(hall, best, rules)
    for what, who in (("coolant mains", "mechanical engineer"),
                      ("power.tap_box", "electrical engineer"),
                      ("power.air_handler_spare", "mechanical engineer"),
                      ("power.air_handler_mm", "mechanical engineer"),
                      ("power.air_handler_kg", "mechanical engineer")):  # fmt: skip
        assert found[what].ask == who, what
        assert found[what].source, what
    # what the file gives is not asked for again
    given = replace(hall.power, tap_box="tap-125a", air_handler_spare=2, air_handler_kg=900,
                    air_handler_mm=(2000, 900, 2000))  # fmt: skip
    d = best.design
    s = replace(hall, power=given).serve(d.plan, d.layout, d.cabling, rules=rules)
    left = set(s.power.assumptions)
    assert not {"tap_box", "air_handler_spare", "air_handler_mm", "air_handler_kg"} & left
    assert "mains" in left and s.air.spare == 2


def test_u10_the_mechanical_and_electrical_sheet_has_them(whole, best):
    hall, rules, _, _ = whole
    text = " ".join(t for p in handoff_pages(hall, best, rules) for t in texts(p))
    for says in ("Coolant mains", "Tap boxes on the busways", "Air handlers",
                 "Size of the coolant mains", "Meant for, L/min", "Power of its fans"):  # fmt: skip
        assert says.casefold() in text.casefold(), says
    assert {"tap box", "coolant main", "air handler"} <= {t.name for t in terms(best)}
    out = io.StringIO()
    csv.writer(out).writerows(materials(best))
    assert "tap" in out.getvalue()
