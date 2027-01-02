"""spaces.placing: floor tiles to line things up with, typed in or the building's own."""

import pytest

from ictdesign import serialize
from ictdesign.spaces.floor import Floor, Grid, Layout, Space, rect
from ictdesign.spaces.placing import (
    PlanError,
    check,
    compare,
    drawing,
    from_text,
    guide,
    keep,
    lay_tiles,
    lock,
    place,
    positions,
    remove,
    snap,
    to_text,
)
from ictdesign.spaces.placing_layout import from_layout, next_issue, to_layout
from ictdesign.spaces.raised_floor import RowTiles

TILED = """
room TR-1, 12 ft x 10 ft
tiles 24 in x 24 in, AC05 at 6 in from west wall, 8 in from north wall
guide G1, aligned with tile 07 south
rack R1, generic-2-post-45u
  left aligned with tile AD west
  front 2 in from tile 08 north
"""


def test_things_line_up_with_floor_tiles():
    plan = from_text(TILED)
    x0, _, _, y1 = positions(plan)["R1"]
    # AD starts 30 in from the west wall, and row 08 starts 80 in from the north.
    assert (x0, y1) == pytest.approx((30 * 25.4, 78 * 25.4))
    one = place(plan, "R1", ["left aligned with tile AD07 west"])
    assert positions(one) == positions(plan)
    middle = place(plan, "R1", ["center aligned with tile AD center"])
    x0, _, x1, _ = positions(middle)["R1"]
    assert (x0 + x1) / 2 == pytest.approx(42 * 25.4)


def test_tiles_read_back_as_text_and_as_a_record():
    plan = from_text(TILED)
    assert from_text(to_text(plan)) == plan
    assert serialize.loads(serialize.dumps(plan)) == plan
    assert "tiles" not in serialize.dumps(lay_tiles(from_text("room A, 9 ft x 9 ft"), ""))


def test_what_is_placed_from_tiles_follows_them():
    plan = from_text(TILED)
    after = lay_tiles(plan, "24 in x 24 in, AC05 at 9 in from west wall, 8 in from north wall")
    said = [c.message for c in compare(plan, after).changes]
    assert said[0].startswith("The floor tiles are 24 in x 24 in, AC05 at 9 in from west wall")
    assert "R1 moves 3 in east." in said
    with pytest.raises(PlanError, match="has no floor tiles"):
        lay_tiles(plan, "")
    bare = lay_tiles(remove(remove(plan, "R1"), "G1"), "")
    assert bare.tiles is None
    assert compare(plan, bare).changes[0].message == "The floor tiles are taken away."
    with pytest.raises(PlanError, match="R1 is locked"):
        lay_tiles(
            lock(plan, "R1"), "24 in x 24 in, AC05 at 9 in from west wall, 8 in from north wall"
        )


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("left aligned with tile AA west", "no column AA of tiles"),
        ("left aligned with tile AD north", "runs the other way"),
        ("left aligned with tile 07 west", "runs the other way"),
        ("left aligned with tile AD", "not a side of a tile"),
        ("left aligned with tile AD front", "not a side of a tile"),
        ("center 2 in from tile AD west", "which way"),
    ],
)
def test_a_tile_that_does_not_read_is_refused(said, why):
    with pytest.raises(PlanError, match=why):
        place(from_text(TILED), "R1", [said])


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("24 in x 24 in, 05 at 0 in from west wall, 0 in from north wall", "not a tile"),
        ("24 in x 24 in, AA00 at 0 in from west wall, 0 in from north wall", "not a tile"),
        ("24 in x 24 in, AA01 at 0 in from east wall, 0 in from north wall", "should read as"),
        ("1 in x 24 in", "or more each way"),
        ("24 in x 24 in, AA01 at 13 ft from west wall, 0 in from north wall", "inside the room"),
    ],
)
def test_tiles_that_do_not_read_are_refused(said, why):
    with pytest.raises(PlanError, match=why):
        lay_tiles(from_text("room TR-1, 12 ft x 10 ft"), said)


@pytest.mark.parametrize(
    ("said", "why"),
    [("6 in from tile AC west", "which way"), ("aligned with tile AC05 center", "both")],
)
def test_a_guide_from_a_tile_says_which_way(said, why):
    with pytest.raises(PlanError, match=why):
        guide(from_text(TILED), f"G2, {said}")


def test_a_guide_can_follow_the_middle_of_a_row_of_tiles():
    plan = guide(from_text(TILED), "G2, aligned with tile 07 center")
    plan = place(plan, "R1", ["middle aligned with G2"])
    _, y0, _, y1 = positions(plan)["R1"]
    assert (y0 + y1) / 2 == pytest.approx(68 * 25.4)


def test_an_item_stops_at_the_tiles_it_is_dragged_to():
    x, y = snap(from_text(TILED), "R1", 54 * 25.4 + 10, 8 * 25.4 - 9)
    assert x.statement == "left aligned with tile AE west"
    assert y.statement == "rear aligned with tile 05 north"


def test_a_distance_can_be_kept_from_a_tile():
    plan = keep(from_text(TILED), "R1 front 4 in from tile 08 north")
    assert "2 in short" in check(plan)[0].message


def test_tiles_are_drawn_with_their_names():
    shapes = drawing(from_text(TILED)).items
    names = [s.text for s in shapes if s.layer == "spaces/tiles/labels"]
    assert names == ["AB", "AC", "AD", "AE", "AF", "AG", "AH", "04", "05", "06", "07", "08", "09"]


def _building(*grids, x=4000):
    room = Space("telecommunications-room", "TR 1", rect(x, 1500, 4000, 3000))
    return Layout(Floor("Level 1", rect(0, 0, 12000, 6000), grids=grids), [room])


def test_a_room_keeps_the_names_of_the_buildings_tiles():
    grid = Grid("Floor tiles", (100, 200), 600)
    site = _building(grid)
    start = from_layout(site, "TR 1")
    # The first whole tile starts at x = 4300 and y = 2000: 7 tiles along and 3 down.
    assert to_text(start.plan).splitlines()[1] == (
        "tiles 600 mm x 600 mm, AH04 at 300 mm from west wall, 500 mm from north wall")  # fmt: skip
    assert grid.location(4300, 2000) == "AH04"
    plan = from_text(to_text(start.plan) + "\nbox B1, 500 mm x 500 mm\n"
                     "  left aligned with tile AJ west\n"
                     "  rear aligned with tile 05 north")  # fmt: skip
    box = to_layout(plan, start, site).layout.floor.keepouts[0]
    assert grid.point("AJ05") == box.outline[0]


def test_what_stands_on_the_buildings_tiles_follows_them_to_the_next_issue():
    start = from_layout(_building(Grid("Floor tiles", (100, 200), 600)), "TR 1")
    plan = from_text(to_text(start.plan) + "\nbox B1, 500 mm x 500 mm\n"
                     "  left aligned with tile AJ west\n  rear 0 in from north wall")  # fmt: skip
    issue = next_issue(plan, start, _building(Grid("Floor tiles", (0, 200), 600)))
    assert positions(plan)["B1"][0] - positions(issue.plan)["B1"][0] == pytest.approx(100)
    gone = next_issue(plan, start, _building())
    assert gone.plan.tiles == plan.tiles, "the plan goes on with the tiles it has"


@pytest.mark.parametrize(
    ("grid", "why"),
    [
        (RowTiles("Floor tiles", (0, 0), 600), "not named by column and row"),
        (Grid("Floor tiles", (9000, 0), 600), "no tile of them starts in the room"),
        (Grid("Planning grid", (0, 0), 50), "can't be a room plan's tiles"),
    ],
)
def test_tiles_a_plan_cannot_hold_are_left_out_and_said(grid, why):
    start = from_layout(_building(grid), "TR 1")
    assert start.plan.tiles is None
    assert why in start.left_out[0]


def test_tiles_laid_in_the_plan_stay_there():
    site = _building()
    start = from_layout(site, "TR 1")
    done = to_layout(lay_tiles(start.plan, "600 mm x 600 mm"), start, site)
    assert done.layout.floor.tiles is None
    assert "floor tiles are different" in done.left_out[0]
