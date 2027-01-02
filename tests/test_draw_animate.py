"""Timelines (``draw.animate``): when each part comes in, and the same moments in the drawing and
in the SVG file's stylesheet."""

import re
import xml.dom.minidom
from pathlib import Path

import pytest

from ictdesign.draw import (
    Arc,
    Circle,
    Component,
    Curve,
    Drawing,
    Group,
    Line,
    Meta,
    Polyline,
    Rect,
    Style,
    Text,
    Transform,
    Use,
    _callouts,
    svg_file,
)
from ictdesign.draw._callouts import bounds
from ictdesign.draw.animate import EASES, Timeline, TimelineError, _cut, ease
from ictdesign.draw.drawing import curve_points
from ictdesign.draw.states import ANIMATION_S, ANIMATIONS, state_css
from ictdesign.draw.transform import IDENTITY
from ictdesign.errors import ICTDesignError
from ictdesign.geometry.plan import line_length

STYLES = {
    "led": Style(fill="#7a7872"),
    "led:up": Style(fill="#2e9e44"),
    "cord": Style(stroke="#e8c33d", width=2),
    "dashed": Style(stroke="#c0392b", linetype="CENTER"),
}


def scene() -> Drawing:
    return Drawing(view=(0, 0, 100, 50), styles=dict(STYLES)).add(
        Rect(0, 10, 10, 10, meta=Meta("a", "device")),
        Group((Rect(90, 10, 10, 10), Circle(95, 15, 1, style="led", meta=Meta("led"))),
              meta=Meta("b", "device")),
        Line(10, 15, 90, 15, style="cord", meta=Meta("cord")),
        Line(10, 30, 90, 30, style="dashed", meta=Meta("spare")),
        Text(50, 40, "Up", 5, layer="cabling/labels", meta=Meta("words")),
    )  # fmt: skip


def ids(d: Drawing) -> list[str]:
    out = []
    for it in d.items:
        while isinstance(it, Group) and not it.meta.id and it.items:
            it = it.items[0]
        out.append(it.meta.id)
    return out


def css_of(svg: bytes) -> str:
    return re.search(r"<style>(.*?)</style>", svg.decode(), re.S).group(1).replace("&gt;", ">")


class TestSteps:
    def test_each_step_starts_when_the_last_one_ends(self):
        story = Timeline(scene(), hold_s=1).show("a", "b", for_s=0.5, each_s=0.25)
        assert story.end_s == 0.75
        story.draw_in("cord", for_s=2).wait(0.25)
        assert (story.end_s, story.duration_s) == (3.0, 4.0)

    def test_at_s_lets_steps_run_together(self):
        story = Timeline(scene()).draw_in("cord", for_s=2).show("words", at_s=0.5, for_s=0.5)
        assert story.end_s == 2.0

    def test_parts_a_step_brings_in_are_hidden_until_then_and_others_stay(self):
        story = Timeline(scene()).show("a", at_s=1, for_s=0)
        assert "a" not in ids(story.at(0.99))
        assert "b" in ids(story.at(0.99))
        assert "a" in ids(story.at(1))

    def test_the_end_is_the_finished_drawing(self):
        d = scene()
        story = Timeline(d).show(kind="device").draw_in("cord", "spare").slide_in("words", dx=9)
        assert story.at(story.end_s).items == d.items
        assert story.at(99).items == d.items

    def test_the_drawing_given_is_left_alone(self):
        d = scene()
        before = list(d.items)
        story = Timeline(d).hide("a")
        d.add(Rect(0, 0, 1, 1))
        story.at(5)
        assert d.items[:-1] == before
        assert len(story.drawing.items) == len(before)

    def test_show_then_hide(self):
        story = Timeline(scene()).show("a", for_s=1, ease="linear").hide("a", for_s=1)
        assert story.at(0.25).items[0].opacity == pytest.approx(0.25)
        assert "a" in ids(story.at(1))
        assert "a" not in ids(story.at(2))

    def test_slide_and_travel_add_up(self):
        story = Timeline(scene()).slide_in("a", dx=20, for_s=1, ease="linear")
        story.travel("a", along=((5, 5), (5, 15), (35, 15)), for_s=4, ease="linear")
        moved = story.at(0.5).items[0].transform
        assert (moved.e, moved.f) == (10, 0)
        for t, spot in ((2, (0, 10)), (3.5, (15, 10)), (5, (30, 10)), (9, (30, 10))):
            moved = story.at(t).items[0].transform
            assert (moved.e, moved.f) == pytest.approx(spot)

    def test_state_changes_reach_a_part_inside_a_group(self):
        story = Timeline(scene()).set_state("led", state="up", label="Link up", at_s=1)
        assert story.at(0.9).items[1].items[1].meta.state == ""
        led = story.at(1).items[1].items[1]
        assert (led.meta.state, led.meta.state_label) == ("up", "Link up")

    def test_a_flow_is_a_dash_over_the_line(self):
        story = Timeline(scene()).flow("cord", for_s=2, every_s=1, share=0.2, color="#ffffff")
        dash = story.at(0.5).items[3]  # its front has come 0.6 of the way
        assert (dash.x1, dash.x2) == pytest.approx((10 + 80 * 0.4, 10 + 80 * 0.6))
        assert (dash.stroke, dash.width) == ("#ffffff", 1)
        assert story.at(1.5).items[3].x2 == pytest.approx(dash.x2)
        assert story.at(2).items == story.drawing.items
        back = Timeline(scene()).flow("cord", for_s=1, share=0.2, reverse=True)
        assert back.at(0.1).items[3].x2 == pytest.approx(90)


class TestPicking:
    def test_by_id_kind_style_and_layer(self):
        d = scene()
        for step, n in (({"kind": "device"}, 2), ({"style": "cord"}, 1), ({"layer": "cabling"}, 1)):
            assert len(Timeline(d).show(**step)._parts) == n
        assert len(Timeline(d).show("*")._parts) == 5

    def test_a_group_all_on_a_layer_is_one_part(self):
        d = Drawing().add(Group((Rect(0, 0, 1, 1), Rect(2, 0, 1, 1)), layer="power"),
                          Rect(4, 0, 1, 1))  # fmt: skip
        assert list(Timeline(d).show(layer="power")._parts) == [(0,)]

    @pytest.mark.parametrize(
        "step",
        [
            lambda s: s.show(),
            lambda s: s.show("nothing"),
            lambda s: s.show("a", for_s=-1),
            lambda s: s.show("a", ease="bouncy"),
            lambda s: s.draw_in("cord", for_s=0),
            lambda s: s.draw_in("cord").draw_in("cord"),
            lambda s: s.travel("a", along=((1, 1), (1, 1))),
            lambda s: s.flow("cord", share=1),
            lambda s: s.wait(-1),
            lambda s: s.show("a", for_s=2).hide("a", at_s=1),
            lambda s: s.svg(),
            lambda s: s.show("a").svg(loops=0),
            lambda s: s.frame_times(0),
        ],
    )
    def test_mistakes_say_what_to_change(self, step):
        with pytest.raises(TimelineError) as raised:
            step(Timeline(scene()))
        assert isinstance(raised.value, ICTDesignError)


class TestDrawingIn:
    LINES = (
        Line(0, 0, 30, 40),
        Polyline(((0, 0), (10, 0), (10, 30))),
        Arc(0, 0, 10, 20, 200),
        Curve(((0, 0), (0, 30), (40, 30), (40, 0), (40, -20), (60, -20), (60, 0))),
    )

    @staticmethod
    def length(it) -> float:
        if isinstance(it, Line):
            return line_length(((it.x1, it.y1), (it.x2, it.y2)))
        if isinstance(it, Arc):
            return it.sweep
        return line_length(curve_points(it.points, 200) if isinstance(it, Curve) else it.points)

    @pytest.mark.parametrize("line", LINES, ids=lambda it: type(it).__name__)
    def test_a_piece_has_its_share_of_the_length(self, line):
        whole = self.length(line)
        for a, b in ((0, 0.25), (0.25, 0.8), (0.8, 1), (0, 1)):
            assert self.length(_cut(line, a, b)) == pytest.approx((b - a) * whole, rel=2e-3)
        assert _cut(line, 0.5, 0.5) is None

    def test_an_arrowhead_waits_for_the_end_and_other_shapes_fade(self):
        d = Drawing(view=(0, 0, 50, 10)).add(
            Group((Line(0, 5, 40, 5, stroke="#000", arrow="end"), Text(20, 2, "1 m", 2)),
                  meta=Meta("m")))  # fmt: skip
        story = Timeline(d).draw_in("m", for_s=1, ease="linear")
        line, words = story.at(0.5).items[0].items
        assert (line.x2, line.arrow) == (20, "")
        assert words.opacity == 0.5
        assert story.at(1).items[0].items[0].arrow == "end"
        back = Timeline(d).draw_in("m", for_s=1, ease="linear", reverse=True)
        assert back.at(0.25).items[0].items[0].x1 == 30


class TestEase:
    @pytest.mark.parametrize("name", EASES)
    def test_from_start_to_end_without_going_back(self, name):
        ways = [ease(name, i / 50) for i in range(51)]
        assert (ways[0], ways[-1]) == (0, 1)
        assert ways == sorted(ways)


class TestFile:
    def test_plays_with_css_only_and_is_still_for_reduced_motion(self):
        story = Timeline(scene()).show(kind="device").draw_in("cord").set_state("led", state="up")
        svg = story.svg()
        xml.dom.minidom.parseString(svg)
        assert b"<script" not in svg and b"<animate" not in svg
        css = css_of(svg)
        still, motion = css.split("@media (prefers-reduced-motion: no-preference)")
        assert " animation: " not in still and " animation: " in motion
        assert "opacity: 0; }" not in re.sub(r"@keyframes.*", "", still)

    def test_keyframes_say_what_the_drawing_shows(self):
        story = Timeline(scene(), hold_s=1).draw_in("cord", at_s=1, for_s=2)
        css = css_of(story.svg())
        assert (
            "{ 0% { stroke-dashoffset: 1; animation-timing-function: step-end; } "
            "25% { stroke-dashoffset: 1; animation-timing-function: ease-in-out; } "
            "75% { stroke-dashoffset: 0; animation-timing-function: step-end; } "
            "100% { stroke-dashoffset: 0; } }"
        ) in css
        assert ' pathLength="1"' in story.svg().decode()

    def test_a_dashed_line_shows_through_a_mask(self):
        svg = Timeline(scene()).draw_in("spare").svg().decode()
        assert svg.count("<mask ") == 1
        assert "stroke-dasharray=" in svg.split("</mask>")[1]

    def test_each_state_has_its_turn(self):
        svg = Timeline(scene()).set_state("led", state="up", label="Link up", at_s=1).svg()
        assert svg.decode().count('data-id="led"') == 2
        assert "visibility: hidden" in css_of(svg)

    def test_parts_that_move_alike_share_a_rule(self):
        svg = Timeline(scene()).show("a", "b", "words").svg().decode()
        assert svg.count("@keyframes") == 1
        assert svg.count('<g class="ictdraw-m0">') == 3

    def test_loops_and_the_still_moment(self):
        story = Timeline(scene()).show("a", at_s=1, for_s=0)
        assert "s linear 2 forwards" in css_of(story.svg(loops=2))
        assert ".ictdraw-m0 { opacity: 0; }" in css_of(story.svg(still_s=0))

    def test_metadata_and_a_name(self, tmp_path):
        story = Timeline(scene()).show("a")
        assert b"<dc:title>Up</dc:title>" in story.svg(metadata={"title": "Up"})
        story.save(str(tmp_path / "a.svg"))
        assert (tmp_path / "a.svg").read_bytes() == story.svg()

    def test_an_ordinary_file_has_no_trace_of_it(self):
        assert b"pathLength" not in svg_file(scene())


class TestLights:
    def test_a_blinking_light_blinks_in_the_drawing_too(self):
        port = Component("port", (Rect(0, 0, 4, 4), Circle(2, 2, 1, style="lamp")))
        d = Drawing(styles={"lamp": Style(fill="#7a7872"),
                            "lamp:busy": Style(fill="#2e9e44", animation="blink")})  # fmt: skip
        d.add(Use(port, meta=Meta("p")))
        story = Timeline(d).set_state("p", state="busy", at_s=1)
        assert isinstance(story.at(0.6).items[0], Use)
        assert isinstance(story.at(1.2).items[0], Use)  # lit
        assert story.at(1.6).items[0].items[1].opacity == pytest.approx(0.15)

    def test_the_two_descriptions_of_an_animation_agree(self):
        assert set(ANIMATION_S) == set(ANIMATIONS)
        for name, (period, low, smooth) in ANIMATION_S.items():
            frames, how = ANIMATIONS[name]
            assert f"opacity: {low};" in frames
            assert how.startswith(f"{period:g}s ")
            assert ("ease-in-out" in how) is smooth

    def test_a_style_with_no_states_runs_too(self):
        d = Drawing(styles={"lamp": Style(fill="#2e9e44", animation="pulse")})
        css = state_css(d.add(Circle(1, 1, 1, style="lamp")))
        assert "@keyframes ictdraw-pulse" in css
        assert ".d-lamp" in css.split("prefers-reduced-motion: reduce")[1]


class TestGroupOpacity:
    def test_svg_and_its_limits(self):
        d = Drawing().add(Group((Rect(0, 0, 5, 5, fill="#000000"),), opacity=0.5))
        assert b'<g opacity="0.5">' in svg_file(d)
        with pytest.raises(ICTDesignError):
            Group((), opacity=1.5)

    def test_png_mixes_the_group_as_one_picture(self):
        pytest.importorskip("PIL")
        from ictdesign.draw.png import to_image

        d = Drawing(view=(0, 0, 10, 10)).add(
            Group((Rect(0, 0, 10, 10, fill="#000000"), Rect(0, 0, 10, 10, fill="#ff0000")),
                  opacity=0.5))  # fmt: skip
        assert to_image(d, width_px=20).getpixel((10, 10))[:3] in ((255, 127, 127),
                                                                    (255, 128, 128))  # fmt: skip

    def test_pdf_gives_it_to_each_shape(self):
        pytest.importorskip("reportlab")
        from ictdesign.draw.pdf import pdf_file

        def page(opacity):
            return pdf_file(Drawing().add(Group((Rect(0, 0, 5, 5, fill="#000000"),),
                                                opacity=opacity)))  # fmt: skip

        assert b"/ca .5" in page(0.5) or b"/ca 0.5" in page(0.5)
        assert b"/ca" not in page(None)


# --- callouts ------------------------------------------------------------------------------------


def callouts(d: Drawing) -> list[Group]:
    """The callouts on a drawing, out of the groups that move and fade them."""
    out = []

    def visit(items):
        for it in items:
            if isinstance(it, Group):
                if it.meta.kind == "callout" and it.items:
                    out.append(it)
                visit(it.items)

    visit(d.items)
    return out


def boxed(d: Drawing) -> tuple[float, float, float, float]:
    """The box around the one callout of a drawing, where it is drawn."""
    boxes = []

    def visit(items, t):
        for it in items:
            if isinstance(it, Group):
                if it.meta.kind == "callout":
                    boxes.append(_callouts.bounds(d, it, t))
                else:
                    visit(it.items, t @ it.transform)

    visit(d.items, IDENTITY)
    (box,) = boxes
    return box


def test_an_arrow_comes_stays_and_goes():
    d = scene()
    t = Timeline(d).point_at("led", text="Link light", for_s=1, stay_s=2)
    assert t.end_s == pytest.approx(3.3)
    assert callouts(t.at(0)) == [] == callouts(t.at(t.end_s))
    assert [type(i) for i in callouts(t.at(0.4))[0].items] == [Line]  # its shaft, half drawn
    assert "Link light" in str(callouts(t.at(2))[0].items)
    assert d.items == scene().items  # the drawing itself is as it was


def test_an_arrow_points_at_the_edge_of_a_part_from_its_side():
    t = Timeline(scene()).point_at("a", side="top", size=2, stay_s=None)
    tip = boxed(t.at(t.end_s))[3]
    assert tip == pytest.approx(10 - 0.25 * 2)  # the box starts at y = 10
    assert boxed(Timeline(scene()).point_at(to=(50, 25), side="left", size=2).at(1))[2] == (
        pytest.approx(49.5)
    )


def test_an_arrow_from_a_side_with_no_room_goes_in_over_its_part():
    d = Drawing(view=(0, 0, 100, 50)).add(Rect(40, 5, 58, 40, meta=Meta("rack")))
    x0, _, x1, _ = boxed(Timeline(d).point_at("rack", side="right", size=2).at(1))
    assert x0 == pytest.approx(93)  # 7 long, up to the drawing's edge
    assert x1 == pytest.approx(100)
    tip = boxed(Timeline(d).point_at("rack", side="right", size=2, length=60).at(1))[0]
    assert tip == pytest.approx(69)  # no further than the middle


def test_an_arrow_to_a_line_points_half_way_along_it():
    x0, _, x1, y1 = boxed(Timeline(scene()).point_at("cord", side="top", size=2).at(1))
    assert ((x0 + x1) / 2, y1) == (pytest.approx(50), pytest.approx(14.5))


def test_an_arrow_keeps_clear_and_in_view():
    d = Drawing(view=(0, 0, 100, 50)).add(
        Rect(0, 0, 100, 50, fill="#ffffff"),
        Rect(45, 0, 10, 8, meta=Meta("top")),
        Rect(0, 0, 40, 30),
        Rect(60, 0, 40, 30),
    )
    x0, y0, x1, y1 = boxed(Timeline(d).point_at("top", text="Here", size=3).at(1))
    assert (x0 >= 0, y0 >= 8, x1 <= 100, y1 <= 50) == (True,) * 4  # only from under it


def test_a_ring_goes_around_a_part():
    x0, y0, x1, y1 = boxed(Timeline(scene()).ring("led", size=2).at(1))
    assert (x0 + x1) / 2 == pytest.approx(95, abs=0.1) and (y0 + y1) / 2 == pytest.approx(15)
    assert x0 < 94 and x1 > 96
    long = Timeline(scene()).ring("cord", size=2)
    assert isinstance(callouts(long.at(1))[0].items[0], Polyline)


def test_a_ring_round_a_part_that_fills_the_drawing_stays_in_it():
    d = Drawing(view=(-5, 0, 60, 100)).add(Rect(0, 1, 20, 98, meta=Meta("rack")))
    points = callouts(Timeline(d).ring("rack", size=5).at(1))[0].items[0].points
    ys, xs = {y for _, y in points}, {x for x, _ in points}
    assert ys == {0.5, 99.5}  # half its line's width from the edges
    assert xs == {-2, 10, 22}  # where there is room, as wide as ever


def test_callouts_go_where_their_part_goes():
    t = Timeline(scene()).label("a", text="Moving", at_s=0, for_s=0.5, stay_s=10)
    t.travel("a", along=((0, 0), (40, 0), (40, 20)), at_s=1, for_s=2, ease="linear")
    before, after = boxed(t.at(1)), boxed(t.at(3))
    assert [b - a for a, b in zip(before, after, strict=True)] == pytest.approx([40, 20, 40, 20])
    late = Timeline(scene()).travel("a", along=((0, 0), (40, 0)), for_s=1).point_at(
        "a", side="top", size=2)  # fmt: skip
    x0, _, x1, _ = boxed(late.at(2))
    assert (x0 + x1) / 2 == pytest.approx(45)  # over the part where it is now


def test_a_callout_follows_a_part_inside_a_group_that_moves_and_is_turned():
    d = Drawing(view=(0, 0, 100, 50)).add(
        Group((Rect(0, 0, 4, 4, meta=Meta("in")),), Transform.rotate(90), meta=Meta("out"))
    )
    t = Timeline(d).label("in", text="x", at_s=0, for_s=0.1, stay_s=9)
    t.travel("in", along=((0, 0), (0, 10)), at_s=1, for_s=1)  # down in the group is right here
    a, b = boxed(t.at(0.9)), boxed(t.at(2))
    assert b[0] - a[0] == pytest.approx(10) and b[1] - a[1] == pytest.approx(0)


def test_a_tour_stops_at_each_note_and_ends_in_its_place():
    way = ((0, 0), (60, 0), (60, 30))
    t = Timeline(scene()).tour(
        "a", along=way, notes={0: "Dock", 1: "Hall", -1: "Row"}, stop_s=1, for_s=3, into_place=True
    )
    where = {s: t._moved((0,), s) for s in (0.5, 3, 3.9, 6)}
    assert where[0.5] == (-60, -30)  # at the first point, which has a note
    assert where[3] == where[3.9] == (0, -30)  # 2 s to go 60 of 90
    assert where[6] == (0, 0)
    said = [re.findall(r"text='(\w+)'", str(callouts(t.at(s)))) for s in (0.9, 2, 3.9, 6)]
    assert said == [["Dock"], ["Dock"], ["Hall"], ["Row"]]


def test_a_tour_without_stops_goes_by():
    t = Timeline(scene()).tour("a", along=((0, 0), (50, 0), (100, 0)), notes={1: "Half way"},
                               stop_s=0, for_s=2, ease="linear")  # fmt: skip
    assert t._moved((0,), 1.0)[0] == pytest.approx(50)
    assert callouts(t.at(0.9)) == [] and callouts(t.at(1.2))


def test_a_spotlight_dims_the_rest_but_not_the_page():
    d = scene()
    d.items.insert(0, Rect(0, 0, 100, 50, fill="#ffffff", meta=Meta("page")))
    t = Timeline(d).spotlight("led", dim=0.2, for_s=1, stay_s=1)
    during = dict(opacities(t.at(1.5)))
    assert during["page"] == during["led"] == 1 and during["a"] == during["cord"] == 0.2
    assert set(dict(opacities(t.at(t.end_s))).values()) == {1}


def opacities(d: Drawing) -> list[tuple[str, float]]:
    out = []

    def visit(items, k):
        for it in items:
            own = k * (it.opacity if isinstance(it, Group) and it.opacity is not None else 1)
            if it.meta.id:
                out.append((it.meta.id, own))
            if isinstance(it, Group):
                visit(it.items, own)

    visit(d.items, 1.0)
    return out


def test_a_spotlight_moves_on_and_ends():
    t = Timeline(scene()).spotlight("a", stay_s=None).spotlight("cord", stay_s=None).spotlight()
    assert t.end_s == pytest.approx(1.2)
    first, second = dict(opacities(t.at(0.4))), dict(opacities(t.at(0.8)))
    assert (first["a"], first["cord"]) == (1, 0.15) and (second["a"], second["cord"]) == (0.15, 1)
    assert set(dict(opacities(t.at(1.2))).values()) == {1}


def test_a_dimmed_part_can_still_come_in():
    t = Timeline(scene()).show("a", at_s=1, for_s=1).spotlight("cord", at_s=0, stay_s=5)
    assert "a" not in dict(opacities(t.at(0.5)))
    assert dict(opacities(t.at(3)))["a"] == pytest.approx(0.15)


def test_a_pulse_comes_back():
    t = Timeline(scene()).pulse("a", times=2, for_s=1, low=0.5)
    assert [dict(opacities(t.at(s)))["a"] for s in (0, 0.5, 1, 1.5, 2)] == [1, 0.5, 1, 0.5, 1]


def test_a_named_callout_can_be_hidden_and_others_are_never_picked():
    t = Timeline(scene()).ring("a", stay_s=None, name="mark").caption("Look", stay_s=None)
    t.hide("mark", for_s=0.5)
    assert len(callouts(t.at(t.end_s))) == 1
    with pytest.raises(TimelineError, match="No part"):
        t.show(kind="callout")
    with pytest.raises(TimelineError, match="No part"):
        t.show("mar*")


def test_callouts_are_drawn_over_every_layer_and_play_in_the_file():
    t = Timeline(scene()).tour("a", along=((0, 0), (50, 0)), notes={0: "Go", 1: "There"})
    svg = t.point_at("led", text="Light").caption("Done").svg()
    xml.dom.minidom.parseString(svg)
    text = svg.decode()
    assert text.index('data-kind="callout"') > text.index("cabling/labels")
    assert "transform: translate(50px, 0px)" in css_of(svg)


@pytest.mark.parametrize(
    ("step", "options", "why"),
    [
        ("point_at", {"side": "up"}, "side is one of"),
        ("point_at", {"length": 0}, "length must"),
        ("point_at", {"to": (1, 1)}, "not both"),
        ("point_at", {"for_s": 0}, "for_s above 0"),
        ("ring", {"shape": "star"}, "shape is"),
        ("ring", {"size": 0}, "size must"),
        ("ring", {"stay_s": -1}, "stay_s"),
        ("label", {"text": "x", "side": "top"}, "side is one of"),
        ("spotlight", {"dim": 1}, "dim is"),
        ("spotlight", {"stay_s": -1}, "stay_s"),
        ("pulse", {"times": 0}, "times of 1"),
        ("pulse", {"for_s": 0.2}, "third of a second"),
        ("tour", {"along": ((0, 0),), "notes": {}}, "some length"),
        ("tour", {"along": ((0, 0), (1, 0)), "notes": {2: "x"}}, "points 0 to 1"),
    ],
)
def test_callouts_that_cannot_be_drawn_say_why(step, options, why):
    with pytest.raises(TimelineError, match=why):
        getattr(Timeline(scene()), step)("a", **options)


def test_a_tour_takes_one_part_and_a_first_move():
    with pytest.raises(TimelineError, match="several"):
        Timeline(scene()).tour("*", along=((0, 0), (1, 0)), notes={})
    moved = Timeline(scene()).slide_in("a", dx=5)
    with pytest.raises(TimelineError, match="first move"):
        moved.travel("a", along=((0, 0), (1, 0)), into_place=True)


# --- the camera ---


def shown(d: Drawing, name: str) -> tuple[float, ...]:
    """The box of a part on the drawing, through the groups that move it."""

    def visit(items, t):
        for it in items:
            if it.meta.id == name:
                yield bounds(d, it, t)
            elif isinstance(it, Group):
                yield from visit(it.items, t @ it.transform)

    return next(visit(d.items, IDENTITY))


def test_the_camera_goes_to_a_part_and_back():
    t = Timeline(scene()).zoom("b", for_s=1).wait(1).zoom(for_s=1)
    assert t.end_s == 3
    x0, y0, x1, y1 = shown(t.at(1), "b")
    # 10 by 10 with 15% round it is 13 of the 50 high; it is at the right edge, so it stays there
    assert y1 - y0 == pytest.approx(500 / 13)
    assert (y0 + y1) / 2 == pytest.approx(25)
    assert x1 == pytest.approx(100)
    assert shown(t.at(2), "b") == pytest.approx((x0, y0, x1, y1))
    assert ids(t.at(3)) == ids(scene())
    half = shown(t.at(0.5), "b")
    assert half[3] - half[1] == pytest.approx((10 + 500 / 13) / 2)


def test_the_camera_shows_an_area_and_never_past_the_drawing():
    t = Timeline(scene()).zoom(to=((50, 40), (30, 30)), for_s=0)
    group = t.at(0).items[0]
    assert group.clip == (0, 0, 100, 50)
    move = group.items[0].transform
    assert move.apply(30, 30) == pytest.approx((0, 0))
    assert move.apply(50, 40) == pytest.approx((100, 50))
    whole = Timeline(scene()).zoom(to=((-500, -500), (500, 500)), for_s=1)
    assert ids(whole.at(1)) == ids(scene())


def test_callouts_suit_what_the_camera_shows_and_a_caption_stays():
    t = Timeline(scene()).zoom("led", for_s=1)
    t.point_at("led", text="On", stay_s=None).caption("Look", stay_s=None)
    d = t.at(t.end_s)
    camera, caption = d.items
    arrow = callouts(camera.items[0])[0]
    words = next(i for i in arrow.items if isinstance(i, Text))
    scale = camera.items[0].transform.a
    assert scale > 10
    assert words.size * scale == pytest.approx(callouts(d)[-1].items[0].size)
    assert caption.items[0].text == "Look"
    near = bounds(d, words)
    x, y, w, h = t._seen(t.end_s).view
    assert x <= near[0] and near[2] <= x + w and y <= near[1] and near[3] <= y + h


def test_the_camera_in_an_svg_scales_a_group():
    svg = Timeline(scene()).zoom("b", for_s=1).svg(fonts=False).decode()
    xml.dom.minidom.parseString(svg)
    assert "scale(1);" in svg
    assert "scale(3.84615385);" in svg
    assert "clip-path" in svg
    assert 'data-kind="camera"' in svg
    assert "scale(" not in Timeline(scene()).show("b").svg(fonts=False).decode()


@pytest.mark.parametrize(("said", "why"), [
    ({"ids": ("b",), "to": ((0, 0), (1, 1))}, "not both"),
    ({"to": ((5, 5), (5, 5))}, "empty"),
    ({"ids": ("b",), "margin": -1}, "margin"),
    ({"ids": ("b",), "ease": "bounce"}, "ease"),
    ({"ids": ("gone",)}, "gone"),
    ({"at_s": 0}, "before"),
])  # fmt: skip
def test_a_camera_move_that_cannot_be_is_refused(said, why):
    t = Timeline(scene()).zoom("a", for_s=1)
    with pytest.raises(TimelineError, match=why):
        t.zoom(*said.pop("ids", ()), **said)


def _ends() -> Drawing:
    """Two devices with a port and a name each, joined by a cord."""
    d = Drawing(view=(0, 0, 100, 50), styles=dict(STYLES))
    for x, n in ((0, "a"), (90, "b")):
        d.add(Rect(x, 10, 10, 10, meta=Meta(n, "device")),
              Circle(x + 5, 15, 1, meta=Meta(f"port-{n}", "port", part_of=n)),
              Text(x + 5, 24, n.upper(), 4, meta=Meta(part_of=n)))  # fmt: skip
    d.add(Line(10, 15, 90, 15, style="cord", meta=Meta("cord", joins=("port-a", "port-b"))))
    return d


def _shown(d: Drawing) -> dict[str, tuple[float, float]]:
    """Where what is to see is, from its place in the drawing, by its id or its words."""
    out: dict[str, tuple[float, float]] = {}

    def visit(items, opacity, dx, dy):
        for it in items:
            style = getattr(it, "opacity", None)
            o = opacity * (1.0 if style is None else style)
            if isinstance(it, Group):
                t = it.transform or IDENTITY
                visit(it.items, o, dx + t.e, dy + t.f)
            elif o > 0.01 and (name := it.meta.id or getattr(it, "text", "")):
                out[name] = dx, dy

    visit(d.items, 1.0, 0.0, 0.0)
    return out


def test_what_is_drawn_for_a_part_moves_with_it_and_its_cords_wait() -> None:
    t = Timeline(_ends()).slide_in("a", dy=-10, at_s=1, for_s=2, ease="linear")
    before, half, after = _shown(t.at(0)), _shown(t.at(2)), _shown(t.at(3))
    assert "cord" not in before and "cord" not in half and after["cord"] == (0, 0)
    assert half["a"] == half["port-a"] == half["A"] == pytest.approx((0, -5))
    assert half["b"] == half["port-b"] == half["B"] == (0, 0)
    assert set(after) == set(_shown(_ends()))


def test_a_part_goes_away_with_what_is_drawn_for_it_and_its_cords() -> None:
    t = Timeline(_ends()).hide("a", for_s=0.5).show("a", at_s=2, for_s=0.5)
    assert set(_shown(t.at(1))) == {"b", "port-b", "B"}
    assert set(_shown(t.at(2.5))) == set(_shown(_ends()))


def test_a_step_on_a_cord_or_a_port_decides_for_it() -> None:
    t = Timeline(_ends()).show("cord", at_s=0, for_s=0.5).hide("a", at_s=1, for_s=0.5)
    assert "cord" in _shown(t.at(2)) and "port-a" not in _shown(t.at(2))
    t = Timeline(_ends()).hide("a", at_s=0, for_s=0.5).show("port-a", at_s=1, for_s=0.5)
    assert "port-a" in _shown(t.at(2)) and "a" not in _shown(t.at(2))


def test_a_cord_fades_as_an_end_leaves_and_waits_for_the_last_to_land() -> None:
    t = Timeline(_ends())
    t.travel("a", along=[(5, 15), (5, 40), (5, 15)], at_s=1, for_s=1)
    t.travel("b", along=[(95, 15), (95, 40), (95, 15)], at_s=1.5, for_s=1)
    there = [s / 10 for s in range(31) if "cord" in _shown(t.at(s / 10))]
    assert [s for s in there if s <= 1] == [s / 10 for s in range(11)]
    assert not [s for s in there if 1.2 <= s <= 2.3] and 2.5 in there


def test_a_spotlight_and_a_pulse_take_what_is_drawn_for_a_part() -> None:
    lit = Timeline(_ends()).spotlight("a", dim=0.0, for_s=0.5)
    assert set(_shown(lit.at(0.5))) == {"a", "port-a", "A"}
    dark = Timeline(_ends()).pulse("a", times=1, low=0.0, for_s=1)
    assert set(_shown(dark.at(0.5))) == {"b", "port-b", "B", "cord"}


def test_the_svg_moves_what_is_drawn_for_a_part_too() -> None:
    drawn = Timeline(_ends()).slide_in("a", dy=-10, for_s=1).svg().decode()
    assert drawn.count('class="ictdraw-m0"') == 3  # the device, its port and its name
    assert drawn.count('class="ictdraw-m1"') == 1  # the cord


def test_a_device_in_a_rack_and_an_item_in_a_room_take_theirs_along() -> None:
    from ictdesign import package
    from ictdesign.design import cross_connect
    from ictdesign.spaces import placing

    design = package.load(Path("docs/blog/files/link-racks.ict")).only("design")
    d = cross_connect(design).drawing()
    found = {m.part_of for it in d.items for x in (it, *getattr(it, "items", ()))
             if (m := getattr(x, "meta", None)) is not None}  # fmt: skip
    assert {"rack:A2", "device:SW-A2", "device:FP-B2"} <= found
    plan = placing.from_text(
        "room TR-1, 12 ft x 10 ft\nrack R1, generic-2-post-45u, facing south, clearance front 36 in"
        "\n  left 30 in from west wall\n  rear 24 in from north wall\n"
    )
    room = placing.drawing(plan)
    assert sum(getattr(it, "meta", Meta()).part_of == "item-R1" for it in room.items) >= 3
