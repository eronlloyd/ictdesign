"""Bundles that share an opening, cables through the openings, hangers within their ratings, and the
risers and valves at the mains (T1 to T10 of the test catalog of #994, #1139)."""

import doctest
import math
import re
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import combinations, pairwise

import pytest

from ictdesign.draw import svg_file
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways import connections as ways
from ictdesign.pathways import pipe_fittings
from ictdesign.pathways.services import RowService, over_row, service_rule
from ictdesign.pathways.systems import rename_pathways
from ictdesign.pathways.tap_boxes import tap_kg_per_m
from ictdesign.pathways.trapezes import fit_trapezes, is_over, with_services
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.hall_parts import materials
from ictdesign.planning.floor.hall_results import bill, plan
from ictdesign.planning.floor.handoff import handoff_pages
from ictdesign.planning.floor.hangers import closer_hangers
from ictdesign.planning.floor.main_joins import with_joins
from ictdesign.planning.floor.overhead import check_overhead, over_floor
from ictdesign.planning.floor.pod_cables import through_openings
from ictdesign.planning.floor.power_sheet import notes, said
from ictdesign.planning.structural_loads import structural_loads
from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, rect
from ictdesign.spaces.floor_move import moved
from ictdesign.spaces.racks import Opening, Rack, VerticalManager, rack_type

from .ifc_room import room
from .test_planning_floor_hall_services import HALL, PIPES, POWER, planned
from .test_planning_floor_handoff import texts

CABINET = rack_type("generic-cabinet-42u-600x1070")


@pytest.fixture(scope="module")
def whole():
    return planned(HALL + POWER + "air_handler_kw = 50\n" + PIPES)


@pytest.fixture(scope="module")
def best(whole):
    return whole[3][0]


@pytest.fixture(scope="module")
def usual(whole):
    """The same hall with the hangers that its products need, before any is set closer."""
    lay = whole[3][0].layout
    return replace(
        lay,
        pathways=[replace(w, support_mm=None) for w in lay.pathways],
        service_runs=[replace(r, support_mm=None) for r in lay.service_runs],
    )


def test_the_examples_run():
    assert doctest.testmod(pipe_fittings).failed == 0


# --- T1: nothing changes where nothing is asked ---


def test_t1_a_hall_with_no_services_is_as_before():
    _, _, found, (made,) = planned(HALL)
    lay = made.layout
    assert made.design.cabling.routes == found.designs[0].cabling.routes
    assert not lay.service_fittings and not lay.connections
    assert all(w.support_mm is None for w in lay.pathways)


# --- T2 to T4: bundles that share an opening ---


def one_cabinet(cabinet, *, facing="south", tray_mm=535, z_mm=3000, od_mm=95.0):
    """A cabinet with a tray over it, its cables as thick as ``od_mm`` in one bundle."""
    rack = PlacedRack(Rack(cabinet, name="A"), 2000, 2000, facing, RackGroup("r", "Row 1"))
    lay = Layout(Floor("Hall", rect(0, 0, 6000, 5000), ceiling_mm=4500), racks=[rack])
    lay = over_row(lay, "Row 1", [RowService("telecom-tray", tray_mm, z_mm)])
    links = {"telecom": ways.Link(od_mm, 75)}
    lay = ways.connect(lay, links=links)
    return lay, [p.message for p in ways.check_connections(lay, links=links)]


def with_opening(wide_mm, deep_mm, back_mm=300):
    """A cabinet 800 mm wide with one vertical manager and an opening as large over it."""
    return replace(CABINET, outer_width_mm=800,
                   openings=(Opening("o", 60, back_mm, wide_mm, deep_mm, ("telecom",)),),
                   managers=(VerticalManager("m", 60, back_mm, wide_mm, deep_mm),))  # fmt: skip


def gap_mm(a, b):
    """The least distance between the centerlines of two bundles."""

    def spots(c):
        return [tuple(p + (q - p) * i / 40 for p, q in zip(s, e, strict=True))
                for s, e in pairwise(c.points) for i in range(41)]  # fmt: skip

    return min(math.dist(p, q) for p in spots(a) for q in spots(b))


@pytest.mark.parametrize("facing", ["south", "north"])
@pytest.mark.parametrize("tray_mm", [300, 535, 800])
@pytest.mark.parametrize("back_mm", [150, 535, 900])
def test_t2_two_bundles_share_one_narrow_opening(facing, tray_mm, back_mm):
    # 95 mm of cables in an opening 80 x 200 mm: two bundles of 67 mm, and 2 x 67 < 200
    lay, wrong = one_cabinet(with_opening(80, 200, back_mm), facing=facing, tray_mm=tray_mm)
    a, b = lay.connections
    assert not wrong and a.od_mm == pytest.approx(95 / math.sqrt(2), abs=0.1)
    ends = [math.dist(a.points[-1][:2], b.points[-1][:2])]
    assert min(ends) >= a.od_mm
    # T3: neither goes through the other, and each keeps its least bend
    assert gap_mm(a, b) >= a.od_mm
    assert all(c.bend_radius_mm >= 75 for c in (a, b))


def test_t2_the_bundle_that_does_not_fit_is_named():
    lay, wrong = one_cabinet(with_opening(80, 110), od_mm=95)  # 2 x 67 > 110
    assert len(lay.connections) == 1 and len(wrong) == 1
    assert wrong[0] == ("1 of the 2 bundles from Row 1 telecom tray into A fit. It is 67 mm thick: "
                        "another opening like “o” would take the one left.")  # fmt: skip


@pytest.mark.parametrize("facing", ["south", "north"])
@pytest.mark.parametrize("od_mm", [120, 160, 190])
def test_t4_a_cabinet_as_wide_as_it_says_takes_them_all(facing, od_mm):
    lay, wrong = one_cabinet(CABINET, facing=facing, od_mm=od_mm)
    assert len(lay.connections) == 4  # two down each side of the equipment
    wide = float(re.search(r"at least (\d+) mm wide", wrong[0])[1])
    assert wide > 600
    there, none = one_cabinet(replace(CABINET, outer_width_mm=wide), facing=facing, od_mm=od_mm)
    assert not none and len(there.connections) == there.connections[0].bundles
    _, short = one_cabinet(replace(CABINET, outer_width_mm=wide - 6), facing=facing, od_mm=od_mm)
    assert short


def telecom(layout):
    out = defaultdict(list)
    for c in layout.connections:
        if c.service == "telecom":
            out[c.rack].append(c)
    return out


def test_t3_no_bundle_in_the_hall_goes_through_another(best):
    for rack, mine in telecom(best.layout).items():
        for a, b in combinations(mine, 2):
            assert gap_mm(a, b) >= (a.od_mm + b.od_mm) / 2 - 0.1, rack
        assert all(c.bend_radius_mm >= 75 for c in mine)


def test_t4_more_bundles_are_joined_and_the_rest_are_told(best):
    joined = {rack: len(mine) for rack, mine in telecom(best.layout).items()}
    assert {n for rack, n in joined.items() if rack.startswith("MDA")} == {4}  # 2 before
    assert sum(joined.values()) == sum(
        4 if c[0].bundles > 4 else c[0].bundles for c in telecom(best.layout).values())  # fmt: skip
    short = [p.message for p in ways.check_connections(best.layout) if "bundles from" in p.message]
    assert short and all(re.search(r"at least \d+ mm wide has room", m) for m in short)


# --- T5 and T6: each cable's own way in ---


def near_mm(point, line):
    """The distance from a point to a line of several legs."""
    return min(math.dist(point, tuple(p + (q - p) * i / 200 for p, q in zip(a, b, strict=True)))
               for a, b in pairwise(line) for i in range(201))  # fmt: skip


def test_t5_a_structured_cable_goes_in_by_the_opening_of_its_bundle():
    lay, plant = room()
    plain = ifc_model(lay, plant)
    joined = ways.connect(lay, links={"telecom": ways.Link(95, 75)})
    bundles = telecom(joined)
    assert set(bundles) >= {"A01", "A03"}
    there = ifc_model(joined, plant)

    def cables(m):
        return {e.key: e for e in m.elements if e.key.startswith("cable:") and not e.parent}

    before, after = cables(plain), cables(there)
    assert set(before) == set(after) and len(before) == 8  # the number of cables is unchanged
    trunk = after["cable:TRUNK-1"]
    props = {n: v for s in trunk.psets for n, v in dict(s[1]).items()}
    path = trunk.geometry[0].path
    for side, rack in (("OpeningA", "A03"), ("OpeningB", "A01")):
        assert props[side][1] in {c.opening for c in bundles[rack]}
        assert any(all(near_mm((x, -y, z), path) < 1 for x, y, z in c.points)
                   for c in bundles[rack])  # fmt: skip
    # the bundles of a cabinet share its cables evenly, and a cable in one cabinet takes none
    assert before["cable:PC-LOCAL"].geometry == after["cable:PC-LOCAL"].geometry
    # it still lies in the same tray and doesn't turn back on itself
    assert trunk.assigned_to == before["cable:TRUNK-1"].assigned_to
    flat = [p for p in path if abs(p[2] - max(q[2] for q in path)) < 1]
    assert sum(math.dist(a, b) for a, b in pairwise(flat)) < 1.1 * sum(
        abs(flat[0][k] - flat[-1][k]) for k in (0, 1)) + 1  # fmt: skip


def test_t6_lengths_follow_the_way_through_the_opening(best, whole):
    before = whole[2].designs[0].cabling
    after = best.design.cabling
    assert set(after.routes) == set(before.routes)
    racks = {r.rack.name: r.box_mm for r in best.layout.racks}
    trays = {w.name: w for w in best.layout.pathways}
    found = telecom(best.layout)

    def way_in(rack):  # by hand: along the tray from the cabinet's middle, then the bundle
        out = 0.0
        for c in found[rack]:
            (ax, _), (bx, _) = trays[c.run].points[:2]
            k = 0 if ax != bx else 1
            out = max(out, abs(c.points[0][k] - (racks[rack][k] + racks[rack][k + 2]) / 2)
                      + sum(math.dist(p, q) for p, q in pairwise(c.points)))  # fmt: skip
        return out

    name, r = next((n, r) for n, r in after.routes.items() if r.a in found and r.b in found)
    old = before.routes[name]
    # what each cabinet's drop was before: half of both together, to its top from its tray
    bare = through_openings(before, replace(best.layout, connections=[]))
    assert bare.routes == before.routes
    change = r.length_mm - old.length_mm
    one = replace(best.layout, connections=[c for c in best.layout.connections if c.rack != r.b])
    other = replace(best.layout, connections=[c for c in best.layout.connections if c.rack != r.a])
    parts = [through_openings(before, x).routes[name].length_mm - old.length_mm
             for x in (one, other)]  # fmt: skip
    assert sum(parts) == pytest.approx(change, abs=0.1)
    # a bundle's curves cut its corners, so its length is a little under that of its points
    assert 0 < change < way_in(r.a) + way_in(r.b)
    for rack in (r.a, r.b):
        longest = max(c.length_mm for c in found[rack])
        assert 0.8 * way_in(rack) < longest <= way_in(rack)


def test_t6_the_bill_has_the_new_lengths(best, whole):
    hall = whole[0]
    new = bill(hall, best.design)
    old = bill(hall, whole[2].designs[0])
    assert sum(x.quantity for x in new.lines) == sum(x.quantity for x in old.lines)
    assert max(x.longest_run_m for x in new.lines) > max(x.longest_run_m for x in old.lines)


# --- T7 and T8: hangers closer together ---


def heavy(ceiling_mm=4500, kinds=(("coolant-supply", 300), ("coolant-return", 700)), size="dn250"):
    """A row of cabinets with four busways and two pipes that hang with them."""
    group = RackGroup("row-1", "Row 1")
    lay = Layout(Floor("Hall", rect(0, 0, 14000, 4000), ceiling_mm=ceiling_mm))
    lay.row([Rack(CABINET, name=f"A{i}") for i in range(16)], (1600, 1000), group=group)
    services = [RowService("ac-busway", 100 + 200 * n, 3300, "track-1000a", f"Row 1 busway {n}")
                for n in range(5)]  # fmt: skip
    return over_row(lay, "Row 1", [*services, *(RowService(k, at, 2900, size) for k, at in kinds)])


def over(layout):
    return [r for _, r in fit_trapezes(layout, share=True) if is_over(r)]


def test_t7_the_widest_spacing_that_holds_is_used():
    lay = heavy()
    assert over(lay)
    there, closer = closer_hangers(lay)
    assert closer and not over(there)
    for c in closer:
        assert 600 <= c.support_mm < c.usual_mm and c.after > c.before
        wider = replace(
            there,
            pathways=[replace(w, support_mm=c.support_mm + 100) if w.name in c.runs else w
                      for w in there.pathways],
            service_runs=[replace(r, support_mm=c.support_mm + 100) if r.name in c.runs else r
                          for r in there.service_runs])  # fmt: skip
        assert over(wider)
    assert all(r.support_mm is None for r in lay.service_runs)  # the layout given is left alone


def test_t7_the_hangers_are_no_farther_apart_than_that():
    there, (c, *_) = closer_hangers(heavy())
    _, parts = with_services(there)
    at = defaultdict(list)
    for p in parts:
        if p.kind == "support" and p.pathway in c.runs:
            at[p.pathway].append(p.points[0][0])
    assert set(at) == set(c.runs)
    for xs in at.values():
        assert max(b - a for a, b in pairwise(sorted(xs))) <= c.support_mm + 0.1


def test_t7_where_none_holds_the_run_and_its_load_are_named():
    lay = heavy()
    there, closer = closer_hangers(lay, least_mm=5000)  # no closer than the pipes' own
    assert there == lay and not closer
    there, closer = closer_hangers(lay, least_mm=600)
    assert closer


def test_t7_a_hall_holds_everything_it_carries(best, usual):
    assert over(usual)
    assert not over(best.layout)
    assert not [p for p in best.served.check(best.layout, best.design.cabling, joins=False)
                if p.kind == "support"]  # fmt: skip
    p = next(p for p in best.served.check(usual, best.design.cabling, joins=False)
             if p.kind == "support")  # fmt: skip
    assert re.search(r"trapezes are over their ratings on the largest rods and clamps, such as the "
                     r"one that holds [\d,]+ kg under Row \d+ ", p.message)  # fmt: skip


def test_t8_they_run_into_nothing_new(best, usual):
    def clashes(lay):
        return Counter(p.kind for p in check_overhead(lay))

    assert clashes(best.layout) <= clashes(usual) + Counter()
    tapped = {(b.rack, b.run, b.circuit) for b in best.layout.tap_boxes}
    assert len(tapped) == len(best.layout.tap_boxes) == len(
        best.served.layout.tap_boxes)  # every cabinet kept its boxes  # fmt: skip


def test_t8_the_parts_and_the_model_count_them(best, usual):
    more = len(fit_trapezes(best.layout, share=True))
    assert more > len(fit_trapezes(usual, share=True))
    clamps = [sum(n for n, _, part, *_ in materials(replace(best, layout=lay)) if "clamp" in part)
              for lay in (usual, best.layout)]  # fmt: skip
    assert clamps[1] > clamps[0]
    assert structural_loads(best.layout, gear=best.served.gear).hanging.weight_kg >= (
        structural_loads(usual, gear=best.served.gear).hanging.weight_kg)  # fmt: skip


# --- T9: risers and valves ---


def test_t9_there_is_a_riser_and_a_valve_at_each_join(best):
    lay, s = best.layout, best.served
    runs = {r.name: r for r in lay.service_runs}
    joins = [(m, j) for m in s.mains for j in m.joins]
    of = {(f.kind, f.run, f.main): f for f in lay.service_fittings}
    assert joins
    assert Counter(f.kind for f in lay.service_fittings)["valve"] == len(joins)
    for m, j in joins:
        riser, valve = of["riser", j.pipe, m.name], of["valve", j.pipe, m.name]
        pipe, main = runs[j.pipe], runs[m.name]
        assert riser.elevation_mm == pytest.approx(pipe.elevation_mm + pipe.height_mm, abs=0.1)
        assert riser.elevation_mm + riser.height_mm == pytest.approx(main.elevation_mm, abs=0.1)
        assert riser.height_mm == pytest.approx(j.rise_mm, abs=0.1)
        assert boxes_overlap(riser.box_mm, main.box_mm)
        # the valve is round its own pipe, on the cabinets' side of the riser
        assert boxes_overlap(valve.box_mm, pipe.box_mm)
        assert not boxes_overlap(valve.box_mm, riser.box_mm)


def test_t9_a_hand_reaches_every_valve(best):
    lay = best.layout
    assert not [p for p in best.served.missing if p.kind == "valve-reach"]
    reach = service_rule("valve-reach-mm")
    there = [(o.name, o.box_mm, o.low_mm, o.high_mm) for o in over_floor(lay)]
    there += [(p.rack.name, p.box_mm, 0.0, 2000.0) for p in lay.racks]
    for f in lay.service_fittings:
        if f.kind != "valve":
            continue
        others = [t for t in there if t[0] not in (f.name, f.run)]
        x0, y0, x1, y1 = f.box_mm
        low, high = f.elevation_mm, f.elevation_mm + f.height_mm

        def free(box, a, b, others=others):
            return not any(s < b - 0.2 and a < h - 0.2 and boxes_overlap(box, o)
                           for _, o, s, h in others)  # fmt: skip

        assert free(f.box_mm, low, high), f.name
        assert (free(f.box_mm, low - reach, low) or free(f.box_mm, high, high + reach)
                or free((x0, y0 - reach, x1, y0), low, high)
                or free((x0, y1, x1, y1 + reach), low, high)), f.name  # fmt: skip


def test_t9_a_valve_no_hand_reaches_is_named(best):
    lay, mains = best.layout, best.served.mains[:1]
    join = mains[0].joins[0]
    x, y = join.at_mm
    shut = Keepout("Duct", rect(x - 2500, y - 1500, 5000, 3000), "duct", 2000, 4500)
    there = replace(lay, floor=replace(lay.floor, keepouts=[*lay.floor.keepouts, shut]))
    made, wrong = with_joins(there, mains)
    assert [p.kind for p in wrong] == ["valve-reach"]
    assert f"{join.pipe} valve" in wrong[0].refs
    assert len([f for f in made.service_fittings if f.kind == "valve"]) == len(mains[0].joins)


def test_t9_the_plan_the_model_the_weights_and_the_parts_have_them(whole, best):
    lay = best.layout
    many = Counter(f.kind for f in lay.service_fittings)
    page = svg_file(plan(whole[0], best.design, best)).decode()
    assert "Shutoff valve at a coolant main" in page
    assert f"{lay.service_fittings[0].name} · " in page
    for schema in ("IFC4", "IFC4X3_ADD2"):
        every = ifc_model(lay, schema=schema).elements
        of = Counter((e.ifc_class, e.predefined) for e in every)
        assert of["IfcValve", "ISOLATING"] == many["valve"]
        assert sum(e.name.find(" riser to ") > 0 for e in every) == many["riser"]
    lines = {part: n for n, _, part, *_ in materials(best)}
    assert lines["generic:shutoff-valve-dn150"] == many["valve"]
    assert sum(n for p, n in lines.items() if p.startswith("generic:riser-")) == many["riser"]
    bare = replace(lay, service_fittings=[])
    kg = [structural_loads(x).hanging.weight_kg for x in (bare, lay)]
    assert kg[1] - kg[0] == pytest.approx(sum(f.weight_kg for f in lay.service_fittings), rel=0.03)
    pipe = next(f.run for f in lay.service_fittings if f.kind == "valve")
    assert tap_kg_per_m(lay)[pipe] > 0


def test_t9_they_move_and_take_new_names_with_their_pipes(best):
    lay = best.layout
    there = moved(lay, (1000, 500))
    a, b = lay.service_fittings[0], there.service_fittings[0]
    assert b.box_mm == pytest.approx(tuple(v + d for v, d in zip(a.box_mm, (1000, 500) * 2,
                                                                 strict=True)))  # fmt: skip
    tray = lay.pathways[0].name
    renamed = replace(lay, pathways=list(lay.pathways), service_fittings=[replace(a, run=tray)])
    rename_pathways(renamed, {tray: "New"})
    assert renamed.service_fittings[0].run == "New"


# --- T10: what the engineers confirm ---


def test_t10_the_spacing_and_the_valves_are_listed(whole, best):
    hall, rules, *_ = whole
    found = assumptions(hall, best, rules)
    for what, who, value in (("least hanger spacing", "structural engineer", 600),
                             ("shutoff valves", "mechanical engineer", "dn150")):  # fmt: skip
        assert found[what].ask == who and found[what].value == value
        assert found[what].source
    text = " ".join(t for p in handoff_pages(hall, best, rules) for t in texts(p))
    for says in ("Shutoff valves at the mains", "Closest that hangers may stand along a row",
                 "shutoff valve"):  # fmt: skip
        assert says.casefold() in text.casefold(), says
    told = said(best.served, best.layout)
    assert told["shutoff_valves"]["dn150"] and told["closer_hangers"][0]["at_most_mm"] >= 600
    assert any("hangers stand closer together than usual over Row 1" in n
               for n in notes(best.served))  # fmt: skip
