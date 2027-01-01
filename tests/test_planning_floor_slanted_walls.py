"""Rooms with slanted walls (N13 to N20 of the test catalog of #994). N13, that rooms with square
walls are as they were, is every other test of the planner."""

import dataclasses
import itertools
import math
import random

import pytest

from ictdesign.draw import Line
from ictdesign.geometry.plan import box_inside, inside, line_length, polygon_area
from ictdesign.planning.floor.areas import FloorGrid, ReservedArea, add_grid, check_areas, reserve
from ictdesign.planning.floor.doors import DoorUse, check_doors, door_ways, with_uses
from ictdesign.planning.floor.equipment import Load, equipment_routes
from ictdesign.planning.floor.floor_use import floor_use, length_steps
from ictdesign.planning.floor.lights import place_lights
from ictdesign.planning.floor.mirror import mirror, mirror_room
from ictdesign.planning.floor.open_floor import floor_left_m2, open_floor
from ictdesign.planning.floor.outline import STEP_MM, check_walls, clear_spans, outside, slanted
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.rows import Room
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.walks import walks
from ictdesign.spaces.floor import Keepout, floor_plan, rect

from .test_planning_floor_room_shapes import LONG, RACKS, SIZES, WIDE, room
from .test_planning_floor_walks import CABINET, door

# The east wall goes 3 in for every 4 down, so 1,200 mm square to it is 1,500 mm along a row.
LINES = [1200 + 1070 + n * (1070 + 2440) for n in range(5)]  # the south side of each line


def slant(top, *, wide=WIDE):
    """A room whose east wall starts at ``top`` in the north and slants in, 3 for every 4."""
    return ((0, 0), (top, 0), (top - 0.75 * wide, wide), (0, wide))


def off(box, wall):
    """How far a box is from a wall, straight from their corners."""

    def to_wall(p):
        (x, y), (x1, y1) = wall
        u, v = x1 - x, y1 - y
        t = min(max(((p[0] - x) * u + (p[1] - y) * v) / (u * u + v * v), 0), 1)
        return math.hypot(p[0] - x - t * u, p[1] - y - t * v)

    def to_box(p):
        return math.hypot(max(box[0] - p[0], 0, p[0] - box[2]),
                          max(box[1] - p[1], 0, p[1] - box[3]))  # fmt: skip

    corners = [(box[i], box[j]) for i in (0, 2) for j in (1, 3)]
    return min(*map(to_wall, corners), *map(to_box, wall))


def walls(corners):
    return list(zip(corners, [*corners[1:], corners[0]], strict=True))


def test_n14_each_row_ends_where_the_way_along_the_wall_begins():
    """By hand: a cabinet's southeast corner is nearest to the wall. The last place of a line ends
    at the wall's x beside that corner, less 1,500 mm."""
    base = fit_pods(Room.of(room(rect(0, 0, LONG, WIDE)), "x"), SIZES, RACKS).best.rows
    assert [x.y_mm + 1070 for x in base.lines] == LINES
    full = {n: [p[3][2] for p in base.positions() if p[0] == n] for n in range(5)}

    def kept(top):
        """How many places each line keeps, in a room that reaches as far as ``top``."""
        here = Room.of(room(slant(top)), "x")
        found = dataclasses.replace(base, room=here).positions()
        return [sum(p[0] == n for p in found) for n in range(5)]

    last = max(full[2])
    top = last + 1500 + 0.75 * LINES[2]  # the third line's last place just fits
    by_hand = [sum(x <= top - 0.75 * y - 1500 for x in full[n]) for n, y in enumerate(LINES)]
    assert by_hand[:3] == [40, 40, 40]
    assert by_hand[3] < 40
    assert kept(top) == by_hand
    nearer = kept(top - 1)
    assert nearer[2] == 39
    assert nearer[:2] == [40, 40]


def test_a_slanted_wall_keeps_its_way_along_the_floor_behind_a_row_too():
    """With 427 mm behind the cabinets for rear doors (#937), a line that faces north ends where the
    floor behind it meets the way: 427 mm farther down the wall, so 0.75 x 427 = 320 mm sooner."""
    sizes = dataclasses.replace(SIZES, behind_mm=427)
    base = fit_pods(Room.of(room(rect(0, 0, LONG, WIDE)), "x"), sizes, RACKS).best.rows
    top = 36_000
    here = dataclasses.replace(base, room=Room.of(room(slant(top)), "x"))
    fronts = set()
    for n, line in enumerate(base.lines):
        fronts.add(line.front)
        south = line.y_mm + 1070 + (427 if line.front < 0 else 0)
        full = [p[3][2] for p in base.positions() if p[0] == n]
        by_hand = [x for x in full if x <= top - 0.75 * south - 1500]
        assert [p[3][2] for p in here.positions() if p[0] == n] == by_hand
    assert fronts == {-1, 1}


def test_n14_a_wall_measured_square_to_it():
    corners = slant(30_000, wide=12_000)
    (span,) = clear_spans(corners, 6000, 7070, 1200)
    assert span == pytest.approx((1200, 30_000 - 0.75 * 7070 - 1500))
    # past the wall's end: round its corner at (21,000, 12,000)
    assert clear_spans(corners, 11_000, 12_000, 0) == [pytest.approx((0, 21_000))]
    assert clear_spans(corners, 11_000, 12_000, 1200) == []


@pytest.mark.parametrize("turned", [False, True])
def test_n15_n16_the_pods_a_slanted_room_takes_by_hand(turned):
    """A pod is 4 SUs of 5. Each of the 5 lines holds one west of the middle corridor. East of it,
    the first two lines hold one each. The third has room for 10 and 5 cabinets and the fourth for
    10, which is 5 SUs, one more than a pod; the fifth has room for 9. Eight pods."""
    corners = slant(30_690 + 1500 + 0.75 * LINES[1])
    if turned:
        corners = tuple((y, x) for x, y in corners)
    found = fit_pods(Room.of(room(corners), "y" if turned else "x"), SIZES, RACKS)
    assert len(found.best.pods) == 8 <= found.at_most


def test_n16_mirrored_and_turned_the_layout_is_the_same():
    corners = slant(36_000)
    one = Room.of(room(corners), "x")
    best = fit_pods(one, SIZES, RACKS).best
    other = mirror_room(one, "x")
    assert mirror_room(other, "x") == one
    assert all(x < 0.75 * WIDE + 1 for x, _ in other.outline if x < 18_000)
    back = mirror(best.rows, other, "x")
    assert len(back.positions()) == len(best.rows.positions())
    swapped = Room.of(room(tuple((y, x) for x, y in corners)), "y")
    turned = fit_pods(swapped, SIZES, RACKS).best
    assert turned.rows.positions() == best.rows.positions()
    assert turned.cabinets() == best.cabinets()


def test_n17_any_slanted_room_is_planned_inside_its_walls():
    r, seen = random.Random(3), 0
    for _ in range(12):
        long, wide = r.randint(26_000, 40_000), r.randint(10_000, 18_000)
        a, b, c = (r.randint(0, 5000) for _ in range(3))
        corners = r.choice([
            ((a, 0), (long, 0), (long - b, wide), (0, wide)),
            ((0, a), (long, 0), (long, wide - b), (long - c - 2, wide), (0, wide)),
            ((0, 0), (long, 0), (long - b - 2, wide // 2), (long, wide), (0, wide)),
        ])  # fmt: skip
        check_walls(corners)
        try:
            found = fit_pods(Room.of(room(corners), "x"), SIZES, RACKS)
        except RuleError:
            continue
        seen += 1
        for p in found.plans[:2]:
            assert len(p.pods) <= found.at_most
            for cab in p.cabinets():
                assert inside((cab.box[0] + 300, cab.box[1] + 500), corners)
                assert min(off(cab.box, w) for w in walls(corners)) >= 1200 - 0.01
            assert all(box_inside(b, corners) for w in p.pathways() for b in w.boxes())
            use = floor_use(p)
            assert sum(dataclasses.astuple(use)) == pytest.approx(polygon_area(corners) / 1e6)
    assert seen > 6


def planned():
    """A slanted hall of eight pods, with a door at each end of the north corridor."""
    corners = slant(36_525)
    doors = [door("West", 0, 100, 100, 1000)]
    empty = room(corners, *doors)
    return empty, fit_pods(Room.of(empty, "x"), SIZES, RACKS).best, corners


def test_n17_the_rest_of_the_hall_stays_inside():
    empty, best, corners = planned()
    hall = best.place(empty, CABINET)
    assert [p for p in hall.check() if p.kind in ("floor", "keepout", "overlap")] == []
    lit = place_lights(hall)
    assert lit.lights
    assert all(inside(x.spot.at, corners) for x in lit.lights)
    # the floor beyond the west end of the lowest rows, and some of it past the wall
    area = ReservedArea("Lift", corner=(16_000, 15_500), size=(1900, 900))
    past = dataclasses.replace(area, corner=(23_000, 15_500))
    grid = FloorGrid(hall.floor.bounds)
    assert check_areas(reserve(hall, grid, [area]), [area]) == []
    with pytest.raises(RuleError, match="Lift: corner: it reaches outside the room"):
        reserve(hall, grid, [past])
    plan = floor_plan(hall, clearances=False, problems=False)
    d = add_grid(plan, hall, grid)
    lines = [i for i in d.items if isinstance(i, Line) and i.layer == "grid/floor-tiles"]
    assert lines
    assert all(inside(((i.x1 + i.x2) / 2, (i.y1 + i.y2) / 2), corners) for i in lines)


def test_n17_a_longer_room_moves_the_slanted_wall_with_its_end():
    _, best, _ = planned()
    steps = length_steps(best, within_mm=1000)
    assert steps.pods == 8


def test_n18_walks_beside_a_slanted_wall_by_hand():
    """A room 20 m along its north wall and 11 m along its south one, 12 m deep. The exit is in the
    slanted wall, its middle at y = 4,000, where the wall is at 17,000."""
    corners = slant(20_000, wide=12_000)
    layout = room(corners, door("Exit", 16_700, 3600, 600, 800))
    layout.place(CABINET, 2000, 9000, facing="north")
    layout.place(CABINET, 13_000, 1000, facing="south")
    ways = walks(layout, way_mm=1000)
    walk = ways.to_rack(layout.racks[0])
    assert walk.points[0] == (2300, 8500)
    assert walk.points[-1] == (17_000, 4000)
    assert walk.length_mm == (17_000 - 2300) + (8500 - 4000)
    assert walk.length_mm == pytest.approx(line_length(walk.points))
    far = ways.longest
    for p, q in itertools.pairwise(far.points[:-1]):
        for k in range(11):
            at = [p[n] + k / 10 * (q[n] - p[n]) for n in (0, 1)]
            assert min(off((*at, *at), w) for w in walls(corners)) >= 500 - STEP_MM


def test_n19_a_door_in_a_slanted_wall():
    """A door 1,250 mm wide along the wall takes 750 mm along x and 1,000 along y. It faces west."""
    corners = slant(20_000, wide=12_000)
    way_out = Keepout("Exit", rect(16_625, 3500, 750, 1000), "door")
    drawn = ((16_625, 4500), (17_375, 3500), (17_535, 3620), (16_785, 4620))
    along = Keepout("Drawn", drawn, "door")
    for k in (way_out, along):
        assert [(w.wall, w.width_mm) for w in door_ways(room(corners, k))] == [
            ("east", pytest.approx(1250))
        ]
    layout = room(corners, dataclasses.replace(way_out, z_max_mm=2500))
    for i in range(10):
        layout.place(CABINET, 2000 + 600 * i, 5000, facing="north")
    layout = with_uses(layout, [DoorUse("Exit", ("check-in", "equipment"))])
    # straight ahead of it is the corridor along the north wall, 5,000 mm wide
    (way,) = door_ways(layout)
    assert (way.onto, way.name) == ("corridor", "the corridor along the north wall")
    assert way.off_mm == pytest.approx(1500)
    assert check_doors(layout) == []
    crate = Load("crate", 1200, 800, 2000, 900, 50)
    routes = equipment_routes(layout, crate, "Exit")
    assert [(p.kind, p.severity) for p in routes.problems if "square to" in p.message] == [
        ("door", "warning")
    ]
    assert routes.to_rack(layout.racks[0]).length_mm > 0
    wide = equipment_routes(layout, dataclasses.replace(crate, width_mm=1300), "Exit")
    assert any("is 1250 mm wide" in p.message for p in wide.problems)


def test_n20_the_same_slanted_room_from_a_building_model(tmp_path):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.site import site_from_ifc

    from .ifc_building import building

    f = building()
    hall = next(s for s in f.by_type("IfcSpace") if s.LongName == "Data hall 1")
    corners = [(0.0, 0.0), (22.0, 0.0), (30.0, 30.0), (0.0, 30.0)]  # y up, from the southwest
    solid = hall.Representation.Representations[0].Items[0]
    points = [f.create_entity("IfcCartesianPoint", p) for p in corners]
    around = f.create_entity("IfcPolyline", [*points, points[0]])
    solid.SweptArea = f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, around)
    for kind in ("IfcColumn", "IfcWall", "IfcDoor", "IfcSlab"):
        for e in f.by_type(kind):
            f.remove(e)
    f.write(str(tmp_path / "slant.ifc"))
    read = site_from_ifc(tmp_path / "slant.ifc", space="Data hall 1")
    given = room(((0, 0), (30_000, 0), (22_000, 30_000), (0, 30_000)))
    plans = [fit_pods(Room.of(x, "x"), SIZES, RACKS).plans for x in (read, given)]
    assert [(p.pods, p.cross_mm, p.cabinets()) for p in plans[0]] == [
        (p.pods, p.cross_mm, p.cabinets()) for p in plans[1]
    ]


def test_a_slanted_wall_drawn_in_the_model_stands_only_where_it_is():
    """Its bounds take in a triangle of open floor, which people walk over."""
    corners = slant(20_000, wide=12_000)
    wall = Keepout("Wall", ((20_000, 0), (20_200, 0), (11_200, 12_000), (11_000, 12_000)), "wall")
    layout = room(corners, door("Exit", 0, 1000, 100, 1000), wall)
    layout.place(CABINET, 13_000, 4000, facing="north")
    assert walks(layout).to_rack(layout.racks[0]).length_mm > 0
    assert open_floor(layout) == open_floor(room(corners, door("Exit", 0, 1000, 100, 1000)))


def test_the_boxes_outside_take_in_all_that_is_and_little_more():
    r = random.Random(5)
    for corners in (slant(20_000, wide=12_000),
                    ((0, 3000), (9000, 0), (20_000, 2000), (16_000, 9000), (18_000, 14_000),
                     (4000, 12_000))):  # fmt: skip
        gone = outside(corners)
        x1, y1 = (max(p[k] for p in corners) for k in (0, 1))
        for _ in range(3000):
            at = r.uniform(0, x1), r.uniform(0, y1)
            shut = any(a <= at[0] <= c and b <= at[1] <= d for a, b, c, d in gone)
            near = min(off((*at, *at), w) for w in walls(corners))
            assert shut or inside(at, corners)
            assert not shut or not inside(at, corners) or near <= STEP_MM
    assert slanted(rect(0, 0, 9, 9)) == slanted(((0, 0), (9000, 1), (9000, 5000), (0, 5000))) == []


def test_the_open_floor_of_a_slanted_room():
    """By hand: the largest rectangle under x = 20,000 - 0.75 y has its corner at the middle of that
    line, 10 by 13.3 m; the room ends at 12 m, where the line is at 11 m, so it is 11 by 12."""
    a, b, c, d = open_floor(room(slant(20_000, wide=12_000)))
    assert (a, b, d) == (0, 0, 12_000)
    assert 11_000 - STEP_MM <= c <= 11_000
    left = floor_left_m2(room(slant(20_000, wide=12_000)))
    assert (20 + 11) / 2 * 12 - 12 * STEP_MM / 1000 <= left <= (20 + 11) / 2 * 12
