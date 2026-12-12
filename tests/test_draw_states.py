"""Parts that change state (``draw.states``, #307): looks per state in every output, the
state written as data and text in SVG, and the stylesheet that shows a state on a page."""

import io

import pytest

from ictdesign.draw import (
    Circle,
    Component,
    Drawing,
    Group,
    Meta,
    Rect,
    Style,
    Text,
    Use,
    to_svg,
    translate,
)
from ictdesign.draw.lower import GroupOp, PathOp, leaves, lower
from ictdesign.draw.states import (
    StateError,
    animations,
    state_css,
    state_styles,
    with_states,
)
from ictdesign.draw.store import from_dict, to_dict

GRAY, GREEN, AMBER, CAGE = "#52514e", "#2e9e44", "#e8a33d", "#c9c7c0"

STYLES = {
    "led": Style(fill=GRAY),
    "led:up": Style(fill=GREEN),
    "led:activity": Style(fill=GREEN, animation="blink"),
    "led:fault": Style(fill=AMBER, animation="blink-fast"),
    "sfp": Style(fill=CAGE),
    "sfp:empty": Style(visible=False),
    "label": Style(color="#000000"),
    "label:fault": Style(color=AMBER),
}

PORT = Component("port", (Rect(0, 0, 10, 8, style="sfp"), Circle(5, 10, 1, style="led")))


def port(state: str = "", label: str = "") -> Group:
    return Group((Rect(0, 0, 10, 8, style="sfp"), Circle(5, 10, 1, style="led"),
                  Text(5, 14, "1", 2, style="label")),
                 meta=Meta.of("p1", "port", state=state, state_label=label),
                 title="Port 1")  # fmt: skip


def drawing(*items) -> Drawing:
    return Drawing(styles=dict(STYLES)).add(*items)


def fills(d: Drawing, **kw) -> list:
    return [op.fill if isinstance(op, PathOp) else op.color
            for op, _ in leaves(lower(d, **kw))]  # fmt: skip


class TestLooks:
    def test_a_part_in_a_state_draws_its_shapes_in_that_state(self):
        assert fills(drawing(port())) == [CAGE, GRAY, "#000000"]
        assert fills(drawing(port("up"))) == [CAGE, GREEN, "#000000"]
        assert fills(drawing(port("fault"))) == [CAGE, AMBER, AMBER]

    def test_a_shape_s_own_state_wins_over_its_part_s(self):
        led = Circle(0, 0, 1, style="led", meta=Meta.of(state="fault"))
        d = drawing(Group((led,), meta=Meta.of("p", state="up")))
        assert d.style(led, state="up").fill == AMBER
        assert fills(d) == [AMBER]

    def test_a_state_without_a_look_keeps_the_style(self):
        assert fills(drawing(port("testing"))) == [CAGE, GRAY, "#000000"]

    def test_the_theme_has_looks_for_states_too(self):
        d = drawing(port("up"))
        theme = {"led:up": Style(fill="#00ff00"), "led": Style(fill="#111111")}
        assert fills(d, theme=theme)[1] == "#00ff00"
        assert fills(drawing(port()), theme=theme)[1] == "#111111"

    def test_a_shape_s_own_color_wins_over_its_state(self):
        led = Circle(0, 0, 1, fill="#123456", style="led")
        assert fills(drawing(Group((led,), meta=Meta.of(state="up")))) == ["#123456"]

    def test_a_style_that_isn_t_visible_leaves_its_shapes_out(self):
        assert fills(drawing(port("empty"))) == [GRAY, "#000000"]

    def test_hidden_shapes_are_kept_and_marked_for_svg(self):
        ops = [op for op, _ in leaves(lower(drawing(port("empty")), hidden=True))]
        assert [op.hidden for op in ops] == [True, False, False]

    def test_a_placed_component_takes_its_state(self):
        d = drawing(Use(PORT, meta=Meta.of("a", state="up")),
                    Use(PORT, translate(20, 0), meta=Meta.of("b")))  # fmt: skip
        uses = [op for op in lower(d) if isinstance(op, GroupOp)]
        assert [u.state for u in uses] == ["up", ""]
        assert [op.fill for op in uses[0].items] == [CAGE, GREEN]
        assert [op.fill for op in uses[1].items] == [CAGE, GRAY]


class TestSvg:
    def test_the_state_is_data_and_words(self):
        svg = to_svg(drawing(port("up", "Link up")))
        assert ('<g data-id="p1" data-kind="port" data-state="up" data-state-label="Link up">'
                "<title>Port 1 (Link up)</title>") in svg  # fmt: skip

    def test_the_state_s_name_is_its_words_when_it_has_no_label(self):
        assert "<title>Port 1 (up)</title>" in to_svg(drawing(port("up")))
        led = Circle(0, 0, 1, style="led", meta=Meta.of(state="up"))
        assert "<title>up</title>" in to_svg(drawing(led))

    def test_state_and_its_label_are_not_written_twice_as_data(self):
        svg = to_svg(drawing(Rect(0, 0, 1, 1, meta=Meta("r", "", (("state", "x"),), "on"))))
        assert svg.count("data-state=") == 1

    def test_hidden_shapes_are_written_hidden(self):
        svg = to_svg(drawing(port("empty")), classes=True)
        assert '<rect x="0" y="0" width="10" height="8" fill="#c9c7c0" display="none" ' in svg

    def test_a_component_in_a_state_is_drawn_in_place(self):
        d = drawing(Use(PORT, meta=Meta.of("a", state="up")),
                    Use(PORT, translate(20, 0), meta=Meta.of("b")))  # fmt: skip
        svg = to_svg(d)
        assert svg.count("<use ") == 1 and '<g id="c-port">' in svg
        assert f'<g data-id="a" data-state="up" data-state-label="up"><title>up</title><rect ' \
               f'x="0" y="0" width="10" height="8" fill="{CAGE}"/><circle cx="5" cy="10" r="1" ' \
               f'fill="{GREEN}"/></g>' in svg  # fmt: skip


class TestStateCss:
    def test_rules_for_each_state_over_the_style_s_own(self):
        css = state_css(drawing(port()))
        lines = css.splitlines()
        assert lines[0] == "@keyframes ictdraw-blink { 50% { opacity: 0.15; } }"
        assert ".d-led:not(text) { fill: #52514e; animation: none; }" in lines
        assert ('[data-state="up"] .d-led:not(text), .d-led[data-state="up"]:not(text) '
                "{ fill: #2e9e44; animation: none; }") in lines  # fmt: skip
        assert ('[data-state="fault"] .d-led:not(text), .d-led[data-state="fault"]:not(text) '
                "{ fill: #e8a33d; animation: ictdraw-blink-fast 0.4s step-end infinite; }"
                ) in lines  # fmt: skip
        assert ('[data-state="empty"] .d-sfp:not(text), .d-sfp[data-state="empty"]:not(text) '
                "{ display: none; }") in lines  # fmt: skip
        assert ('[data-state="fault"] text.d-label, text.d-label[data-state="fault"] '
                "{ fill: #e8a33d; }") in lines  # fmt: skip
        assert lines[-1] == ("@media (prefers-reduced-motion: reduce) { .d-led "
                             "{ animation: none !important; } }")  # fmt: skip

    def test_a_shape_s_own_state_comes_after_its_part_s(self):
        lines = state_css(drawing(port())).splitlines()
        part = lines.index(".d-sfp:not(text) { display: inline; }")
        own = lines.index(".d-sfp[data-state]:not(text) { display: inline; }")
        assert part < own

    def test_the_class_prefix_matches_the_svg_s(self):
        css = state_css(drawing(port()), class_prefix="x-")
        assert ".x-led:not(text)" in css and ".d-led" not in css

    def test_empty_without_states(self):
        assert state_css(Drawing(styles={"led": Style(fill=GRAY)})) == ""

    def test_a_state_s_color_needs_one_on_its_style(self):
        d = Drawing(styles={"led": Style(), "led:up": Style(fill=GREEN)})
        with pytest.raises(StateError, match="'led:up' sets fill but 'led' doesn't"):
            state_css(d)

    def test_unknown_animations_are_refused(self):
        d = Drawing(styles={"led": Style(fill=GRAY), "led:up": Style(animation="spin")})
        with pytest.raises(StateError, match="Unknown animation 'spin'; use one of blink"):
            state_css(d)

    def test_state_names_must_be_css_safe(self):
        d = Drawing(styles={"led": Style(fill=GRAY), 'led:a"b': Style(fill=GREEN)})
        with pytest.raises(StateError, match="can't be written as CSS"):
            state_css(d)


class TestStates:
    def test_animations(self):
        assert animations() == ("blink", "blink-fast", "pulse")

    def test_state_styles(self):
        assert state_styles(drawing()) == {"led": ("up", "activity", "fault"),
                                           "sfp": ("empty",), "label": ("fault",)}  # fmt: skip

    def test_with_states_sets_parts_by_id(self):
        inner = Rect(0, 0, 1, 1, meta=Meta.of("inner"))
        d = drawing(Group((inner,), meta=Meta.of("outer")), Use(PORT, meta=Meta.of("u")))
        e = with_states(d, {"inner": "up", "u": ("fault", "Fault")})
        assert e.items[0].items[0].meta.state == "up"
        assert e.items[1].meta == Meta("u", "", (), "fault", "Fault")
        assert d.items[0].items[0].meta.state == ""  # the drawing itself is unchanged
        assert e.styles == d.styles and e.items is not d.items

    def test_with_states_refuses_unknown_ids(self):
        with pytest.raises(StateError, match="No part has the id 'nope'"):
            with_states(drawing(port()), {"nope": "up"})

    def test_meta_shows_its_state_only_when_it_has_one(self):
        assert repr(Meta.of("p")) == "Meta(id='p', kind='', data=())"
        assert repr(Meta.of("p", state="up")) == "Meta(id='p', kind='', data=(), state='up')"
        assert Meta.of(state="up")

    def test_states_are_stored(self):
        d = drawing(port("up", "Link up"))
        back = from_dict(to_dict(d))
        assert back.items == d.items and back.styles == d.styles


class TestOtherOutputs:
    def test_pdf_and_png_draw_the_state(self):
        pytest.importorskip("reportlab")
        pytest.importorskip("PIL")
        from ictdesign.draw.pdf import pdf_file
        from ictdesign.draw.png import to_image

        d = drawing(port("empty")).fit(1)
        assert pdf_file(d).startswith(b"%PDF")
        image = to_image(drawing(Circle(5, 5, 4, style="led", meta=Meta.of(state="up")))
                         .fit(1), dpi=50).convert("RGB")  # fmt: skip
        assert image.getpixel((image.width // 2, image.height // 2)) == (0x2E, 0x9E, 0x44)

    def test_dxf_draws_the_state_and_places_a_stated_component_in_place(self):
        ezdxf = pytest.importorskip("ezdxf")
        from ictdesign.draw.dxf import to_dxf

        d = drawing(Use(PORT, meta=Meta.of("a", state="empty")),
                    Use(PORT, translate(20, 0), meta=Meta.of("b")))  # fmt: skip
        msp = ezdxf.read(io.StringIO(to_dxf(d).decode())).modelspace()
        assert len(msp.query("INSERT")) == 1  # "b" as the block
        assert len(msp.query("CIRCLE")) == 1 and not msp.query("LWPOLYLINE")  # "a", no cage
