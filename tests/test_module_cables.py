"""DAC, active copper and AOC cables: assemblies with module ends (#364, step 4)."""

import pytest

from ictdesign.cabling.assemblies import (
    Assembly,
    AssemblyError,
    End,
    Legs,
    Profile,
    assembly_drawing,
    spec,
)
from ictdesign.cabling.build import describe, parse
from ictdesign.cabling.catalog import CatalogError, check, from_part_number, spec_sheet
from ictdesign.draw.svg import svg_file

LINES = {
    "QSFP28 → 4 × SFP28, dac-passive, 3 m, legs 0.5 m": "QSFP28-4SFP28-DAC-3M-L0.5",
    "QSFP-DD → QSFP-DD, aoc, 10 m": "QSFPDD-QSFPDD-AOC-10M",
    "OSFP → 2 × QSFP112, dac-active, 2 m, legs 0.3 m": "OSFP-2QSFP112-ACC-2M-L0.3",
    "SFPP → SFPP, dac-passive, 1 m": "SFPP-SFPP-DAC-1M",
}


@pytest.mark.parametrize("line", LINES)
def test_line_and_part_number_round_trip(line):
    asm = parse(line)
    assert asm.modules and asm.part_number == LINES[line]
    assert from_part_number(asm.part_number) == asm
    assert parse(describe(asm)) == asm
    assert check(asm) == []


def test_breakout_profile_and_name():
    asm = from_part_number("QSFP28-4SFP28-DAC-3M-L0.5")
    assert asm.profile == Profile(1, 4, 4, 1) and asm.type == "dac-passive"
    assert asm.name == "QSFP28 to 4 × SFP28 passive DAC breakout, 3 m"
    assert (asm.end_label("A"), asm.end_label("B")) == ("1 × QSFP28", "4 × SFP28")
    rows = dict(spec(asm))
    assert "Polarity" not in rows and rows["Lanes"].startswith("4")


def test_module_ends_are_checked():
    with pytest.raises(AssemblyError, match="modules at both"):
        Assembly("x", "dac-passive", Profile(1, 4, 4, 1), End.of_module("qsfp28"),
                 End("lc", "upc"), 3, legs=Legs(0.5))  # fmt: skip
    with pytest.raises(AssemblyError, match="dac-passive"):
        Assembly("x", "smf-os2", Profile(1, 1, 1, 1), End.of_module("sfp28"),
                 End.of_module("sfp28"), 3)  # fmt: skip
    with pytest.raises(AssemblyError, match="lane"):
        Assembly("x", "dac-passive", Profile(1, 8, 1, 8), End.of_module("qsfp28"),
                 End.of_module("qsfp28"), 3)  # fmt: skip
    with pytest.raises(AssemblyError, match="no connector"):
        End("lc", module="sfp28")
    with pytest.raises(CatalogError):
        from_part_number("QSFP28-4SFP28-XYZ-3M")


def test_drawings():
    for pn in LINES.values():
        asm = from_part_number(pn)
        assert b"<svg" in svg_file(assembly_drawing(asm))
        assert b"<svg" in svg_file(spec_sheet(asm))
