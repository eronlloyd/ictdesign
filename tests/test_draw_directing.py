"""Directing an animation: marks that become steps, and changes to the steps."""

import pytest

from ictdesign.draw import Drawing, Group, Line, Meta, Rect, directing
from ictdesign.draw.directing import edit, insert, mark, meant, place, retime, retime_step, say
from ictdesign.draw.sequence import (
    Action,
    Cite,
    Sequence,
    SequenceError,
    Step,
    Value,
    View,
    Waypoint,
    moments,
    timeline,
)
from ictdesign.draw.transform import translate

SHOW = Action("show", ("rack-a",), for_s=1)
TWO = Sequence("Two", (Step("one", "One", (SHOW,)), Step("two", "Two", (SHOW, SHOW))))


def a_room():
    """Two racks, one with a device in it, on a page, and a cable between them."""
    device = Rect(1, 2, 8, 4, meta=Meta("switch"))
    return Drawing(view=(0, 0, 100, 60)).add(
        Rect(0, 0, 100, 60, meta=Meta("page")),
        Group((Rect(0, 0, 10, 40), device), translate(10, 10), meta=Meta("rack-a")),
        Group((Rect(0, 0, 10, 40),), translate(80, 10), meta=Meta("rack-b")),
        Line(20, 30, 80, 30, meta=Meta("cable")),
    )


def test_an_arrow_means_the_smallest_part_at_its_head_then_what_holds_it():
    assert meant("arrow", [(40, 5), (15, 14)], a_room()) == ("switch", "rack-a")
    assert meant("arrow", [(40, 5), (15, 40)], a_room()) == ("rack-a",)
    assert meant("label", [(85, 20)], a_room()) == ("rack-b",)


def test_a_line_counts_where_it_runs_and_not_in_its_box():
    slope = Drawing(view=(0, 0, 100, 60)).add(Line(0, 0, 100, 60, meta=Meta("cable")))
    assert meant("arrow", [(0, 0), (50, 30.5)], slope) == ("cable",)
    assert meant("arrow", [(0, 0), (50, 10)], slope) == ()
    assert meant("arrow", [(50, 5), (50, 30.2)], a_room()) == ("cable",)


def test_a_circle_means_the_part_it_fits():
    assert meant("circle", [(8, 8), (22, 52)], a_room())[0] == "rack-a"
    assert meant("circle", [(22, 17), (10, 11)], a_room())[0] == "switch"  # corners either way
    assert meant("circle", [(40, 1), (60, 9)], a_room()) == ()


def test_a_page_is_no_part():
    assert meant("arrow", [(50, 50), (50, 55)], a_room()) == ()
    with pytest.raises(SequenceError, match="no part there"):
        mark("arrow", [(50, 50), (50, 55)], a_room())


@pytest.mark.parametrize(
    ("tail", "side"), [((15, 0), "top"), ((60, 40), "right"), ((40, 65), "bottom-right")]
)
def test_an_arrow_comes_from_where_it_was_drawn(tail, side):
    a = mark("arrow", [tail, (15, 40)], a_room(), text="Here")
    assert a == Action("point_at", ("rack-a",), text="Here", side=side, stay="step")


def test_a_mark_can_name_another_part_and_plays():
    d = a_room()
    ring = mark("circle", [(10, 11), (22, 17)], d, part="rack-a")
    assert ring == Action("ring", ("rack-a",), stay="step")
    words = mark("label", [(85, 20)], d, text="Rack B")
    s = Sequence(steps=(Step("a", actions=(ring, words)),))
    assert timeline(s, d).end_s > 1
    with pytest.raises(SequenceError, match="no-such"):
        mark("circle", [(10, 11), (22, 17)], d, part="no-such")


@pytest.mark.parametrize(
    ("kind", "points", "text", "why"),
    [
        ("scribble", [(0, 0), (1, 1)], "", "no mark"),
        ("arrow", [(15, 40)], "", "two points"),
        ("label", [(15, 40)], "", "needs its text"),
        ("circle", [(8, 8), (22, 52)], "Rack", "takes no text"),
    ],
)
def test_a_mark_that_cannot_be_is_refused(kind, points, text, why):
    with pytest.raises(SequenceError, match=why):
        mark(kind, points, a_room(), text=text)


def test_an_action_goes_after_those_that_have_started():
    first, second = moments(TWO, a_room())
    assert (first.step, first.start_s, first.starts_s) == ("one", 0, (0,))
    assert second.start_s >= first.end_s
    assert second.starts_s[1] == pytest.approx(second.start_s + 1)
    d = a_room()
    assert place(TWO, d, 0.5) == ("one", 1)
    assert place(TWO, d, second.start_s + 0.5) == ("two", 1)
    assert place(TWO, d, 99) == ("two", 2)
    with pytest.raises(SequenceError, match="no steps"):
        place(Sequence(), d, 0)


def names(s):
    return [step.name for step in s.steps]


def test_steps_are_added_changed_moved_and_removed():
    s = edit(TWO, [
        {"op": "add-step", "name": "zero", "caption": "Zero", "before": "one",
         "cites": [{"reference": "ANSI/TIA-569-E", "clause": "6.3"}]},
        {"op": "change-step", "name": "one", "to": "first", "pause_s": 3},
        {"op": "move-step", "name": "zero"},
    ])  # fmt: skip
    assert names(s) == ["first", "two", "zero"]
    assert (s.step("first").pause_s, s.step("first").caption) == (3, "One")
    assert s.step("zero").cites == (Cite("ANSI/TIA-569-E", "6.3"),)
    assert names(edit(s, [{"op": "move-step", "name": "two", "before": "first"}])) == [
        "two", "first", "zero"]  # fmt: skip
    assert edit(s, [{"op": "move-step", "name": "two", "before": "two"}]) == s
    assert names(edit(s, [{"op": "remove-step", "name": "two"}])) == ["first", "zero"]
    assert names(TWO) == ["one", "two"]  # left as it was


def test_actions_are_added_changed_and_removed():
    path = [{"x_mm": 0, "y_mm": 0}, {"x_mm": 5, "y_mm": 5, "note": "Here"}]
    s = edit(TWO, [
        {"op": "add-action", "step": "one", "index": 0,
         "action": {"do": "tour", "parts": ["rack-a"], "path": path}},
        {"op": "change-action", "step": "one", "index": 1, "to": {"for_s": 4, "each_s": 1}},
        {"op": "remove-action", "step": "two", "index": 0},
        {"op": "change", "name": "Slower", "hold_s": 5},
    ])  # fmt: skip
    tour, show = s.step("one").actions
    assert tour.path == (Waypoint(0, 0), Waypoint(5, 5, "Here"))
    assert (show.for_s, show.each_s, show.parts) == (4, 1, ("rack-a",))
    assert len(s.step("two").actions) == 1
    assert (s.name, s.hold_s) == ("Slower", 5)
    again = edit(s, [{"op": "change-action", "step": "one", "index": 1, "to": {"for_s": None}}])
    assert again.step("one").actions[1].for_s is None  # back to the usual time


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"op": "explode"}, "no op"),
        ({"op": "add-step"}, "needs name"),
        ({"op": "remove-step", "name": "one", "index": 1}, "takes no index"),
        ({"op": "remove-step", "name": "gone"}, "no step 'gone'"),
        ({"op": "move-step", "name": "one", "before": "gone"}, "no step 'gone'"),
        ({"op": "add-step", "name": "one"}, "Two steps"),
        ({"op": "remove-action", "step": "one", "index": 1}, "no action 1"),
        ({"op": "remove-action", "step": "one", "index": -1}, "no action -1"),
        ({"op": "change-action", "step": "one", "index": 0, "to": {"speed": 2}}, "speed"),
        ({"op": "change-action", "step": "one", "index": 0, "to": {"for_s": "slow"}}, "a number"),
        ({"op": "change-action", "step": "one", "index": 0, "to": "slower"}, "by their names"),
        ({"op": "change-action", "step": "one", "index": 0, "to": {"do": None}}, "do"),
    ],
)
def test_changes_are_made_all_or_none(change, why):
    with pytest.raises(SequenceError, match=f"Edit 2: .*{why}"):
        edit(TWO, [{"op": "change", "name": "Changed"}, change])


def test_every_action_can_be_said():
    from ictdesign.draw.sequence import _TAKES

    assert set(directing._SAID) == set(_TAKES)
    assert say(Action("set_state", ("led",), state="up", text="Link up")) == (
        "Change led to up: “Link up”"
    )
    assert say(Action("show", layer="fills")) == "Show layer fills"


def test_a_note_on_an_animation_names_its_step_and_moment():
    from ictdesign import serialize
    from ictdesign.markups.design import DesignMarkup, DesignMarkupError, DesignMarkups

    note = DesignMarkup(1, "text", ((1, 2),), "Slower", step="trays", at_s=8.2,
                        view_mm=(0, 5, 40, 20.5))  # fmt: skip
    kept = DesignMarkups((note,))
    assert serialize.loads(serialize.dumps(kept)) == kept
    with pytest.raises(DesignMarkupError, match="at_s"):
        DesignMarkup(1, "text", ((1, 2),), "Slower", at_s=8.2)
    for wrong in ({"view_mm": (0, 0, 9, 9)}, {"step": "trays", "view_mm": (0, 0, 9, 0)}):
        with pytest.raises(DesignMarkupError, match="view_mm"):
            DesignMarkup(1, "text", ((1, 2),), "Slower", **wrong)


def test_a_box_moves_the_camera_to_an_area_or_to_a_part():
    corners = [(8, 8), (22, 52)]
    assert meant("box", corners, a_room())[0] == "rack-a"
    area = mark("box", corners, a_room())
    assert area == Action("zoom", path=(Waypoint(8, 8), Waypoint(22, 52)))
    part = mark("box", corners, a_room(), part="rack-a")
    assert part == Action("zoom", ("rack-a",))
    assert [say(a) for a in (area, part, Action("zoom"))] == [
        "Zoom to an area", "Zoom to rack-a", "Zoom to the whole drawing"]  # fmt: skip
    assert mark("box", [(1, 55), (5, 58)], a_room()).do == "zoom"  # nothing needs to be there
    with pytest.raises(SequenceError, match="no text"):
        mark("box", corners, a_room(), text="Here")


def test_a_path_carries_the_part_it_starts_on_or_brings_in_the_one_it_ends_on():
    shaky = [(15, 45), (30, 45.1), (45, 44.9), (60, 45), (60.1, 30), (60, 5)]
    assert meant("path", shaky, a_room()) == ("rack-a",)
    away = mark("path", shaky, a_room())
    assert away == Action("travel", ("rack-a",),
                          path=(Waypoint(15, 45), Waypoint(60, 45), Waypoint(60, 5)))  # fmt: skip
    assert say(away) == "Move rack-a"
    place_in = mark("path", [(50, 55), (85, 45)], a_room(), text="Its place")
    assert (place_in.do, place_in.parts, place_in.into_place) == ("tour", ("rack-b",), True)
    assert [p.note for p in place_in.path] == ["", "Its place"]
    assert timeline(Sequence(steps=(Step("s", "", (away, place_in)),)), a_room()).end_s > 8
    across = [(15, 45), (85, 45)]
    assert meant("path", across, a_room()) == ("rack-a", "rack-b")
    assert not mark("path", across, a_room()).into_place
    assert mark("path", across, a_room(), part="rack-b").into_place


def test_a_path_needs_a_part_and_some_length():
    with pytest.raises(SequenceError, match="no part there"):
        mark("path", [(50, 5), (50, 20)], a_room())
    with pytest.raises(SequenceError, match="some length"):
        mark("path", [(15, 45), (15, 45)], a_room())


LINE = Sequence("Line", (
    Step("one", "One", (SHOW, Action("ring", ("rack-b",), stay="step"),
                        Action("show", ("cable",), for_s=1)), pause_s=2),
    Step("two", "Two", (Action("show", ("rack-b",), for_s=1),), pause_s=1),
))  # fmt: skip


def _when(s):
    """When each action starts and ends, by its step."""
    return {m.step: [(round(a, 2), round(b, 2)) for a, b in zip(m.starts_s, m.ends_s, strict=True)]
            for m in moments(s, a_room())}  # fmt: skip


def test_the_moments_say_when_each_action_ends():
    # By hand: a ring that stays takes 0.6 s to come, and lets the next one start then.
    assert _when(LINE) == {"one": [(0, 1), (1, 4.6), (1.6, 2.6)], "two": [(4.9, 5.9)]}
    assert [m.free_s for m in moments(LINE, a_room())] == pytest.approx([2.6, 5.9])


def test_a_bar_moves_and_the_others_stay():
    s, step, index = retime(LINE, a_room(), "one", 0, start_s=3)
    assert (step, index) == ("one", 2)
    assert _when(s) == {"one": [(1, 4.6), (1.6, 2.6), (3, 4)], "two": [(4.9, 5.9)]}
    back, step, index = retime(s, a_room(), step, index, start_s=0)
    assert (step, index) == ("one", 0) and _when(back) == _when(LINE)


def test_a_bar_goes_into_the_step_that_plays_then():
    s, step, index = retime(LINE, a_room(), "one", 2, start_s=5.5)
    assert (step, index) == ("two", 1)
    assert _when(s) == {"one": [(0, 1), (1, 4.6)], "two": [(4.9, 5.9), (5.5, 6.5)]}
    last, step, _ = retime(LINE, a_room(), "one", 0, start_s=60)
    assert step == "two" and _when(last)["two"][-1] == (60, 61)


def test_a_bar_is_stretched():
    s, *_ = retime(LINE, a_room(), "one", 0, end_s=1.5)
    assert _when(s)["one"] == [(0, 1.5), (1, 4.6), (1.6, 2.6)]
    s, *_ = retime(LINE, a_room(), "one", 2, end_s=9)  # the step has to last longer
    assert _when(s) == {"one": [(0, 1), (1, 9), (1.6, 9)], "two": [(9.3, 10.3)]}
    s, *_ = retime(LINE, a_room(), "one", 1, start_s=1, end_s=3)  # a callout that goes earlier
    assert _when(s)["one"] == [(0, 1), (1, 3), (1.6, 2.6)]
    s, *_ = retime(s, a_room(), "one", 1, end_s=4.6)
    assert _when(s) == _when(LINE) and s.step("one").actions[1].stay == "step"


def test_a_pulse_stretches_to_whole_pulses_and_never_flashes():
    s = Sequence(steps=(Step("s", actions=(Action("pulse", ("rack-a",)),)),))  # 3 of 0.7 s
    longer, *_ = retime(s, a_room(), "s", 0, end_s=3)
    assert (longer.steps[0].actions[0].times, longer.steps[0].actions[0].for_s) == (3, 1)
    shorter, *_ = retime(s, a_room(), "s", 0, end_s=0.7)
    assert (shorter.steps[0].actions[0].times, shorter.steps[0].actions[0].for_s) == (2, 0.35)


def test_an_action_is_put_at_a_moment():
    pulse = Action("pulse", ("rack-a",), times=1, for_s=0.5)
    s, step, index = insert(LINE, a_room(), pulse, 2)
    assert (step, index) == ("one", 3)
    assert _when(s) == {"one": [(0, 1), (1, 4.6), (1.6, 2.6), (2, 2.5)], "two": [(4.9, 5.9)]}
    late, *_ = insert(LINE, a_room(), pulse, 7)  # the step lasts longer, with time to read it
    assert _when(late)["two"] == [(4.9, 5.9), (7, 7.5)]
    assert moments(late, a_room())[-1].end_s == 9
    with pytest.raises(SequenceError, match="no steps"):
        insert(Sequence(), a_room(), pulse, 2)


def test_a_step_ends_when_it_is_told_to_or_when_its_actions_are_done():
    assert _when(retime_step(LINE, a_room(), "one", 3.6))["two"] == [(3.9, 4.9)]
    assert _when(retime_step(LINE, a_room(), "one", 0))["two"] == [(2.9, 3.9)]
    with pytest.raises(SequenceError, match="no step"):
        retime_step(LINE, a_room(), "three", 1)


def test_views_are_kept_for_the_camera():
    from ictdesign import serialize

    add = {"op": "add-view", "name": "Left", "x_mm": 0, "y_mm": 0, "width_mm": 50, "height_mm": 30}
    s = edit(LINE, [add, {**add, "width_mm": 40}])  # the second takes the first one's place
    assert s.views == (View("Left", 0, 0, 40, 30),)
    assert serialize.loads(serialize.dumps(s)) == s
    Action("zoom", path=s.views[0].corners)
    assert edit(s, [{"op": "remove-view", "name": "Left"}]) == LINE
    for wrong, why in ((dict(add, width_mm=0), "width"), (dict(add, name=""), "name"),
                       ({"op": "remove-view", "name": "Top"}, "no view")):  # fmt: skip
        with pytest.raises(SequenceError, match=why):
            edit(LINE, [wrong])


def test_a_step_with_its_own_look_and_values_is_timed_without_them():
    named = Value("n", kind="rack", of="count")
    s = Sequence(steps=(Step("s", "{n} racks", (SHOW,), values=(named,), look="house style"),))
    later, *_ = retime(s, a_room(), "s", 0, start_s=1)
    assert later.steps[0].look == "house style" and later.steps[0].values == (named,)
    assert later.steps[0].actions[0].delay_s == 1
