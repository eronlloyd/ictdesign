"""Drop shadows, outer glows, symbol levels and scale-dependent visibility (#540 step 7)."""

import pytest

from ictdesign.draw import (
    Drawing,
    Group,
    Line,
    Meta,
    Polyline,
    Rect,
    Style,
    Text,
    to_svg,
    to_svg_fragment,
)
from ictdesign.draw.lower import lower
from ictdesign.draw.sheets import fold
from ictdesign.draw.store import dumps, loads
from ictdesign.draw.styles import StyleFileError, StyleSheet, dumps_style, loads_style
from ictdesign.draw.symbols import (
    DropShadow,
    OuterGlow,
    SimpleFill,
    SimpleLine,
    SymbolError,
    scale_symbol,
    symbol_levels,
    symbol_parts,
)
from ictdesign.draw.transform import Transform

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
LINE = [(0.0, 0.0), (20.0, 0.0)]


def test_drop_shadow_hand_calculation():
    ((fill, pts),) = symbol_parts((DropShadow("#999", 1, 2),), SQUARE, True)
    assert isinstance(fill, SimpleFill) and fill.fill == "#999"
    assert pts == [(1, 2), (11, 2), (11, 12), (1, 12)]
    # A line's shadow is as wide as its widest line unless given.
    symbol = (DropShadow(dx=0.5, dy=0.5), SimpleLine("#000", 3), SimpleLine("#ff0", 2))
    (shadow, pts), *_ = symbol_parts(symbol, LINE, False)
    assert isinstance(shadow, SimpleLine) and shadow.width == 3 and pts[0] == (0.5, 0.5)


def test_outer_glow_bands_hand_calculation():
    got = symbol_parts((OuterGlow("#ff0000", 2, 2),), SQUARE, True)
    # Two bands: 2 out (paler) then 1 out, fading from the color toward white.
    assert [fill.fill for fill, _ in got] == ["#ff8080", "#ff0000"]
    assert sorted(got[0][1])[0] == (-2, -2) and sorted(got[1][1])[0] == (-1, -1)
    lines = symbol_parts((OuterGlow("#0000ff", 1, 2), SimpleLine("#000", 2)), LINE, False)
    assert [layer.width for layer, _ in lines] == [4, 3, 2]  # 2 + 2 × 1, 2 + 2 × 0.5, the line
    with pytest.raises(SymbolError, match="glow's width"):
        OuterGlow(width=0)


def test_effects_scale_with_a_view():
    shadow, glow = scale_symbol((DropShadow(dx=1, dy=2, width=4), OuterGlow(width=2)), 0.5)
    assert (shadow.dx, shadow.dy, shadow.width, glow.width) == (0.5, 1, 2, 1)


TRAY = Style(symbol=(SimpleLine("#6b5a17", 4), SimpleLine("#f3d36b", 3)))


def test_symbol_levels_draw_layer_by_layer():
    meta = Meta.of("T1", "tray")
    d = Drawing(styles={"tray": TRAY})
    d.add(Rect(0, 0, 1, 1), Line(0, 5, 20, 5, style="tray", meta=meta),
          Line(10, 0, 10, 20, style="tray"), Line(0, 9, 9, 9))  # fmt: skip
    out = symbol_levels(d)
    assert [it.style for it in out.items] == ["", "tray@0", "tray@0", "tray@1", "tray@1", ""]
    assert out.styles["tray@1"].symbol == (TRAY.symbol[1],)
    # The meta goes on the top copy only, so the tray is found once.
    assert [it.meta for it in out.items[1:5]] == [Meta(), Meta(), meta, Meta()]
    assert d.items[1].style == "tray"  # the drawing is left as it was
    ops = lower(out, layers=False)
    assert [op.items[0].stroke for op in ops[1:5]] == ["#6b5a17"] * 2 + ["#f3d36b"] * 2


def test_levels_inside_groups_and_round_trip():
    d = Drawing(styles={"tray": TRAY})
    d.add(
        Group((Polyline(((0, 0), (5, 0)), style="tray"), Polyline(((0, 1), (5, 1)), style="tray")))
    )
    out = symbol_levels(d)
    assert [it.style for it in out.items[0].items] == ["tray@0", "tray@0", "tray@1", "tray@1"]
    assert loads(dumps(out)).drawing == out


def test_scale_dependent_visibility_on_sheet_views():
    d = Drawing(styles={"detail": Style(scales=(1, 100))})
    d.add(Line(0, 0, 10, 0), Line(0, 5, 10, 5, style="detail"))
    at_50 = fold(d, Transform(1 / 50, 0, 0, 1 / 50), {})
    at_200 = fold(d, Transform(1 / 200, 0, 0, 1 / 200), {})
    assert len(at_50) == 2 and len(at_200) == 1  # the detail drops out at 1:200
    assert len(fold(d, Transform(1 / 100, 0, 0, 1 / 100), {})) == 2  # 1:100 is in the range


def test_an_svg_carries_the_scales_for_a_page_to_zoom_by():
    detail = {"detail": Style(scales=(100, 1))}
    d = Drawing(view=(0, 0, 10, 10), styles=detail)
    part = Line(0, 5, 10, 5, style="detail", meta=Meta("cord"))
    d.add(Line(0, 0, 10, 0), part, Text(1, 1, "Rack", 2, style="detail"))
    svg = to_svg(d)
    assert svg.count("data-scales") == 2  # the line and the text, each in a group of its own
    assert '<g data-scales="1 100"><line x1="0" y1="5" x2="10" y2="5"' in svg
    assert "data-scales" not in to_svg_fragment(d, "cord")  # the group stays when a part is swapped
    inches = Drawing(view=(0, 0, 10, 10), units="in", styles=detail).add(part)
    assert 'data-scales="0.0394 3.937"' in to_svg(inches)  # of its units to a mm of paper
    themed = to_svg(d, theme={"detail": Style(scales=(1, 50))})
    assert 'data-scales="1 50"' in themed


def test_a_shape_drawn_in_parts_has_one_range():
    fx = (DropShadow("#a0aec0", 1, 1), SimpleFill("#2d3748"))
    d = Drawing(view=(0, 0, 10, 10), styles={"rack": Style(scales=(1, 100), symbol=fx)})
    assert to_svg(d.add(Rect(1, 1, 5, 5, style="rack"))).count("data-scales") == 1


def test_a_sheet_view_settles_the_scales():
    d = Drawing(styles={"detail": Style(scales=(1, 100))}).add(Line(0, 5, 10, 5, style="detail"))
    styles = {}
    fold(d, Transform(1 / 50, 0, 0, 1 / 50), styles)
    assert styles["detail"].scales is None  # so the sheet doesn't hide it at the sheet's own scale


def test_style_files_carry_effects_and_scales():
    fx = (DropShadow("#a0aec0", 1, 1), OuterGlow("#e53e3e", 2, 3), SimpleFill("#2d3748"))
    sheet = StyleSheet("fx", {"rack": Style(scales=(1, 100), symbol=fx)})
    text = dumps_style(sheet)
    assert 'type = "drop-shadow"' in text and "scales = [1, 100]" in text
    assert loads_style(text) == sheet
    with pytest.raises(StyleFileError, match="scales is two numbers"):
        loads_style('[style]\nname = "x"\n[styles.t]\nscales = [100]\n')
