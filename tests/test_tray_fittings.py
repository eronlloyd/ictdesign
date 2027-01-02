"""Tray fittings by hand and size, what joins a tray to a cabinet, and guides where a long tray
slides (#1083)."""

import math

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import check_widths, components, fitting_outline
from ictdesign.pathways.detail import pathway_plan
from ictdesign.pathways.joints import held, joints
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.routing.graph import build
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type


def room(*pathways, long_mm=12_000, joints=()):
    floor = Floor("TR", rect(0, 0, long_mm, 8000), ceiling_mm=3500, joints=joints)
    lay = Layout(floor)
    lay.pathways += pathways
    return lay


def tray(name, points, width_in=24, carrier="ladder", **kw):
    size = f"{width_in}x4"
    kw.setdefault("elevation_mm", 2600)
    return Pathway(name, points, width_in * 25.4, product=f"generic:{carrier}-{size}", **kw)


def names(layout, **kw):
    return {name: n for n, _, _, name, _ in bom(layout, **kw)}


def fitting(layout, kind):
    (found,) = [c for c in components(layout) if c.kind == kind]
    return found


MAIN = tray("Main", ((300, 3000), (11_000, 3000)))


# --- tees and crosses that change width ---


def test_a_tee_with_a_narrower_branch_is_named_by_its_three_widths():
    lay = room(MAIN, tray("Branch", ((5000, 3000), (5000, 7000)), 12))
    assert names(lay)["Reducing horizontal tee, 610 x 610 x 305 mm, generic:ladder-24x4"] == 1
    even = room(MAIN, tray("Branch", ((5000, 3000), (5000, 7000))))
    assert names(even)["Horizontal tee, generic:ladder-24x4"] == 1


def test_a_cross_of_two_widths_is_a_reducing_one():
    lay = room(MAIN, tray("Row", ((5000, 500), (5000, 7000)), 18))
    got = names(lay)
    assert got["Reducing horizontal cross, 610 x 610 x 457 x 457 mm, generic:ladder-24x4"] == 1
    assert check_widths(lay) == []  # a cross may change the width


# --- wyes ---


@pytest.mark.parametrize(
    ("to", "hand"),
    [((8000, 6000), "right"), ((8000, 0), "left"), ((2000, 6000), "left"), ((2000, 0), "right")],
)
def test_a_branch_at_45_degrees_is_a_wye_with_a_hand(to, hand):
    # looking along the run the way the branch goes on, with y to the south
    lay = room(MAIN, tray("Branch", ((5000, 3000), to)))
    wye = fitting(lay, "tee")
    assert (wye.branch_deg, wye.branch_hand) == (45, hand)
    assert names(lay)[f"Horizontal wye 45°, {hand} hand, generic:ladder-24x4"] == 1


def test_a_wye_reaches_past_the_sweep_in_its_sharp_corner():
    lay = room(MAIN, tray("Branch", ((5000, 3000), (8000, 6000)), 12))
    wye = fitting(lay, "tee")
    # by hand: the sides of the 610 run and the 305 branch meet (304.8 + 152.4 cos 45) / sin 45
    # along the branch, and its sweep of 304.8 starts 304.8 / tan 22.5 past that
    corner = (304.8 + 152.4 * math.cos(math.pi / 4)) / math.sin(math.pi / 4)
    assert wye.reach_mm == pytest.approx(corner + 304.8 / math.tan(math.pi / 8), abs=0.01)
    _, edges = fitting_outline(wye)
    for edge in edges:  # no side doubles back on itself
        for (a, b), (c, d), (e, f) in zip(edge, edge[1:], edge[2:], strict=False):
            one, two = (c - a, d - b), (e - c, f - d)
            if math.hypot(*one) > 1 and math.hypot(*two) > 1:
                assert one[0] * two[0] + one[1] * two[1] > 0


def test_a_cable_turns_45_degrees_into_a_wye_and_135_the_other_way():
    lay = room(MAIN, tray("Branch", ((5000, 3000), (8000, 6000))))
    key = fitting(lay, "tee").key
    turns = sorted(e.turn_deg for e in build(lay).edges if e.key == key)
    assert turns == [0, 45, 135]


# --- reducers with one side straight ---


@pytest.mark.parametrize(("off", "hand"), [(152.4, "right"), (-152.4, "left")])
def test_trays_in_line_along_one_side_take_a_reducer_of_that_hand(off, hand):
    lay = room(tray("Wide", ((300, 3000), (5000, 3000))),
               tray("Narrow", ((5000, 3000 + off), (11_000, 3000 + off)), 12))  # fmt: skip
    r = fitting(lay, "reducer")
    assert names(lay)[f"{hand.capitalize()}-hand reducer, 610 x 305 mm, generic:ladder-24x4"] == 1
    # the maker's table: 14 15/16 in for a step of 12 in
    assert 2 * r.reach_mm == pytest.approx(14.9375 * 25.4, abs=2)
    straight = 3000 + math.copysign(304.8, off)
    one, other = fitting_outline(r)[1]
    assert sum(all(y == pytest.approx(straight, abs=0.1) for _, y in e) for e in (one, other)) == 1
    runs = {c.pathway: c.points for c in components(lay) if c.key.endswith(":s1")}
    assert runs["Narrow"][0][0] == pytest.approx(5000 + r.reach_mm, abs=0.01)
    (warned,) = check_widths(lay)  # it stays a reducer that someone has to ask for
    assert warned.kind == "tray-reducer"
    assert any(e.key == r.key for e in build(lay).edges)  # cables go through it
    assert pathway_plan(lay)
    assert ifc_model(lay, detail="fine")


def test_trays_off_each_others_sides_are_not_joined():
    lay = room(tray("Wide", ((300, 3000), (5000, 3000))),
               tray("Narrow", ((5000, 3080), (11_000, 3080)), 12))  # fmt: skip
    assert not [c for c in components(lay) if c.kind == "reducer"]


# --- a tray that enters a cabinet ---


def test_a_box_connector_goes_where_a_tray_stops_against_a_cabinet():
    low = tray("Feed", ((1600, 3000), (8000, 3000)), 12, elevation_mm=1500,
               fitted=("box-connector", "blind-end"))  # fmt: skip
    lay = room(low)
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070")), 1000, 2500)  # its side is at 1600
    got = {c.kind: c for c in components(lay) if c.kind in ("box-connector", "blind-end")}
    assert got["box-connector"].points == ((1600, 3000, 1500),)
    assert got["box-connector"].mount.startswith("rack:")
    assert got["blind-end"].points == ((8000, 3000, 1500),)  # only the end that meets nothing
    assert names(lay)["Box connector, generic:ladder-12x4"] == 1
    assert any(e.key.startswith("box-connector") for e in ifc_model(lay).elements)
    assert pathway_plan(lay)


def test_cables_go_through_a_box_connector_and_not_over_a_waterfall():
    points = ((1600, 3000), (8000, 3000))
    runs = []
    for fitted in ((), ("box-connector",)):
        lay = room(tray("Feed", points, 12, elevation_mm=1500, fitted=fitted))
        for n, x in (("A", 1000), ("B", 8000)):
            lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name=n), x, 2500)
        line = CableLine.of("cat6a", 24)
        runs.append((lay, route_cables(lay, [Cable("Link", "A", "B", line)])))
    assert [c.kind for c in components(runs[1][0])].count("waterfall") == 0
    assert runs[1][1].problems == ()
    assert runs[1][1].cables[0].route.pathways == runs[0][1].cables[0].route.pathways == ("Feed",)


def test_no_box_connector_goes_on_a_tray_that_passes_over_the_cabinet():
    lay = room(tray("Over", ((1600, 3000), (8000, 3000)), 12, fitted=("box-connector",)))
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070")), 1000, 2500)
    assert not [c for c in components(lay) if c.kind == "box-connector"]


# --- where a long tray slides ---


def test_a_long_run_is_fixed_at_the_middle_support_between_splices_and_guided_at_the_rest():
    lay = room(tray("Long", ((500, 3000), (99_500, 3000)), 12), long_mm=100_000)
    (splice,) = [j for j in joints(lay) if j.kind == "expansion"]
    how = held(lay)
    at = {c.key: c.points[0][0] for c in components(lay) if c.kind == "support"}
    assert set(how) == set(at)
    fixed = sorted(at[k] for k, v in how.items() if v == "fixed")
    middles = (500 + splice.at[0]) / 2, (splice.at[0] + 99_500) / 2
    spacing = sorted(at.values())[1] - sorted(at.values())[0]
    assert len(fixed) == 2
    assert all(abs(x - m) <= spacing for x, m in zip(fixed, middles, strict=True))
    plain, slides = names(lay), names(lay, bonding=True)
    clips, guide = "Hold-down clip (tray to support)", "Expansion guide (tray slides along its "
    assert plain[clips] == 2 * len(at) and slides[clips] == 2 * 2
    assert slides[guide + "support)"] == 2 * (len(at) - 2)


def test_a_short_run_is_clamped_at_every_support():
    lay = room(MAIN)
    assert held(lay) == {}
    assert not any("guide" in name for name in names(lay, bonding=True))
