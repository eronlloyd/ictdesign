"""One cable's route in elevation (``pathways.elevation``)."""

import doctest
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.cabling.cables import CableLine
from ictdesign.draw import Polyline, Rect, Text, to_svg
from ictdesign.pathways import elevation
from ictdesign.pathways.elevation import route_elevation, route_legs
from ictdesign.pathways.routing import Cable, route_cables
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.routes import Leg, corner_legs

CAB = "generic-cabinet-42u-600x1070"  # 2,000 mm high


def room(high=3000, low=2600, kind="overhead"):
    lay = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3500))
    lay.place(Rack(rack_type(CAB), name="A"), 1000, 465)
    lay.place(Rack(rack_type(CAB), name="B"), 7500, 465)
    lay.pathways += [
        Pathway("High", ((500, 1000), (4500, 1000)), 304.8, high, kind=kind),
        Pathway("Low", ((4500, 1000), (8500, 1000)), 304.8, low, kind=kind),
    ]
    return lay


def routed(lay, a="A", b="B"):
    return route_cables(lay, [Cable("T", a, b, CableLine.of("cat6a", 24), slack_m=3)])


def cable_points(d):
    line = next(i for i in d.items if isinstance(i, Polyline) and i.style == "cable")
    return line.points


def words(d):
    return [i.text for i in d.items if isinstance(i, Text)]


def test_doctests():
    assert doctest.testmod(elevation).failed == 0


def test_the_legs_run_from_drop_to_drop_through_the_change_of_level():
    lay = room()
    plan = routed(lay)
    legs = route_legs(lay, plan, "T")
    assert [(leg.pathway, leg.elevation_mm) for leg in legs] == [("High", 3000), ("Low", 2600)]
    assert legs[1].at_mm == legs[0].length_mm
    total = sum(leg.length_mm for leg in legs) / 1000
    assert total == pytest.approx(6.5)  # between the racks, 1 m and 7.5 m along the room
    assert plan.cable("T").route.horizontal_m == pytest.approx(total, abs=0.1)  # and its sweeps


def test_turns_read_as_the_cable_goes():
    lay = Layout(Floor("Room", rect(0, 0, 9000, 6000), ceiling_mm=3600))
    lay.place(Rack(rack_type(CAB), name="A"), 1200, 1330)
    lay.place(Rack(rack_type(CAB), name="B"), 7100, 4000)
    lay.pathways.append(Pathway("Row", ((900, 1865), (7400, 1865), (7400, 5400)), 304.8, 2700))
    # east, then south: a right turn; back north and then west: a left one
    assert [x.turn for x in route_legs(lay, routed(lay), "T")] == ["90° right", ""]
    assert [x.turn for x in route_legs(lay, routed(lay, "B", "A"), "T")] == ["90° left", ""]


def test_corner_legs_meet_where_a_change_of_level_turns_a_corner():
    lay = room()
    lay.pathways[1] = Pathway("Low", ((4500, 1000), (4500, 2800)), 304.8, 2200)
    lay.place(Rack(rack_type(CAB), name="C"), 4200, 1600)
    there, back = corner_legs(lay, 0, 2), corner_legs(lay, 2, 0)
    assert [g.pathway for g in there] == ["High", "Low"]
    assert there[0].end == there[1].start == (4500, 1000)  # where the two trays meet
    assert back == tuple(Leg(g.pathway, g.end, g.start) for g in reversed(there))


@pytest.mark.parametrize(("a", "b"), [("A", "B"), ("B", "A")])
@pytest.mark.parametrize("low", [2600, 2000.5])
def test_the_cable_runs_inside_the_trays_and_never_jumps(a, b, low):
    lay = room(low=low)
    d = route_elevation(lay, routed(lay, a, b), "T")
    pts = cable_points(d)
    assert pts[0] == (0.0, -2000) and pts[-1][1] == -2000  # from rack top to rack top
    assert max(-y for _, y in pts) == pytest.approx(3050)  # the middle of the upper tray
    assert all(x1 >= x0 - 1e-6 for (x0, _), (x1, _) in pairwise(pts))
    # through the bends it moves in chords, not in one jump from level to level
    steps = [abs(y1 - y0) for (_, y0), (_, y1) in pairwise(pts[1:-1])]
    assert max(steps) < 0.75 * (3000 - low)
    assert to_svg(d) == to_svg(route_elevation(lay, routed(lay, a, b), "T"))


def test_it_names_the_racks_levels_and_change_of_level():
    lay = room()
    d = route_elevation(lay, routed(lay), "T")
    text = words(d)
    assert {"A", "B", "Ceiling +3500", "High +3000", "Low +2600", "Rack top +2000"} <= set(text)
    assert "down 400 mm through two 60° bends" in text
    assert any("slack = 14.56 m" in t for t in text)
    kinds = [i.meta.kind for i in d.items if getattr(i, "meta", None)]
    assert kinds.count("riser") == 1 and kinds.count("rack") == 2 and "support" in kinds
    bare = route_elevation(lay, routed(lay), "T", supports=False)
    assert "support" not in [i.meta.kind for i in bare.items if getattr(i, "meta", None)]


def test_an_underfloor_route_comes_up_through_the_floor():
    lay = room(high=-300, low=-300, kind="underfloor")
    lay.floor.structure = replace(lay.floor.structure, raised_floor_mm=600)
    lay.pathways = [Pathway("Under", ((500, 1000), (8500, 1000)), 304.8, -300, kind="underfloor")]
    d = route_elevation(lay, routed(lay), "T")
    pts = cable_points(d)
    assert pts[0][1] == 0 and pts[-1][1] == 0 and max(y for _, y in pts) == pytest.approx(250)
    assert "Slab -600" in words(d) and "Under -300" in words(d)
    assert sum(isinstance(i, Rect) and i.style == "support" for i in d.items) > 0
