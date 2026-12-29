"""Power and cooling under a raised floor: one row of cabinets, then a planned hall (#1140)."""

from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.draw import Circle, Line, Polyline, Text, to_svg
from ictdesign.geometry.plan import boxes_overlap
from ictdesign.ifc.model import ifc_model
from ictdesign.pathways.connections import OPEN_BASE, Link, check_connections, connect
from ictdesign.pathways.services import RowService, check_services, service_parts
from ictdesign.pathways.underfloor import (
    check_underfloor,
    services_between_posts,
    underfloor_section,
)
from ictdesign.planning.floor.hall_file import loads
from ictdesign.planning.floor.hall_parts import materials
from ictdesign.planning.floor.hall_results import plan, results
from ictdesign.planning.floor.hall_services import HallService, serve
from ictdesign.planning.floor.overhead import check_overhead, overhead_section
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import Grid, floor_plan
from ictdesign.spaces.hall import SectionLine
from ictdesign.spaces.racks import Opening, rack_type
from ictdesign.spaces.raised_floor import RaisedFloor, RaisedFloorError

from .test_planning_floor_hall_services import HALL, PIPES, POWER, planned
from .test_row_services import kinds, row

LOW = (
    RowService("power-tray", 250, -420, "generic:ladder-12x4"),
    RowService("coolant-supply", 740, -420, "dn100"),
    RowService("coolant-return", 900, -420, "dn100"),
)
HOLES = tuple(
    Opening(name, face="floor", left_mm=left, back_mm=back, width_mm=120, depth_mm=120, takes=takes)
    for name, left, back, takes in (
        ("Front left", 150, 250, ("power",)),
        ("Rear left", 150, 850, ("coolant",)),
        ("Rear right", 450, 850, ("coolant",)),
    )
)
FLOOR = """
[raised_floor]
height = 900
weight_kg = {"*" = 900}
[underfloor]
cables = []
heat_kw = {"*" = 5}
"""


def floor_of(lay, height_mm=600):
    return RaisedFloor(lay.floor.outline, Grid(pitch_mm=600), height_mm=height_mm)


def laid(services=LOW, **more):
    """A row on a raised floor, its services between the pedestals, and the floor."""
    lay = row(services=services, **more)
    floor = floor_of(lay)
    return services_between_posts(floor, lay, [s.name for s in lay.service_runs]
                                  + [w.name for w in lay.pathways]), floor  # fmt: skip


@pytest.fixture(scope="module")
def joined():
    lay, floor = laid()
    return connect(lay, floor=floor), floor


def test_each_cabinet_is_joined_from_below(joined):
    lay, floor = joined
    assert check_connections(lay, floor=floor) == []
    assert Counter((c.service, c.opening) for c in lay.connections) == {
        ("power", OPEN_BASE): 3, ("coolant", OPEN_BASE): 6}  # fmt: skip
    for c in lay.connections:
        p = next(p for p in lay.racks if p.rack.name == c.rack)
        x, y, z = c.points[-1]
        assert c.points[0][2] < 0 < z  # up from the run, and a little inside
        x0, y0, x1, y1 = p.box_mm
        assert x0 + 50 <= x <= x1 - 50 and y0 + 50 <= y <= y1 - 50
        t = floor.tile_at((x, y)).box  # through its panel, not its edge
        assert min(x - t[0], y - t[1], t[2] - x, t[3] - y) >= 103.5 + c.od_mm / 2


def test_hoses_and_whips_keep_apart_and_miss_the_pedestals(joined):
    lay, floor = joined
    for i, c in enumerate(lay.connections):
        for x, y, z in c.points:
            r = c.od_mm / 2
            if z < 0:
                assert not any(boxes_overlap((x - r, y - r, x + r, y + r),
                                             (p.x_mm - 22, p.y_mm - 22, p.x_mm + 22, p.y_mm + 22))
                               for p in floor.pedestals)  # fmt: skip
        for o in lay.connections[i + 1 :]:
            (x, y, _), (u, v, _) = c.points[-1], o.points[-1]
            assert (x - u) ** 2 + (y - v) ** 2 >= ((c.od_mm + o.od_mm) / 2 + 9.9) ** 2


def test_a_section_shows_what_comes_up(joined):
    lay, floor = joined
    x = lay.racks[1].box_mm[0] + 300
    d = underfloor_section(floor, lay, SectionLine("A", (x, 1200), (x, 4200)))
    assert sum(isinstance(i, Circle) for i in d.items) == 2  # the two pipes
    names = {i.title for i in d.items if isinstance(i, Polyline)}
    assert names == {c.name for c in lay.connections if c.rack == "A1"}


def test_the_names_in_a_section_keep_apart(joined):
    lay, floor = joined
    x = lay.racks[1].box_mm[0] + 300
    d = underfloor_section(floor, lay, SectionLine("A", (x, 1200), (x, 4200)))
    names = [i for i in d.items if isinstance(i, Text) and "Row 1" in i.text]
    assert len(names) == 3 and names[1].y != names[2].y  # the pipes are side by side


def test_they_move_to_the_nearest_place_between_pedestals():
    asked, (lay, floor) = row(services=LOW), laid()
    ways = [w for w in lay.pathways if w.kind == "underfloor"]
    assert len(ways) == 1 and check_services(lay) == [] and check_underfloor(floor, ways) == []
    moved = [abs(a.points[0][1] - b.points[0][1])
             for a, b in zip(asked.service_runs, lay.service_runs, strict=True)]  # fmt: skip
    assert max(moved) < 300 and any(moved)
    assert [r.elevation_mm for r in lay.service_runs] == [-420, -420]
    # one that is clear already stays
    again = services_between_posts(floor, lay, [r.name for r in lay.service_runs])
    assert again.service_runs == lay.service_runs


def test_one_too_wide_is_refused():
    lay = row(services=[RowService("power-tray", 300, -420, "generic:ladder-24x4")])
    with pytest.raises(RaisedFloorError, match="too wide"):
        services_between_posts(floor_of(lay), lay, [lay.pathways[0].name])


def test_openings_listed_in_a_cabinets_floor_are_used():
    cabinet = replace(rack_type("generic-cabinet-42u-600x1070"), openings=HOLES)
    lay, _ = laid(cabinet=cabinet)
    lay = connect(lay)  # the slab's own panels are left out: only the cabinet's floor counts
    into = {s: {c.opening for c in lay.connections if c.service == s} for s in ("power", "coolant")}
    assert into["power"] == {"Front left"} and into["coolant"] <= {"Rear left", "Rear right"}
    assert check_connections(lay) == []
    opened = [e for e in ifc_model(lay).elements if e.key.startswith("opening:")]
    assert len(opened) >= 6 and {e.origin[2] for e in opened} == {0.0}
    dry = replace(cabinet, openings=HOLES[:1])
    lay, _ = laid(cabinet=dry, count=1)
    assert kinds(check_connections(connect(lay))) == ["no-opening"] * 2


def test_what_leaves_no_room_is_told():
    lay, floor = laid(count=1)
    x0, y0, x1, y1 = lay.racks[0].box_mm
    whole = [(x0 - 600, y0 - 600, x1 + 600, y1 + 600)]
    found = check_connections(connect(lay, floor=floor, taken=whole), floor=floor, taken=whole)
    assert kinds(found) == ["panel-edge"] * 3
    stiff = {"coolant": Link(60, 900)}
    found = check_connections(connect(lay, links=stiff, floor=floor), links=stiff, floor=floor)
    assert set(kinds(found)) == {"no-connection"}  # one pipe is right under a way in


def test_over_and_under_at_once():
    over = [RowService("telecom-tray", 300, 3000, "generic:ladder-18x4"),
            RowService("coolant-supply", 740, 2600, "dn100")]  # fmt: skip
    lay = connect(row(services=[*over, LOW[2]], count=1))
    assert check_services(lay) == [] and check_connections(lay) == []
    ends = {c.run.removeprefix("Row 1 "): c.points[0][2] > 0 for c in lay.connections}
    assert ends == {"telecom tray": True, "coolant supply": True, "coolant return": False}
    said = [name for *_, name, _ in service_parts(lay)]
    assert sum("under the floor" in n for n in said) == 1
    assert sum("overhead" in n for n in said) == 1
    svg = to_svg(floor_plan(lay))
    assert "Coolant return under the floor" in svg and "Coolant supply under" not in svg


# --- a planned hall ---


@pytest.fixture(scope="module")
def whole():
    tray = PIPES + '[[service]]\nkind = "power-tray"\nback_mm = 250\nelevation_mm = 2900\n'
    return planned(HALL + POWER + FLOOR + (tray + 'size = "generic:ladder-12x4"\n')
                   .replace("2900", "-420"))  # fmt: skip


def test_a_hall_has_them_under_its_floor(whole):
    hall, rules, found, (made, *_) = whole
    under, lay = made.under, made.layout
    assert under.ok and under.services and check_overhead(lay) == []
    assert {w.service for w in under.trays} == {"power"}
    low = [c for c in lay.connections if c.points[0][2] < 0]
    assert Counter(c.service for c in low)["coolant"] == 48
    assert not {p.kind for p in made.served.check(lay, made.design.cabling)} & {
        "service-low", "no-opening", "opening-full", "panel-edge"}  # fmt: skip
    # each comes up through an opening in a panel, and no air does there
    for c in low:
        x, y = c.points[-1][:2]
        assert any(b[0] < x < b[2] and b[1] < y < b[3] for b in under.cutouts)
    said = results(hall, rules, found, [made])
    assert said["underfloor"]["airflow"]["panels"] > 0
    assert said["underfloor"]["services"] == len(under.services)
    assert any("pipe, busway and busbar" in n for n in said["notes"])
    svg = to_svg(plan(hall, made.design, made))
    assert "openings for hoses and whips" in svg
    names = [name for _, _, _, name, *_ in materials(made)]
    assert any("Coolant hose" in n and "under the floor" in n for n in names)


def test_the_section_over_a_row_has_the_pipes_between_its_pedestals(whole):
    made = whole[3][0]
    d = overhead_section(made.layout, row="Row 1", floor=made.raised.floor)
    posts = [i.x1 for i in d.items if isinstance(i, Line) and i.title == "Pedestal"]
    pipes = [i for i in d.items if isinstance(i, Circle) and "coolant" in i.title]
    assert len(pipes) == 4 and len(posts) > 3
    assert all(abs(u - i.cx) > i.r for i in pipes for u in posts)


def test_a_service_below_needs_the_floor(whole):
    low = PIPES.replace("2900", "-420")
    with pytest.raises(RuleError, match="underfloor"):
        loads(HALL + low)
    d = whole[3][0].design
    with pytest.raises(RuleError, match="no raised floor"):
        serve(d.plan, d.layout, None, [HallService("coolant-supply", 850, -420, "dn150")])


def test_one_too_deep_for_the_floor_is_found():
    *_, (made, *_) = planned(HALL + FLOOR + PIPES.replace("2900", "-950"))
    assert not made.under.ok
