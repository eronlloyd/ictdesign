"""Doors whose swing is known are drawn standing open, with their arc."""

import pytest

from ictdesign.draw import Arc, Line, Text
from ictdesign.routing.graph import inputs
from ictdesign.spaces.door_swings import hang_doors, leaves
from ictdesign.spaces.floor import Floor, Keepout, Layout, LayoutError, floor_plan, rect

ACROSS = rect(3000, 2000, 900, 100)  # a door in a wall that runs east and west
UPRIGHT = rect(3000, 2000, 100, 900)


def level(outline):
    return Layout(Floor("Room", rect(0, 0, 8000, 6000), [Keepout("1-104", outline, "door")]))


@pytest.mark.parametrize(
    ("outline", "hinge", "opens", "at", "tip"),
    [
        (ACROSS, "west", "south", (3000, 2100), (3000, 3000)),
        (ACROSS, "east", "north", (3900, 2000), (3900, 1100)),
        (UPRIGHT, "north", "east", (3100, 2000), (4000, 2000)),
        (UPRIGHT, "south", "west", (3000, 2900), (2100, 2900)),
    ],
)
def test_a_leaf_turns_on_its_hinge_the_way_it_opens(outline, hinge, opens, at, tip):
    lay = level(outline)
    hang_doors(lay, {"1-104": (hinge, opens)})
    (leaf,) = leaves(lay.floor.keepouts[0])
    assert (leaf.hinge, leaf.open, leaf.width_mm) == (at, tip, 900)
    parts = [p for p, *_ in floor_plan(lay).walk()]
    drawn = [p for p in parts if getattr(p, "style", "") == "door-swing-leaf"]
    assert [(p.x1, p.y1, p.x2, p.y2) for p in drawn] == [(*at, *tip)]
    assert sum(isinstance(p, Arc) and p.style == "door-swing" for p in parts) == 1
    assert not any(isinstance(p, Line) and p.style == "door-line" for p in parts)
    tag = next(p for p in parts if isinstance(p, Text) and p.style == "door-label")
    x0, y0, x1, y1 = leaf.box
    assert not (x0 < tag.x < x1 and y0 < tag.y < y1)  # the tag is clear of the swing


def test_a_pair_has_a_leaf_on_each_side_that_meet_in_the_middle():
    lay = level(rect(3000, 2000, 1800, 100))
    hang_doors(lay, {"1-104": ("both", "south")})
    left, right = leaves(lay.floor.keepouts[0])
    assert left.closed == right.closed == (3900, 2100)
    assert (left.open, right.open) == ((3000, 3000), (4800, 3000))


def test_a_door_that_swings_into_the_room_keeps_its_tag_clear():
    lay = level(rect(3000, 0, 900, 100))
    hang_doors(lay, {"1-104": ("west", "south")})
    tag = next(p for p, *_ in floor_plan(lay).walk() if getattr(p, "style", "") == "door-label")
    assert tag.y > leaves(lay.floor.keepouts[0])[0].box[3]


@pytest.mark.parametrize(
    ("swings", "said"),
    [
        ({"9-999": ("west", "south")}, "no door “9-999” on the floor; its doors are 1-104"),
        ({"1-104": ("north", "south")}, "hinged west, east or both, and opens north or south"),
        ({"1-104": ("west", "east")}, "hinged west, east or both, and opens north or south"),
    ],
)
def test_a_swing_the_door_cannot_have_is_refused_and_changes_nothing(swings, said):
    lay = level(ACROSS)
    before = list(lay.floor.keepouts)
    with pytest.raises(LayoutError, match=said):
        hang_doors(lay, swings)
    assert lay.floor.keepouts == before


def test_a_swing_does_not_change_the_routes_stamp():
    lay = level(ACROSS)
    before = inputs(lay)
    hang_doors(lay, {"1-104": ("west", "south")})
    assert inputs(lay) == before
