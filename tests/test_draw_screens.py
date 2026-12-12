"""Screens and partial redraws (#310): a drawing shown in a box on a part, text set to fit a
display, and one part written as it is in the whole SVG, for a page to swap."""

import pytest

from ictdesign.draw import (
    Component,
    Drawing,
    Group,
    Line,
    Meta,
    Rect,
    Style,
    Text,
    Use,
    to_svg,
    to_svg_fragment,
    translate,
)
from ictdesign.draw.screens import screen, screen_text
from ictdesign.draw.svg import FragmentError


def trace(end_y: float = 40) -> Drawing:
    d = Drawing(view=(0, 0, 100, 50), styles={"trace": Style(stroke="#2e9e44", width=0.8)})
    return d.add(Line(0, 10, 100, end_y, style="trace"), Text(50, 45, "1550 nm", 4))


def instrument(end_y: float = 40) -> Drawing:
    d = Drawing(styles={"trace": Style(stroke="#ffffff")})
    d.add(Rect(0, 0, 120, 80, fill="#3a3936"))
    screen(d, trace(end_y), (10, 10, 80, 60), background="#0b0b0b",
           meta=Meta.of("otdr-screen", "screen"))  # fmt: skip
    return d.fit()


class TestScreen:
    def test_fits_its_content_in_the_box_and_clips_to_it(self):
        g = instrument().items[1]
        assert g.clip == (10, 10, 80, 60) and g.meta.id == "otdr-screen"
        inner = g.items[1]
        assert inner.transform.apply(0, 0) == pytest.approx((10, 20))  # centered down the box
        assert inner.transform.apply(100, 50) == pytest.approx((90, 60))

    def test_fill_stretches_it(self):
        g = screen(Drawing(), trace(), (0, 0, 50, 50), fit="fill")
        assert g.items[0].transform.apply(100, 50) == pytest.approx((50, 50))

    def test_its_styles_are_its_own(self):
        d = instrument()
        assert d.styles["trace"].stroke == "#ffffff"
        assert d.styles["otdr-screen/trace"].stroke == "#2e9e44"
        line = d.items[1].items[1].items[0]
        assert line.style == "otdr-screen/trace" and d.style(line).stroke == "#2e9e44"

    def test_components_are_renamed_with_it(self):
        dot = Component("dot", (Rect(0, 0, 1, 1, style="trace"),))
        content = Drawing(view=(0, 0, 10, 10), styles={"trace": Style(fill="#f00")})
        content.add(Use(dot), Group((Use(dot, translate(5, 5)),)))
        d = Drawing()
        screen(d, content, (0, 0, 10, 10))
        assert [c.name for c in d.components()] == ["screen-1/dot"]
        assert d.components()[0].items[0].style == "screen-1/trace"

    def test_writes_in_every_output(self):
        pytest.importorskip("reportlab")
        from ictdesign.draw.pdf import pdf_file
        from ictdesign.draw.png import to_image

        d = instrument()
        assert "clip-path" in to_svg(d) and pdf_file(d).startswith(b"%PDF")
        image = to_image(d, dpi=96).convert("RGB")
        assert image.getpixel((image.width // 2, round(image.height * 0.3))) == (11, 11, 11)

    def test_refuses_an_unknown_fit_or_an_empty_box(self):
        with pytest.raises(ValueError, match="fit must be one of contain, fill"):
            screen(Drawing(), trace(), (0, 0, 1, 1), fit="cover")
        with pytest.raises(ValueError, match="need a width and a height"):
            screen(Drawing(), trace(), (0, 0, 0, 1))


class TestScreenText:
    def test_lines_fit_the_box(self):
        texts = screen_text(["A", "B", "C"], (0, 0, 30, 12), rows=4)
        assert [t.text for t in texts] == ["A", "B", "C"]
        assert texts[0].size == pytest.approx(12 / (4 * 1.2)) and texts[0].valign == "top"
        assert texts[1].y - texts[0].y == pytest.approx(texts[0].size * 1.2)

    def test_anchor(self):
        (t,) = screen_text(["OK"], (10, 0, 20, 5), anchor="end", style="lcd")
        assert (t.x, t.anchor, t.style) == (30, "end", "lcd")


class TestFragment:
    def test_a_part_as_it_is_in_the_whole_drawing(self):
        d = instrument()
        part = to_svg_fragment(d, "otdr-screen")
        assert part.startswith('<g data-id="otdr-screen" data-kind="screen"><clipPath id="clip-1">')
        assert part in to_svg(d)

    def test_the_same_options_give_the_same_element(self):
        d = instrument()
        d.items.insert(0, Group((Rect(0, 0, 1, 1),), clip=(0, 0, 1, 1)))  # clip-1 is taken
        part = to_svg_fragment(d, "otdr-screen", classes=True, id_prefix="a-")
        assert 'clipPath id="a-clip-2"' in part
        assert part in to_svg(d, classes=True, id_prefix="a-", interactive=True)

    def test_only_what_changed_changes(self):
        before, after = instrument(40), instrument(20)
        assert to_svg_fragment(before, "otdr-screen") != to_svg_fragment(after, "otdr-screen")
        whole = to_svg(before).replace(to_svg_fragment(before, "otdr-screen"),
                                       to_svg_fragment(after, "otdr-screen"))  # fmt: skip
        assert whole == to_svg(after)

    def test_wrapped_for_html_parsers(self):
        part = to_svg_fragment(instrument(), "otdr-screen", wrap=True)
        assert part.startswith('<svg xmlns="http://www.w3.org/2000/svg"><g data-id="otdr-screen"')
        assert part.endswith("</g></svg>")

    def test_shapes_and_placed_components_are_parts_too(self):
        port = Component("port", (Rect(0, 0, 2, 2),))
        d = Drawing().add(Rect(0, 0, 5, 5, meta=Meta.of("r", state="up")),
                          Use(port, translate(9, 0), meta=Meta.of("u")))  # fmt: skip
        assert to_svg_fragment(d, "r").startswith('<rect x="0" y="0" width="5" height="5"')
        assert to_svg_fragment(d, "u") == '<use href="#c-port" transform="translate(9 0)" ' \
                                          'data-id="u"/>'  # fmt: skip

    def test_a_part_not_there_or_written_twice(self):
        with pytest.raises(FragmentError, match="'nope' isn't in the drawing"):
            to_svg_fragment(instrument(), "nope")
        two = (Rect(0, 0, 1, 1, layer="equipment"), Rect(2, 0, 1, 1, layer="cabling"))
        d = Drawing().add(Group(two, meta=Meta.of("split")))
        with pytest.raises(FragmentError, match="'split' is written 2 times"):
            to_svg_fragment(d, "split")
        assert to_svg_fragment(d, "split", layers=False).startswith('<g data-id="split">')

    def test_interactive_script_sets_up_a_part_swapped_in(self):
        from ictdesign.draw import interactive_script

        js = interactive_script()
        assert 'root.closest("svg[data-draw-interactive]")' in js and "setup(host, root)" in js

    def test_interactive_script_picks_up_htmx_2_and_htmx_4_swaps(self):
        from ictdesign.draw import interactive_script

        js = interactive_script()
        # htmx 2 fires htmx:load on new content; htmx 4 fires htmx:after:process instead
        assert '"htmx:load"' in js and '"htmx:after:process"' in js
