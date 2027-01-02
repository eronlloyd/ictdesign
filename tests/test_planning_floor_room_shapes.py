"""Rooms that aren't rectangles, and columns estimated from a longest span (N1 to N12 of the test
catalog of #994)."""

import dataclasses
import itertools
import random

import pytest

from ictdesign import api
from ictdesign.draw import Text
from ictdesign.draw import to_svg as svg
from ictdesign.planning.floor import columns, hall_results, outline
from ictdesign.planning.floor.areas import FloorGrid, ReservedArea, reserve
from ictdesign.planning.floor.assumptions import assumptions
from ictdesign.planning.floor.columns import HallColumnGrid, column_grid, columns_in, settle
from ictdesign.planning.floor.doors import DoorUse, _lanes, check_doors, with_uses
from ictdesign.planning.floor.floor_use import floor_use, length_steps
from ictdesign.planning.floor.hall_file import example, example_texts, load, loads
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.mirror import mirror, mirror_room
from ictdesign.planning.floor.open_floor import open_floor
from ictdesign.planning.floor.outline import check_walls, outside
from ictdesign.planning.floor.overhead import section_across
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.pods import PodRacks, PodTrays
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.rules import loads as rules_of
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.walks import walks
from ictdesign.serialize import dumps
from ictdesign.serialize import loads as read_back
from ictdesign.spaces.floor import Floor, Layout, RackGroup, rect

from .test_planning_floor_hall_file import SMALL
from .test_planning_floor_walks import CABINET, door

# Aisles of 2.44 m, corridors of 1.83 m or more and rows of 10 cabinets or more; a pod is 20.
SIZES = Spacing((2440, 2440), (1830, 3050), (10, 26))
RACKS = PodRacks(tuple(f"R{i}" for i in range(1, 6)), 4, mdas=0)
BLOCK = 2 * 6000 + 1830  # two rows of 10 and the corridor between them
LONG, INNER_X = 2 * 1200 + 2 * BLOCK + 1830, 2 * 1200 + BLOCK
WIDE, INNER_Y = 2 * 1200 + 5 * 1070 + 4 * 2440, 2 * 1200 + 3 * 1070 + 2 * 2440


def ell(length, width, x, y):
    """A room with its southeast corner missing, from ``x`` east and ``y`` south."""
    return ((0, 0), (length, 0), (length, y), (x, y), (x, width), (0, width))


def room(corners, *keepouts):
    return Layout(Floor("Hall", corners, list(keepouts), ceiling_mm=5000))


def in_walls(box, corners):
    """Whether a box is inside a room of square walls, straight from the corners: every piece of it
    that the walls' own lines cut has its middle inside, counting the walls west of it."""

    def in_room(x, y):
        return sum(a[0] < x and min(a[1], b[1]) < y < max(a[1], b[1])
                   for a, b in itertools.pairwise((*corners, corners[0]))) % 2 == 1  # fmt: skip

    cuts = []
    for k in (0, 1):
        between = {p[k] for p in corners if box[k] < p[k] < box[k + 2]}
        cuts.append(sorted({box[k], box[k + 2], *between}))
    return all(in_room((a + c) / 2, (b + d) / 2) for a, c in itertools.pairwise(cuts[0])
               for b, d in itertools.pairwise(cuts[1]))  # fmt: skip


def grown(box, by):
    return box[0] - by, box[1] - by, box[2] + by, box[3] + by


def file(shape, extra=""):
    """The small hall's file with another room, and more tables."""
    text = SMALL.replace("length_mm = 30000\nwidth_mm = WIDTH", shape)
    return text.replace("[search]", f"{extra}\n[search]")


def planned(text):
    hall, rules = loads(text), rules_of(example_texts()[1])
    found = search(**hall.request(rules))
    made = finish(hall, found.designs[:1], rules)
    return hall, rules, found, made


# --- rooms ---


def test_n1_a_rectangle_is_the_same_room_by_its_size_or_its_corners():
    text, rules = example_texts()
    corners = "outline = [[0, 0], [50000, 0], [50000, 26000], [0, 26000]]\n"
    other = text.replace("length_mm = 50000 ", f"{corners}#").replace("width_mm = 26000 ", "#", 1)
    one, two = loads(text), loads(other)
    assert two.room.outline
    assert dumps(one.layout()) == dumps(two.layout())
    assert Room.of(two.layout()).missing == ()
    # the search is given the same, to the last field, so it finds the same
    assert one.request(rules_of(rules)) == two.request(rules_of(rules))


SHAPE = "outline = [[0, 0], [30000, 0], [30000, 17600], [14000, 17600], [14000, 30000], [0, 30000]]"
EVERYTHING = """
[grid]
tile = 600
[[area]]
name = "Lift"
size = [1905, 813]
near = "Way in"
[raised_floor]
height = 600
panel = "concrete-1250"
weight_kg = {"*" = 900}
[racking]
gap_mm = 120
[lights]
lux = 500
face_lux = 200
light_lm = 6000
draw_w = 45
length_mm = 1200
height_mm = 2600
[containment]
aisle = "cold"
"""


def test_n6_nothing_stands_or_hangs_outside_the_walls():
    hall, _, found, made = planned(file(SHAPE, EVERYTHING))
    corners, layout = hall.room.corners, made[0].layout
    assert found.best.plan.pods
    pieces = [(r.rack.name, r.box_mm) for r in layout.racks]
    pieces += [(p.name, b) for p in layout.pathways for b in p.boxes()]
    pieces += [(k.name, columns.bounding_box(k.outline)) for k in layout.floor.keepouts]
    pieces += [(e.name, e.box) for e in _lanes(layout)]
    pieces += [("light", (*e.spot.at, *e.spot.at)) for e in made[0].lights.lights]
    assert len(pieces) > 200
    assert [p for p in pieces if not in_walls(p[1], corners)] == []
    # each tile of the grid is drawn inside them too, and all of the floor has one
    drawn = plan(hall, made[0].design, made[0])
    for line in (i for i in drawn.items if getattr(i, "layer", "") == "grid/floor-tiles"):
        if not isinstance(line, Text):
            assert in_walls((line.x1, line.y1, line.x2, line.y2), corners)
    # one panel is notched around the inner corner, and its box is the whole panel's
    tiles = [t.box for t in hall.check_floor(found.best.plan, layout).floor.tiles]
    assert sum(not in_walls(b, corners) for b in tiles) <= 1
    area = sum((c - a) * (d - b) for a, b, c, d in tiles)
    assert area == pytest.approx(30_000 * 17_600 + 14_000 * 12_400, abs=600 * 600)


def test_n6_an_area_outside_the_walls_is_an_error():
    layout = room(ell(LONG, WIDE, INNER_X, INNER_Y))
    grid = FloorGrid.of(layout, 600)
    shelves = ReservedArea("Shelves", corner=(INNER_X - 600, INNER_Y), size=(900, 900))
    with pytest.raises(RuleError, match="reaches outside the room"):
        reserve(layout, grid, [shelves])


def beside(x, y):
    """The positions of one plan of rows in an L whose inner corner is at ``x``, ``y``."""
    corners = ell(LONG, WIDE, x, y)
    best = fit_pods(Room.of(room(ell(LONG, WIDE, INNER_X, INNER_Y)), "x"), SIZES, RACKS).best.rows
    return {p[:3] for p in dataclasses.replace(best, room=Room.of(room(corners), "x")).positions()}


def test_n7_a_cabinet_as_near_an_inner_wall_as_the_rules_allow():
    right = beside(INNER_X, INNER_Y)
    assert len(right) == 3 * 40 + 2 * 20
    # 1 mm nearer the wall east of the lower rows, and 1 mm nearer the one south of the upper rows
    assert right - beside(INNER_X - 1, INNER_Y) == {(3, 1, 9), (4, 1, 9)}
    assert right - beside(INNER_X, INNER_Y - 1) == {(2, m, i) for m in (2, 3) for i in range(10)}
    assert right == beside(INNER_X + 1, INNER_Y + 1)


@pytest.mark.parametrize("turned", [False, True])
def test_n8_the_pods_an_l_shaped_room_takes_by_hand(turned):
    """Three lines of two pods over two lines of one: eight, where the whole rectangle takes ten."""
    corners = ell(LONG, WIDE, INNER_X, INNER_Y)
    if turned:
        corners = tuple((y, x) for x, y in corners)
    axis = "y" if turned else "x"

    def most(corners):
        found = fit_pods(Room.of(room(corners), axis), SIZES, RACKS)
        assert len(found.best.pods) <= found.at_most
        return len(found.best.pods)

    assert most(corners) == 8
    assert most(rect(0, 0, *((WIDE, LONG) if turned else (LONG, WIDE)))) == 10


def test_n8_any_square_room_is_planned_inside_its_walls():
    """Rooms with up to three corners missing, checked straight from the walls."""
    r, seen = random.Random(7), 0
    sizes = Spacing((1829, 2440), (1830, 3050), (3, 26))
    for _ in range(40):
        long, wide = r.randint(18_000, 44_000), r.randint(9000, 22_000)
        a, b = sorted(r.sample(range(3000, long - 3000), 2))
        north, south = r.randint(1000, wide // 3), r.randint(2 * wide // 3, wide - 1000)
        corners = r.choice([
            ell(long, wide, b, south),
            ((0, north), (a, north), (a, 0), (long, 0), (long, wide), (0, wide)),  # northwest
            ((a, 0), (b, 0), (b, north), (long, north), (long, south), (b, south), (b, wide),
             (a, wide), (a, north), (0, north), (0, north - 1), (a, north - 1))[:9]
            + ((0, north), (0, 0)),
            ((0, 0), (a, 0), (a, north), (b, north), (b, 0), (long, 0), (long, wide), (0, wide)),
        ])  # fmt: skip
        try:
            check_walls(corners)
        except RuleError:
            continue
        axis = r.choice("xy")
        try:
            found = fit_pods(Room.of(room(corners), axis), sizes, RACKS)
        except RuleError:
            continue
        seen += 1
        for p in found.plans[:3]:
            here = p.rows.room.in_building
            assert len(p.pods) <= found.at_most
            assert len(p.cabinets()) == 20 * len(p.pods)
            assert all(in_walls(grown(here(c.box), 1200), corners) for c in p.cabinets())
            assert all(in_walls(b, corners) for w in p.pathways() for b in w.boxes())
    assert seen > 15


def test_the_shares_of_an_l_shaped_floor():
    plan = fit_pods(Room.of(room(ell(LONG, WIDE, INNER_X, INNER_Y)), "x"), SIZES, RACKS).best
    use = floor_use(plan)
    area = LONG * WIDE - (LONG - INNER_X) * (WIDE - INNER_Y)
    assert sum(dataclasses.astuple(use)) == pytest.approx(area / 1e6)
    assert use.cabinets_m2 == pytest.approx(8 * 20 * 0.6 * 1.07)
    # by hand: 2 aisles between four rows each, and 2 between the two rows of the lower leg. East of
    # the leg, the upper rows have only the 1.2 m to the inner wall behind them
    lower = 2 * 12_000 * 2440
    upper = 2 * 24_000 * 2440 + 12_000 * 1200
    assert use.aisles_m2 == pytest.approx((lower + upper) / 1e6)
    # the east wall moves with the missing corner beside it: a pod takes both legs' rows
    steps = length_steps(plan, within_mm=2000)
    assert (steps.pods, steps.spare_mm) == (8, 0)


def test_an_l_shaped_room_mirrors_with_its_plan():
    best = fit_pods(Room.of(room(ell(LONG, WIDE, INNER_X, INNER_Y)), "x"), SIZES, RACKS).best.rows
    other = mirror_room(best.room, "x")
    assert other.missing == ((0, INNER_Y, LONG - INNER_X, WIDE),)
    assert len(mirror(best, other, "x").positions()) == len(best.positions())


def test_n9_a_walk_goes_around_the_inner_corner():
    """By hand: from a cabinet at the foot of an L, up its leg and along to a door in the far
    wall. Straight through the missing part would be 13 m shorter one way."""
    corners = ell(20_000, 14_000, 6000, 5000)
    layout = room(corners, door("Exit", 19_900, 1000, 100, 1000))
    layout.place(CABINET, 1000, 12_000, facing="north")
    walk = walks(layout, way_mm=1000).to_rack(layout.racks[0])
    x, y = 1300, 12_000 - 500  # the middle of the cabinet's front, half a way before it
    assert walk.points[0] == (x, y)
    assert walk.length_mm == (20_000 - x) + (y - 1500)
    for p, q in itertools.pairwise(walk.points):
        assert in_walls((min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1])),
                        corners)  # fmt: skip


def test_n10_only_the_floor_inside_the_walls_counts():
    corners = ell(20_000, 14_000, 6000, 5000)
    # by hand: 20 by 5 m along the north wall is 100 m2; 6 by 14 m along the west one is 84
    assert open_floor(room(corners)) == (0, 0, 20_000, 5000)
    assert open_floor(room(corners), shortest_side_mm=5500) == (0, 0, 6000, 14_000)
    # cabinets along the north wall leave a corridor along the inner south wall, and no other there
    layout = room(corners, door("Exit", 0, 13_000, 100, 1000))
    for i in range(10):
        layout.place(CABINET, 8000 + 600 * i, 1200, facing="south")
    layout = with_uses(layout, [DoorUse("Exit", ("check-in",))])
    lanes = {e.name: e.box for e in _lanes(layout)}
    assert lanes["the corridor along the inner south wall"] == (6000, 1200 + 1070, 20_000, 5000)
    assert all(in_walls(b, corners) for b in lanes.values())
    assert [p.kind for p in check_doors(layout)] == []


@pytest.mark.parametrize(
    ("corners", "said"),
    [
        (((0, 0), (10_000, 0), (2000, 5000), (8000, 5000)), "meets the wall from"),
        (((0, 0), (9, 0), (9, 5), (4, 5), (4, -2), (0, -2)), "meets the wall from"),
        (((0, 0), (10_000, 0)), "walls"),
        # a hole joined to the outline by a wall there and back
        (((0, 0), (9000, 0), (9000, 9000), (0, 9000), (0, 4000), (3000, 4000), (3000, 6000),
          (6000, 6000), (6000, 3000), (3000, 3000), (3000, 4000), (0, 4000)), "no holes"),
    ],
)  # fmt: skip
def test_n11_walls_it_cannot_plan_are_named(corners, said):
    with pytest.raises(RuleError, match=said) as e:
        check_walls(corners)
    assert str(e.value)[0].isupper()
    if len(corners) > 2:
        with pytest.raises(RuleError, match=said):
            Room.of(room(corners))
    with pytest.raises(RuleError, match="outline: "):
        loads(file(f"outline = {[list(p) for p in corners]}"))


def test_n12_the_same_room_from_a_building_model(tmp_path):
    pytest.importorskip("ifcopenshell")
    from .ifc_building import building

    f = building()
    hall = next(s for s in f.by_type("IfcSpace") if s.LongName == "Data hall 1")
    # the model's y is up, from the space's southwest corner: 30 by 30 m, less its southeast
    corners = [(0.0, 0.0), (14.0, 0.0), (14.0, 12.4), (30.0, 12.4), (30.0, 30.0), (0.0, 30.0)]
    solid = hall.Representation.Representations[0].Items[0]
    points = [f.create_entity("IfcCartesianPoint", p) for p in corners]
    around = f.create_entity("IfcPolyline", [*points, points[0]])
    solid.SweptArea = f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, around)
    for kind in ("IfcColumn", "IfcWall", "IfcDoor", "IfcSlab"):
        for e in f.by_type(kind):
            f.remove(e)
    f.write(str(tmp_path / "ell.ifc"))
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    model = file('ifc = "ell.ifc"\nspace = "Data hall 1"')
    a, b = model.index("door = ["), model.index("[pods]")
    (tmp_path / "hall.toml").write_text(model[:a] + model[b:])
    one = load(tmp_path / "hall.toml")
    two = loads(file(SHAPE))
    given = Layout(Floor("Hall", two.room.corners))
    assert (
        Room.of(one.layout()).missing
        == Room.of(given).missing
        == ((14_000, 17_600, 30_000, 30_000),)
    )
    racks = two.request(rules_of(example_texts()[1]))["racks"]
    s = Spacing((1829, 2440), (1830, 3050), (10, 26))
    plans = [fit_pods(Room.of(x, "x"), s, racks).plans for x in (one.layout(), given)]
    assert [(p.pods, p.mdas, p.cross_mm, p.cabinets()) for p in plans[0]] == [
        (p.pods, p.mdas, p.cross_mm, p.cabinets()) for p in plans[1]
    ]


def test_a_section_stops_at_an_inner_wall():
    layout = room(ell(20_000, 14_000, 6000, 5000))
    group = RackGroup("row-1", "Row 1")
    for i in range(3):
        layout.place(CABINET, 8000 + 600 * i, 2800, facing="south", group=group)
    # 1130 mm behind the cabinets to the inner wall, where an open floor would show 1500
    cut = section_across(layout)
    assert sorted((cut.start[1], cut.end[1])) == [1300, 5000]


def test_a_saved_layout_keeps_the_shape():
    layout = room(ell(LONG, WIDE, INNER_X, INNER_Y))
    assert Room.of(read_back(dumps(layout))) == Room.of(layout)


# --- estimated columns ---

HALL = rect(0, 0, 50_000, 26_000)


def test_n2_the_even_grid_by_hand():
    """50 m in spans of 12 m or less is five of 10 m, and 26 m is three of 8.67 m."""
    grid = columns_in(column_grid(HallColumnGrid(12_000), HALL), HALL)
    assert len(grid) == 4 * 2
    at = [columns.bounding_box(k.outline) for k in grid]
    assert sorted({(a + c) / 2 for a, _, c, _ in at}) == [10_000, 20_000, 30_000, 40_000]
    assert sorted({round((b + d) / 2, -1) for _, b, _, d in at}) == [8670, 17_330]
    assert {round(c - a) for a, _, c, _ in at} == {600}
    # an L keeps the columns inside its walls, and those of the missing part go
    corners = ell(50_000, 26_000, 30_500, 12_000)
    left = columns_in(column_grid(HallColumnGrid(12_000), corners), corners)
    assert {k.name for k in grid} - {k.name for k in left} == {"B4"}
    assert all(in_walls(columns.bounding_box(k.outline), corners) for k in left)


@pytest.mark.parametrize(
    ("room_", "said"),
    [
        ("length_mm = 30000\nwidth_mm = 17600\ncolumn_grid = {longest_span_mm = 0}",
         "longest_span_mm"),
        ("length_mm = 30000\nwidth_mm = 17600\ncolumn_grid = {longest_span_mm = 9000}\n"
         'column = [{name = "A1", x_mm = 1, y_mm = 1, width_mm = 9, depth_mm = 9}]',
         "column_grid: the columns are listed"),
        ('ifc = "a.ifc"\ncolumn_grid = {longest_span_mm = 9000}', "column_grid: the model has"),
        ('ifc = "a.ifc"\noutline = [[0, 0], [9, 0], [9, 9], [0, 9]]', "outline: give it in place"),
    ],
)  # fmt: skip
def test_n3_a_setting_that_cannot_stand_is_named(room_, said):
    with pytest.raises(RuleError, match=said):
        loads(file(room_))


@pytest.mark.parametrize(
    ("size", "span", "pods"),
    [
        ((50_000, 17_600), 12_000, (14, 15)),
        ((30_000, 30_000), 9000, (9, 10)),
        ((50_000, 26_000), 12_000, None),  # none better: the even grid stays
        ((44_000, 17_600), 15_000, None),
    ],
)
def test_n4_lines_that_move_never_hold_fewer_pods(size, span, pods):
    s = Spacing((1829, 2440), (1830, 3050), (10, 26))
    want, corners = HallColumnGrid(span, move=True), rect(0, 0, *size)
    even = room(corners, *columns_in(column_grid(want, corners), corners))
    moved = settle(even, want, [s], RACKS, PodTrays(), rows_along="x")
    got = tuple(len(fit_pods(Room.of(x, "x"), s, RACKS).best.pods) for x in (even, moved))
    assert got == pods or (pods is None and moved is even)
    boxes = [columns.bounding_box(c.outline) for c in moved.floor.keepouts]
    for k in (0, 1):
        at = [0, *sorted({(b[k] + b[k + 2]) / 2 for b in boxes}), size[k]]
        assert max(b - a for a, b in itertools.pairwise(at)) <= span + 0.001


def framed(more, size="length_mm = 30000\nwidth_mm = 17600"):
    return file(f"{size}\ncolumn_grid = {{longest_span_mm = 16000, {more}}}")


def test_n6_a_named_framing_sizes_the_assumed_columns():
    """Two spans of 15 m by two of 8.8 m: the one column carries 132 m² of 1.2 x (1.2 + 1.2 hung)
    + 1.6 x 0.96 = 4.416 kN/m², or 582.9 kN."""
    hall, rules, found, made = planned(framed('framing = "joist-roof"'))
    said = results(hall, rules, found, made)
    sizes = said["column_sizes"]
    assert (sizes["tributary_m2"], sizes["load_kn"]) == (132.0, 582.9)
    assert sizes["girder_depth_mm"] == 750  # 8.8 m / 12, the shorter spans
    assert sizes["beam_depth_mm"] == 650  # 15 m / 24
    assert sizes["capacity_kn"] >= sizes["load_kn"]
    note = next(n for n in said["notes"] if "first sizes" in n)
    assert "583 kN" in note
    listed = {v.what: v for v in assumptions(hall, made[0], rules).values}
    assert listed["room.column_grid.roof_dead_kn_m2"].value == 1.2
    assert listed["room.column_grid.height_mm"].value == hall.room.ceiling_mm
    assert listed["room.column_grid.snow_kn_m2"].value == 0
    assert "room.column_grid.floor_live_kn_m2" not in listed
    # with no framing there is no size, and nothing else about it
    plain = loads(framed("move = false"))
    assert "column_sizes" not in results(plain, rules, found, made)


def test_n6_what_the_file_gives_is_used():
    """Snow governs: 1.2 x (1.2 + 0.5) + 3 = 5.04 kN/m². A floor above with 20 kN/m² on it:
    1.2 x (1.7 + 5.5) + 1.6 x 20 + 0.5 x 0.96 = 41.12."""
    text = framed('framing = "joist-roof", snow_kn_m2 = 3, min_column_mm = 300, height_mm = 7000')
    hall = loads(text + "\n[structure]\nhanging_kn_m2 = 0.5\n")
    sizes, _ = hall_results._framed(hall, hall.layout())
    assert sizes["column_sizes"]["factored_kn_m2"] == 5.04
    assert sizes["column_sizes"]["finished_mm"] == 404.8
    above = 'framing = "multistory-steel", floors_above = 1, floor_live_kn_m2 = 20'
    hall = loads(framed(above) + "\n[structure]\nhanging_kn_m2 = 0.5\n")
    sizes, _ = hall_results._framed(hall, hall.layout())
    assert sizes["column_sizes"]["factored_kn_m2"] == 41.12


def test_n6_a_load_no_column_carries_is_said_and_a_room_with_none_has_depths():
    hall = loads(framed('framing = "joist-roof", floors_above = 9'))
    sizes, notes = hall_results._framed(hall, hall.layout())
    assert not sizes
    assert "no first size: No square HSS" in notes[0]
    hall = loads(framed('framing = "precast"', "length_mm = 15000\nwidth_mm = 15000"))
    sizes, notes = hall_results._framed(hall, hall.layout())
    assert sizes["column_sizes"] == {
        "framing": "precast", "girder_depth_mm": 950, "beam_depth_mm": 500}  # fmt: skip
    assert "busiest" not in notes[0]


@pytest.mark.parametrize(
    ("more", "said"),
    [
        ("snow_kn_m2 = 1", "only the sizes of a framing use it"),
        ('framing = "timber"', "Unknown framing"),
        ('framing = "precast", height_mm = 0', "a height is above 0"),
        ('framing = "precast", floors_above = -1', "not negative"),
    ],
)
def test_n6_a_wrong_framing_is_named(more, said):
    with pytest.raises(RuleError, match=said):
        loads(framed(more))


def test_n5_the_notes_and_the_plan_say_the_columns_are_assumed():
    grid = "length_mm = 30000\nwidth_mm = 17600\ncolumn_grid = {longest_span_mm = 16000%s}"
    for move in ("", ", move = true"):
        hall, rules, found, made = planned(file(grid % move))
        said = results(hall, rules, found, made)
        note = next(n for n in said["notes"] if "assumed" in n)
        assert "the structural engineer has to confirm" in note
        assert "spans of up to 15 m by 8.8 m" in note or move
        assert [c["name"] for c in said["columns"]] == ["A1"]
        drawn = plan(hall, made[0].design, made[0])
        words = [i for i in drawn.items if isinstance(i, Text) and "structural engineer" in i.text]
        assert len(words) == 1
        assert words[0].text.casefold() == note.casefold()
        assert drawn.layers[words[0].layer].label == "Notes"
        assert words[0].text in svg(drawn)
    # a hall that needs none says so too, and one with columns of its own says nothing
    hall = loads(file(grid.replace("16000", "30000") % ""))
    assert "no columns" in columns.assumed_note(hall.layout())
    one = example()
    found = search(**one.request())
    assert "assumed" not in str(
        results(one, one.ruleset(), found, finish(one, found.designs[:1]))["notes"]
    )


def test_a_large_room_does_not_hold_up_a_call():
    text, rules = example_texts()
    a, b = text.index("column = ["), text.index("door = [")
    for new, said in (
        ("{longest_span_mm = 700}", "more than 50 columns"),
        ("{longest_span_mm = 12000, move = true}", "moving the columns"),
    ):
        big = f"{text[:a]}column_grid = {new}\n{text[b:]}".replace(
            "width_mm = 26000", "width_mm = 80000", 1
        )
        with pytest.raises(api.ApiError, match=said):
            api.hall_plan(big, rules)


def test_the_parts_of_a_strip_inside_the_walls():
    gone = outside(ell(10, 10, 6, 4))
    assert gone == [(6, 4, 10, 10)]
    assert outline.inside_parts((0, 2, 10, 5), gone, 0) == [(0, 2, 6, 5), (6, 2, 10, 4)]
    assert outline.inside_parts((0, 5, 10, 6), gone, 0) == [(0, 5, 6, 6)]
    assert outline.inside_parts((7, 0, 9, 10), gone, 1) == [(7, 0, 9, 4)]
    assert outline.inside_parts((0, 2, 10, 5), [], 0) == [(0, 2, 10, 5)]
