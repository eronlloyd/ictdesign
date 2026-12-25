"""Showing a sheet set's lengths in another unit (``draw.lengths``, ``SheetSet.units``)."""

import pytest

from ictdesign.draw import Dim, Drawing, Rect, Text
from ictdesign.draw.lengths import column_in_feet, dim_text, unitless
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
