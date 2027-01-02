"""Trays that change level, read from another tool's IFC model (#969)."""

from __future__ import annotations

import pytest

from ictdesign.ifc.tray_joins import Solid, join_trays, slope_deg, stands
from ictdesign.pathways.components import components
from ictdesign.spaces.floor import Floor, Layout, Pathway

from .ifc_room import needs_ifc

FLOOR = Floor("Level 1", ((0, 0), (20000, 0), (20000, 12000), (0, 12000)), ceiling_mm=5000)
SPINE = Pathway("Spine", ((1000, 2000), (9000, 2000)), 450, 3600)
ROW = Pathway("Row", ((6000, 2000), (6000, 8000)), 300, 2400)
WEST = Pathway("West", ((1000, 2000), (6000, 2000)), 300, 2400)
EAST = Pathway("East", ((6000, 2000), (12000, 2000)), 300, 3000)


def _again(*ways: Pathway, without: str = "") -> Layout:
    """The trays written to IFC and read as another tool's, some elements left out by name."""
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout
    from ictdesign.ifc.write import to_ifc

    model = from_ifc(to_ifc(Layout(FLOOR, pathways=list(ways)), issued="2027-01-01"))
    if without:
        model.elements[:] = [e for e in model.elements if without not in e.name]
    return site_layout(model)


def _ends(lay: Layout) -> set[tuple]:
    return {(w.name.split(",")[0], *sorted(w.points), w.elevation_mm) for w in lay.pathways}


def _kinds(lay: Layout) -> list[str]:
    return sorted(c.kind for c in components(lay) if c.kind not in ("segment", "support"))


@needs_ifc
@pytest.mark.parametrize("ways", [
    (SPINE, ROW),  # the row's riser comes up to a tee part way along the spine
    (Pathway("Spine", SPINE.points, 450, 2400), Pathway("Row", ROW.points, 300, 3600)),
    (Pathway("Spine", ((1000, 2000), (6000, 2000)), 450, 3600), ROW),
    (WEST, EAST),  # in line, and straight up
    (WEST, Pathway("East", EAST.points, 300, 3000, climb_deg=45)),
    (WEST, Pathway("East", EAST.points, 300, 2700, climb_deg=30)),
    (WEST, Pathway("East", EAST.points, 300, 2650)),  # a riser shorter than the tray is deep
    (Pathway("A", ((1000, 2000), (5000, 2000)), 300, 2400),  # up over something, and down again
     Pathway("B", ((5000, 2000), (8000, 2000)), 300, 3000, climb_deg=45),
     Pathway("C", ((8000, 2000), (12000, 2000)), 300, 2400)),
    (Pathway("S1", ((1000, 2000), (6000, 2000)), 450, 3600),  # two tiers that turn down together
     Pathway("R1", ((6000, 2000), (6000, 8000)), 450, 2700),
     Pathway("S2", ((1000, 2000), (5700, 2000)), 450, 3300),
     Pathway("R2", ((5700, 2000), (5700, 8000)), 300, 2200)),
    (Pathway("A", ((1000, 2000), (6000, 2000)), 300, 3000, foot_mm=0),),
    (Pathway("A", ((6000, 2000), (1000, 2000)), 300, 3000, foot_mm=150),),
])  # fmt: skip
def test_trays_that_change_level_meet_as_they_did(ways):
    first, read = Layout(FLOOR, pathways=list(ways)), _again(*ways)
    assert _ends(read) == _ends(first)
    assert _kinds(read) == _kinds(first) and "riser" in _kinds(read)
    assert [w.foot_mm for w in read.pathways if w.foot_mm is not None] == [
        w.foot_mm for w in ways if w.foot_mm is not None]  # fmt: skip


@needs_ifc
def test_a_sloping_section_gives_its_angle():
    climbs = {w.climb_deg for w in _again(WEST, Pathway("E", EAST.points, 300, 3000, climb_deg=60))
              .pathways}  # fmt: skip
    assert climbs == {None, 60.0}


@needs_ifc
@pytest.mark.parametrize("without", ["inside bend", "Vertical"])
def test_a_riser_is_never_a_tray_itself_whatever_else_is_modeled(without):
    read = _again(SPINE, ROW, without=without)
    assert "Riser" not in {w.name.split(",")[0] for w in read.pathways}


@needs_ifc
def test_cables_take_the_riser_between_trays_of_another_tools_model():
    from ictdesign.routing import build, shortest
    from ictdesign.spaces.racks import Rack, rack_type

    lay = _again(SPINE, ROW)
    cabinet = rack_type("generic-cabinet-42u-600x1070")
    lay.place(Rack(cabinet, name="A"), 1500, 1500)
    lay.place(Rack(cabinet, name="B"), 5700, 6500)
    route = shortest(build(lay), "rack:A", "rack:B")
    assert route is not None
    assert {"Spine", "Row"} <= {e.pathway.split(",")[0] for e in route.edges if e.pathway}


def _box(x0, y0, z0, x1, y1, z1) -> Solid:
    return Solid.of([(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)])


def _way(name, a, b, z) -> tuple[str, Pathway]:
    return "", Pathway(name, (a, b), 300.0, z)


def test_trays_that_come_up_to_a_riser_meet_over_it():
    ways = [_way("Low", (0.0, 0.0), (1000.0, 0.0), 2400.0),
            _way("High", (1050.0, 150.0), (1050.0, 4000.0), 3000.0)]  # fmt: skip
    low, high = join_trays(ways, [], [_box(1000, -150, 2400, 1100, 150, 3100)])
    assert low.points[1] == high.points[0] == (1050.0, 0.0)


def test_two_bends_with_nothing_between_them_change_level():
    """A pair that turns by 45 degrees and back, and one that turns straight down."""
    import math

    rise = 300.0
    run = rise / math.tan(math.radians(22.5))
    ways = [_way("Low", (0.0, 0.0), (1000.0, 0.0), 2400.0),
            _way("High", (1000.0 + run, 0.0), (5000.0, 0.0), 2400.0 + rise)]  # fmt: skip
    mid = 1000 + run / 2
    bends = [_box(1000, -150, 2400, mid + 35, 150, 2600),
             _box(mid - 35, -150, 2600, 1000 + run, 150, 2500 + rise)]  # fmt: skip
    low, high = join_trays(ways, bends, [])
    assert low.points[1] == high.points[0] == pytest.approx((mid, 0.0), abs=0.1)
    assert [low.climb_deg, high.climb_deg].count(45.0) == 1

    ways[1] = _way("High", (1350.0, 400.0), (1350.0, 4000.0), 3200.0)
    bends = [_box(1000, -150, 2400, 1400, 150, 2850), _box(1200, 0, 2850, 1500, 400, 3300)]
    low, high = join_trays(ways, bends, [])
    assert low.points[1] == high.points[0] == (1350.0, 0.0)
    assert low.climb_deg is high.climb_deg is None


def test_one_fitting_with_trays_at_two_levels_joins_them():
    ways = [_way("Low", (0.0, 0.0), (1000.0, 0.0), 2400.0),
            _way("High", (1800.0, 0.0), (5000.0, 0.0), 3400.0)]  # fmt: skip
    low, high = join_trays(ways, [_box(1000, -150, 2400, 1800, 150, 3500)], [])
    assert low.points[1] == high.points[0] == (1400.0, 0.0)


def test_a_riser_that_lands_on_a_tray_running_past_has_no_foot():
    past = _way("Past", (0.0, 0.0), (4000.0, 0.0), 2400.0)
    top = _way("Top", (2050.0, 0.0), (6000.0, 0.0), 3000.0)
    riser = _box(1950, -150, 2500, 2050, 150, 3100)
    assert [w.foot_mm for w in join_trays([past, top], [], [riser])] == [None, None]
    (alone,) = join_trays([top], [], [riser])
    assert (alone.points[0], alone.foot_mm) == ((2000.0, 0.0), 2500.0)


def test_a_riser_to_another_story_is_left_out_and_the_trays_at_its_foot_still_join():
    ways = [_way("W", (0.0, 0.0), (1600.0, 0.0), 2400.0),
            _way("E", (2400.0, 0.0), (5000.0, 0.0), 2400.0)]  # fmt: skip
    tee = _box(1600, -150, 2400, 2400, 150, 2800)
    up = _box(1950, -150, 2800, 2050, 150, 4800)
    (one,) = join_trays(ways, [tee], [up])
    assert (one.points, one.foot_mm) == (((0.0, 0.0), (5000.0, 0.0)), None)
    assert join_trays([], [], [up]) == []


def test_what_stands_and_what_slopes():
    level = {(300.0, 100.0)}
    assert stands(_box(0, 0, 0, 300, 100, 2000), level)
    assert stands(_box(0, 0, 0, 308, 100, 200), level)  # a short one, by a tray's cross section
    assert not stands(_box(0, 0, 0, 300, 90, 100), level)  # a stub of a level tray
    assert not stands(_box(0, 0, 0, 3000, 300, 100), level)
    assert slope_deg(_box(0, 0, 0, 3000, 300, 100)) == 0.0
    assert slope_deg(_box(0, 0, 0, 300, 100, 2000)) == 0.0
    ramp = [(x - y, x + y, z + x) for x in (0, 3000) for y in (0, 150) for z in (0, 100)]
    assert slope_deg(Solid.of(ramp)) == pytest.approx(35.3)  # across the room's axes
    assert not Solid.of([])
