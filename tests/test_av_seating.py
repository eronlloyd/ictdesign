import doctest
from itertools import pairwise
from math import hypot

import pytest

from ictdesign import data
from ictdesign.av import seating
from ictdesign.av.rooms import Room
from ictdesign.av.seating import (
    SeatingError,
    arrange,
    assistive_listening_required,
    check,
    layout,
    layouts,
    row_clearance_required_mm,
    wheelchair_spaces_required,
)
from ictdesign.spaces.floor import rect


def test_module_doctests():
    assert doctest.testmod(seating).failed == 0


def test_every_row_has_a_source_and_is_pending_validation():
    for table in ("layout", "row_clearance", "wheelchair_spaces", "assistive_listening"):
        for row in data.rows("av_seating", table):
            assert "needs validation (#411)" in row["source"]


def test_every_room_type_layout_exists():
    from ictdesign.av.rooms import room_types

    slugs = {lay.slug for lay in layouts()}
    assert {t.layout for t in room_types()} <= slugs


@pytest.mark.parametrize(
    ("capacity", "spaces"),
    [(3, 0), (4, 1), (25, 1), (26, 2), (50, 2), (51, 4), (150, 4), (151, 5), (300, 5),
     (301, 6), (500, 6), (501, 7), (650, 7), (651, 8), (5000, 36), (5001, 37), (5200, 37),
     (5201, 38)],
)  # fmt: skip
def test_wheelchair_spaces_by_hand(capacity, spaces):
    # 501 to 5000: 6 plus 1 for each 150 or part over 500; over 5000: 36 plus 1 per 200 or part
    assert wheelchair_spaces_required(capacity) == spaces


@pytest.mark.parametrize(
    ("capacity", "receivers", "compatible"),
    [(0, 0, 0), (50, 2, 2), (51, 3, 1), (75, 3, 1), (76, 4, 1), (200, 8, 2), (500, 20, 5),
     (501, 21, 6), (1000, 36, 9), (1001, 36, 9), (2000, 55, 14), (2001, 56, 14)],
)  # fmt: skip
def test_assistive_listening_by_hand(capacity, receivers, compatible):
    # 51 to 500: 2 plus 1 per 25 or part over 50; a quarter hearing-aid compatible, rounded up
    assert assistive_listening_required(capacity) == (receivers, compatible)


def test_row_clearance_by_hand():
    assert row_clearance_required_mm(14) == 304.8  # 12 in
    assert row_clearance_required_mm(24) == round(15 * 25.4, 1)  # 12 + 10 x 0.3 in
    assert row_clearance_required_mm(100) == round(22 * 25.4, 1)  # capped at 22 in
    assert row_clearance_required_mm(7, ends=1) == 304.8
    assert row_clearance_required_mm(10, ends=1) == round(13.8 * 25.4, 1)  # 12 + 3 x 0.6 in
    with pytest.raises(SeatingError):
        row_clearance_required_mm(10, ends=0)


def _hall(**kw):
    return Room("Hall", rect(0, 0, 14_000, 16_000), type="lecture-hall", **kw)


def test_fixed_seating_places_wheelchair_spaces_with_companions():
    plan = arrange(_hall(seats=160))
    assert plan.capacity == 160
    assert plan.wheelchair_spaces == wheelchair_spaces_required(160) == 5
    assert plan.companion_seats == 5
    rear = plan.rows[-2:]
    assert all(s.row in rear for s in plan.seats if s.kind != "seat")
    assert check(plan) == []
    for s in plan.seats:
        assert s.facing == (0.0, -1.0)  # toward the north (front) wall


def test_movable_seating_has_no_wheelchair_spaces():
    room = Room("Town hall", rect(0, 0, 14_000, 16_000), type="multipurpose", seats=120)
    plan = arrange(room, "theater")
    assert not plan.fixed and plan.wheelchair_spaces == 0
    assert plan.assistive_listening == assistive_listening_required(plan.capacity)
    assert arrange(room, "theater", amplified=False).assistive_listening == (0, 0)


def test_rows_are_inside_the_room_and_spaced_by_pitch():
    plan = arrange(_hall())
    lay = plan.layout
    ys = sorted({s.position[1] for s in plan.seats})
    assert ys[0] == lay.first_row_mm + lay.chair_depth_mm / 2
    assert all(b - a == pytest.approx(lay.row_pitch_mm) for a, b in pairwise(ys))
    assert ys[-1] + lay.chair_depth_mm / 2 + lay.back_clearance_mm <= 16_000
    xs = [s.position[0] for s in plan.seats]
    assert min(xs) - lay.seat_width_mm / 2 >= lay.side_clearance_mm - 1e-6


def test_checks_catch_tight_and_long_rows():
    wide = Room("Wide", rect(0, 0, 70_000, 9_000), type="auditorium")
    plan = arrange(wide, aisles=0, fixed=False)
    kinds = {p.kind for p in check(plan)}
    assert {"row-clearance", "row-length"} <= kinds  # 120 seats a row
    walled = arrange(wide, aisles=1, side_clearance_mm=300, fixed=False)
    lengths = [p for p in check(walled) if p.kind == "row-length"]
    assert lengths and "one end" in lengths[0].message
    shut = arrange(Room("Shut", rect(0, 0, 6000, 8000), type="lecture-hall"), "theater",
                   aisles=0, side_clearance_mm=300)  # fmt: skip
    assert "row-access" in {p.kind for p in check(shut)}


def test_capacity_and_occupancy_checks():
    small = Room("Small", rect(0, 0, 4000, 5000), type="training", seats=40)
    kinds = [p.kind for p in check(arrange(small))]
    assert kinds == ["capacity"]
    crowded = Room("Crowded", rect(0, 0, 8000, 10_000), type="conference")
    plan = arrange(crowded, "theater", aisles=0, seat_width_mm=460, side_clearance_mm=300,
                   first_row_mm=500, back_clearance_mm=300)  # fmt: skip
    assert "occupancy" in {p.kind for p in check(plan)}


def test_boardroom_table_seats_both_sides_and_the_far_end():
    room = Room("Board", rect(0, 0, 5000, 8000), type="boardroom")
    plan = arrange(room)
    assert plan.rows == ("L", "R", "E")
    assert len(plan.row("L")) == len(plan.row("R"))
    [table] = plan.tables
    assert table.depth_mm == layout("boardroom").table_width_mm
    left, right = plan.row("L")[0], plan.row("R")[0]
    assert left.facing == (1.0, 0.0) and right.facing == (-1.0, 0.0)
    assert len(arrange(room, seats=12).seats) == 12


def test_u_shape_is_open_to_the_front():
    room = Room("U", rect(0, 0, 7000, 8000), type="training")
    plan = arrange(room, "u-shape")
    assert plan.rows == ("L", "B", "R") and len(plan.tables) == 3
    nearest = min(s.position[1] for s in plan.seats)
    assert nearest > layout("u-shape").first_row_mm


def test_cabaret_tables_leave_the_front_open():
    room = Room("Banquet", rect(0, 0, 15_000, 15_000), type="multipurpose")
    plan = arrange(room)
    assert plan.layout.slug == "cabaret" and len(plan.tables) > 1
    for t in plan.tables:
        around = [
            s
            for s in plan.seats
            if hypot(s.position[0] - t.center[0], s.position[1] - t.center[1]) < 2000
        ]
        assert len(around) == 6
        assert all(s.position[1] > t.center[1] - t.width_mm / 2 for s in around)  # none in front


def test_a_room_facing_east_lays_rows_along_x():
    room = Room("East", rect(0, 0, 12_000, 8000), type="lecture-hall", front_wall=2)
    plan = arrange(room)
    assert {s.facing for s in plan.seats} == {(1.0, 0.0)}
    assert max(s.position[0] for s in plan.seats) < 12_000 - plan.layout.first_row_mm


def test_an_l_shaped_room_keeps_seats_on_the_floor():
    outline = ((0, 0), (12_000, 0), (12_000, 6000), (6000, 6000), (6000, 12_000), (0, 12_000))
    plan = arrange(Room("L", outline, type="lecture-hall"))
    assert all(not (x > 6000 and y > 6000) for x, y in (s.position for s in plan.seats))


def test_bad_arguments_are_refused():
    room = _hall()
    with pytest.raises(SeatingError):
        layout("banquet")
    with pytest.raises(SeatingError):
        arrange(room, row_pitch_cm=90)
    with pytest.raises(SeatingError):
        arrange(room, aisles=-1)
