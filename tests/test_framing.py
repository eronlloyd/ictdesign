"""Framed walls: studs, the holes bored for microducts, their checks and their parts."""

import itertools

import pytest

from ictdesign.ifc.framing import framing_elements
from ictdesign.spaces.framing import Box, FramedWall, FramingError, Hole, bore, check

WALL = FramedWall("W1", (0, 0), (2400, 0), 2440, boxes=(Box("O1", 1430, 400, "right"),))
DROP = ((600, 0, 2700), (600, 0, 700), (1430, 0, 700), (1430, 0, 460))


def test_the_studs_stand_at_16_in_with_one_at_each_end():
    assert WALL.studs[0] == pytest.approx(19.05) and WALL.studs[-1] == pytest.approx(2400 - 19.05)
    assert WALL.studs[3] - WALL.studs[2] == pytest.approx(406.4)
    assert WALL.deep_mm == pytest.approx(88.9)


def test_a_drop_needs_a_hole_where_it_crosses_a_plate_or_a_stud():
    holes = bore(WALL, {"D1": DROP})
    assert [h.member for h in holes] == ["stud 3", "stud 4", "top plate"]
    assert {round(h.height_mm) for h in holes[:2]} == {700}
    assert check(WALL, holes) == []  # 1 in through the middle leaves 1-1/4 in each side


@pytest.mark.parametrize("end", [(0, 2400), (-2400, 0), (0, -2400), (1700, 1700)])
def test_a_wall_may_run_any_way(end):
    wall = FramedWall("W1", (100, 200), (100 + end[0], 200 + end[1]), 2440)
    line = [(*wall.at(along, 10), 700) for along in (200, 1000)]
    (first, second) = bore(wall, {"D1": line})
    assert (first.along_mm, second.along_mm) == pytest.approx(wall.studs[1:3])
    assert first.off_mm == pytest.approx(10)


def test_tubes_side_by_side_share_a_hole_and_others_have_their_own():
    lines = {f"D{i}": ((200, 0, z), (600, 0, z)) for i, z in enumerate((700, 708.5, 717, 900))}
    holes = bore(WALL, lines)
    assert [h.names for h in holes] == [("D0", "D1", "D2"), ("D3",)]
    assert holes[0].dia_mm == pytest.approx(25.5)  # three tubes of 8.5 mm, over the usual bit


def hole(dia_mm=25.4, off_mm=0.0):
    return Hole("stud 2", 425.45, off_mm, 700, dia_mm, ("D1",))


@pytest.mark.parametrize(("holes", "bearing", "kinds"), [
    ([hole()], True, []),
    ([hole(40)], True, ["hole-size", "nail-plate"]),  # 40 % of 88.9 mm is 35.6
    ([hole(40)], False, ["nail-plate"]),  # 60 % is 53.3
    ([hole(off_mm=10)], False, ["nail-plate"]),  # 21.7 mm left, under 31.75
    ([hole(off_mm=20)], False, ["hole-edge"]),  # 11.7 mm left, under 15.9
])  # fmt: skip
def test_holes_are_checked_for_size_and_edge(holes, bearing, kinds):
    wall = FramedWall("W1", (0, 0), (2400, 0), 2440, bearing=bearing)
    assert [p.kind for p in check(wall, holes)] == kinds


@pytest.mark.parametrize("change", [
    {"stud": "3x9"}, {"height_mm": 100}, {"spacing_mm": 40}, {"boxes": (Box("O1", 425, 400),)},
    {"boxes": (Box("O1", 600, 400, "front"),)},
])  # fmt: skip
def test_a_wall_that_cant_be_built_is_refused(change):
    with pytest.raises(FramingError):
        FramedWall(**{"name": "W1", "start": (0, 0), "end": (2400, 0), "height_mm": 2440, **change})


def volume(geometry):
    total = 0.0
    for outer, holes in geometry.faces:
        for loop in (outer, *holes):
            a, *rest = [geometry.points[i] for i in loop]
            for b, c in itertools.pairwise(rest):
                total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                          + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6  # fmt: skip
    return total


def test_the_parts_of_a_wall_open_and_closed():
    holes = bore(WALL, {"D1": DROP})
    is_open = framing_elements(WALL, holes)
    assert sum(e.ifc_class == "IfcMember" for e in is_open) == len(WALL.studs) + 3
    closed = framing_elements(WALL, holes, boards="both")
    boards = [e for e in closed if e.ifc_class == "IfcCovering"]
    assert len(closed) == len(is_open) + 2 == len({e.key for e in closed})
    whole, cut = sorted((volume(b.geometry[0]) for b in boards), reverse=True)
    assert whole == pytest.approx(2400 * 2440 * 12.7)
    assert whole - cut == pytest.approx(2.25 * 3.75 * 25.4**2 * 12.7)  # the box's opening
    studs = {e.name: volume(e.geometry[0]) for e in is_open if e.predefined == "STUD"}
    assert studs["W1, stud 2"] > studs["W1, stud 3"] > 0  # one with a hole weighs less
    with pytest.raises(FramingError):
        framing_elements(WALL, boards="front")
