"""Style files and renderers (draw.styles, #540 step 1)."""

import doctest
from pathlib import Path

import pytest

from ictdesign.draw import (
    Component,
    Drawing,
    Group,
    Meta,
    Polyline,
    Rect,
    Style,
    Text,
    Use,
    to_svg,
)
from ictdesign.draw import styles as st
from ictdesign.draw.dxf import to_dxf
from ictdesign.draw.styles import (
    Categorized,
    Graduated,
    Range,
    Rule,
    RuleBased,
    Single,
    StyleFileError,
    StyleSheet,
    apply_style,
    dumps_style,
    highlight,
    legend,
    legend_entries,
    load_style,
    loads_style,
    ramp,
    save_style,
)
from ictdesign.draw.symbols import SimpleFill, SimpleLine
from ictdesign.draw.transform import translate

TRAY_FILL = Path(__file__).parent / "data" / "tray-fill-style.toml"


def test_doctests():
    assert doctest.testmod(st).failed == 0


def trays(*fills) -> Drawing:
    d = Drawing(view=(0, 0, 100, 100))
    for i, f in enumerate(fills):
        meta = Meta.of(f"T-{i + 1}", "tray", fill_pct=f)
        d.add(Polyline(((0, i * 10), (50, i * 10)), meta=meta))
    return d


def names(d: Drawing) -> list[str]:
    return [it.style for it in d.items]


def test_graduated_ranges_hand_checked():
    g = Graduated("fill", "fill_pct", (Range(0, 40, Style(stroke="#0f0")),
                                       Range(40, 50, Style(stroke="#fa0")),
                                       Range(50, None, Style(stroke="#f00"))))  # fmt: skip
    sheet = StyleSheet("t", renderers=(g,))
    # 40 is in 40-50 (a range holds its lower bound), 50 in 50-, 39.9 in 0-40.
    out = apply_style(trays(39.9, 40, 49.99, 50, 120), sheet)
    assert names(out) == ["fill.0-40", "fill.40-50", "fill.40-50", "fill.50-", "fill.50-"]
    assert out.style(out.items[3]).stroke == "#f00"


def test_a_part_in_no_range_or_without_the_value_is_left_alone():
    sheet = StyleSheet("t", renderers=(Graduated("fill", "fill_pct", (Range(0, 40),)),))
    d = trays(80)
    d.add(Polyline(((0, 0), (1, 0)), meta=Meta.of("X", "tray")))
    assert names(apply_style(d, sheet)) == ["", ""]


def test_from_breaks_colors_along_the_ramp():
    g = Graduated.from_breaks("fill", "fill_pct", (0, 50, 100), ("#000000", "#ffffff"),
                              paint="both", base=Style(width=0.5))  # fmt: skip
    looks = [(r.style.fill, r.style.stroke, r.style.width) for r in g.ranges]
    assert looks == [("#000000", "#000000", 0.5), ("#ffffff", "#ffffff", 0.5)]
    with pytest.raises(StyleFileError, match="must rise"):
        Graduated.from_breaks("f", "v", (0, 0), ("#000000",))


def test_ramp():
    assert ramp(("#000000", "#ffffff"), 0.25) == "#404040"  # 255 * 0.25 = 63.75, rounds to 64
    assert ramp(("#ff0000",), 0.7) == "#ff0000"
    assert ramp(("#000", "#fff"), 2) == "#ffffff"


def test_categorized_with_a_default():
    c = Categorized("svc", "service", (Rule("fiber", Style(stroke="#0bc")),
                                       Rule("copper", Style(stroke="#26d"))),
                    default=Style(stroke="#777"))  # fmt: skip
    d = Drawing()
    for svc in ("fiber", "copper", "power"):
        d.add(Polyline(((0, 0), (1, 0)), meta=Meta.of(svc, "cable", service=svc)))
    out = apply_style(d, StyleSheet("t", renderers=(c,)))
    assert names(out) == ["svc.fiber", "svc.copper", "svc.other"]
    assert [out.style(it).stroke for it in out.items] == ["#0bc", "#26d", "#777"]


def test_categories_by_number():
    c = Categorized("size", "pairs", (Rule("4", Style(stroke="#111")), Rule("25", "big")))
    d = Drawing(styles={"big": Style(stroke="#f00")})
    d.add(Polyline(((0, 0), (1, 0)), meta=Meta.of("a", pairs=25)))
    out = apply_style(d, StyleSheet("t", renderers=(c,)))
    assert out.style(out.items[0]).stroke == "#f00"


def test_rule_based_draws_every_rule_that_holds_and_otherwise():
    r = RuleBased("fill", (Rule("base", Style(stroke="#999"), "fill_pct >= 0"),
                           Rule("over", Style(stroke="#f00"), "fill_pct > 50"),
                           Rule("unknown", Style(stroke="#00f"), otherwise=True)))  # fmt: skip
    d = trays(20, 60)
    d.add(Polyline(((0, 0), (1, 0)), meta=Meta.of("X", "tray")))
    out = apply_style(d, StyleSheet("t", renderers=(r,)))
    assert names(out) == ["fill.base", "fill.base", "fill.over", "fill.unknown"]


def test_applies_and_first_renderer_wins():
    a = Single("trays", Style(stroke="#a00"), applies="kind = 'tray'")
    b = Single("all", Style(stroke="#00a"))
    d = trays(10)
    d.add(Rect(0, 0, 5, 5, meta=Meta.of("R", "rack")), Text(0, 0, "no meta", 2))
    out = apply_style(d, StyleSheet("t", renderers=(a, b)))
    assert names(out) == ["trays.all", "all.all", ""]


def test_group_meta_reaches_its_shapes():
    tray = Group((Polyline(((0, 0), (10, 0))), Text(5, 2, "T-1", 2)),
                 meta=Meta.of("T-1", "tray", fill_pct=60))  # fmt: skip
    d = Drawing().add(tray)
    out = apply_style(d, StyleSheet("t", renderers=(Single("t", Style(stroke="#f00")),)))
    assert [it.style for it in out.items[0].items] == ["t.all", "t.all"]
    assert out.items[0].meta == tray.meta


def test_data_defined_width_hand_calculation():
    # 96 fibers drawn 0.3 + 96 / 24 = 4.3 wide; 12 fibers 0.8 wide; the same width twice
    # shares one computed style.
    r = Single("svc", Style(stroke="#0bc"), data=(("width", "0.3 + count / 24"),))
    d = Drawing()
    for n in (96, 12, 96):
        d.add(Polyline(((0, 0), (1, 0)), meta=Meta.of("c", "cable", count=n)))
    out = apply_style(d, StyleSheet("t", renderers=(r,)))
    assert [out.style(it).width for it in out.items] == pytest.approx([4.3, 0.8, 4.3])
    assert out.items[0].style == out.items[2].style != out.items[1].style


def test_sheet_styles_lie_over_the_drawings():
    d = Drawing(styles={"tray": Style(stroke="#000", width=0.5)})
    d.add(Polyline(((0, 0), (1, 0)), style="tray"))
    out = apply_style(d, StyleSheet("t", {"tray": Style(stroke="#f00")}))
    assert (out.styles["tray"].stroke, out.styles["tray"].width) == ("#f00", 0.5)
    assert d.styles["tray"].stroke == "#000"  # the drawing given is unchanged


def test_a_missing_named_style_is_an_error():
    sheet = StyleSheet("t", renderers=(Single("x", "nowhere"),))
    with pytest.raises(StyleFileError, match="names style 'nowhere'"):
        apply_style(Drawing(), sheet)


def test_legend_follows_the_renderers():
    sheet = load_style(TRAY_FILL)
    entries = legend_entries(sheet)
    assert entries[:3] == [("Tray fill", "Under 40 %", "Tray fill.0-40"),
                           ("Tray fill", "40 to 50 %", "Tray fill.40-50"),
                           ("Tray fill", "50 % and over", "Tray fill.50-")]  # fmt: skip
    styled = apply_style(trays(10), sheet)
    shapes = legend(sheet, styled, 120, 10)
    texts = [s.text for s in shapes if isinstance(s, Text)]
    assert texts[:2] == ["Tray fill", "Under 40 %"]
    boxes = [s for s in shapes if isinstance(s, Rect)]
    assert {b.style for b in boxes} == {"Cabinets.Hot", "Cabinets.Other"}  # fills get boxes
    styled.add(*shapes)
    assert to_svg(styled).startswith("<svg")


# --- files ------------------------------------------------------------------------------------


def test_file_round_trip(tmp_path):
    sheet = load_style(TRAY_FILL)
    assert sheet.name == "Tray fill review"
    assert sheet.styles["tray"].symbol == (SimpleLine("#6b5a17", 4.2), SimpleLine("#f3d36b", 3.4))
    assert sheet.styles["cabinet"].symbol == (SimpleFill("#2d3748"),)
    assert [type(r).__name__ for r in sheet.renderers] == ["Graduated", "Categorized",
                                                           "RuleBased"]  # fmt: skip
    again = loads_style(dumps_style(sheet))
    assert again == sheet
    path = save_style(sheet, tmp_path / "s.toml")
    assert load_style(path) == sheet
    assert dumps_style(load_style(path)) == dumps_style(sheet)  # stable text


def test_every_renderer_kind_round_trips():
    sheet = StyleSheet(
        "all kinds",
        {"a b": Style(fill="#fff", hatch=st.Hatch("ANSI31", 0.5), pattern=(2, 1))},
        (
            Single("one", "a b", label="One", data=(("opacity", "0.5"),)),
            Categorized(
                "c",
                "lower(service)",
                (Rule("fiber", Style(stroke="#0bc")), Rule("12", Style(stroke="#111"))),
                "kind = 'cable'",
                Style(stroke="#777"),
            ),  # fmt: skip
            Graduated(
                "g",
                "v",
                (
                    Range(None, 10, Style(stroke="#000"), "low"),
                    Range(10, None, Style(stroke="#fff")),
                ),
            ),  # fmt: skip
            RuleBased(
                "r", (Rule("x", Style(width=2), "a = 'it''s'"), Rule("y", "a b", otherwise=True))
            ),  # fmt: skip
        ),
        source="ictdesign.dev",
        description='Quotes "and" backslashes \\',
    )
    assert loads_style(dumps_style(sheet)) == sheet


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[styles.a]\nfill = '#fff'", "starts with a \\[style\\] table"),
        ("[style]\nname = 'x'\nschema = 2", "schema 2; this library reads schema 1"),
        ("[style]\nname = 'x'\ncolor = 'red'", "\\[style\\]: unknown key 'color'"),
        ("[style]\nname = 'x'\n[styles.a]\nfil = '#fff'", "\\[styles.a\\]: unknown key 'fil'"),
        (
            "[style]\nname = 'x'\n[styles.a]\nsymbol = [{ type = 'star' }]",
            "no symbol layer type 'star'",
        ),
        (
            "[style]\nname = 'x'\n[styles.a]\nsymbol = [{ type = 'line', pattern = [1] }]",
            "pairs of dash and gap",
        ),
        (
            "[style]\nname = 'x'\n[[renderers]]\nname = 'r'\ntype = 'heatmap'",
            "type is single, categorized",
        ),
        ("[style]\nname = 'x'\n[[renderers]]\nname = 'r'\ntype = 'graduated'", "missing 'value'"),
        (
            "[style]\nname = 'x'\n[[renderers]]\nname = 'r'\ntype = 'single'\napplies = 'a >'",
            "expected a value",
        ),
        (
            "[style]\nname = 'x'\n[[renderers]]\nname = 'r'\ntype = 'single'\n"
            "data = { size = '1' }",
            "data can set",
        ),
        ("[style\nname = 'x'", "Not TOML"),
    ],
)
def test_bad_files_say_where(text, message):
    with pytest.raises(StyleFileError, match=message):
        loads_style(text)


def test_renderer_names_are_unique_and_plain():
    with pytest.raises(StyleFileError, match="share a name"):
        StyleSheet("t", renderers=(Single("a", Style()), Single("a", Style())))
    with pytest.raises(StyleFileError, match=r"without '\.'"):
        Single("a.b", Style())


def test_a_style_file_carries_the_shared_header_and_one_without_it_reads():
    sheet = st.loads_style('[style]\nname = "Plain"\n[styles.tray]\nstroke = "#123456"\n')
    text = st.dumps_style(sheet)
    assert text.startswith('[style]\nformat = "ictdesign.style"\nschema = 1\nname = "Plain"\n')
    assert st.loads_style(text) == sheet
    with pytest.raises(st.StyleFileError, match=r"format is 'ictdesign\.layout'"):
        st.loads_style(text.replace('"ictdesign.style"', '"ictdesign.layout"'))


def test_a_second_highlight_leaves_the_first_alone():
    d = Drawing(view=(0, 0, 20, 10)).add(
        Rect(0, 0, 9, 1, meta=Meta.of("T-1", "tray", fill_pct=62)),
        Rect(0, 4, 9, 1, meta=Meta.of("T-2", "tray", fill_pct=12)),
    )
    red = highlight(d, "fill_pct > 40", Style(fill="#ff0000"))
    both = highlight(red, "fill_pct < 40", Style(fill="#00ff00"))
    assert [both.style(i).fill for i in both.items] == ["#ff0000", "#00ff00"]
    assert red.style(red.items[1]).fill != "#00ff00"


LOADED = {
    "single": Single("load", "over"),
    "categorized": Categorized("load", "fill_pct", (Rule("45", "over"), Rule("50", "over"))),
    "graduated": Graduated("load", "fill_pct", (Range(40, None, "over", "over"),)),
    "rule-based": RuleBased("load", (Rule("over", "over", "fill_pct > 40"),)),
}


def cabinets(kind=Use, fills=(30, 45, 50)) -> Drawing:
    box = Component("cabinet", (Rect(0, 0, 6, 10, style="cabinet"),))
    styles = {"cabinet": Style(fill="#cccccc"), "over": Style(fill="#c53030")}
    return Drawing(view=(0, 0, 100, 20), styles=styles).add(
        *(
            Use(box, translate(10 * i, 0), meta=Meta.of(f"A{i}", "rack", fill_pct=f))
            if kind is Use
            else Group(box.items, translate(10 * i, 0), meta=Meta.of(f"A{i}", "rack", fill_pct=f))
            for i, f in enumerate(fills)
        )
    )


def fills_of(d: Drawing) -> list[str]:
    return [d.style(it).fill for it, _, _ in d.walk()]


@pytest.mark.parametrize("renderer", LOADED.values(), ids=LOADED)
def test_a_placed_component_looks_as_a_group_does(renderer):
    sheet = StyleSheet("Load", renderers=(renderer,))
    placed = apply_style(cabinets(Use), sheet)
    assert fills_of(placed) == fills_of(apply_style(cabinets(Group), sheet))
    assert "#c53030" in fills_of(placed)


def test_placements_with_one_look_share_a_copy_and_the_drawing_is_unchanged():
    d = cabinets()
    red = highlight(d, "fill_pct > 40", Style(fill="#c53030"))
    assert fills_of(red) == ["#cccccc", "#c53030", "#c53030"]
    assert [c.name for c in red.components()] == ["cabinet", "cabinet-look-1"]
    assert d == cabinets()
    assert highlight(d, "fill_pct > 90", Style(fill="#c53030")).components() == d.components()
    assert to_svg(red).count("<use") == 3
    assert to_svg(red).count('fill="#c53030"') == 1  # drawn once
    assert "cabinet-look-1" in str(to_dxf(red))


def test_a_component_in_a_component_is_styled_and_names_stay_apart():
    led = Component("led", (Rect(0, 0, 1, 1),))
    taken = Component("rack-look-1", (Rect(0, 0, 2, 2),))
    own = Rect(2, 0, 1, 1, meta=Meta.of("P1", "port", fill_pct=10))  # keeps to its own data
    rack = Component("rack", (Use(led), own))
    d = Drawing().add(Use(taken), Use(rack, meta=Meta.of("A", "rack", fill_pct=60)))
    red = highlight(d, "fill_pct > 40", Style(fill="#c53030"))
    assert fills_of(red) == [None, "#c53030", None]
    assert {c.name for c in red.components()} == {"rack-look-1", "led-look-1", "rack-look-2"}
