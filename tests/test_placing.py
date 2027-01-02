"""spaces.placing: positions said as statements, the rules on them, and the inferences."""

import pytest

from ictdesign import problems
from ictdesign.draw.svg import to_svg
from ictdesign.spaces import placing
from ictdesign.spaces.placing import (
    PlanError,
    check,
    compare,
    drawing,
    edit,
    from_text,
    infer,
    positions,
    rate,
    to_text,
)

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
    assert [x.kind for x in c.changes] == ["relaxed"]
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


def test_the_drawing_gives_the_size_of_each_item_and_door(plan):
    texts = {getattr(i, "text", "") for i in placing.drawing(plan).items}
    # A generic 2-post rack is 520 x 380 mm.
    assert {"D1, 36 in", "20 1/2 x 14 15/16 in", "20 x 6 in"} <= texts


def test_the_drawing_shows_where_things_were(plan):
    after = placing.remove(placing.repeat(placing.place(
        plan, "R1", ["rear 24 in from north wall"]), "R2", 1), "LP-1")  # fmt: skip
    titles = {getattr(i, "title", None) for i in placing.drawing(after, was=plan).items}
    assert {"R1 was here", "R2 was here", "LP-1 removed", "R3 is new"} <= titles
    same = placing.drawing(plan, was=plan)
    assert len(same.items) == len(placing.drawing(plan).items)


REASONS = """\
room TR-1, 12 ft x 10 ft
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 18 in, because the wall, a \
shaft, can't move
  left 24 in from west wall, because RFI #12 says so
  rear 18 in from north wall
keep R1 front 48 in from south wall, because the lift needs it
dropped R1 left 30 in from west wall, because the pipe was removed"""


def test_reasons_are_kept_in_the_text(plan):
    p = from_text(REASONS)
    assert to_text(p) == REASONS
    assert p.items[0].reason == "the wall, a shaft, can't move"
    assert p.items[0].at[0].reason == "RFI #12 says so"
    assert placing.check(p) == []
    noted = from_text(REASONS + "  # not part of the reason")
    assert noted == p


def test_reasons_are_on_the_drawing():
    text = "\n".join(getattr(i, "text", "") for i in placing.drawing(from_text(REASONS)).items)
    assert "Reasons" in text
    assert "Dropped R1 left 30 in from west wall" in text


def test_a_reason_goes_when_what_it_explains_changes():
    p = from_text(REASONS)
    p = placing.place(p, "R1", clearance="front 36 in, rear 12 in")
    p = placing.place(p, "R1", ["left 20 in from west wall"])
    assert (p.items[0].reason, p.items[0].at[0].reason) == ("", "")
    p = placing.place(p, "R1", ["left 21 in from west wall"], reason="room for a manager")
    assert p.items[0].at[0].reason == "room for a manager"


def test_dropping_a_rule_with_a_reason_remembers_it(plan):
    rule = str(plan.rules[0])
    assert placing.unkeep(plan, rule).dropped == ()
    p = placing.unkeep(plan, rule, reason="the lift is gone")
    assert (p.rules, len(p.dropped)) == ((), 1)
    assert [(c.kind, c.reason) for c in placing.compare(plan, p).changes] == [
        ("relaxed", "the lift is gone")
    ]
    assert placing.unkeep(p, rule).dropped == ()  # forget it
    assert placing.keep(p, rule).dropped == ()  # or ask for it again


def test_a_stricter_rule_is_not_relaxed(plan):
    kept = placing.keep(plan, "R1 left 10 in from west wall")
    more = placing.keep(kept, "R1 left 20 in from west wall")
    assert placing.compare(kept, more).changes[0].kind == "rule"
    gone = placing.compare(plan, placing.remove(plan, "R1"))
    assert "relaxed" not in {c.kind for c in gone.changes}


def test_explain_gives_a_reason_only_where_one_is_missing(plan):
    after = placing.edit(plan, [
        {"op": "place", "name": "R1", "clearance": "front 30 in, rear 24 in"},
        {"op": "place", "name": "R2", "clearance": "front 30 in, rear 24 in", "reason": "mine"},
        {"op": "unkeep", "text": str(plan.rules[0])},
    ])  # fmt: skip
    said = placing.explain(plan, after, "One rack is shallow.")
    assert [i.reason for i in said.items] == ["One rack is shallow", "mine", ""]
    assert said.dropped[0].statement.reason == "One rack is shallow"
    assert said.revision == after.revision
    assert all(c.reason for c in placing.compare(plan, said).changes if c.kind == "relaxed")
    assert placing.explain(plan, after, " ") == after


def test_a_long_reason_is_refused(plan):
    with pytest.raises(PlanError, match="under 300"):
        placing.keep(plan, "R1 left 10 in from west wall", reason="x" * 301)


GUIDED = """\
room TR-1, 12 ft x 10 ft
guide G1, 42 in from north wall, because the tray runs along it
guide G2, 24 in from west wall
guide G3, 24 in south of G1
guide G4, 6 in from R1 right
rack R1, generic-2-post-45u, facing south
  left 0 in from G2
  front aligned with G1
rack R2, generic-2-post-45u, facing north
  right aligned with G4
  front 6 in from G3
lock G2, because it is the edge of a tile"""


@pytest.fixture
def guided():
    return from_text(GUIDED)


def test_guides_place_items_and_follow_them(guided):
    assert to_text(guided) == GUIDED
    x0, _, x1, y1 = positions(guided)["R1"]
    assert (x0, y1) == pytest.approx((24 * 25.4, 42 * 25.4))
    b = positions(guided)["R2"]
    # Facing north, its right, as seen from the front, is on the west.
    assert b[0] == pytest.approx(x1 + 6 * 25.4)
    assert b[1] == pytest.approx((42 + 24 + 6) * 25.4)  # its front looks north, at the guide
    moved = placing.guide(guided, "G1, 48 in from north wall")
    assert positions(moved)["R1"][3] == pytest.approx(48 * 25.4)
    assert positions(moved)["R2"][1] == pytest.approx((48 + 24 + 6) * 25.4)
    assert moved.guides[0].at.reason == "the tray runs along it"
    said = [c.message for c in placing.compare(guided, moved).changes]
    assert "R1 moves 6 in south, following G1." in said
    assert "Guide G3 moves 6 in south." in said


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("G1, 24 in south of G3", "itself"),
        ("G5, 24 in east of G1", "other way"),
        ("G5, 24 in from G1", "which way"),
        ("G5, 24 in from R1 center", "which way"),
        ("G5, 24 in south of R1", "no guide"),
        ("G5, aligned with room", "both ways"),
        ("G5, 40 ft from north wall", "outside"),
        ("G5, somewhere", "should read"),
        ("R1, 24 in from north wall", "twice"),
    ],
)
def test_a_guide_that_cannot_work_says_why(guided, line, why):
    with pytest.raises(PlanError, match=why):
        placing.guide(guided, line)


def test_items_cannot_go_round_in_a_circle_through_a_guide(guided):
    with pytest.raises(PlanError, match="circle"):
        placing.place(guided, "R1", ["right 2 in from G4"])
    x, _ = infer(guided, "R1", 600, 700)
    assert "left aligned with G4" not in {c.statement for c in x}


def test_a_dropped_item_stops_on_a_guide(guided):
    y = placing.snap(guided, "R2", 2000, 48 * 25.4 + 20 - 6 * 25.4)[1]
    assert y.statement == "front aligned with G1"
    assert y.why == "on guide G1"


def test_an_item_names_its_edge(guided):
    with pytest.raises(PlanError, match="give its edge"):
        placing.place(guided, "R2", ["front aligned with R1"])


def test_removing_a_guide_leaves_things_where_they_are(guided):
    before = positions(guided)
    after = placing.remove(guided, "G1")
    assert positions(after) == {n: pytest.approx(b) for n, b in before.items()}
    assert "66 in from south wall" not in to_text(after)
    assert "guide G3, 54 in from south wall" in to_text(after)


def test_a_rule_can_be_kept_from_a_guide(guided):
    p = placing.keep(guided, "R2 front 12 in from G3")
    assert "R2 front is 6 in from G3" in check(p)[0].message


def test_a_lock_holds_against_every_way_to_move(guided):
    with pytest.raises(PlanError, match="G2 is locked, and this would move it"):
        placing.guide(guided, "G2, 30 in from west wall")
    with pytest.raises(PlanError, match="remove"):
        placing.remove(guided, "G2")
    p = placing.lock(guided, "R2")
    for change in (
        {"op": "place", "name": "R2", "at": "front 7 in from G3"},
        {"op": "guide", "text": "G1, 48 in from north wall"},
        {"op": "place", "name": "R2", "clearance": "front 36 in"},
        {"op": "remove", "name": "R2"},
    ):
        with pytest.raises(PlanError, match="R2 is locked"):
            placing.edit(p, [change])
    assert placing.unlock(p, "R2").locks == guided.locks
    with pytest.raises(PlanError, match="not locked"):
        placing.unlock(guided, "R1")
    with pytest.raises(PlanError, match="to lock"):
        placing.lock(guided, "R9")


def test_getting_round_a_lock_shows(guided):
    p = placing.lock(guided, "R1")
    after = placing.edit(p, [
        {"op": "unlock", "name": "R1"},
        {"op": "place", "name": "R1", "at": "left 3 in from G2"},
        {"op": "lock", "name": "R1"},
    ])  # fmt: skip
    said = {(c.kind, c.message) for c in placing.compare(p, after).changes}
    assert ("relaxed", "R1 was locked, and is moved.") in said
    gone = placing.compare(p, placing.unlock(p, "R1")).changes
    assert [(c.kind, c.message) for c in gone] == [("relaxed", "R1 is no longer locked.")]


def test_pull_reads_a_drag_as_a_guide(guided):
    x0, y0, x1, y1 = positions(guided)["R1"]
    at = (x1 + 5, (y0 + y1) / 2)
    assert str(placing.pull(guided, at, (at[0] + 300, 0))) == "12 in from R1 right"
    assert str(placing.pull(guided, at, (x0, 0))) == "aligned with R1 right"
    wall = placing.pull(guided, (2000, 10), (2500, 910))
    assert (wall.name, str(wall)) == ("G5", "36 in from north wall")
    assert str(placing.pull(guided, (2000, 10), (0, 99999))) == "10 ft from north wall"
    g3 = placing.pull(guided, (0, 0), (0, (42 - 10) * 25.4), name="G3")
    assert str(g3) == "10 in north of G1"
    g1 = placing.pull(guided, (0, 0), (0, 50 * 25.4 + 3), name="G1")
    assert (str(g1), g1.at.reason) == ("50 in from north wall", "the tray runs along it")
    placing.guide(guided, f"{wall.name}, {wall}")


def test_guides_and_locks_are_on_the_drawing(guided):
    metas = {i.meta.id: dict(i.meta.data) for i in placing.drawing(guided).items
             if getattr(i, "meta", None)}  # fmt: skip
    assert metas["guide-G2"]["locked"] == "yes"
    assert metas["guide-G1"]["runs"] == "east-west"


def test_rename_changes_the_name_everywhere_and_nothing_else():
    plan = placing.from_text("""
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from east wall
guide G1, 6 in from R1 right
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 24 in from west wall
  rear 36 in from north wall
rack R2, generic-2-post-45u, facing south
  left 0 in from G1
  front aligned with R1 front
keep R1 front 40 in from south wall, because a cart passes
""")
    after = placing.rename(plan, "R1", "S1")
    assert placing.to_text(after) == placing.to_text(plan).replace("R1", "S1")
    assert [i.name for i in after.items] == ["S1", "R2"]
    c = placing.compare(plan, after)
    assert [(x.kind, x.message) for x in c.changes] == [("renamed", "R1 is now named S1.")]
    assert not c.new and not c.fixed
    assert "S1, was R1" in to_svg(placing.drawing(after, was=plan))

    after = placing.edit(plan, [{"op": "rename", "name": "G1", "to": "aisle"},
                                {"op": "rename", "name": "D1", "to": "D9"}])  # fmt: skip
    assert after.items[1].at[0].to == "aisle"
    assert after.doors[0].name == "D9"
    for name, to in (("R9", "S1"), ("R1", "R2"), ("R1", "two words")):
        with pytest.raises(placing.PlanError):
            placing.rename(plan, name, to)
    with pytest.raises(placing.PlanError, match="locked"):
        placing.rename(placing.lock(plan, "R1"), "R1", "S1")


def test_a_rename_does_not_hide_a_looser_rule():
    plan = placing.from_text("""
room TR-1, 12 ft x 10 ft
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 24 in from west wall
  rear 36 in from north wall
""")
    edits = [{"op": "rename", "name": "R1", "to": "S1"},
             {"op": "place", "name": "S1", "clearance": "front 36 in, rear 12 in"}]  # fmt: skip
    after = placing.edit(plan, edits)
    assert [c.kind for c in placing.compare(plan, after).changes][:2] == ["renamed", "relaxed"]
    assert placing.explain(plan, after, "front access").item("S1").reason == "front access"


def test_a_rack_beside_the_arc_of_a_door_is_clear():
    text = """
room TR-1, 12 ft x 10 ft
door D1, south wall, 36 in, 12 in from east wall, swings in, hinge east
rack R2, generic-2-post-45u, facing south
  right 46 in from east wall
  front {} in from south wall
"""
    # The hinge is 34 in east of the rack's near corner: 33 in up, that is 47 in for a 36 in leaf.
    assert not check(placing.from_text(text.format(33)))
    # 11 in up it is 35.7 in away, and the leaf reaches it.
    assert "swing of D1" in check(placing.from_text(text.format(11)))[0].message


def test_a_rated_wall_is_flagged_kept_as_text_and_compared():
    plan = from_text("room TR-1, 12 ft x 10 ft\ndoor D1, south wall, 36 in, 6 in from west wall")
    rated = rate(plan, "south", 1, reason="corridor")
    assert "fire-rated south wall, 1 h, because corridor" in to_text(rated)
    assert from_text(to_text(rated)).fire_ratings == rated.fire_ratings
    assert [c.message for c in compare(plan, rated).changes] == [
        "The south wall is fire rated for 1 h."
    ]
    two = edit(rated, [{"op": "rate", "wall": "south", "hours": 2}])
    assert [(c.kind, c.message) for c in compare(two, rated).changes] == [
        ("relaxed", "The south wall is fire rated for 1 h, not 2 h.")
    ]
    assert compare(rated, rate(rated, "south", 0)).changes[0].kind == "relaxed"
    band = [i for i in drawing(rated).items if getattr(i, "layer", "") == "spaces/fire-rated"]
    assert [round(i.x2 - i.x1) for i in band] == [152, 2591]  # each side of the door


@pytest.mark.parametrize(
    "line",
    ["fire-rated up wall, 1 h", "fire-rated north wall, 9 h", "fire-rated north wall",
     "fire-rated north wall, 1.2.3 h",
     "fire-rated north wall, 1 h\nfire-rated north wall, 2 h"],
)  # fmt: skip
def test_a_fire_rating_that_makes_no_sense_is_refused(line):
    with pytest.raises(PlanError):
        from_text(f"room TR-1, 12 ft x 10 ft\n{line}")


def test_a_rating_that_is_not_there_cant_be_taken_away():
    with pytest.raises(PlanError, match="no fire rating"):
        rate(from_text("room TR-1, 12 ft x 10 ft"), "north", 0)


R3 = "rack R3, generic-2-post-45u, facing south"


def near_the_panel(why: str = "") -> placing.RoomPlan:
    return placing.add(
        from_text(PLAN), R3, [f"right 30 in from LP-1 front{why}", "front aligned with R1 front"]
    )


def test_a_rule_set_aside_has_its_reason_and_a_code_requirement_its_approval():
    assert placing.set_aside(near_the_panel()) == []  # no reason: still to be solved
    one = placing.set_aside(near_the_panel(", because the conduits land here"))[0]
    assert (one.item, one.reason, one.requirement) == ("LP-1", "the conduits land here", True)
    assert one.needs_approval
    assert str(one).endswith("Kept because the conduits land here; not approved yet.")
    plan = near_the_panel(", because the conduits land here, approved by J. Ruiz, inspector")
    for p in (plan, from_text(to_text(plan))):  # it is kept in the plan's text
        one = placing.set_aside(p)[0]
        assert (one.reason, one.approved_by) == ("the conduits land here", "J. Ruiz, inspector")
        assert not one.needs_approval


def test_an_approval_can_come_later():
    plan = near_the_panel(", because the conduits land here")
    done = placing.edit(plan, [{"op": "approve", "name": "LP-1", "by": "J. Ruiz"}])
    assert placing.set_aside(done)[0].approved_by == "J. Ruiz"
    assert positions(done) == positions(plan)
    again = placing.approve(done, "LP-1", "P. Okafor.")  # in place of the first
    assert again.item("R3").at[0].reason == "the conduits land here, approved by P. Okafor"
    assert placing.approve(placing.lock(plan, "R3"), "LP-1", "J. Ruiz")  # it moves nothing


def test_an_approval_needs_a_name_and_something_to_approve():
    plan = near_the_panel(", because the conduits land here")
    with pytest.raises(PlanError, match="Say who"):
        placing.approve(plan, "LP-1", " ")
    with pytest.raises(PlanError, match="nothing to approve"):
        placing.approve(plan, "R1", "J. Ruiz")
    with pytest.raises(PlanError, match="nothing to approve"):
        placing.approve(near_the_panel(), "LP-1", "J. Ruiz")  # no reason yet


def test_a_reason_covers_what_follows_the_item_but_only_for_that_direction():
    plan = placing.place(
        near_the_panel(), "R1", ["rear 20 in from north wall, because the lift needs room"]
    )
    found = placing.set_aside(plan)
    # R3 is in line with R1 too, but R1's reason isn't why R3 stands in front of the panel.
    assert [(s.item, s.reason, s.requirement) for s in found] == [
        ("R1", "the lift needs room", False),
        ("R2", "the lift needs room", False),
    ]


def test_dropped_rules_and_set_clearances_are_listed_with_their_reasons():
    kept = placing.keep(from_text(PLAN), "R1 front 40 in from south wall")
    plan = placing.unkeep(kept, "R1 front 40 in from south wall", "no lift is used")
    plan = placing.place(plan, "R2", clearance="front 30 in", reason="it is shallow")
    assert [(s.item, s.rule, s.reason) for s in placing.set_aside(plan)] == [
        ("R1", "The rule to keep R1 front 40 in from south wall was dropped.", "no lift is used"),
        ("R2", "R2's clearance was set to front 30 in.", "it is shallow"),
    ]


def test_the_table_of_rules_set_aside_says_what_is_not_approved():
    plan = placing.place(
        near_the_panel(", because the conduits land here"),
        "R1",
        ["rear 20 in from north wall, because the lift needs room"],
    )
    rows = placing.set_aside_table(plan).rows
    assert [(r[0], r[-1]) for r in rows] == [
        ("LP-1", "Not approved yet"), ("R1", "Not needed"), ("R2", "Not needed")]  # fmt: skip


@pytest.mark.parametrize("held", [(600, 900), (2130.4, 812.6), (-40, 3000), (1282, 914)])
def test_a_page_can_pick_the_place_an_item_stops_at_from_its_targets(held):
    plan = placing.guide(from_text(PLAN), "G1, 50 in from north wall")
    found = sorted(placing.targets(plan, "R2"), key=lambda t: t.order(*held))
    for axis, wanted in zip("xy", infer(plan, "R2", *held), strict=True):
        assert [(t.at_mm, t.statement, t.why) for t in found if t.axis == axis] == [
            (i.at_mm, i.statement, i.why) for i in wanted
        ]


def test_what_is_placed_from_an_item_gives_it_no_targets():
    assert not [t for t in placing.targets(from_text(PLAN), "R1") if " R2 " in t.statement]
    assert [t for t in placing.targets(from_text(PLAN), "R2") if " R1 " in t.statement]


def test_of_two_places_as_near_the_lower_rank_is_first_and_halves_round_up():
    one, two = (placing.Target("x", at, rank, "s", "w") for at, rank in ((10.0, 2), (10.4, 1)))
    assert min((one, two), key=lambda t: t.order(0, 0)) is two  # both are 10 mm away
    assert placing.Target("x", 2.5, 0, "s", "w").order(0, 0)[0] == 3


def boxes_of(plan):
    return {n: tuple(round(v, 2) for v in b) for n, b in positions(plan).items()}


def shifted(box, dx, dy):
    return tuple(round(v + d, 2) for v, d in zip(box, (dx, dy, dx, dy), strict=True))


@pytest.mark.parametrize(("name", "others"), [("R1", ["R2"]), ("R2", ["R1"])])
def test_items_moved_together_keep_what_they_say_about_each_other(name, others):
    plan = from_text(PLAN)
    was = boxes_of(plan)
    x, y = was[name][0] + 3 * IN, was[name][1] - 2 * IN
    at = [f"left {x / IN:g} in from west wall", f"rear {y / IN:g} in from north wall"]
    now = placing.place_together(plan, name, at, others)
    after = boxes_of(now)
    for n in ("R1", "R2"):
        assert after[n] == pytest.approx(shifted(was[n], 3 * IN, -2 * IN), abs=0.02)
    assert after["LP-1"] == was["LP-1"]
    assert now.item("R2").at == plan.item("R2").at  # still 6 in from R1 and in line with it
    assert now.revision == plan.revision + 1


def test_what_is_not_placed_from_the_others_gets_a_place_of_its_own():
    plan = from_text(PLAN)
    was = boxes_of(plan)
    now = placing.place_together(plan, "R1", ["left 34 in from west wall"], ["LP-1"], "shift")
    after = boxes_of(now)
    assert after["LP-1"] == pytest.approx(shifted(was["LP-1"], 10 * IN, 0), abs=0.02)
    assert after["R2"] == pytest.approx(shifted(was["R2"], 10 * IN, 0), abs=0.02)  # it follows
    assert [p.kind for p in check(now)].count("room") == 1  # the panel is through the wall now
    back = placing.place_together(now, "R1", ["left 24 in from west wall"], ["LP-1"])
    assert boxes_of(back) == {n: pytest.approx(b, abs=0.02) for n, b in was.items()}


def test_moving_several_respects_a_lock_and_says_what_is_not_there():
    plan = placing.lock(from_text(PLAN), "LP-1")
    with pytest.raises(PlanError, match="LP-1 is locked"):
        placing.place_together(plan, "R1", ["left 34 in from west wall"], ["LP-1"])
    with pytest.raises(PlanError):
        placing.place_together(plan, "R1", ["left 34 in from west wall"], ["R9"])
    stops = placing.targets(plan, "R1", ["LP-1"])
    assert not [t for t in stops if " LP-1 " in t.statement]
    x = placing.snap(plan, "R1", 3505.2 - 520, 900, reach_mm=5)[0]
    assert "LP-1" in x.statement
    x = placing.snap(plan, "R1", 3505.2 - 520, 900, reach_mm=5, others=["LP-1"])[0]
    assert "LP-1" not in x.statement


ROW = """\
room TR-1, 20 ft x 12 ft
rack R1, generic-2-post-45u, facing south
  rear 36 in from north wall
  left 24 in from west wall
rack R2, generic-2-post-45u, facing north
  rear 60 in from south wall, because the ladder rack is there
  right 60 in from west wall
rack R3, generic-2-post-45u, facing south
  front aligned with R2 rear
  left 130 in from west wall"""


@pytest.mark.parametrize("edge", placing.EDGES)
def test_items_line_up_with_an_edge_whichever_way_they_face(edge):
    plan = from_text(ROW)
    was, side = boxes_of(plan), plan.item("R1").side(edge)
    axis = 0 if side in ("east", "west") else 1
    end = axis + 2 if side in ("east", "south") else axis
    now = boxes_of(placing.align(plan, "R1", ["R2", "R3"], edge))
    for n in ("R2", "R3"):  # all three are the same size, so any edge will do
        assert now[n][end] == pytest.approx(was["R1"][end], abs=0.02)
        assert now[n][1 - axis] == pytest.approx(was[n][1 - axis], abs=0.02)
    assert now["R1"] == was["R1"]


def test_items_in_line_say_so_and_follow():
    now = placing.align(from_text(ROW), "R1", ["R2", "R3"], reason="one cold aisle")
    assert str(now.item("R2").at[0]) == "rear aligned with R1 front"
    assert now.item("R2").at[0].reason == "one cold aisle"
    assert str(now.item("R3").at[0]) == "front aligned with R2 rear"  # as it did
    assert now.revision == 2
    moved = boxes_of(placing.place(now, "R1", ["rear 40 in from north wall"]))
    assert len({moved[n][3] for n in ("R1", "R2", "R3")}) == 1


def test_lining_up_with_an_item_that_is_placed_from_the_others():
    plan = from_text(PLAN)  # R2 is placed from R1
    was = boxes_of(plan)
    now = placing.align(plan, "R2", ["R1"], "left")
    assert boxes_of(now)["R2"] == was["R2"]
    assert boxes_of(now)["R1"][0] == was["R2"][0]
    assert str(now.item("R2").at[0]) == "left aligned with R1 left"


def test_items_spaced_evenly_between_the_first_and_the_last():
    plan = from_text(ROW)
    was = boxes_of(plan)
    now = placing.space_evenly(plan, ["R3", "R1", "R2"])
    boxes = boxes_of(now)
    assert (boxes["R1"], boxes["R3"]) == (was["R1"], was["R3"])
    # By hand: R1 ends at 609.6 + 520 and R3 starts at 3302, with R2's 520 between them.
    assert boxes["R2"][0] - boxes["R1"][2] == pytest.approx((3302 - 1129.6 - 520) / 2, abs=0.02)
    close = placing.space_evenly(plan, ["R1", "R2", "R3"], "6 in")
    assert boxes_of(close)["R3"][0] == pytest.approx(609.6 + 2 * (520 + 152.4), abs=0.02)
    assert str(close.item("R3").at[1]) == "left 6 in from R2 left"


def test_what_cannot_be_spaced_or_lined_up_is_refused():
    plan = from_text(ROW)
    with pytest.raises(PlanError, match="3 or more"):
        placing.space_evenly(plan, ["R1", "R2", "R2"])
    with pytest.raises(PlanError, match="don't fit"):
        placing.space_evenly(placing.align(plan, "R1", ["R2", "R3"]), ["R1", "R2", "R3"],
                             along="south")  # fmt: skip
    with pytest.raises(PlanError, match="along one of"):
        placing.space_evenly(plan, ["R1", "R2", "R3"], along="up")
    with pytest.raises(PlanError, match="2 or more"):
        placing.align(plan, "R1", ["R1"])
    with pytest.raises(PlanError, match="not an edge"):
        placing.align(plan, "R1", ["R2"], "top")
    with pytest.raises(PlanError, match="R2 is locked"):
        placing.align(placing.lock(plan, "R2"), "R1", ["R2"])


def test_a_copy_takes_the_next_free_name_and_leaves_approvals_behind():
    plan = placing.place(from_text(PLAN), "R1", ["rear 50 in from north wall"], reason="column")
    for one in placing.set_aside(plan):
        if one.requirement:
            plan = placing.approve(plan, one.item, "J. Ruiz")
    plan = placing.lock(plan, "R1")
    was = boxes_of(plan)
    now = placing.copy(plan, "R1", ["left 80 in from west wall"], ["R2"])
    assert [i.name for i in now.items] == ["R1", "R2", "LP-1", "R3", "R4"]
    boxes = boxes_of(now)
    assert {n: boxes[n] for n in was} == was
    assert boxes["R4"][0] - boxes["R3"][0] == pytest.approx(was["R2"][0] - was["R1"][0], abs=0.02)
    assert str(now.item("R4").at[0]) == "left 6 in from R3 right"
    assert "J. Ruiz" not in str(now.item("R3")) + str(now.item("R4"))
    assert now.item("R3").clearance == now.item("R1").clearance
    assert (now.rules, now.locks, now.revision) == (plan.rules, plan.locks, plan.revision + 1)


def test_a_copy_can_stand_from_its_original_and_the_room_can_be_full():
    now = placing.copy(from_text(PLAN), "LP-1", ["center 60 in from north wall"])
    assert now.items[-1].name == "LP-2"
    full = placing.repeat(from_text(PLAN), "R2", placing.MAX_ITEMS - 3)
    with pytest.raises(PlanError, match="up to"):
        placing.copy(full, "R1", ["left 80 in from west wall"])


def test_arranging_as_edits_is_one_revision():
    now = edit(from_text(ROW), [
        {"op": "align", "name": "R1", "others": ["R2", "R3"]},
        {"op": "space-evenly", "names": ["R1", "R2", "R3"], "gap": "6 in"},
        {"op": "copy", "name": "R1", "at": "rear 80 in from north wall", "others": ["R2"]},
    ])  # fmt: skip
    assert now.revision == 2
    assert [i.name for i in now.items] == ["R1", "R2", "R3", "R4", "R5"]


def test_a_problem_has_the_distance_the_limit_and_the_space_to_keep_clear():
    plan = placing.from_text(
        "room A, 12 ft x 12 ft\nrack R1, generic-2-post-45u, facing south, clearance front 36 in\n"
        "  rear 12 in from north wall\n  left 30 in from west wall\n"
        "box B, 12 in x 12 in\n"
        "  rear 30 in from R1 front\n  left 30 in from west wall\n"
    )
    [p] = [p for p in placing.check(plan) if p.kind == "clearance"]
    assert isinstance(p, problems.Problem)
    assert (p.refs, p.measured_to) == (("R1",), "B")
    assert (p.value_mm, p.limit_mm) == (pytest.approx(762), pytest.approx(914.4))
    r1 = placing.positions(plan)["R1"]
    assert p.space_mm == pytest.approx((r1[0], r1[3], r1[2], r1[3] + 914.4))
    assert problems.as_dict(p)["value_mm"] == pytest.approx(762)


def test_a_problem_that_is_not_about_a_distance_has_none():
    plan = placing.from_text(
        "room A, 12 ft x 12 ft\nbox B, 24 in x 24 in\n"
        "  rear 12 in from north wall\n  left 30 in from west wall\n"
        "box C, 24 in x 24 in\n"
        "  rear 12 in from north wall\n  left 40 in from west wall\n"
    )
    [p] = placing.check(plan)
    assert (p.kind, p.value_mm, p.limit_mm, p.space_mm) == ("overlap", None, None, None)
