"""Animated SVG files: ``svg_file(animate=True)`` with each part's state animation in the
file, and ``svg_frames`` stepping through drawings, still for reduced motion."""

import re
import xml.dom.minidom

import pytest

from ictdesign.draw import Circle, Drawing, Meta, Rect, Style, svg_file, svg_frames

STYLES = {
    "led": Style(fill="#52514e"),
    "led:up": Style(fill="#2e9e44"),
    "led:fault": Style(fill="#e8a33d", animation="blink-fast"),
}


def led(state: str, r: float = 1) -> Drawing:
    d = Drawing(view=(0, 0, 10, 10), styles=dict(STYLES))
    return d.add(Circle(5, 5, r, style="led", meta=Meta.of("led", "led", state=state)))


def style_of(svg: bytes) -> str:
    return re.search(r"<style>(.*?)</style>", svg.decode(), re.S).group(1)


class TestAnimatedFile:
    def test_the_state_stylesheet_is_in_the_file(self):
        svg = svg_file(led("fault"), animate=True)
        css = style_of(svg)
        assert "@keyframes ictdraw-blink-fast" in css
        assert "prefers-reduced-motion: reduce" in css
        assert 'class="d-led"' in svg.decode()
        xml.dom.minidom.parseString(svg)  # well formed, with the rules escaped

    def test_a_still_file_is_unchanged(self):
        assert svg_file(led("fault")) == svg_file(led("fault"), animate=False)
        assert b"<style>" not in svg_file(led("fault"))

    def test_a_drawing_without_states_gets_no_style(self):
        d = Drawing(view=(0, 0, 10, 10)).add(Rect(0, 0, 5, 5, fill="#000000"))
        assert b"<style>" not in svg_file(d, animate=True)


class TestFrames:
    def test_each_frame_has_its_turn(self):
        svg = svg_frames([led("up"), led("fault"), led("")], [1, 2, 1])
        css = style_of(svg)
        assert "@keyframes ictdraw-frame-0 { 0% { visibility: visible; } 25% { visibility: " \
               "hidden; } }" in css  # fmt: skip
        assert (
            "@keyframes ictdraw-frame-1 { 0% { visibility: hidden; } 25% { visibility: "
            "visible; } 75% { visibility: hidden; } }"
        ) in css
        assert "@keyframes ictdraw-frame-2 { 0% { visibility: hidden; } 75% { visibility: " \
               "visible; } }" in css  # fmt: skip
        assert ".ictdraw-frame-0 { animation: ictdraw-frame-0 4s step-end infinite; }" in css
        xml.dom.minidom.parseString(svg)

    def test_reduced_motion_shows_the_still_frame(self):
        css = style_of(svg_frames([led("up"), led("fault")], 1, still=0))
        assert ".ictdraw-frame { visibility: hidden; }" in css
        assert ".ictdraw-frame-0 { visibility: visible; }" in css
        motion = css[css.index("@media (prefers-reduced-motion: no-preference)") :]
        assert "animation: ictdraw-frame-1" in motion.split("}\n")[0]
        assert ".ictdraw-frame-1 { visibility: visible; }" in style_of(
            svg_frames([led("up"), led("fault")], 1)
        )  # the last by default

    def test_frames_keep_their_states_and_ids_apart(self):
        svg = svg_frames([led("up"), led("fault")], 1).decode()
        assert 'class="f0-led"' in svg and 'class="f1-led"' in svg
        css = style_of(svg.encode())
        assert '[data-state="fault"] .f1-led' in css
        assert css.count("@keyframes ictdraw-blink-fast") == 1

    def test_the_file_takes_the_first_frame_s_size_and_a_title(self):
        svg = svg_frames([led("up"), led("fault", 2)], 1, title="A light").decode()
        assert '<svg viewBox="0 0 10 10" role="img"' in svg
        assert 'width="10mm" height="10mm"' in svg
        assert "<title>A light</title>" in svg

    @pytest.mark.parametrize(
        ("frames", "seconds", "still"),
        [([], 1, -1), ([Drawing()], [1, 2], -1), ([Drawing()], 0, -1), ([Drawing()], 1, 1)],
    )
    def test_bad_arguments_say_what_to_change(self, frames, seconds, still):
        with pytest.raises(ValueError):
            svg_frames(frames, seconds, still=still)
