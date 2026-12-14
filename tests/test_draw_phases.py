"""Built-in phase styles and style files sized by the line width (draw.styles, #540)."""

import pytest

from ictdesign.draw import Drawing, Meta, Polyline, Rect, Style, to_svg
from ictdesign.draw.lower import GroupOp, lower
from ictdesign.draw.store import dumps, loads
from ictdesign.draw.styles import (
    Rule,
    RuleBased,
    Single,
    StyleFileError,
    StyleSheet,
    apply_style,
    builtin_style,
    builtin_styles,
    dumps_style,
    legend_entries,
    loads_style,
)
from ictdesign.draw.symbols import CrossOut, SimpleFill, SimpleLine, SymbolError


def room(stroke: float = 1.0) -> Drawing:
    d = Drawing(view=(0, 0, 100, 60), stroke=stroke)
    for i, phase in enumerate(("existing", "Demolition", "new", "existing-remove")):
        d.add(Rect(10 + i * 20, 10, 10, 20, meta=Meta.of(f"A0{i + 1}", "rack", phase=phase)))
    d.add(Polyline(((0, 50), (90, 50)), meta=Meta.of("C1", "conduit", phase="demolition")))
    d.add(Rect(0, 0, 5, 5))  # no phase: left alone
    return d


def test_builtin_styles_list_and_load():
    assert "phases" in builtin_styles()
    sheet = builtin_style("phases")
    assert sheet.units == "stroke"
    assert sheet.source == "ictdesign.dev"
    with pytest.raises(StyleFileError, match="No built-in style 'nope'"):
        builtin_style("nope")


def test_phases_by_data_case_ignored():
    out = apply_style(room(), builtin_style("phases"))
    assert [it.style for it in out.items] == [
        "Phase.existing", "Phase.demolition", "Phase.new", "Phase.demolition", "Phase.demolition",
        ""]  # fmt: skip
    labels = [label for _, label, _ in legend_entries(builtin_style("phases"))]
    assert labels == ["New", "Existing to remain", "Existing to be removed"]


def test_stroke_units_scale_with_the_drawing_line_hand_calculation():
    # The demolition line is 0.7 strokes wide, dashed 7 on 3.5: on a plan drawn at stroke 6
    # that is 4.2 wide, dashed 42 on 21.
    out = apply_style(room(6.0), builtin_style("phases"))
    line = out.style(out.items[1]).symbol[0]
    assert isinstance(line, SimpleLine)
    assert line.width == pytest.approx(4.2)
    assert line.pattern == pytest.approx((42.0, 21.0))
    assert out.style(out.items[1]).symbol[2].width == pytest.approx(3.0)  # the X, 0.5 strokes


def test_drawing_units_are_left_as_written():
    sheet = StyleSheet("t", renderers=(Single("all", Style(width=0.5)),))
    out = apply_style(Drawing(stroke=6.0).add(Rect(0, 0, 1, 1, meta=Meta.of("A", "rack"))), sheet)
    assert out.style(out.items[0]).width == 0.5
    with pytest.raises(StyleFileError, match="units is one of drawing, stroke"):
        StyleSheet("t", units="mm")


def test_units_round_trip():
    sheet = StyleSheet("t", renderers=(RuleBased("r", (Rule("a", Style(width=2), "x = 1"),)),),
                       units="stroke")  # fmt: skip
    text = dumps_style(sheet)
    assert 'units = "stroke"' in text
    assert loads_style(text) == sheet
    assert "units" not in dumps_style(StyleSheet("t"))


def test_cross_out_draws_the_diagonals_of_a_closed_shape():
    look = Style(symbol=(CrossOut("#f00", 0.5),))
    d = Drawing(view=(0, 0, 100, 60), styles={"x": look}).add(Rect(10, 10, 20, 10, style="x"))
    group = lower(d, layers=False)[0]
    assert isinstance(group, GroupOp)
    (op,) = group.items
    assert op.stroke == "#f00"
    assert op.width == 0.5
    # The bounding box's two diagonals, corner to corner.
    assert op.segments == (("M", 10, 10), ("L", 30, 20), ("M", 10, 20), ("L", 30, 10))


def test_cross_out_skips_a_line_and_checks_its_pattern():
    look = Style(symbol=(CrossOut(),))
    d = Drawing(view=(0, 0, 100, 60), styles={"x": look}).add(Polyline(((0, 0), (9, 0)), style="x"))
    group = lower(d, layers=False)[0]
    assert isinstance(group, GroupOp)
    assert group.items == ()
    with pytest.raises(SymbolError, match="pairs of dash and gap"):
        CrossOut(pattern=(1, 2, 3))


def test_a_phased_drawing_stores_and_renders():
    out = apply_style(room(), builtin_style("phases"))
    assert loads(dumps(out)).drawing == out
    assert "<svg" in to_svg(out)


def test_fills_in_phase_styles_skip_lines():
    look = Style(symbol=(SimpleFill("#eee"), SimpleLine("#111", 0.5)))
    d = Drawing(view=(0, 0, 9, 9), styles={"s": look}).add(Polyline(((0, 0), (9, 0)), style="s"))
    group = lower(d, layers=False)[0]
    assert isinstance(group, GroupOp)
    assert len(group.items) == 1
