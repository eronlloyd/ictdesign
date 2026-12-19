"""The duct banks sheet (#417), its section drawing and the APWA utility colors."""

import doctest
import math

import pytest

from ictdesign.draw import Circle, Polyline
from ictdesign.errors import ICTDesignError
from ictdesign.pathways import ductbank_views, marking
from ictdesign.pathways.ductbank import DuctBankInput, calculate
from ictdesign.pathways.ductbank_views import section
from ictdesign.pathways.marking import FACILITIES, MarkingError, color_for, utility_colors
from ictdesign.refsheets import duct_banks_sheet, sheet


def test_module_doctests():
    for m in (duct_banks_sheet, ductbank_views, marking):
        assert doctest.testmod(m).failed == 0


def test_the_sheet_fits_every_format_and_is_filed_under_pathways_and_spaces():
    s = sheet("duct-banks")
    assert s.category == "Pathways and spaces"
    assert all(not s.check(f) for f in s.formats)


def test_concrete_is_the_envelope_less_the_conduits_by_hand():
    r = duct_banks_sheet.bank()
    od_m = r.ducts[0].outer_mm / 1000
    by_hand = (r.width_mm * r.height_mm / 1e6 - 6 * math.pi / 4 * od_m**2) * 100
    assert r.concrete_m3(100) == pytest.approx(by_hand)
    assert duct_banks_sheet.quantity_rows()[0][1] == f"{by_hand:.1f} m³"


def test_every_facility_has_a_color_and_every_color_a_source():
    assert set(FACILITIES.values()) <= set(utility_colors())
    assert color_for("power").name == "Red" and color_for("communications").name == "Orange"
    assert all(c.source and c.needs_validation for c in utility_colors().values())
    with pytest.raises(MarkingError):
        color_for("steam")


def test_the_section_tints_each_used_conduit_and_leaves_spares_white():
    d = section(duct_banks_sheet.bank(), uses=duct_banks_sheet.USES)
    fills = {c.title.split(":")[0]: c.fill for c in d.items
             if isinstance(c, Circle) and c.title[:1] in "AB" and ":" in c.title}  # fmt: skip
    assert fills["A1"] == color_for("communications").hex and fills["B3"] == "#ffffff"


def test_a_soil_break_is_drawn_only_when_the_bank_is_deeper():
    r = duct_banks_sheet.bank()
    assert any(isinstance(i, Polyline) for i in section(r, soil_mm=300).items)
    assert not any(isinstance(i, Polyline) for i in section(r).items)


def test_a_use_at_an_empty_position_is_refused():
    r = calculate(DuctBankInput("pvc40", ((103, None),)))
    with pytest.raises(ICTDesignError):
        section(r, uses={"A2": "communications"})
