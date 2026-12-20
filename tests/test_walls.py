import doctest

import pytest

from ictdesign.security.fit import plan_handing
from ictdesign.spaces import walls as walls_module
from ictdesign.spaces.floor import rect
from ictdesign.spaces.walls import Wall, WallError, WallOpening, plan_shapes, shared_run_mm, walls


def test_module_doctests():
    assert doctest.testmod(walls_module).failed == 0


def test_sides_either_way_round_and_for_an_l():
    assert [w.side for w in walls(tuple(reversed(rect(0, 0, 4000, 3000))))] == [
        "south", "east", "north", "west"]  # fmt: skip
    ell = ((0, 0), (8000, 0), (8000, 4000), (4000, 4000), (4000, 7000), (0, 7000))
    assert [w.side for w in walls(ell)] == ["north", "east", "south", "east", "south", "west"]


def test_opening_position_fit_and_jambs():
    w = walls(rect(0, 0, 5000, 4000))[0]
    centered = WallOpening(1, 1000, 2100)
    assert centered.start_mm(w) == 2000
    assert centered.jambs(w) == ((2000.0, 0.0), (3000.0, 0.0))
    assert centered.fits(w, 2700)
    assert not WallOpening(1, 1000, 2100, offset_mm=4500).fits(w, 2700)
    assert not WallOpening(1, 1000, 2100, sill_mm=900).fits(w, 2700)
    assert WallOpening(1, 900, 2100, tag="101A").label == "101A"


@pytest.mark.parametrize(
    "kwargs",
    [{"kind": "hatch"}, {"width_mm": 0}, {"leaves": 3}, {"hinge": "left"}, {"swing": "away"}],
)
def test_bad_openings_are_refused(kwargs):
    with pytest.raises(WallError):
        WallOpening(**({"wall": 1, "width_mm": 900, "height_mm": 2100} | kwargs))


def test_walls_need_three_points_and_runs_need_one_line():
    with pytest.raises(WallError):
        walls(((0, 0), (1, 0)))
    a = walls(rect(0, 0, 4000, 4000))[1]
    assert shared_run_mm(a, walls(rect(5000, 0, 4000, 4000))[3]) == 0.0


def test_walls_carry_their_outward_normal_either_way_round():
    cw = walls(rect(0, 0, 6000, 4500))
    ccw = walls(tuple(reversed(rect(0, 0, 6000, 4500))))
    for ws in (cw, ccw):
        by_side = {w.side: w.outward for w in ws}
        assert by_side == {"north": (0.0, -1.0), "east": (1.0, 0.0), "south": (0.0, 1.0),
                           "west": (-1.0, 0.0)}  # fmt: skip
    diagonal = walls(((0, 0), (4000, 0), (0, 4000)))[1]
    nx, ny = diagonal.outward
    assert nx > 0 and ny > 0 and abs(nx * nx + ny * ny - 1) < 1e-9
    # A wall made by hand, without a normal, falls back to its compass side.
    assert Wall(1, (0, 0), (10, 0), "north").outward == (0.0, -1.0)


def test_repeated_point_is_refused():
    with pytest.raises(WallError, match="are one"):
        walls(((0, 0), (0, 0), (10, 0), (10, 10)))


def _arc_tip(sw, deg):
    from math import cos, radians, sin

    r = sw.width_mm
    return (round(sw.hinge[0] + r * cos(radians(deg)), 3),
            round(sw.hinge[1] - r * sin(radians(deg)), 3))  # fmt: skip


@pytest.mark.parametrize("hinge", ["start", "end"])
@pytest.mark.parametrize("swing", ["in", "out"])
@pytest.mark.parametrize("wall", [1, 2, 3, 4])
def test_single_leaf_swings_square_into_or_out_of_the_room(hinge, swing, wall):
    room = walls(rect(0, 0, 6000, 4500))
    w = room[wall - 1]
    door = WallOpening(wall, 900, 2100, hinge=hinge, swing=swing)
    (sw,) = door.swings(w)
    near, far = door.jambs(w)
    assert sw.hinge == (near if hinge == "start" else far)
    assert sw.width_mm == 900
    nx, ny = w.outward
    d = ((sw.open[0] - sw.hinge[0]) / 900, (sw.open[1] - sw.hinge[1]) / 900)
    assert d == ((nx, ny) if swing == "out" else (-nx + 0.0, -ny + 0.0))
    # The arc runs 90 degrees, between the closed and the open leaf.
    a, b = sw.arc_degrees()
    assert round((b - a) % 360) == 90
    assert {_arc_tip(sw, a), _arc_tip(sw, b)} == {sw.closed, sw.open}
    # Its box is the square the leaf sweeps.
    x0, y0, x1, y1 = sw.box
    assert (x1 - x0, y1 - y0) == (900, 900)


def test_pair_has_two_equal_leaves_active_first():
    w = walls(rect(0, 0, 6000, 4500))[0]
    pair = WallOpening(1, 1800, 2100, leaves=2, hinge="end", swing="out")
    a, b = pair.swings(w)
    assert a.hinge == (3900.0, 0.0) and b.hinge == (2100.0, 0.0)
    assert a.closed == b.closed == (3000.0, 0.0)
    assert a.open == (3900.0, -900.0) and b.open == (2100.0, -900.0)


def test_no_swing_without_hinge_and_swing_or_for_windows():
    w = walls(rect(0, 0, 6000, 4500))[0]
    assert WallOpening(1, 900, 2100).swings(w) == ()
    assert WallOpening(1, 1200, 1200, kind="window", hinge="start", swing="in").swings(w) == ()


@pytest.mark.parametrize("hinge", ["start", "end"])
@pytest.mark.parametrize("swing", ["in", "out"])
def test_drawn_swing_agrees_with_plan_handing(hinge, swing):
    # Seen from inside the room facing out: a right-hand hinge is on the viewer's right.
    w = walls(rect(0, 0, 6000, 4500))[0]  # north wall: inside faces north, right is east
    door = WallOpening(1, 900, 2100, hinge=hinge, swing=swing)
    (sw,) = door.swings(w)
    hinge_right = sw.hinge[0] > sw.closed[0]
    hand = plan_handing(door, w)
    assert hand.startswith("RH" if hinge_right else "LH")
    assert hand.endswith("R") == (swing == "in")


def test_plan_shapes_cut_openings_and_draw_swings():
    room = walls(rect(0, 0, 6000, 4500))
    door = WallOpening(1, 900, 2100, hinge="start", swing="in")
    window = WallOpening(3, 1200, 1200, kind="window", sill_mm=900)
    shapes = plan_shapes(room, [door, window], wall_width=120)
    lines = [s for s in shapes if type(s).__name__ == "Line" and s.layer == "spaces/walls"]
    assert len(lines) == 6  # two walls cut in two, two whole
    assert sum(abs(s.x2 - s.x1) + abs(s.y2 - s.y1) for s in lines) == 2 * 6000 + 2 * 4500 - 2100
    doors = [s for s in shapes if s.layer == "spaces/doors"]
    assert [type(s).__name__ for s in doors] == ["Line", "Arc"]
    with pytest.raises(WallError, match="no wall 9"):
        plan_shapes(room, [WallOpening(9, 900, 2100)])


def test_tag_point_sits_off_the_middle_of_the_opening():
    w = walls(rect(0, 0, 6000, 4500))[0]
    door = WallOpening(1, 900, 2100)
    assert door.tag_point(w) == (3000.0, 600.0)
    assert door.tag_point(w, inset_mm=-500) == (3000.0, -500.0)
