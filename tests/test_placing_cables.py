"""The cables between the racks of a room plan follow the racks."""

import doctest

import pytest

from ictdesign.design import Design, from_text
from ictdesign.draw import Polyline
from ictdesign.spaces import placing, placing_cables
from ictdesign.spaces.placing_cables import check_links, link_shapes, links

ROOM = """
room TR-1, 20 ft x 12 ft
rack R1, generic-2-post-45u, facing south
  left 2 ft from west wall
  rear 3 ft from north wall
box B1, 2 ft x 4 ft, facing south
  left 2 ft from R1 right
  rear 1 ft from north wall
rack R2, generic-2-post-45u, facing south
  left 8 ft from R1 right
  front aligned with R1 front
rack R3, generic-2-post-45u, facing south
  left 6 in from R2 right
  front aligned with R1 front
"""
RACKS = """
rack R1, generic-2-post-45u
U42 PP-1, patch-panel-24-1u
U40 SW-1, switch-48-1u
rack R2, generic-2-post-45u
U42 PP-2, patch-panel-24-1u
rack R3, generic-2-post-45u
U42 PP-3, patch-panel-24-1u
PP-1 1 to SW-1 interface 1, cat6a, 1 m
PP-2 1 to SW-1 interface 2, cat6a, 2 m
PP-2 2 to SW-1 interface 3, cat6a
PP-2 3 to SW-1 interface 4, cat6a, 20 ft
"""


@pytest.fixture
def plan():
    return placing.from_text(ROOM)


@pytest.fixture
def racks():
    return from_text(RACKS)


def test_the_module_examples_run():
    assert doctest.testmod(placing_cables).failed == 0


def test_cables_are_grouped_by_the_racks_they_join(plan, racks):
    [link] = links(plan, racks)
    assert (link.a, link.b, link.cables) == ("R1", "R2", (1, 2, 3))
    assert link.gap_mm == pytest.approx(8 * 304.8)


def test_a_cable_that_can_not_reach_is_an_error(plan, racks):
    [problem] = check_links(plan, racks)
    assert problem.kind == "length"
    assert problem.refs == (1,)
    assert "R1 and R2 stand 96 in apart" in problem.message
    nearer = placing.place(plan, "R2", ["left 5 ft from R1 right"])
    assert check_links(nearer, racks) == []


def test_the_line_goes_round_what_is_between_and_follows_the_rack(plan, racks):
    def route(p):
        return next(s for s in link_shapes(p, racks) if isinstance(s, Polyline))

    line, box = route(plan), placing.positions(plan)["B1"]
    for (x0, y0), (x1, y1) in zip(line.points, line.points[1:], strict=False):
        assert x0 == x1 or y0 == y1
        assert not (min(x0, x1) < box[2] and max(x0, x1) > box[0]
                    and min(y0, y1) < box[3] and max(y0, y1) > box[1])  # fmt: skip
    assert dict(line.meta.data) == {"a": "R1", "b": "R2", "cables": "3"}
    moved = placing.place(plan, "R2", ["left 9 ft from R1 right"])
    after = route(moved)
    assert after.points[0] == line.points[0]
    assert after.points[-1][0] - line.points[-1][0] == pytest.approx(304.8)
    assert after.meta.id == line.meta.id == "link-R1-R2"


def test_racks_closed_in_still_get_a_line(racks):
    walled = placing.from_text(ROOM.replace("2 ft x 4 ft", "2 ft x 12 ft").replace(
        "rear 1 ft from north", "rear 0 ft from north"))  # fmt: skip
    assert [s for s in link_shapes(walled, racks) if isinstance(s, Polyline)]


def test_a_room_without_cables_between_its_racks_has_no_links(plan):
    assert links(plan, Design()) == []
    assert link_shapes(plan, from_text("rack R1, generic-2-post-45u")) == []


def test_a_rack_against_the_wall_has_its_line_leave_by_the_side(plan, racks):
    back = placing.place(plan, "R1", ["rear 0 in from north wall"])
    line = next(s for s in link_shapes(back, racks) if isinstance(s, Polyline))
    assert min(y for _, y in line.points) > 0
    assert line.points[0][1] == line.points[1][1]
