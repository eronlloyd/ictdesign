"""spaces.placing: ladder rack and tray, placed by statements over the racks."""

from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
from ictdesign.spaces.placing import (
    PlanError,
    add,
    align,
    check,
    compare,
    copy,
    drawing,
    from_text,
    lock,
    place,
    place_together,
    positions,
    remove,
    repeat,
    snap,
    targets,
    to_text,
)
from ictdesign.spaces.placing_layout import from_layout, to_layout

IN = 25.4
TEXT = """\
room TR-1, 12 ft x 10 ft
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  rear 36 in from north wall
  left 24 in from west wall
rack R2, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 6 in from R1 right
  front aligned with R1 front
tray T1, ladder, 12 in wide, 90 in above floor, facing east
  rear 0 in from west wall
  front aligned with R2 left
  center aligned with R1 middle
tray T2, basket, 6 in wide, 96 in above floor, facing south, because it drops to the door
  rear aligned with T1 center
  front 0 in from south wall
  left aligned with R2 left"""


@pytest.fixture
def plan():
    return from_text(TEXT)


def said(before, after):
    return [c.message for c in compare(before, after).changes]


def test_a_tray_reads_back_as_text_and_as_a_record(plan):
    assert to_text(plan) == TEXT
    assert serialize.loads(serialize.dumps(plan)) == plan


def test_a_trays_length_is_what_it_runs_between(plan):
    # R2's left is 24 in + 520 mm + 6 in from the west, and R1's middle 36 in + 190 mm south.
    left, middle = 30 * IN + 520, 36 * IN + 190
    at = positions(plan)
    assert at["T1"] == pytest.approx((0, middle - 6 * IN, left, middle + 6 * IN))
    assert at["T2"] == pytest.approx((left, middle, left + 6 * IN, 120 * IN))


def test_it_hangs_over_the_racks_and_their_clearances(plan):
    assert check(plan) == []


def test_it_follows_the_racks_and_says_how_long_it_is(plan):
    after = place(plan, "R1", ["left 36 in from west wall"])
    assert "T1 is 62 1/2 in long now, not 50 1/2 in." in said(plan, after)
    assert "T2 moves 12 in east, following R2." in said(plan, after)
    assert not any(m.startswith("T1 moves") for m in said(plan, after)), "its rear end stays"


def test_moved_with_the_racks_it_still_runs_to_the_wall(plan):
    at = ["left 30 in from west wall", "rear 40 in from north wall"]
    after = place_together(plan, "R1", at, ["R2", "T1", "T2"])
    was, now = positions(plan), positions(after)
    assert now["T1"][0] == 0
    assert now["T1"][2] - was["T1"][2] == pytest.approx(6 * IN)
    assert now["T2"][3] == pytest.approx(120 * IN)
    assert after.item("T1").at == plan.item("T1").at, "it follows R1 and R2 as it did"


def test_its_ends_change_one_at_a_time(plan):
    after = place(plan, "T1", ["front 0 in from east wall"])
    assert [str(s) for s in after.item("T1").at] == [
        "front 0 in from east wall", "rear 0 in from west wall", "center aligned with R1 middle",
    ]  # fmt: skip
    with pytest.raises(PlanError, match="give all its statements again"):
        place(plan, "T1", facing="south")


@pytest.mark.parametrize(
    ("line", "at", "why"),
    [
        ("tray T3, ladder, 12 in wide, facing east", [], "should read as"),
        ("tray T3, rope, 12 in wide, 90 in above floor", [], "“rope” doesn't read"),
        ("tray T3, ladder, 12 in wide, 90 in above floor, facing east",
         ["rear 0 in from west wall", "center 2 ft from north wall"], "needs three statements"),
        ("tray T3, ladder, 12 in wide, 90 in above floor, facing east",
         ["rear 0 in from R2 right", "front 9 ft from east wall", "center 2 ft from north wall"],
         "end before it starts"),
    ],
)  # fmt: skip
def test_a_tray_that_does_not_run_is_refused(plan, line, at, why):
    with pytest.raises(PlanError, match=why):
        add(plan, line, at)


def test_a_tray_into_the_top_of_a_rack_is_an_overlap(plan):
    low = replace(plan, items=tuple(
        replace(i, elevation_mm=72 * IN) if i.name == "T1" else i for i in plan.items))  # fmt: skip
    found = check(low)
    assert [(p.kind, p.refs) for p in found] == [("overlap", ("T1", "R1"))]
    assert "T1 is 72 in above the floor and runs into R1" in found[0].message


def test_a_tray_keeps_out_of_the_height_of_nec_working_space(plan):
    near = add(plan, "panel LP-1, 20 in x 6 in, facing north, clearance nec-110-26-150v",
               ["rear 0 in from south wall", "right 52 in from west wall"])  # fmt: skip
    assert check(near) == []
    text = to_text(near).replace("6 in wide, 96 in above", "6 in wide, 76 in above")
    found = check(from_text(text))
    assert [p.severity for p in found if "height of its NEC working space" in p.message] == [
        "error"
    ]


def test_what_a_removed_rack_held_stays_where_it_was(plan):
    for name in ("R2", "T1"):
        after = remove(plan, name)
        for n, box in positions(after).items():
            assert box == pytest.approx(positions(plan)[n])


def test_a_locked_tray_holds_what_it_runs_between(plan):
    with pytest.raises(PlanError, match="T1 is locked, and this would move it"):
        place(lock(plan, "T1"), "R1", ["left 36 in from west wall"])


def test_a_copy_runs_as_far_somewhere_else(plan):
    after = copy(plan, "T1", ["center 24 in from south wall"])
    assert positions(after)["T3"][::2] == positions(plan)["T1"][::2]
    with pytest.raises(PlanError, match="copy it"):
        repeat(plan, "T1", 1)
    with pytest.raises(PlanError, match="T1 is a tray"):
        align(plan, "R1", ["T1"])


def test_a_tray_is_dragged_across_its_run_alone(plan):
    assert {t.axis for t in targets(plan, "T1")} == {"y"}
    x, y = snap(plan, "T1", 200, 3048 - 12 * IN - 20)
    assert x.at_mm == 0
    assert y.statement == "left 0 in from south wall"
    # A rack can be centered under a tray, and not against its sides.
    more = add(plan, "rack R3, generic-2-post-45u, facing south",
               ["rear 0 in from north wall", "right 0 in from east wall"])  # fmt: skip
    under = [t.statement for t in targets(more, "R3") if " T1 " in t.statement]
    assert under == ["middle aligned with T1 center"]


def test_the_drawing_shows_it_over_the_racks(plan):
    svg = to_svg(drawing(plan))
    assert svg.index("item-R2") < svg.index("item-T1")
    assert "90 in up" in svg


def test_a_tray_becomes_a_pathway_of_the_building():
    room = Space("telecommunications-room", "TR 1", rect(6000, 2000, 4000, 3000))
    theirs = Pathway("Corridor", ((0, 2500), (12000, 2500)))
    site = Layout(Floor("Level 1", rect(0, 0, 12000, 9000)), [room], pathways=[theirs])
    start = from_layout(site, "TR 1")
    assert start.left_out == ("Pathways that cross the room already: Corridor.",)
    plan = add(start.plan, "tray T1, ladder, 300 mm wide, 2300 mm above floor, facing west",
               ["rear 0 in from east wall", "front 1 m from west wall",
                "center 500 mm from south wall"])  # fmt: skip
    placed = to_layout(plan, start, site)
    run = placed.layout.pathways[-1]
    assert run.points == ((10000, 4500), (7000, 4500)), "from its rear end to its front"
    assert (run.width_mm, run.elevation_mm, run.carrier) == (300, 2300, "ladder")
    assert placed.new == ("T1",)

    # A product given in the layout stays when the plan is handed over again.
    placed.layout.pathways[-1] = replace(run, product="generic:ladder-12x4")
    longer = place(plan, "T1", ["front 0 in from west wall"])
    again = to_layout(longer, start, placed.layout)
    assert again.kept == ("T1",)
    assert again.layout.pathways[-1].points[1] == (6000, 4500)
    assert again.layout.pathways[-1].product == "generic:ladder-12x4"
    gone = to_layout(start.plan, start, again.layout)
    assert gone.taken_out == ("T1",)
    assert gone.layout.pathways == [theirs]
