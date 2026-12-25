"""Every text format reads a length in any unit (``ictdesign.units``)."""

import pytest

from ictdesign.cabling import build, chain, patching
from ictdesign.lines import LineError, cut, fields
from ictdesign.network.pon import describe_odn, parse_odn
from ictdesign.pathways import pole_hardware


@pytest.mark.parametrize(
    ("text", "length", "unit"),
    [("3 ft 6 in", 3.5, "ft"), ("3' 6\"", 3.5, "ft"), ("5' 7\"", 67, "in"), ("10 feet", 10, "ft"),
     ("3 m", 3, "m")],
)  # fmt: skip
def test_a_cable_keeps_its_length_as_written(text, length, unit):
    asm = build.parse(f'2 x LC/UPC -> 2 x LC/UPC, OS2, {text}, label "Row 1, left"')
    assert (asm.length, asm.length_unit, asm.label) == (length, unit, "Row 1, left")
    again = build.parse(build.describe(asm))
    assert (again.length, again.length_unit) == (length, unit)


def test_bulk_cable_and_patching_read_feet_and_inches():
    ch = chain.parse("bulk Horizontal, Cat6A, 85' 6\"")
    assert ch.length_m == pytest.approx(26.0604)
    racks = (
        "rack A, generic-wall-cabinet-12u\n"
        "U11 PP-A1, patch-panel-24-1u\nU9 PP-A2, patch-panel-24-1u\n"
    )
    xc = patching.parse(racks + 'PP-A1 1 to PP-A2 1, cat6a, 5\' 7", label "Up, link"')
    cable = xc.plant.cables[0]
    assert (cable.length, cable.length_unit, cable.label) == (67.0, "in", "Up, link")


def test_pon_text_reads_feet_and_miles():
    odn = parse_odn("odn Test, olt OLT-1\nfdh-1, 1:32, from OLT-1, 1/2 mi\n"
                    "ont-1, ont, from fdh-1, 150' 6\"")  # fmt: skip
    text = describe_odn(odn)
    assert "804.672 m" in text
    assert "45.8724 m" in text


def test_a_pole_is_measured_across():
    a = pole_hardware.parse('5/8 in × 14 in machine bolt + square nut + pole, pole 12 1/2"')
    assert a.pole_diameter_mm == 317.5


def test_an_inch_mark_is_not_a_quote():
    assert [w.text for w in fields('a, 3\' 6", "x, 5", b')] == ["a", "3' 6\"", '"x, 5"', "b"]
    assert [w.text for w in cut('a 12" | "b | 4"', "|")] == ['a 12"', '"b | 4"']
    with pytest.raises(LineError, match="not closed"):
        fields('a, "b')
