"""spaces.placing: positions said as statements, the rules on them, and the inferences."""

import pytest

from ictdesign.spaces import placing
from ictdesign.spaces.placing import PlanError, check, edit, from_text, infer, positions, to_text

IN = 25.4
PLAN = """\
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from east wall, swings in, hinge east
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  rear 36 in from north wall
  left 24 in from west wall
rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 6 in from R1 right
  front aligned with R1 front
panel LP-1, 20 in x 6 in, facing west, clearance nec-110-26-150v
  rear 0 in from east wall
  center 36 in from north wall
keep R1 front 60 in from south wall"""


@pytest.fixture
def plan():
    return from_text(PLAN)


def test_positions_match_a_hand_calculation(plan):
    # A generic 2-post rack is 520 x 380 mm.
    at = positions(plan)
    assert at["R1"] == pytest.approx((24 * IN, 36 * IN, 24 * IN + 520, 36 * IN + 380))
    assert at["R2"][0] == pytest.approx(24 * IN + 520 + 6 * IN)
    assert at["LP-1"] == pytest.approx((138 * IN, 26 * IN, 144 * IN, 46 * IN))
    assert check(plan) == []


def test_the_text_reads_back_the_same(plan):
    assert to_text(plan) == PLAN
    metric = placing.place(plan, "R1", ["left 612.7 mm from west wall"])
    assert positions(from_text(to_text(metric))) == positions(metric)


def test_a_statement_stays_true_when_what_it_refers_to_moves(plan):
    now = positions(edit(plan, [{"op": "place", "name": "R1", "at": "rear 30 in from north wall"}]))
    assert now["R2"][1] == now["R1"][1] == pytest.approx(30 * IN)


@pytest.mark.parametrize(
    ("facing", "sides"),
    [("south", "WE"), ("north", "EW"), ("east", "SN"), ("west", "NS")],
)
def test_left_and_right_are_as_seen_from_the_front(facing, sides):
    walls = {"N": "north", "S": "south", "E": "east", "W": "west"}
    ns = facing in ("north", "south")
    other = "front 5 ft from " + ("south" if ns else "east") + " wall"
    for edge, side in zip(("left", "right"), sides, strict=True):
        p = from_text(
            f"room A, 12 ft x 12 ft\nbox B, 30 in x 10 in, facing {facing}\n"
            f"  {edge} 0 in from {walls[side]} wall\n  {other}"
        )
        x0, y0, x1, y1 = positions(p)["B"]
        edge_at = {"N": y0, "S": 144 * IN - y1, "W": x0, "E": 144 * IN - x1}[side]
        assert edge_at == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("facing", ["south", "north", "east", "west"])
def test_the_clear_space_is_in_front_whichever_way_it_faces(facing):
    side = facing
    p = from_text(
        f"room A, 12 ft x 12 ft\nbox B, 30 in x 10 in, facing {facing}, clearance front 36 in\n"
        f"  front 30 in from {side} wall\n  center aligned with room center"
    )
    [problem] = check(p)
    assert problem.message == (
        f"B has 30 in clear at its front, up to the {side} wall: 6 in short of the 36 in clearance."
    )
    assert problem.warning


def test_nec_working_space_is_an_error_and_names_what_is_in_it(plan):
    # The rack's right side, 24 in off the panel's front.
    p = placing.add(
        plan, "rack R3, generic-2-post-45u", ["right 24 in from LP-1 front",
                                              "front aligned with R1 front"])  # fmt: skip
    [problem] = check(p)
    assert (problem.kind, problem.severity, problem.refs) == ("clearance", "error", ("LP-1",))
    assert "up to R3" in problem.message
    assert "110.26" in problem.source


def test_overlap_door_wall_and_kept_distance(plan):
    p = edit(plan, [
        {"op": "place", "name": "R2", "at": ["right 20 in from east wall",
                                             "front 10 in from south wall"]},
        {"op": "place", "name": "R1", "at": "front 50 in from south wall"},
        {"op": "add", "line": "box B, 10 in x 10 in", "at": ["left 20 in from west wall",
                                                            "front 55 in from south wall"]},
    ])  # fmt: skip
    kinds = {(x.kind, x.refs) for x in check(p)}
    assert {("door", ("R2", "D1")), ("overlap", ("R1", "B")), ("keep", ("R1",))} <= kinds
    out = placing.place(plan, "R2", ["left 13 ft from west wall"])
    assert "through the east wall" in " ".join(x.message for x in check(out))


def test_a_door_that_swings_out_needs_no_floor(plan):
    text = to_text(placing.place(plan, "R2", ["right 20 in from east wall",
                                              "front 10 in from south wall"]))  # fmt: skip
    assert any(p.kind == "door" for p in check(from_text(text)))
    out = from_text(text.replace("swings in", "swings out"))
    assert not any(p.kind == "door" for p in check(out))


def test_edits_make_one_revision_or_nothing(plan):
    assert edit(plan, [{"op": "unkeep", "text": "R1 front 60 in from south wall"},
                       {"op": "repeat", "name": "R2", "count": 1, "gap": "6 in"}]
                ).revision == 2  # fmt: skip
    with pytest.raises(PlanError, match="no item “R9”"):
        edit(plan, [{"op": "remove", "name": "R2"}, {"op": "remove", "name": "R9"}])
    with pytest.raises(PlanError, match="wrong or missing"):
        edit(plan, [{"op": "remove", "nmae": "R2"}])


def test_removing_a_rack_leaves_the_others_where_they_were(plan):
    p = placing.remove(plan, "R1")
    assert positions(p)["R2"] == pytest.approx(positions(plan)["R2"])
    assert p.rules == ()


def test_repeat_makes_a_row(plan):
    at = positions(placing.repeat(plan, "R2", 2, gap="6 in"))
    pitch = 520 + 6 * IN
    assert [round(at[f"R{n}"][0], 3) for n in range(1, 5)] == [
        round(24 * IN + pitch * n, 3) for n in range(4)
    ]


@pytest.mark.parametrize(
    ("at", "why"),
    [
        (["left 6 in from R2 right"], "circle"),
        (["front 6 in from R9 front"], "R9"),
        (["left 6 in from north wall"], "not on that side"),
        (["left 6 in from west wall", "right 6 in from east wall"], "same way"),
        (["left near R2"], "should read"),
        (["left -6 in from west wall"], "not a length"),
        (["top 6 in from west wall"], "start with an edge"),
    ],
)
def test_a_statement_that_cannot_work_says_why(plan, at, why):
    with pytest.raises(PlanError, match=why):
        placing.place(plan, "R1", at)


def test_same_way_faces_need_aligned_with(plan):
    with pytest.raises(PlanError, match="which way"):
        placing.place(plan, "R2", ["front 6 in from R1 front"])


@pytest.mark.parametrize(
    "text",
    ["", "rack R1, x", "room A, 12 ft", "room A, 0 in x 3 ft", "room A, 3 ft x 3 ft\nsofa B",
     "room A, 9 ft x 9 ft\nrack R1, no-such-rack\n  left 0 in from west wall",
     "room A, 9 ft x 9 ft\nbox B, 3 in x 3 in\n  left 0 in from west wall",
     "room A, 9 ft x 9 ft\nbox B, 3 in x 3 in, clearance nothing",
     "room A, 9 ft x 9 ft\ndoor D, south wall, 3 ft, 1 ft from north wall"],
)  # fmt: skip
def test_bad_text_is_refused(text):
    with pytest.raises(PlanError):
        from_text(text)


def test_every_inference_is_a_statement_that_puts_it_there(plan):
    for axis, choices in enumerate(infer(plan, "R2", 1500, 1000)):
        assert choices
        for c in choices:
            assert positions(placing.place(plan, "R2", [c.statement]))["R2"][axis] == (
                pytest.approx(c.at_mm, abs=0.001)
            )


def test_inferences_never_use_what_depends_on_the_item(plan):
    x, y = infer(plan, "R1", 600, 900)
    assert not any("R2" in c.statement for c in x + y)


def test_snap_takes_the_nearest_inference_or_a_whole_inch(plan):
    x, y = placing.snap(plan, "R2", 1290, 925)
    assert (x.statement, y.statement) == ("left 6 in from R1 right", "front aligned with R1 front")
    x, _ = placing.snap(plan, "R2", 1650, 925, reach_mm=5)
    assert x.statement == "right 59 in from east wall"
    x, y = placing.snap(plan, "R2", -5000, 99999)
    assert (x.statement, y.statement) == ("left 0 in from west wall", "front 0 in from south wall")


def test_the_drawing_names_each_item(plan):
    ids = {getattr(i, "meta", None) and i.meta.id for i in placing.drawing(plan).items}
    assert {"item-R1", "item-R2", "item-LP-1"} <= ids


def test_compare_says_what_moved_and_what_got_tighter(plan):
    after = placing.place(plan, "R1", ["rear 18 in from north wall"])
    c = placing.compare(plan, after)
    said = [(x.kind, x.item) for x in c.changes]
    assert said[:2] == [("moved", "R1"), ("moved", "R2")]
    assert "following R1" in c.changes[1].message
    tight = [x for x in c.changes if x.kind == "tighter"]
    assert {x.item for x in tight} == {"R1", "R2"}
    assert tight[0].after_mm == pytest.approx(18 * 25.4)
    assert "It needs 24 in" in tight[0].message
    assert len(c.new) == 2
    assert c.fixed == ()
    back = placing.compare(after, plan)
    assert (len(back.new), len(back.fixed)) == (0, 2)


def test_compare_shows_a_rule_loosened_to_pass(plan):
    tight = placing.place(plan, "R1", ["rear 18 in from north wall"])
    passed = placing.place(tight, "R1", clearance="front 36 in, rear 18 in")
    c = placing.compare(tight, passed)
    assert [x.kind for x in c.changes] == ["rule"]
    assert "from front 36 in, rear 24 in to front 36 in, rear 18 in" in c.changes[0].message
    kept = placing.keep(plan, "R1 left 20 in from west wall")
    lower = placing.keep(kept, "R1 left 10 in from west wall")
    assert (
        "becomes “R1 left 10 in from west wall”" in placing.compare(kept, lower).changes[0].message
    )
    assert "is dropped" in placing.compare(kept, plan).changes[0].message
    assert "is added" in placing.compare(plan, kept).changes[0].message


def test_compare_sees_a_relationship_lost_where_nothing_moved(plan):
    left = positions(plan)["R2"][0]
    after = placing.place(plan, "R2", [f"left {left} mm from west wall"])
    c = placing.compare(plan, after)
    assert [x.kind for x in c.changes] == ["placed"]
    assert "It was left 6 in from R1 right" in c.changes[0].message


def test_compare_added_removed_and_turned(plan):
    after = placing.remove(placing.repeat(plan, "R2", 1), "LP-1")
    kinds = {x.item: x.kind for x in placing.compare(plan, after).changes}
    assert (kinds["R3"], kinds["LP-1"]) == ("added", "removed")
    turned = placing.place(
        plan, "LP-1", ["rear 0 in from north wall", "right 0 in from west wall"], facing="south"
    )
    assert [x.message for x in placing.compare(plan, turned).changes if x.kind == "turned"] == [
        "LP-1 turns from facing west to south."
    ]
    assert placing.compare(plan, plan).changes == ()


def test_a_problem_that_stays_is_neither_new_nor_fixed(plan):
    tight = placing.place(plan, "R1", ["rear 18 in from north wall"])
    tighter = placing.place(tight, "R1", ["rear 12 in from north wall"])
    c = placing.compare(tight, tighter)
    assert (c.new, c.fixed, len(c.remain)) == ((), (), 2)


def test_the_drawing_shows_where_things_were(plan):
    after = placing.remove(placing.repeat(placing.place(
        plan, "R1", ["rear 24 in from north wall"]), "R2", 1), "LP-1")  # fmt: skip
    titles = {getattr(i, "title", None) for i in placing.drawing(after, was=plan).items}
    assert {"R1 was here", "R2 was here", "LP-1 removed", "R3 is new"} <= titles
    same = placing.drawing(plan, was=plan)
    assert len(same.items) == len(placing.drawing(plan).items)
