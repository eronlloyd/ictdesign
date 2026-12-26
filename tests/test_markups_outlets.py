"""A count laid out over a room, and made into outlets (#1031)."""

import pytest

from ictdesign.cabling.work_areas import Furniture, plan, propose, work_areas
from ictdesign.draw.svg import to_svg
from ictdesign.geometry.plan import inside
from ictdesign.markups.design import DesignMarkup
from ictdesign.markups.outlets import MAX_FILL, FillError, fill, outlets
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect

ELL = ((0, 0), (12000, 0), (12000, 4000), (4000, 4000), (4000, 12000), (0, 12000))


def office(**more) -> Layout:
    layout = Layout(Floor("Level 3", rect(0, 0, 20000, 12000), **more))
    layout.spaces += [Space("work-area", "301", ELL),
                      Space("work-area", "302", rect(12000, 0, 8000, 6000))]  # fmt: skip
    return layout


def count(symbol: str, *points, label: str = "X-01") -> DesignMarkup:
    return DesignMarkup(1, "count", points, symbol=symbol, label=label)


def test_a_ceiling_is_laid_out_in_equal_parts_no_wider_than_the_spacing():
    # 8 m by 6 m at 5 m: two parts across, 4 m wide, and two down, 3 m.
    assert fill(office(), "302", "access-point", 5000) == (
        (14000, 1500), (18000, 1500), (14000, 4500), (18000, 4500))  # fmt: skip


def test_what_is_outside_the_room_or_in_a_column_is_left_out():
    points = fill(office(), "301", "camera", 4000)
    assert len(points) == 5  # of nine in the box around the L
    assert all(inside(p, ELL) for p in points)
    column = Keepout("C1", rect(1800, 1800, 400, 400), "column")
    assert (2000, 2000) not in fill(office(keepouts=[column]), "301", "camera", 4000)


def test_along_the_walls_it_keeps_clear_of_a_door():
    # 28 m around at 4 m is seven, the first in the middle of the first 4 m.
    walls = fill(office(), "302", "outlet", 4000)
    assert len(walls) == 7
    assert walls[0] == (14000, 0)
    door = Keepout("D1", rect(13500, -100, 1000, 200), "door")
    beside = fill(office(keepouts=[door]), "302", "outlet", 4000)
    assert len(beside) == 7
    assert beside[0] == (13350, 0)
    assert beside[1:] == walls[1:]


@pytest.mark.parametrize(
    ("room", "symbol", "spacing", "why"),
    [
        ("999", "camera", 4000, "no room “999”"),
        ("301", "tea", 4000, "not a symbol"),
        ("301", "camera", 0, "more than 0"),
        ("301", "camera", float("nan"), "more than 0"),
        ("301", "camera", 10, f"more than {MAX_FILL}"),
    ],
)
def test_what_can_not_be_laid_out(room, symbol, spacing, why):
    with pytest.raises(FillError, match=why):
        fill(office(), room, symbol, spacing)


def test_a_room_with_no_clear_place():
    keep = Keepout("C1", rect(15000, 2000, 2000, 2000), "column")
    with pytest.raises(FillError, match="No place"):
        fill(office(keepouts=[keep]), "302", "camera", 9000)


def test_an_outlet_is_on_the_wall_it_is_near_and_otherwise_in_the_floor():
    points = (14000, 100), (16000, 3000), (19000, 11000)
    made = outlets(office(), count("outlet", *points, label="TO-09"))
    at_wall, inside_it, no_room = made
    assert (inside_it.tag, inside_it.space, inside_it.mounting) == ("TO-10", "302", "floor")
    assert (no_room.tag, no_room.space, no_room.mounting) == ("TO-11", "", "wall")
    assert [len(o.jacks) for o in (at_wall, inside_it)] == [2, 2]


@pytest.mark.parametrize(
    ("symbol", "use", "mounting", "jacks"),
    [
        ("access-point", "wireless", "ceiling", 2),
        ("camera", "security", "ceiling", 1),
        ("speaker", "av", "ceiling", 1),
        ("card-reader", "security", "wall", 1),
        ("display", "av", "wall", 2),
        ("floor-box", "data", "floor", 2),
    ],
)
def test_each_symbol_is_an_outlet_of_its_own_kind(symbol, use, mounting, jacks):
    (made,) = outlets(office(), count(symbol, (14000, 100)))
    assert (made.use, made.mounting, len(made.jacks)) == (use, mounting, jacks)


def test_what_does_not_say_what_or_which_makes_no_outlets():
    layout = office()
    with pytest.raises(FillError, match="what it counts"):
        outlets(layout, DesignMarkup(1, "count", ((1, 1),), label="A-1"))
    with pytest.raises(FillError, match="no labels"):
        outlets(layout, count("outlet", (1, 1), label=""))
    layout.outlets += outlets(layout, count("outlet", (1, 1)))
    with pytest.raises(FillError, match="already has an outlet X-01"):
        outlets(layout, count("outlet", (9, 9)))


def test_a_plan_tells_proposed_outlets_from_those_that_are_there():
    layout = office()
    desk = [Furniture("desk", rect(14000, 300, 1600, 800))]
    areas = work_areas(layout, desk)
    offered = propose(layout, areas)
    before = to_svg(plan(layout, areas, desk, proposed=offered))
    assert "302-1: 2 proposed" in before
    layout.outlets += offered
    after = to_svg(plan(layout, areas, desk))
    assert "302-1: 2 of 2 ports" in after
