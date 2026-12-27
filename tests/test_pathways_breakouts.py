"""Breakouts placed in the trays (``pathways.breakouts``)."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.cabling.assemblies import Legs, assembly
from ictdesign.draw import to_svg
from ictdesign.pathways import breakouts
from ictdesign.pathways.breakouts import breakout_plan, place_breakout
from ictdesign.pathways.components import components
from ictdesign.pathways.routing import RoutingError
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.routes import route

CAB = "generic-cabinet-42u-600x1070"  # 2,000 mm high


def hall(spine_mm=2700):
    """Six cabinets under a row tray, and an MDA beside the spine that crosses its end."""
    lay = Layout(Floor("Hall", rect(0, 0, 12000, 8000), ceiling_mm=3600))
    for i in range(6):
        lay.place(Rack(rack_type(CAB), name=f"A{i + 1}"), 1800 + i * 600, 1330)
    lay.place(Rack(rack_type(CAB), name="MDA"), 10700, 4330)
    lay.pathways += [
        Pathway("Row", ((1200, 1865), (10500, 1865)), 304.8, 2700),
        Pathway("Spine", ((10500, 1865), (10500, 6000)), 304.8, spine_mm),
    ]
    return lay


def fan(length, leg, stagger=0.0):
    return replace(assembly("mpo8-lc-breakout-os2-5m"), name="B1", length=length,
                   legs=Legs(leg, stagger))  # fmt: skip


def test_doctests():
    assert doctest.testmod(breakouts).failed == 0


@pytest.mark.parametrize("spine", [2700, 3500])
def test_trunk_and_leg_make_up_each_route(spine):
    lay = hall(spine)
    names = ["A6", "A5", "A4", "A3"]
    b = place_breakout(lay, "MDA", names, fan(9, 3))
    index = {p.rack.name: i for i, p in enumerate(lay.racks)}
    for leg in b.legs:
        assert b.trunk_m + leg.needs_m == pytest.approx(
            route(lay, index["MDA"], index[leg.name]).length_m, abs=0.002)  # fmt: skip


def test_the_body_goes_as_far_as_the_trunk_reaches():
    # MDA to the corner: 0.7 m up and 3 m along; a 6 m trunk leaves about 2.3 m down the row,
    # give or take the cable's sweep out of its drop and round the bend
    lay = hall()
    b = place_breakout(lay, "MDA", ["A6", "A5"], fan(9, 3))
    assert b.pathway == "Row" and b.trunk_m == pytest.approx(6.0)
    assert b.body == (pytest.approx(10500 - 2300, abs=100), 1865)
    # 1 m more of trunk puts the body 1 m further on, along straight tray
    more = place_breakout(lay, "MDA", ["A6", "A5"], fan(10, 3))
    assert b.body[0] - more.body[0] == pytest.approx(1000)
    assert b.trunk_spare_m == 0


def test_a_long_trunk_stops_where_the_ways_part_and_the_rest_is_spare():
    b = place_breakout(hall(), "MDA", ["A6", "A3"], fan(20, 3))
    # A6 is nearest: the body lies half its length short of A6's drop
    assert b.body[0] == pytest.approx(5100 + breakouts.BODY_MM[0] / 2)
    assert b.trunk_spare_m == pytest.approx(17 - b.trunk_m)


def test_the_body_stays_off_the_bend():
    lay = hall()
    bend = next(c for c in components(lay) if c.kind == "bend")
    corner = 0.7 + 3.0  # m along the trunk to the corner of the row and the spine
    b = place_breakout(lay, "MDA", ["A6", "A5"], fan(corner + 3, 3))
    assert b.pathway == "Spine"
    assert b.body[1] >= 1865 + bend.reach_mm + breakouts.BODY_MM[0] / 2 - 0.1
    assert b.trunk_spare_m > 0


def test_short_legs_are_one_problem_with_a_way_out():
    b = place_breakout(hall(), "MDA", ["A6", "A5"], fan(8, 3), slack_m=0.5)
    (p,) = b.problems
    assert (p.kind, p.severity) == ("breakout-leg", "error")
    assert p.refs == ("A6", "A5", "Row") and "or a trunk" in p.message
    more = max(-leg.spare_m for leg in b.legs)
    longer = place_breakout(hall(), "MDA", ["A6", "A5"], fan(8 + more, 3), slack_m=0.5)
    assert not longer.problems and min(x.spare_m for x in longer.legs) == pytest.approx(0)


def test_staggered_legs_get_longer_in_order():
    b = place_breakout(hall(), "MDA", ["A6", "A5", "A4", "A3"], fan(9, 3, 0.25))
    assert [(leg.connectors, leg.length_m) for leg in b.legs] == [
        (2, 3.0), (2, 3.5), (2, 4.0), (2, 4.5)]  # fmt: skip


def test_a_trunk_too_short_and_a_body_too_wide():
    b = place_breakout(hall(), "MDA", ["A6", "A5"], fan(9.3, 9))
    assert "breakout-trunk" in {p.kind for p in b.problems}
    wide = place_breakout(hall(), "MDA", ["A6", "A5"], fan(9, 3), body_mm=(60, 400))
    assert "breakout-body" in {p.kind for p in wide.problems}
    # legs that go opposite ways from the first point leave no shared run at all
    apart = place_breakout(hall(), "A3", ["A1", "A6"], fan(9, 5))
    assert "breakout-body" in {p.kind for p in apart.problems}


def test_what_it_refuses():
    lay = hall()
    with pytest.raises(RoutingError, match="not a breakout"):
        place_breakout(lay, "MDA", ["A6"], assembly("cat6a-8p8c-3m"))
    with pytest.raises(RoutingError, match="share"):
        place_breakout(lay, "MDA", ["A6", "A5", "A4"], fan(9, 3))
    with pytest.raises(RoutingError, match="where its trunk"):
        place_breakout(lay, "MDA", ["A6", "MDA"], fan(9, 3))


def test_the_plan_shows_the_trunk_the_legs_and_what_is_short():
    lay = hall()
    b = place_breakout(lay, "MDA", ["A6", "A5", "A4", "A3"], fan(9, 3), slack_m=0.5)
    d = breakout_plan(lay, b)
    kinds = [i.meta.kind for i in d.items if getattr(i, "meta", None)]
    assert (kinds.count("trunk"), kinds.count("leg"), kinds.count("breakout")) == (1, 4, 1)
    svg = to_svg(d)
    assert "short" in svg and svg == to_svg(breakout_plan(lay, b))
