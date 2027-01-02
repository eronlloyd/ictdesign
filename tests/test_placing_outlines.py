"""spaces.placing: rooms that aren't rectangles, with numbered walls."""

import pytest

from ictdesign import serialize
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.firestop import RatedBarrier
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
from ictdesign.spaces.placing import (
    PlanError,
    add,
    check,
    compare,
    drawing,
    from_text,
    guide,
    keep,
    place,
    positions,
    pull,
    rate,
    remove,
    set_aside,
    snap,
    targets,
    to_text,
)
from ictdesign.spaces.placing_layout import from_layout, next_issue, to_layout

IN = 25.4
# 16 ft x 12 ft, less 6 ft x 5 ft in the southeast, whose inner corner is cut off at 45 degrees.
TEXT = """\
room TR-1, 16 ft x 12 ft
outline 0 in x 0 in, 16 ft x 0 in, 16 ft x 84 in, 10 ft x 84 in, 10 ft x 108 in, 84 in x 12 ft, \
0 in x 12 ft
door D1, wall 5, 32 in, 6 in from west end, swings in, hinge west
door D2, north wall, 36 in, 12 in from east wall, swings out, hinge east
fire-rated wall 3, 1 h, because there is a stair behind it
guide G1, 12 in from wall 4
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  rear 24 in from north wall
  left 30 in from west wall
rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  front 36 in from wall 3
  right 0 in from east wall"""
BOX = "box B1, 24 in x 24 in, facing south"


@pytest.fixture
def plan():
    return from_text(TEXT)


def test_the_text_and_the_record_read_back_the_same(plan):
    assert to_text(plan) == TEXT
    assert serialize.loads(serialize.dumps(plan)) == plan


def test_things_are_placed_from_numbered_walls(plan):
    _, _, x1, y1 = positions(plan)["R2"]
    assert (x1, y1) == pytest.approx((192 * IN, 48 * IN))
    assert check(plan) == []


def test_a_wall_in_the_way_is_named_with_how_far_through_it_is(plan):
    two = add(plan, BOX, ["rear 80 in from north wall", "right 0 in from east wall"])
    assert "B1 is 20 in through wall 3." in [p.message for p in check(two)]
    # At the inner corner, 2 in past one wall and 20 in past the other: 2 in is enough.
    corner = add(plan, BOX, ["rear 80 in from north wall", "right 70 in from east wall"])
    assert "B1 is 2 in through wall 4." in [p.message for p in check(corner)]


def test_a_slanted_wall_is_checked_too(plan):
    # Its southeast corner is at 106 in, 132 in: 22 in past the 45 degree wall each way.
    near = add(plan, BOX, ["front 12 in from south wall", "right 86 in from east wall"])
    assert [p.message for p in check(near)][:2] == [
        "B1 is 7 1/16 in through wall 5.",
        "B1 is in the swing of D1.",
    ]


def test_outside_the_room_is_said_once(plan):
    out = add(plan, BOX, ["front 2 in from south wall", "right 2 in from east wall"])
    assert [p.message for p in check(out)] == ["B1 is outside the room."]
    because = place(out, "B1", ["right 2 in from east wall, because it is next door"])
    assert set_aside(because)[0].reason == "it is next door"


def test_a_clearance_ends_at_the_nearest_wall_in_front(plan):
    near = place(plan, "R2", ["front 30 in from wall 3"])
    assert [p.message for p in check(near)] == [
        "R2 has 30 in clear at its front, up to wall 3: 6 in short of the 36 in clearance."
    ]
    said = [c.message for c in compare(plan, near).changes]
    assert "R2 front has 30 in clear, down from 36 in. It needs 36 in." in said
    # In front of the slanted wall, the corner nearest to it counts.
    slant = place(plan, "R2", ["right 0 in from wall 4", "front 40 in from south wall"])
    assert "up to wall 5" in check(slant)[0].message


@pytest.mark.parametrize(
    ("outline", "why"),
    [
        ("0 in x 0 in, 10 ft x 0 in", "3 to 64 corners"),
        ("0 in x 0 in, 9 ft x 0 in, 9 ft x 9 ft, 0 in x 9 ft", "It is 108 in x 108 in"),
        ("0 in x 0 in, 10 ft x 10 ft, 10 ft x 0 in, 0 in x 10 ft", "cross"),
        ("0 in x 0 in, 0 in x 0 in, 10 ft x 0 in, 10 ft x 10 ft, 0 in x 10 ft", "twice in a row"),
        ("5 ft x 0 in, 10 ft x 5 ft, 5 ft x 10 ft, 0 in x 5 ft", "Turn it square"),
        ("0 in, 10 ft x 0 in, 10 ft x 10 ft", "two lengths"),
    ],
)
def test_an_outline_that_is_no_room_is_refused(outline, why):
    with pytest.raises(PlanError, match=why):
        from_text(f"room A, 10 ft x 10 ft\noutline {outline}")


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ("front 0 in from wall 5", "at an angle"),
        ("front 0 in from wall 9", "has 7 walls"),
        ("left 0 in from wall 3", "not on that side"),
    ],
)
def test_a_wall_that_cannot_be_measured_from_is_refused(plan, said, why):
    with pytest.raises(PlanError, match=why):
        place(plan, "R1", [said])


def test_a_rectangles_walls_go_by_their_side():
    with pytest.raises(PlanError, match="is a rectangle"):
        from_text("room A, 10 ft x 10 ft\nguide G1, 2 ft from wall 1")


U = """room U, 12 ft x 10 ft
outline 0 in x 0 in, 4 ft x 0 in, 4 ft x 4 ft, 8 ft x 4 ft, 8 ft x 0 in, 12 ft x 0 in, \
12 ft x 10 ft, 0 in x 10 ft"""


def test_two_walls_on_one_side_are_told_apart_where_it_matters():
    plan = from_text(f"{U}\n{BOX}\n  rear 0 in from north wall\n  left 0 in from west wall")
    assert check(plan) == [], "both are on one line, so either gives the same place"
    with pytest.raises(PlanError, match=r"more than one north wall\. Say which: wall 1 and wall 5"):
        rate(plan, "north", 1)
    assert rate(plan, "wall 5", 1).fire_ratings[0].wall == "wall 5"


def test_a_room_with_no_straight_wall_on_a_side_says_so():
    with pytest.raises(PlanError, match="no straight wall all the way north"):
        from_text("room A, 10 ft x 10 ft\noutline 5 ft x 0 in, 10 ft x 5 ft, 10 ft x 10 ft, "
                  "0 in x 10 ft\nguide G1, 1 ft from north wall")  # fmt: skip


def test_dragging_stops_at_the_walls_that_face_it(plan):
    x, y = snap(plan, "R2", 192 * IN - 520 - 9, 84 * IN - 380 + 9)
    assert (x.statement, y.statement) == ("right 0 in from east wall", "front 0 in from wall 3")
    near = next(t for t in targets(plan, "R1") if t.statement == "front 0 in from wall 3")
    assert near.across_mm == pytest.approx((120 * IN, 192 * IN))
    # Away from any, it is measured from a wall it is beside.
    x, y = snap(plan, "R2", 130 * IN, 50 * IN)
    assert y.statement == "front 19 in from wall 3"


def test_a_guide_is_pulled_from_a_numbered_wall(plan):
    got = pull(plan, (150 * IN, 83 * IN), (150 * IN, 60 * IN))
    assert str(got) == "24 in from wall 3"
    assert "G2" in to_text(guide(plan, f"{got.name}, {got}"))


def test_what_followed_something_removed_stays_by_a_wall_beside_it(plan):
    two = add(plan, BOX, ["front 30 in from R2 rear", "right aligned with R2 right"])
    at = positions(two)["B1"]
    after = remove(keep(two, "R2 front 20 in from wall 3"), "R2")
    assert positions(after)["B1"] == pytest.approx(at)
    assert after.rules == ()


def test_the_drawing_has_every_wall_and_its_number(plan):
    svg = to_svg(drawing(plan))
    assert all(f">wall {n}<" in svg for n in range(1, 8))
    assert "wall 3 · 1 h fire rated" in svg


# --- from and to a building ----------------------------------------------------------------

L_ROOM = ((6000, 2000), (12000, 2000), (12000, 5000), (9000, 5000), (9000, 7000), (6000, 7000))


def site(*keepouts, outline=L_ROOM, **more):
    room = Space("telecommunications-room", "TR 1", outline)
    return Layout(
        Floor("Level 1", rect(0, 0, 20000, 9000), keepouts=list(keepouts)), [room], **more
    )


DOOR = Keepout("D1", rect(9000, 5500, 150, 914.4), "door")


def test_a_room_of_a_building_keeps_its_shape():
    lay = site(
        DOOR,
        Keepout("C1", rect(8600, 6600, 400, 400), "column"),
        Keepout("C9", rect(10000, 6000, 400, 400), "column"),
        barriers=[RatedBarrier("W3", ((9000, 5050), (12000, 5050)), 1.0)],
    )
    start = from_layout(lay, "TR 1")
    assert to_text(start.plan).splitlines() == [
        "room TR-1, 6000 mm x 5000 mm",
        "outline 0 in x 0 in, 6000 mm x 0 in, 6000 mm x 3000 mm, 3000 mm x 3000 mm, "
        "3000 mm x 5000 mm, 0 in x 5000 mm",
        "door D1, wall 4, 36 in, 500 mm from north end, swings in, hinge north",
        "fire-rated wall 3, 1 h, because W3 in the building's model",
        "box C1, 400 mm x 400 mm, facing south",
        "  right 0 in from wall 4",
        "  front 0 in from south wall",
        "lock C1, because it is a column in the building's model",
    ]
    assert start.left_out == (), "C9 is outside the room, in the corner it doesn't have"
    plan = add(start.plan, BOX, ["front 100 mm from wall 3", "right 0 in from east wall"])
    placed = to_layout(plan, start, lay)
    assert placed.new == ("B1",)
    assert placed.layout.floor.keepouts[-1].outline[2] == pytest.approx((12000, 4900))


def test_points_in_the_middle_of_a_wall_are_not_corners():
    more = (*L_ROOM[:1], (8000, 2000), *L_ROOM[1:])
    assert len(from_layout(site(outline=more[::-1]), "TR 1").plan.outline) == 6
    square = ((6000, 2000), (8000, 2000), (9000, 2000), (9000, 5000), (6000, 5000))
    assert from_layout(site(outline=square), "TR 1").plan.outline == ()


def test_the_next_issue_may_number_the_walls_another_way():
    start = from_layout(site(DOOR), "TR 1")
    plan = add(start.plan, BOX, ["front 100 mm from wall 3", "right 50 mm from east wall"])
    plan = keep(plan, "B1 front 50 mm from wall 3")
    plan = guide(rate(plan, "wall 3", 2), "G1, 300 mm from wall 4")
    # The northeast corner is cut off too, so that wall 3 is wall 5 now.
    cut = ((6000, 2000), (11000, 2000), (11000, 2500), (12000, 2500), (12000, 5000),
           (9000, 5000), (9000, 7000), (6000, 7000))  # fmt: skip
    issue = next_issue(plan, start, site(DOOR, outline=cut))
    assert str(issue.plan.item("B1").at[0]) == "front 100 mm from wall 5"
    assert positions(issue.plan)["B1"] == pytest.approx(positions(plan)["B1"])
    assert str(issue.plan.rules[0]) == "B1 front 50 mm from wall 5"
    assert [f.wall for f in issue.plan.fire_ratings] == ["wall 5"]
    assert issue.plan.doors[0].wall == "wall 6"
    assert str(issue.plan.guides[0]) == "300 mm from wall 6"
    assert issue.notes == ()
    assert issue.comparison.changes[0].message.startswith("The room's outline now goes by 0 in x")


def test_what_stood_by_a_wall_that_is_gone_stays_where_it_was():
    start = from_layout(site(DOOR), "TR 1")
    plan = add(start.plan, BOX, ["right 100 mm from wall 4", "front 0 in from south wall"])
    plan = keep(plan, "B1 right 50 mm from wall 4")
    wide = ((6000, 2000), (12000, 2000), (12000, 5000), (9000, 7000), (6000, 7000))
    issue = next_issue(plan, start, site(outline=wide))
    assert positions(issue.plan)["B1"] == pytest.approx(positions(plan)["B1"])
    assert issue.plan.rules == (), "the only wall that faces that way now is the east wall"
