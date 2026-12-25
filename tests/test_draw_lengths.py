"""Showing a sheet set's lengths in another unit (``draw.lengths``, ``SheetSet.units``)."""

import math
from dataclasses import replace

import pytest

from ictdesign.draw import Dim, Drawing, Rect, Text, svg_file
from ictdesign.draw.drawing import dim_texts
from ictdesign.draw.lengths import both_units, column_in_feet, dim_rows, dim_text, unitless
from ictdesign.draw.sheets import (
    Column,
    Heading,
    Project,
    Sheet,
    SheetError,
    SheetSet,
    Table,
    View,
    scale,
    scale_bar,
)
from ictdesign.draw.store import dumps, loads

QUARTER = '1/4" = 1\'-0"'


def _dim(span, text, vertical=False):
    return Dim(0, 0, 0 if vertical else span, span if vertical else 0, text, 100, vertical=vertical)


@pytest.mark.parametrize(
    ("span", "text", "shown"),
    [(1066.8, "1066.8", "3'-6\""), (1200, "1200 mm", "3'-11 1/4\""),
     (12000, "Pod: 12,000", "Pod: 39'-4 7/16\""), (1200, "wall 1200", "wall 3'-11 1/4\""),
     (304.8, "305 mm tray", "1'-0\" tray"),
     (1800, "3 × 600 = 1800", "3 × 1'-11 5/8\" = 5'-10 7/8\""),
     (1066.8, "42 in", "3'-6\"")],
)  # fmt: skip
def test_a_dimension_that_states_its_own_length_converts(span, text, shown):
    assert dim_text(_dim(span, text), "ft-in") == shown
    assert dim_text(_dim(span, text, vertical=True), "ft-in") == shown


@pytest.mark.parametrize(
    ("span", "text"),
    [(100, "18 m of cable"), (100, "1200"), (1200, "42U, 1200"), (1200, "varies"), (1200, ""),
     (1201, "1200"), (1800, "3 × 500 = 1800"), (1000, "1:1000")],
)  # fmt: skip
def test_a_dimension_that_might_mean_something_else_does_not(span, text):
    assert dim_text(_dim(span, text), "ft-in") is None


def test_dimensions_go_to_mm_too():
    assert dim_text(_dim(3657.6, "12 ft"), "mm") == "3657.6 mm"
    assert dim_text(_dim(1200, "1200"), "mm") == "1200"
    assert dim_text(_dim(42, "3'-6\""), "mm", "in") == "1066.8 mm"
    assert [unitless(t) for t in ("1200", "3'-6\"", "1200 mm")] == [True, False, False]


def test_a_column_converts_whole_or_not_at_all():
    assert column_in_feet(["900", "–", "900–1200"], "mm") == (
        ["2'-11 7/16\"", "–", "2'-11 7/16\"–3'-11 1/4\""], "ft-in")  # fmt: skip
    assert column_in_feet(["10"], "m²") == (["108"], "ft²")
    assert column_in_feet(["900", "to suit 600"], "mm") is None
    assert column_in_feet(["900"], "kg") is None


def test_a_table_in_feet_and_inches():
    t = Table("Doors", [Column("Door", 20), Column("Width", 20, unit="mm"), Column("Run (m)", 20)],
              [Heading("Level 1"), ("101", "914.4", "30.0")])  # fmt: skip
    out = t.in_units("ft-in")
    assert [c.label for c in out.columns] == ["Door", "Width (ft-in)", "Run (ft)"]
    assert out.rows == [Heading("Level 1"), ("101", "3'-0\"", "98.4")]
    assert t.in_units("mm") is t
    assert t.rows[1] == ("101", "914.4", "30.0")


def test_a_feet_scale_bar_is_as_long_as_it_says():
    for label, units, mm in (
        (QUARTER, "in", 304.8),
        (QUARTER, "ft-in", 304.8),
        ("1:50", "mm", 1000),
    ):
        s = scale(label)
        shapes = scale_bar(s, 0, 0, units=units)
        bar = sum(r.w for r in shapes if isinstance(r, Rect))
        states = max(float(t.text) for t in shapes if isinstance(t, Text) and t.text[0].isdigit())
        assert bar == pytest.approx(states * mm / s.ratio)


def _room(units):
    mm = 1.0 if units == "mm" else 25.4
    d = Drawing(view=(0, 0, 3657.6 / mm, 3048 / mm), units=units)
    d.add(Rect(0, 0, 3657.6 / mm, 3048 / mm, stroke="#000", width=20 / mm))
    d.add(_dim(3657.6 / mm, "3658" if units == "mm" else "12 ft"))
    return d


@pytest.mark.parametrize("units", ["mm", "in"])
def test_a_view_prints_at_its_scale_whatever_its_units(units):
    v = View(_room(units), (0, 0, 200, 200), QUARTER)
    _, _, box = v.place("imperial", {})
    assert box[2] == pytest.approx(3657.6 / 48)  # 12 ft at 1/4 in to the foot is 3 in
    fit = View(_room(units), (0, 0, 200, 200)).resolved("imperial")
    assert fit.ratio == 24


def _set(d, units):
    sheet = Sheet("T-101", "Plan", [View(d, (40, 40, 200, 150), QUARTER, title="Room", number="1")])
    sheet.tables.append((Table("Racks", [Column("Width", 20, unit="mm")], [("609.6",)]), 300, 60))
    return SheetSet(Project("Example"), [sheet], cover=False, index_number="", units=units)


def _texts(ss):
    return [it.text for it, _, _ in ss.pages()[0].walk() if isinstance(it, Text)]


def test_a_sheet_set_shows_one_unit():
    ss = _set(_room("mm"), "ft-in")
    texts = _texts(ss)
    assert "12'-0\"" in texts
    assert "2'-0\"" in texts
    assert "WIDTH (FT-IN)" in texts
    assert "ft" in texts
    assert "3658" not in texts
    assert not [p for p in ss.check() if p.kind == "units"]
    as_drawn = _texts(_set(_room("mm"), ""))
    assert "3658" in as_drawn
    assert "609.6" in as_drawn
    assert "3657.6 mm" in _texts(_set(_room("in"), "mm"))


def test_check_names_the_dimensions_left_as_drawn():
    d = _room("mm")
    d.add(_dim(1200, "2 × 610"))
    found = [p for p in _set(d, "ft-in").check() if p.kind == "units"]
    assert len(found) == 1
    assert "2 × 610" in found[0].message
    assert not [p for p in _set(d, "").check() if p.kind == "units"]


def test_a_unit_it_does_not_know_is_an_error():
    with pytest.raises(SheetError, match="ft-in, mm"):
        _set(_room("mm"), "cubits")


@pytest.mark.parametrize(
    ("span", "text", "feet_first", "mm_first"),
    [(1066.8, "3'-6\"", "3'-6\" (1067 mm)", "1067 mm (3'-6\")"),
     (1066.8, "1066.8", "3'-6\" (1066.8 mm)", "1066.8 mm (3'-6\")"),
     (1200, "1200 mm", "3'-11 1/4\" (1200 mm)", "1200 mm (3'-11 1/4\")"),
     (12.7, "1/2 in", "1/2\" (12.7 mm)", "12.7 mm (1/2\")"),
     (12000, "Pod: 12,000", "Pod: 39'-4 7/16\" (12,000 mm)", "Pod: 12,000 mm (39'-4 7/16\")"),
     (1800, "3 × 600 = 1800 mm", "3 × 1'-11 5/8\" = 5'-10 7/8\" (3 × 600 = 1800 mm)",
      "3 × 600 = 1800 mm (3 × 1'-11 5/8\" = 5'-10 7/8\")")],
)  # fmt: skip
def test_a_dimension_in_both_units(span, text, feet_first, mm_first):
    assert dim_text(_dim(span, text), "ft-in+mm") == feet_first
    assert dim_text(_dim(span, text, vertical=True), "mm+ft-in") == mm_first
    assert " ".join(dim_rows(_dim(span, text), "ft-in+mm")) == feet_first


def test_both_units_from_an_inch_drawing_or_not_at_all():
    assert dim_text(_dim(42, "3'-6\""), "ft-in+mm", "in") == "3'-6\" (1067 mm)"
    assert dim_text(_dim(100, "18 m of cable"), "ft-in+mm") is None


def _dual(d, units="ft-in+mm", scale="1:50"):
    v = View(d, (0, 0, 300, 300), scale)
    return [it for it in v.place("metric", {}, units=units)[0] if isinstance(it, Text)]


@pytest.mark.parametrize("vertical", [False, True])
def test_a_short_dimension_puts_the_second_unit_across_its_line(vertical):
    d = Drawing(view=(0, 0, 4000, 4000), font=100)
    d.add(_dim(600, "600", vertical))
    first, second = _dual(d)
    assert (first.text, second.text) == ("1'-11 5/8\"", "(600 mm)")
    dx, dy = second.x - first.x, second.y - first.y
    assert (dx, dy) == pytest.approx((3.0, 0) if vertical else (0, 3.0))  # 1.5 × a 2 mm text
    assert first.rotate == second.rotate == (90 if vertical else 0)


def test_a_long_dimension_keeps_both_in_a_row():
    d = Drawing(view=(0, 0, 4000, 4000), font=100)
    d.add(_dim(3000, "3000"))
    assert [t.text for t in _dual(d)] == ["9'-10 1/8\" (3000 mm)"]


def test_annotative_text_is_judged_at_the_size_it_prints():
    d = Drawing(view=(0, 0, 4000, 4000), font=20)
    d.add(_dim(1200, "1200"))
    assert len(_dual(d)) == 1
    v = View(d, (0, 0, 300, 300), "1:50", min_text_mm=3)
    texts = [it for it in v.place("metric", {}, units="ft-in+mm")[0] if isinstance(it, Text)]
    assert len(texts) == 2
    assert math.dist((texts[0].x, texts[0].y), (texts[1].x, texts[1].y)) == pytest.approx(4.5)


def test_a_table_in_both_units():
    t = Table("Doors", [Column("Door", 20), Column("Width", 20, unit="mm"), Column("Run (m)", 20)],
              [Heading("Level 1"), ("101", "914.4", "30.0"), ("102", "", "3")])  # fmt: skip
    out = t.in_units("ft-in+mm")
    assert [c.label for c in out.columns] == [
        "Door", "Width (ft-in)", "Width (mm)", "Run (ft)", "Run (m)"]  # fmt: skip
    assert out.rows == [Heading("Level 1"), ("101", "3'-0\"", "914.4", "98.4", "30.0"),
                        ("102", "", "", "10", "3")]  # fmt: skip
    assert out.width == 100
    metric = t.in_units("mm+ft-in")
    assert [c.label for c in metric.columns][1:3] == ["Width (mm)", "Width (ft-in)"]


def test_a_view_has_a_scale_bar_in_each_unit():
    for units, words in (("ft-in+mm", ["ft", "m"]), ("mm+ft-in", ["m", "ft"]), ("mm", ["m"])):
        page = _set(_room("mm"), units).pages()[0]
        bars = [t for t, _, _ in page.walk() if isinstance(t, Text) and t.text in ("ft", "m")]
        assert [t.text for t in sorted(bars, key=lambda t: t.y)] == words


def test_check_names_a_table_the_second_unit_makes_too_wide():
    ss = _set(_room("mm"), "ft-in+mm")
    assert not [p for p in ss.check() if p.kind == "units"]
    table = ss.sheets[0].tables[0][0]
    ss.sheets[0].tables = [(table, 300, 60), (table, 325, 60)]
    found = [p.message for p in ss.check() if p.kind == "units"]
    assert found == ["Racks: with its lengths in ft-in+mm it is 40 mm wide and runs into what is "
                     "to its right."]  # fmt: skip
    ax, _, aw, _ = ss.area
    ss.sheets[0].tables = [(table, ax + aw - 30, 60)]
    assert len([p for p in ss.check() if p.kind == "units"]) == 1
    ss.units = "ft-in"
    assert not [p for p in ss.check() if p.kind == "units"]


TYPED = "3'-6\" (1067 mm)"


@pytest.mark.parametrize("text", [TYPED, "1067 mm [3'-6\"]", "12' (3.66 m)"])
def test_one_length_in_two_units_is_recognized(text):
    assert " ".join(both_units(text)) == text


@pytest.mark.parametrize("text", ["900 mm (typical)", "900 mm (24 in)", "3'-6\"", "(900 mm)", ""])
def test_other_text_is_not(text):
    assert both_units(text) is None


def _rows(d, font=100, **kw):
    return [r[0] for r in dim_texts(d, font, **kw)]


def test_a_typed_label_splits_only_when_it_does_not_fit():
    assert _rows(_dim(1066.8, TYPED), font=150) == ["3'-6\"", "(1067 mm)"]
    assert _rows(_dim(1066.8, TYPED), font=40) == [TYPED]
    assert _rows(_dim(1066.8, TYPED), font=40, size=150) == ["3'-6\"", "(1067 mm)"]
    assert _rows(_dim(200, "900 mm (typical)")) == ["900 mm (typical)"]


def test_one_dimension_can_decide():
    long, short = _dim(1066.8, TYPED), _dim(1066.8, "1067 (typical)")
    assert _rows(replace(long, stack=True), font=20) == ["3'-6\"", "(1067 mm)"]
    assert _rows(replace(long, stack=False), font=150) == [TYPED]
    assert _rows(replace(short, stack=True)) == ["1067", "(typical)"]
    assert _rows(_dim(100, "100")) == _rows(replace(_dim(100, "100"), stack=True)) == ["100"]


def test_stacking_holds_on_a_sheet_and_in_a_plain_drawing():
    d = Drawing(view=(0, 0, 4000, 4000), font=100)
    d.add(replace(_dim(600, "600"), stack=False), _dim(600, "1'-11 5/8\" (600 mm)"))
    assert [t.text for t in _dual(d, "ft-in+mm")] == [
        "1'-11 5/8\" (600 mm)", "1'-11 5/8\"", "(600 mm)"]  # fmt: skip
    assert "(600 mm)" in [t.text for t in _dual(d, "")]
    plain = Drawing(font=100).add(_dim(600, "1'-11 5/8\" (600 mm)"))
    assert b"(600 mm)<" in svg_file(plain)


def test_a_stored_dimension_keeps_its_choice():
    d = Drawing().add(replace(_dim(600, TYPED), stack=False), _dim(600, TYPED))
    text = dumps(d)
    assert [it.stack for it in loads(text).drawing.items] == [False, None]
    assert text.count('"stack"') == 1
