"""Sequences: the steps that explain a drawing, kept as data."""

import pytest

from ictdesign import package, serialize
from ictdesign.draw import Drawing, Line, Meta, Rect, Style
from ictdesign.draw.sequence import (
    Action,
    Cite,
    Sequence,
    SequenceError,
    Step,
    Value,
    Waypoint,
    check,
    moments,
    script,
    stills,
    timeline,
)
from ictdesign.draw.styles import StyleSheet
from ictdesign.draw.svg import to_svg
from ictdesign.markups.design import DesignMarkups

ENDS = Action("show", ("a", "b"), for_s=1)


def a_link():
    return Drawing(view=(0, 0, 60, 20)).add(
        Rect(2, 5, 10, 10, meta=Meta("a", kind="device")),
        Rect(48, 5, 10, 10, meta=Meta("b", kind="device")),
        Line(12, 10, 48, 10, meta=Meta("cord")),
    )


def ids(drawing):
    return {i.meta.id for i in drawing.items if getattr(i, "meta", None)}


def words(drawing):
    return to_svg(drawing)


FULL = Sequence(
    "Everything",
    (
        Step("in", "In", (ENDS, Action("slide_in", ("cord",), dx_mm=5, dy_mm=-3, ease="linear")),
             (Cite("ANSI/TIA-569-E", "6.3"), Cite("The owner's rules"))),
        Step("point", "Point", (
            Action("point_at", ("b",), text="Port 12", side="top", color="#aa0000", name="tip"),
            Action("ring", kind="device", start="with", stay="step"),
            Action("label", ("a",), text="Switch", stay_s=2, delay_s=0.5),
            Action("spotlight", ("a",)),
            Action("pulse", ("b",), times=2),
            Action("hide", ("tip",)),
        ), pause_s=0),
        Step("move", "", (
            Action("travel", ("a",), path=(Waypoint(0, 0), Waypoint(7, 10)), into_place=True),
            Action("tour", ("b",), path=(Waypoint(53, 2, "Start"), Waypoint(53, 10)), stop_s=1),
            Action("flow", ("cord",), for_s=2, reverse=True),
            Action("set_state", ("b",), state="up", text="Link up"),
            Action("zoom", ("b",), for_s=1, ease="linear"),
            Action("zoom", path=(Waypoint(0, 0), Waypoint(30, 10))),
            Action("zoom"),
        )),
    ),
    hold_s=1,
)  # fmt: skip


def test_every_action_plays_and_the_record_reads_back():
    assert serialize.loads(serialize.dumps(FULL)) == FULL
    played = timeline(FULL, a_link())
    assert b"@keyframes" in played.svg()
    assert check(FULL, a_link()) == []  # "tip" is a callout of the step before


def test_actions_follow_one_another_and_with_starts_together():
    def end(*actions):
        return timeline(Sequence(steps=(Step("s", actions=actions, pause_s=0),)), a_link()).end_s

    cord = Action("draw_in", ("cord",), for_s=2)
    beside = Action("draw_in", ("cord",), for_s=2, start="with")
    late = Action("draw_in", ("cord",), for_s=2, start="with", delay_s=0.5)
    assert end(ENDS, cord) == pytest.approx(3)
    assert end(ENDS, beside) == pytest.approx(2)
    assert end(ENDS, late) == pytest.approx(2.5)


def test_making_one_action_longer_moves_everything_after_it():
    def end(for_s):
        steps = (Step("a", actions=(Action("show", ("a",), for_s=for_s),)), Step("b", "", (ENDS,)))
        return timeline(Sequence(steps=steps), a_link()).end_s

    assert end(4) - end(1) == pytest.approx(3)


def test_a_callout_that_stays_goes_with_its_step():
    s = Sequence(steps=(
        Step("point", actions=(Action("point_at", ("b",), text="Port 12", stay="step"),
                               Action("draw_in", ("cord",), for_s=3))),
        Step("ends", actions=(Action("pulse", ("a",)),)),
    ))  # fmt: skip
    first, second = (words(d) for _, d in stills(s, a_link()))
    assert "Port 12" in first
    assert "Port 12" not in second


def test_stills_show_each_step_with_its_caption_under_the_drawing():
    s = Sequence(steps=(Step("ends", "The ends", (ENDS,)),
                        Step("cord", "The cord", (Action("show", ("cord",)),))))  # fmt: skip
    drawing = a_link()
    (one, first), (two, second) = stills(s, drawing)
    assert (one.name, two.name) == ("ends", "cord")
    assert "The ends" in words(first) and "The cord" not in words(first)
    assert "The cord" in words(second) and "The ends" not in words(second)
    assert "cord" not in ids(first) and "cord" in ids(second)
    assert first.view[:3] == drawing.view[:3] and first.view[3] > drawing.view[3]
    assert drawing.view == (0, 0, 60, 20) and len(drawing.items) == 3  # left as it was
    bare = stills(s, drawing, captions=False)[0][1]
    assert bare.view == drawing.view and "The ends" not in words(bare)


def test_a_long_caption_takes_more_lines_in_the_view():
    def tall(caption):
        return stills(Sequence(steps=(Step("a", caption, (ENDS,)),)), a_link())[0][1].view[3]

    assert tall("Run the cord " * 12) > tall("Run the cord")


def test_the_script_lists_the_steps_with_their_clauses():
    assert script(FULL) == (
        "1. In (ANSI/TIA-569-E, 6.3; The owner's rules)\n2. Point\n3. move"
    )  # fmt: skip


def test_check_names_the_step_of_each_missing_part():
    s = Sequence(steps=(Step("ends", actions=(Action("show", ("a", "gone")),)),
                        Step("trays", actions=(Action("show", kind="tray"),))))  # fmt: skip
    found = check(s, a_link())
    assert [p.kind for p in found] == ["sequence-part"] * 2
    assert "'ends'" in found[0].message and "gone" in found[0].message
    assert "'trays'" in found[1].message
    with pytest.raises(SequenceError, match="ends"):
        timeline(s, a_link())


def test_taking_it_out_of_a_package_changes_no_other_file():
    alone = package.contents(package.package("TR-1", DesignMarkups()))
    both = package.contents(package.package("TR-1", DesignMarkups(), FULL))
    assert {k: v for k, v in both.items() if k != "sequence.ict.json"} == alone


@pytest.mark.parametrize(
    ("said", "why"),
    [
        ({"do": "explode", "parts": ("a",)}, "no action"),
        ({"do": "show"}, "needs its parts"),
        ({"do": "show", "parts": ("a",), "text": "x"}, "takes no text"),
        ({"do": "show", "parts": ("a",), "for_s": -1}, "negative"),
        ({"do": "show", "parts": ("a",), "ease": "bouncy"}, "Unknown ease"),
        ({"do": "ring", "parts": ("a",), "stay": "step", "stay_s": 1}, "not both"),
        ({"do": "travel", "parts": ("a",)}, "two points"),
        ({"do": "travel", "parts": ("a",), "path": (Waypoint(0, 0, "x"), Waypoint(1, 1))}, "tour"),
        ({"do": "tour", "kind": "device", "path": (Waypoint(0, 0), Waypoint(1, 1))}, "one part"),
        ({"do": "label", "parts": ("a",)}, "its text"),
        ({"do": "set_state", "parts": ("a",)}, "a state"),
    ],
)
def test_an_action_that_cannot_be_is_refused(said, why):
    with pytest.raises(SequenceError, match=why):
        Action(**said)


def test_steps_have_names_of_their_own():
    with pytest.raises(SequenceError, match="Two steps"):
        Sequence(steps=(Step("a"), Step("a")))
    with pytest.raises(SequenceError, match="needs a name"):
        Step("")
    with pytest.raises(SequenceError, match="negative"):
        Step("a", pause_s=-1)
    with pytest.raises(SequenceError, match="negative"):
        Sequence(hold_s=-1)
    assert FULL.step("move").name == "move"
    with pytest.raises(SequenceError, match="no step"):
        FULL.step("gone")


def test_an_empty_sequence_has_no_stills():
    assert stills(Sequence(), a_link()) == []
    assert script(Sequence()) == ""


def test_the_camera_stays_between_steps_and_leaves_the_captions_alone():
    close = Sequence(steps=(
        Step("near", "Look here", (Action("zoom", ("b",), for_s=1),)),
        Step("ring", "This one", (Action("ring", ("b",), stay="step"),)),
        Step("far", "All of it", (Action("zoom", for_s=1),)),
    ))  # fmt: skip
    near, ring, far = (d for _, d in stills(close, a_link()))
    for d in (near, ring):
        camera, band, *said = d.items
        assert camera.clip == (0, 0, 60, 20)
        assert (band.x, band.y, band.w) == (0, 20, 60)  # under the drawing, not moved
        assert [i.meta.kind for i in said if i.items] == ["callout"]
    assert ids(far) >= {"a", "b", "cord"}


@pytest.mark.parametrize("said", [
    {"parts": ("a",), "path": (Waypoint(0, 0), Waypoint(1, 1))},
    {"path": (Waypoint(0, 0),)},
    {"path": (Waypoint(0, 0, "Here"), Waypoint(1, 1))},
])  # fmt: skip
def test_a_zoom_takes_parts_or_two_corners(said):
    with pytest.raises(SequenceError, match="two corners"):
        Action("zoom", **said)


def test_a_zoom_to_a_missing_part_is_a_problem_and_one_to_the_drawing_is_not():
    s = Sequence(steps=(Step("s", "", (Action("zoom"), Action("zoom", ("gone",)))),))
    assert [p.message for p in check(s, a_link())] == [
        "Step 's', zoom: No part of the drawing has id 'gone'."
    ]


def test_a_spotlight_leaves_the_page_white_above_a_caption():
    d = a_link()
    d.items.insert(0, Rect(0, 0, 60, 20, fill="#ffffff"))
    light = Step("a", "Look here", (Action("spotlight", ("a",), stay="step"),))
    [(_, still)] = stills(Sequence("", (light,)), d)
    assert still.items[0] == d.items[0]
    assert any(getattr(i, "opacity", None) for i in still.items)  # the rest is dimmed


# --- values and looks -----------------------------------------------------------------------------


def trays():
    return Drawing(view=(0, 0, 60, 30), styles={"tray": Style(fill="#cccccc")}).add(
        Rect(2, 2, 50, 4, style="tray", meta=Meta.of("T-1", "tray", fill_pct=31.4)),
        Rect(2, 8, 50, 4, style="tray", meta=Meta.of("T-2", "tray", fill_pct=18)),
        Rect(2, 9, 50, 1, style="tray", meta=Meta.of("T-2", "tray", fill_pct=18)),  # its lid
    )


def says(caption, *values, data=None, drawing=None):
    s = Sequence(steps=(Step("s", caption, values=values),))
    assert serialize.loads(serialize.dumps(s)) == s
    return script(s, drawing or trays(), data)[3:]


def test_a_caption_takes_its_numbers_from_the_parts():
    of = {"kind": "tray"}
    assert says("{n} trays", Value("n", of="count", **of)) == "2 trays"  # the lid is no tray
    assert says("{x} %", Value("x", "fill_pct", of="max", **of)) == "31.4 %"
    assert says("{x} %", Value("x", "fill_pct", of="max", digits=0, **of)) == "31 %"
    assert says("{x}", Value("x", "fill_pct", of="sum", **of)) == "49.4"
    assert says("{x}", Value("x", "fill_pct * 1000", of="min", **of)) == "18,000"
    assert says("{x}", Value("x", "id || '!'", ("T-1",))) == "T-1!"


def test_a_value_can_say_a_checks_limit_and_clause_from_a_table():
    table = {t: {"limit_pct": 40, "clause": "6.3"} for t in ("T-1", "T-2")}
    got = says("{limit} % allowed by {clause}", Value("limit", "limit_pct", kind="tray"),
               Value("clause", "clause", kind="tray"), data=table)  # fmt: skip
    assert got == "40 % allowed by 6.3"


def test_values_are_in_the_callouts_too_and_other_braces_stay():
    step = Step("s", "Not {this}", (Action("label", ("T-1",), text="{x} %", stay="step"),),
                values=(Value("x", "fill_pct", ("T-1",)),))  # fmt: skip
    drawn = words(stills(Sequence(steps=(step,)), trays())[0][1])
    assert "31.4 %" in drawn and "Not {this}" in drawn


def test_a_value_without_an_answer_is_a_problem():
    def wrong(*args, **kw):
        s = Sequence(steps=(Step("s", "{x}", values=(Value("x", *args, **kw),)),))
        [found] = check(s, trays())
        with pytest.raises(SequenceError, match="Step 's'"):
            timeline(s, trays())
        assert found.kind == "sequence-value"
        return found.message

    assert "no limit_pct" in wrong("limit_pct", kind="tray")
    assert "differ" in wrong("fill_pct", kind="tray")
    assert "takes numbers" in wrong("id", kind="tray", of="sum")
    assert "No part" in wrong("id", ("gone",))


def test_a_value_that_cant_be_is_refused():
    for bad in ({"name": "a b", "text": "id"}, {"text": ""}, {"text": "id", "of": "count"},
                {"text": "id ("}, {"text": "id", "digits": -1}, {"text": "id", "kind": ""},
                {"text": "id", "of": "mean"}):  # fmt: skip
        with pytest.raises(SequenceError):
            Value(**{"name": "x", "kind": "tray", **bad})
    v = Value("x", "id", ("T-1",))
    with pytest.raises(SequenceError, match="nowhere"):
        Step("s", "No value", values=(v,))
    with pytest.raises(SequenceError, match="two values"):
        Step("s", "{x}", values=(v, v))


def test_a_look_stays_until_a_step_with_another():
    red = StyleSheet("Red", {"tray": Style(fill="#ff0000")})
    s = Sequence(steps=(Step("a", "A"), Step("b", "B", look="red"), Step("c", "C"),
                        Step("d", "D", look="own")))  # fmt: skip
    assert serialize.loads(serialize.dumps(s)) == s
    got = [d.style(d.items[0]).fill for _, d in stills(s, trays(), looks={"red": red})]
    assert got == ["#cccccc", "#ff0000", "#ff0000", "#cccccc"]
    assert [p.kind for p in check(s, trays())] == ["sequence-look"]
    with pytest.raises(SequenceError, match="red"):
        timeline(s, trays())
    builtin = Sequence(steps=(Step("a", "A", look="monochrome"),))
    assert check(builtin, trays()) == []


def test_steps_play_at_the_same_moments_with_their_captions_elsewhere():
    """A page that shows the captions itself asks for a drawing without them."""
    s = Sequence(
        "Two", (Step("a", "First", (ENDS,)), Step("b", "Then", (ENDS,)), Step("c", "Last"))
    )
    with_, without = (timeline(s, a_link(), captions=c) for c in (True, False))
    assert with_.end_s == without.end_s
    assert moments(s, a_link())[-1].end_s <= without.end_s
