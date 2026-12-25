"""One hall's rows mirrored into another (#994)."""

import random
from dataclasses import replace

import pytest

from ictdesign.planning.floor.mirror import mirror, mirror_room, misfits, row_plans_for_both
from ictdesign.planning.floor.rows import Door, Line, Room, Row, RowPlan, row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

from .ifc_room import needs_ifc
from .test_planning_floor_rows import DEPTH, SIZES, SMALL, broken, hall, small_room


def another(rng, room):
    """A small room of the same size, with its own columns and doors."""
    new = small_room(rng)
    size = room.length_mm, room.width_mm
    return Room(
        *size,
        tuple(c for c in new.columns if c[2] <= size[0] and c[3] <= size[1]),
        tuple(d for d in new.doors if d.span_mm[1] <= size[d.at_row_ends]),
    )


KINDS = {"aisle width": "aisle", "beside a column": "aisle", "corridor width": "corridor",
         "corridor shut": "corridor",
         "column in a tray": "tray"}  # fmt: skip


def boxes(plan):
    return {(n, m, i): box for n, m, i, box in plan.positions()}


# --- a mirror image ------------------------------------------------------------------------


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("turned", [False, True])
def test_a_true_mirror_holds_the_same_plan_number_for_number(axis, turned):
    room = replace(hall(), turned=turned)
    twin = mirror_room(room, axis)
    assert mirror_room(twin, axis) == room
    plan = row_plans(room, SIZES)[0]
    other = mirror(plan, twin, axis)
    assert misfits(other) == [] == broken(other)
    assert other.cabinets == plan.cabinets
    ours, theirs = boxes(plan), boxes(other)
    assert ours.keys() == theirs.keys()  # the same positions are lost, under the same numbers
    long, wide = room.length_mm, room.width_mm
    for k, (x0, y0, x1, y1) in ours.items():
        assert theirs[k] == ((long - x1, y0, long - x0, y1) if (axis == "y") == turned
                             else (x0, wide - y1, x1, wide - y0))  # fmt: skip
    assert mirror(other, room, axis) == plan


@pytest.mark.parametrize("axis", ["x", "y"])
def test_the_racks_stand_and_face_as_in_a_mirror(axis):
    """Placed in the building, a hall and its twin 40 m east or south of it."""
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"))
    off = (40_000, 0) if axis == "x" else (0, 40_000)
    size = (30_000, 15_000)

    def layout(at, *keepouts):
        return Layout(Floor("Hall", rect(*at, *size), list(keepouts)))

    one = layout((0, 0), Keepout("C", rect(11_000, 7000, 300, 400), "column"))
    x, y = (30_000 - 11_300, 7000) if axis == "x" else (11_000, 15_000 - 7400)
    two = layout(off, Keepout("C", rect(x + off[0], y + off[1], 300, 400), "column"))
    turn = {"x": {"east": "west", "west": "east"}, "y": {"north": "south", "south": "north"}}[axis]
    about = off[0] + size[0] if axis == "x" else off[1] + size[1]
    for rows_along in ("x", "y"):
        plan = row_plans(Room.of(one, rows_along), SIZES)[0]
        a = plan.place(one, rack)
        b = mirror(plan, Room.of(two, rows_along), axis).place(two, rack)
        assert len(a.racks) == len(b.racks) > 0
        for p, q in zip(a.racks, b.racks, strict=True):
            assert p.group.name == q.group.name
            assert q.facing == turn.get(p.facing, p.facing)
            x0, y0, x1, y1 = p.box_mm
            want = (about - x1, y0, about - x0, y1) if axis == "x" else (
                x0, about - y1, x1, about - y0)  # fmt: skip
            assert q.box_mm == want


def test_two_halls_on_one_layout_need_names_of_their_own():
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"))
    building = Layout(Floor("Level 1", rect(0, 0, 50_000, 11_000)))
    one, two = Room(20_000, 11_000), Room(20_000, 11_000, origin_mm=(30_000, 0))
    a, b = row_plans_for_both(one, two, SIZES)[0]
    west = a.place(building, rack)
    with pytest.raises(RuleError, match="already has a Row 1: pass a prefix"):
        b.place(west, rack)
    both = b.place(west, rack, prefix="H2 ")
    assert {p.group.slug for p in both.racks if p.x_mm >= 30_000} == {
        "h2-row-1", "h2-row-2", "h2-row-3"}  # fmt: skip
    assert not [p for p in both.check() if p.kind in ("floor", "keepout", "overlap", "alignment")]


def test_numbers_can_start_from_the_same_corner_instead():
    plan = row_plans(hall(), SIZES)[0]
    other = mirror(plan, mirror_room(hall()))
    same = replace(other, rows_from_far=False)
    assert other.positions()[0][3][0] > same.positions()[0][3][0] == other.rows[0].x_mm
    assert {b for *_, b in same.positions()} == {b for *_, b in other.positions()}


def test_only_rooms_of_one_size_mirror_each_other():
    plan = row_plans(Room(20_000, 11_000), SIZES)[0]
    rounded = mirror(plan, Room(20_001, 10_998))
    assert rounded.rows[0].x_mm == 20_001 - plan.rows[0].x_mm - plan.rows[0].cabinets * 600
    with pytest.raises(RuleError, match=r"are 20 by 11 m and 20\.003 by 11 m"):
        mirror(plan, Room(20_003, 11_000))
    with pytest.raises(RuleError, match="same axis"):
        mirror(plan, Room(20_000, 11_000, turned=True))
    with pytest.raises(RuleError, match=r"along the building"):
        mirror(plan, Room(20_000, 11_000), "z")


# --- what the second room has against it ---------------------------------------------------

FITS = RowPlan(Room(20_000, 2 * 1200 + 2 * DEPTH + 1829), SIZES,
               (Line(1200, 1), Line(1200 + DEPTH + 1829, -1)), (Row(1200, 26),))  # fmt: skip


@pytest.mark.parametrize(
    ("room", "found"),
    [
        ({}, []),
        ({"doors": (Door("2-4", (2000, 3000), True),)},
         ["Line 1 stands 0.27 m into the opening of door 2-4."]),
        ({"doors": (Door("2-4", (2270, 4099), True),)}, []),  # onto the aisle, to the millimeter
        ({"doors": (Door("2-4", (16_799, 18_000), False),)},
         ["Row 1 stands 0.001 m into the opening of door 2-4."]),
        ({"columns": ((5000, 1600, 5300, 1700), (9000, 1600, 9300, 1700))},
         ["Line 1's tray has no clear path: a column stands in it at x 5 m, y 1.6 m and 1 more."
          ]),
        ({"columns": ((5000, 2900, 5300, 3500),)},
         ["The aisle between lines 1 and 2 has 0.63 m clear past a column; 1.2 m is needed."]),
        ({"columns": ((5000, 2270, 5300, 2899),)}, []),  # 1.2 m left beside it
        ({"columns": ((400, 0, 700, 10),)},
         ["The way along the wall beside line 1 has 1.19 m clear past a column; 1.2 m is needed.",
          "The way along the wall beside row 1 has 0.5 m clear past a column; 1.2 m is needed."]),
        ({"length_mm": 17_900},
         ["The way along the wall beside row 1 is 1.1 m wide; it has to be at least 1.2 m."]),
    ],
)  # fmt: skip
def test_each_misfit_is_named_and_measured(room, found):
    plan = replace(FITS, room=replace(FITS.room, **room))
    assert [p.message for p in misfits(plan)] == found
    assert bool(broken(plan)) == bool(found)


def test_misfits_use_the_plans_own_numbers():
    room = replace(FITS.room, doors=(Door("2-4", (2000, 3000), True),))
    plan = replace(FITS, room=room, lines_from_far=True)
    assert [(p.kind, p.refs) for p in misfits(plan)] == [("door", (2,))]
    short = replace(FITS, rows=(Row(1200, 9), Row(1200 + 9 * 600 + 4000, 10)), rows_from_far=True)
    assert [(p.kind, p.refs) for p in misfits(short)] == [("corridor", (1, 2)), ("row", (2,))]
    assert "is 4 m wide; it has to be at most 3.05 m" in misfits(short)[0].message


@pytest.mark.parametrize("seed", range(150))
def test_misfits_agree_with_the_rules_checked_on_their_own(seed):
    """A small room's plans fit it; moved to another small room, they break what the independent
    check in the rows' tests says they break."""
    rng = random.Random(seed)
    room = small_room(rng)
    for plan in row_plans(room, SMALL):
        assert misfits(plan) == []
        moved = mirror(plan, another(rng, room))
        length = SMALL.cabinet_mm[0]
        ends = [(x.y_mm, x.y_mm + SMALL.cabinet_mm[1]) for x in moved.lines]
        sides = [(q.x_mm, q.x_mm + q.cabinets * length) for q in moved.rows]
        doors = {d.name for d in moved.room.doors for a, b in (ends if d.at_row_ends else sides)
                 if a < d.span_mm[1] and b > d.span_mm[0]}  # fmt: skip
        want = {KINDS[k] for k in broken(moved) if k in KINDS} | ({"door"} if doors else set())
        assert {p.kind for p in misfits(moved)} == want


# --- both at once --------------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(80))
@pytest.mark.parametrize("axis", ["x", "y"])
def test_a_plan_for_both_rooms_fits_both_and_beats_no_room_alone(seed, axis):
    rng = random.Random(seed)
    one = small_room(rng)
    two = another(rng, one)
    for a, b in row_plans_for_both(one, two, SMALL, axis):
        assert misfits(a) == misfits(b) == []
        assert (a.room, b.room) == (one, two)
        assert mirror(a, two, axis) == b
        for plan, room in ((a, one), (b, two)):
            assert len(plan.lines) <= max(len(p.lines) for p in row_plans(room, SMALL))


def test_true_mirrors_lose_nothing_to_being_fitted_together():
    room = hall()
    both = row_plans_for_both(room, mirror_room(room), SIZES)
    assert [a for a, _ in both] == row_plans(room, SIZES)


def test_rooms_with_no_plan_in_common_give_none():
    blocked = Room(20_000, 6000, columns=((0, 0, 20_000, 6000),))
    assert row_plans_for_both(Room(20_000, 6000), blocked, SIZES) == []


@needs_ifc
def test_the_two_halls_of_a_building(tmp_path):
    """From the IFC file: the outer doors mirror, and the wall between has a column and a door."""
    from ictdesign.ifc.site import site_from_ifc

    from .ifc_building import building

    path = tmp_path / "campus.ifc"
    building().write(str(path))
    one, two = (Room.of(site_from_ifc(path, space=f"Data hall {n}")) for n in (1, 2))
    assert mirror_room(two).columns == one.columns
    sizes = replace(SIZES, row_cabinets=(5, 26))
    a, b = row_plans_for_both(one, two, sizes)[0]
    assert misfits(a) == misfits(b) == [] and a.cabinets == b.cabinets > 0
