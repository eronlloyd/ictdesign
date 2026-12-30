"""Timelines (``draw.animate``): when each part comes in, and the same moments in the drawing and
in the SVG file's stylesheet."""

import re
import xml.dom.minidom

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
    Use,
    svg_file,
)
from ictdesign.draw.animate import EASES, Timeline, TimelineError, _cut, ease
from ictdesign.draw.drawing import curve_points
from ictdesign.draw.states import ANIMATION_S, ANIMATIONS, state_css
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
