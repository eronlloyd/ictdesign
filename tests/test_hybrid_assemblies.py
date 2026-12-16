"""Hybrid cables: an assembly with power pairs under the fiber's jacket (#356)."""

import doctest
from dataclasses import replace

import pytest

from ictdesign.cabling import _hybrid, build, chain, trace
from ictdesign.cabling.assemblies import Assembly, Conductors, assembly_drawing, spec
from ictdesign.cabling.build import BuildError, describe, diagnose, parse
from ictdesign.cabling.catalog import from_part_number
from ictdesign.draw.svg import to_svg

LINES = [
    "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B",
    "MPO-8/APC/pinned → 8 × LC/UPC, OS2 + 4 × 12 AWG Cu stranded, 20 m, type A, legs 0.5 m",
    '2 × LC/UPC → 2 × LC/UPC, OM4 + 2 × 16 AWG Cu, 15 m, type B, label "AP-12"',
    "2 × LC/APC → 2 × LC/APC, OS2 + 4 × 10 AWG Cu stranded, 60 m, type B, color Black",
    'SN/UPC → SN/UPC, OS2 + 2 × 16 AWG Cu, 10 m, type B, name "Camera drop"',
]
PN = "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B"  # LINES[0]


def test_module_doctests():
    assert doctest.testmod(_hybrid).failed == 0


@pytest.mark.parametrize("line", LINES)
def test_lines_round_trip_through_the_model_and_part_number(line):
    h = parse(line)
    assert isinstance(h, Assembly) and h.power
    assert describe(h) == line
    assert parse(describe(h)) == h
    assert from_part_number(h.part_number, name=h.name, label=h.label, color=h.color) == h
    assert Assembly.from_dict(h.to_dict()) == h
    assert build.resolve(h.part_number) == from_part_number(h.part_number)


def test_fiber_with_power_pairs():
    h = parse(LINES[0])
    assert h.type == "smf-os2" and h.part_number == PN
    assert [(c.count, c.conductor) for c in h.power] == [(2, "12awg-cu-stranded")]
    assert h.fiber == parse("2 × LC/UPC → 2 × LC/UPC, OS2, 30 m, type B")
    assert h.fiber.part_number == "2LCU-2LCU-OS2-30M-B" and not h.fiber.power
    fan = parse(LINES[1])
    assert fan.legs is not None
    assert fan.part_number == "MPO8AM-8LCU-OS2+4X12AWGCUSTR-20M-A-L0.5"


def test_ascii_input():
    assert parse("2 x LC/UPC -> 2 x LC/UPC, OS2 + 2 x 12 AWG Cu stranded, 30 m") == parse(LINES[0])


@pytest.mark.parametrize(
    ("line", "message", "hint", "words"),
    [
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A + 2 × 16 AWG Cu, 30 m",
            "can't go in a hybrid cable",
            "own assembly",
            "Cat6A",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 30 m",
            "not a fiber plug",
            "Drop it",
            "RJ45",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + OM4 + 2 × 16 AWG Cu, 30 m",
            "Two fiber cable types",
            "each medium once",
            "OM4",
        ),
        (
            "2 × LC/APC → 2 × LC/UPC, OM4 + 2 × 16 AWG Cu, 30 m",
            "Fiber unit: End A: APC",
            "UPC",
            "2 × LC/APC",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 30 m, legs 1 m",
            "no unit fans",
            "Leave legs out",
            "legs 1 m",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS9 + 2 × 16 AWG Cu, 30 m",
            "not a cable type",
            "Did you mean OS2?",
            "OS9",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + usb + 2 × 16 AWG Cu, 3 m",
            "can't go in a hybrid cable",
            "own assembly",
            "usb",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 30 m, colr Blue",
            "not an option",
            "Did you mean color?",
            "colr Blue",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + 3 × 12 AWG Cu stranded, 30 m",
            "come in pairs",
            "4 ×",
            "3 × 12 AWG Cu stranded",
        ),
    ],
)
def test_errors_point_at_the_words(line, message, hint, words):
    (e,) = diagnose(line)
    assert message in e.message and hint in e.hint
    assert line[e.span[0] : e.span[1]] == words
    with pytest.raises(BuildError):
        parse(line)


def test_power_goes_under_a_fiber_jacket_in_pairs():
    from dataclasses import replace

    cu = parse("RJ45 → RJ45, Cat6A, 30 m")
    fiber = parse("2 × LC/UPC → 2 × LC/UPC, OS2, 30 m")
    pair = Conductors(2, "12awg-cu-stranded")
    with pytest.raises(ValueError, match="twisted-pair or coax cable is its own assembly"):
        replace(cu, power=(pair,))
    with pytest.raises(ValueError, match="in pairs"):
        replace(fiber, power=(Conductors(3, "12awg-cu-stranded"),))
    with pytest.raises(ValueError, match="once"):
        replace(fiber, power=(pair, pair))
    assert replace(fiber, power=(pair,)).power == (pair,)
    assert fiber.fiber is fiber  # an assembly without power is its own fiber


def test_part_number_errors():
    for pn, match in (("2LCU-2LCU-OS2+C9-30M-B", "not a fiber cable type code"),
                      ("2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B", "its own assembly"),
                      ("2LCU-2LCU-OS2+3X12AWGCUSTR-30M-B", "in pairs")):  # fmt: skip
        with pytest.raises(ValueError, match=match):
            from_part_number(pn)


def test_a_hybrid_cable_takes_its_place_in_a_channel():
    text = f"equipment Switch, 2 × LC/UPC\n{LINES[0]}\nequipment AP, 2 × LC/UPC"
    ch = chain.parse(text)
    assert chain.describe(ch) == text and chain.parse(chain.describe(ch)) == ch
    assert ch.items[1] == parse(LINES[0])
    by_pn = chain.parse(f"equipment Switch, 2 × LC/UPC | {PN} | equipment AP, 2 × LC/UPC")
    assert by_pn.items[1] == from_part_number(PN)
    assert ch.total_loss(1310) == chain.parse(text.replace(" + 2 × 12 AWG Cu stranded", "")
                                              ).total_loss(1310)  # fmt: skip


def test_unit_fiber_is_deprecated():
    text = f"equipment Switch, 2 × LC/UPC | unit fiber, {LINES[0]} | equipment AP, 2 × LC/UPC"
    with pytest.warns(DeprecationWarning, match="unit fiber"):
        ch = chain.parse(text)
    assert ch.items[1] == parse(LINES[0])
    with (
        pytest.warns(DeprecationWarning, match="unit fiber"),
        pytest.raises(BuildError, match="one fiber"),
    ):
        chain.parse(f"equipment Switch, 2 × LC/UPC | unit coax, {LINES[0]}")


def test_the_hybrids_module_is_a_deprecated_alias():
    import importlib
    import sys

    sys.modules.pop("ictdesign.cabling.hybrids", None)
    with pytest.warns(DeprecationWarning, match="cabling.hybrids is deprecated"):
        hybrids = importlib.import_module("ictdesign.cabling.hybrids")
    h = hybrids.parse(LINES[0])
    asm = hybrids.as_assembly(h)
    assert asm == parse(LINES[0]) and hybrids.from_assembly(asm) == h
    assert h.unit("fiber").part_number == asm.fiber.part_number
    assert hybrids.Conductors is Conductors
    assert h.to_netbox() == asm.to_netbox()


def test_netbox_gets_a_fiber_and_a_power_cable():
    h = parse(LINES[2])
    rows = h.to_netbox()
    assert [r["type"] for r in rows] == ["mmf-om4", "power"]
    assert [r["label"] for r in rows] == ["AP-12 (fiber)", "AP-12 (power)"]
    assert {r["custom_fields"]["ictdesign_assembly"] for r in rows} == {LINES[2]}
    assert rows[0]["profile"] == "trunk-2c1p"


def test_spec_and_drawing():
    h = parse(LINES[1])
    rows = dict(spec(h))
    assert rows["Part number"] == h.part_number
    assert (rows["End A"], rows["End B"]) == ("1 × MPO-8/APC/pinned", "8 × LC/UPC")
    svg = to_svg(assembly_drawing(h))
    assert LINES[1].replace("→", "&#8594;") in svg or "MPO-8/APC/pinned" in svg
    d = assembly_drawing(h)  # the fiber in its jacket color, the power red and black
    assert d.styles["power-0"].stroke == _hybrid.POWER_COLORS[0]
    assert "twisted-pair-cable" not in d.styles


def test_drawing_shows_one_jacket_breaking_out_into_legs():
    from ictdesign.draw import Polyline, Rect, Text, Use

    h = parse(POWER[1])  # a duplex fiber and two power pairs under one jacket
    d = assembly_drawing(h)
    runs = [it for it in d.items if isinstance(it, Polyline)]
    # one jacket, carrying the line and part number, and no other cable between the breakouts
    (jacket,) = [r for r in runs if r.style == "jacket"]
    assert jacket.meta is not None and jacket.meta.kind == "hybrid"
    assert dict(jacket.meta.data)["part-number"] == h.part_number
    breakouts = [it for it in d.items if isinstance(it, Rect) and it.title.endswith("breakout")]
    assert [b.title for b in breakouts] == ["End A breakout", "End B breakout"]
    (x0, y), (x1, _) = jacket.points[0], jacket.points[-1]  # its slack coils between them
    starts = {r.points[0] for r in runs if r.style != "jacket" and not r.style.endswith("edge")}
    assert (x0, y) in starts and (x1, y) in starts  # legs leave from each breakout
    # each end: two LC plugs on the fiber's leg, and four conductors ending bare, red and black
    plugs = [it for it in d.items if isinstance(it, Use) and "unit," in it.title]
    assert len(plugs) == 4
    assert len([r for r in runs if r.style == "bare"]) == 8
    colors = [r.style for r in runs if r.style in ("power-0", "power-1")]
    assert colors == ["power-0", "power-1"] * 4  # red and black for each pair
    texts = [it.text for it in d.items if isinstance(it, Text)]
    assert "End A face view, 3× zoom" in texts and not any("face ×" in t for t in texts)
    assert "DC power" in texts
    assert assembly_drawing(h, "simple").view[3] < d.view[3]  # no faces in simple detail
    with pytest.raises(ValueError, match="detailed or simple"):
        assembly_drawing(h, "rough")


def test_trace_reads_a_hybrid_cable_as_one_assembly():
    assert trace._assembly(LINES[0]) == parse(LINES[0])


POWER = [
    "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m, type B",
    "2 × LC/APC → 2 × LC/APC, OS2 + 4 × 12 AWG Cu stranded, 30 m, type B",
    "MPO-12/APC/pinned → 12 × LC/APC, OS2 + 2 × 2.5 mm² Cu, 80 m, type A, legs 1 m",
]


@pytest.mark.parametrize("line", POWER)
def test_power_conductors_round_trip(line):
    h = parse(line)
    assert describe(h) == line and parse(describe(h)) == h
    assert from_part_number(h.part_number) == h
    assert Assembly.from_dict(h.to_dict()) == h


def test_power_conductors_read_power_conductors_data():
    from ictdesign.power.conductors import conductor

    h = parse(POWER[1])
    (c,) = h.power
    assert (c.count, c.conductor) == (4, "12awg-cu-stranded")
    assert c.spec == conductor("12 AWG Cu stranded") and c.code == "4X12AWGCUSTR"
    assert h.part_number == "2LCA-2LCA-OS2+4X12AWGCUSTR-30M-B"
    assert Conductors.read("4X12AWGCUSTR") == c
    assert parse(POWER[0]).part_number == "2LCU-2LCU-OS2+2X16AWGCU-50M-B"
    assert parse(POWER[2]).power[0].conductor == "2-5mm2-cu-stranded"


def test_voltage_drop_over_the_cable():
    h = parse(POWER[0])
    assert h.voltage_drop_v(1.5) == 1.98
    assert h.voltage_drop_v(1.5, temperature_c=60) > 1.98
    assert parse(POWER[1]).voltage_drop_v(10) == 1.59  # two pairs share the current
    two_sizes = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu + 2 × 12 AWG Cu, 50 m")
    with pytest.raises(ValueError, match="one conductor size"):
        two_sizes.voltage_drop_v(1)


def test_power_in_spec_netbox_and_drawing():
    h = parse(POWER[0])
    rows = dict(spec(h))
    assert rows["Power conductors"] == "2 × 16 AWG Cu, 13.17 Ω/km at 20 °C, 1.32 Ω out and back"
    assert h.to_netbox()[-1]["type"] == "power"
    assert "DC power pairs, bare ends" in to_svg(assembly_drawing(h))
    tinned = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG TC stranded, 50 m")
    assert "strand diameter" in dict(spec(tinned))["Power conductors"]


@pytest.mark.parametrize(
    ("line", "message", "words"),
    [
        ("2 × LC/UPC → 2 × LC/UPC, OS2 + power, 50 m", "need their size", "power"),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 17.5 AWG Cu, 50 m",
            "not a conductor size",
            "2 × 17.5 AWG Cu",
        ),
        (
            "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu + 2 × 16 AWG Cu, 50 m",
            "given twice",
            "2 × 16 AWG Cu",
        ),
        ("RJ45 → RJ45, Cat6A + 2 × 16 AWG Cu, 50 m", "can't go in a hybrid cable", "Cat6A"),
    ],
)
def test_power_errors(line, message, words):
    (e,) = diagnose(line)
    assert message in e.message
    assert line[e.span[0] : e.span[1]] == words


BREAKOUT_LINE = ("2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m, "
                 "breakout A fiber 1 m power 3 m, breakout B fiber 0.5 m power 2 m")  # fmt: skip


def test_breakouts_read_write_and_round_trip():
    from ictdesign.cabling.assemblies import Assembly, Breakout, spec
    from ictdesign.cabling.build import describe, parse
    from ictdesign.cabling.catalog import from_part_number, hybrid_rows

    asm = parse(BREAKOUT_LINE)
    assert asm.breakouts == (Breakout(1, 3), Breakout(0.5, 2))
    assert asm.part_number == "2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B-F1P3F0.5P2"
    assert describe(asm) == BREAKOUT_LINE.replace("60 m,", "60 m, type B,")
    assert parse(describe(asm)) == asm
    assert from_part_number(asm.part_number) == asm
    assert Assembly.from_dict(asm.to_dict()) == asm
    assert asm.fiber.breakouts == () and asm.fiber.part_number == "2LCA-2LCA-OS2-60M-B"
    assert asm.voltage_drop_v(10) == 6.38  # the length is end to end, legs included
    assert ("Breakout, end B", "fiber 0.5 m, power 2 m") in spec(asm)
    assert ("Breakout, end A", "fiber 1 m, power 3 m") in hybrid_rows(asm)
    both = parse("2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m, "
                 "breakout fiber 1 m power 3 m")  # fmt: skip
    assert both.part_number.endswith("-F1P3") and both.breakouts == (Breakout(1, 3),) * 2
    assert "breakout fiber 1 m power 3 m" in describe(both)
    assert from_part_number(both.part_number) == both


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("2 × LC/UPC → 2 × LC/UPC, OS2, 30 m, breakout fiber 1 m power 3 m", "Only a hybrid"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu, 3 m, breakout fiber 1 m power 3 m",
         "no shared jacket"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu, 30 m, breakout A fiber 1 m power 3 m",
         "Only end A's"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu, 30 m, breakout fiber 1 m",
         "is not a breakout"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu, 30 m, breakout fiber 0 m power 3 m",
         "positive"),
    ],
)  # fmt: skip
def test_breakout_problems_point_at_the_words(line, message):
    from ictdesign.cabling.build import diagnose

    (e,) = diagnose(line)
    assert message in e.message


def test_breakouts_need_power_and_both_ends():
    from ictdesign.cabling.assemblies import AssemblyError, Breakout
    from ictdesign.cabling.build import parse

    asm = parse(BREAKOUT_LINE)
    with pytest.raises(AssemblyError, match="only a hybrid cable"):
        replace(asm, power=())
    with pytest.raises(AssemblyError, match="end A and one for end B"):
        replace(asm, breakouts=(Breakout(1, 3),))


def test_the_drawing_labels_each_breakout():
    from ictdesign.cabling.assemblies import assembly_drawing
    from ictdesign.cabling.build import parse
    from ictdesign.draw.svg import to_svg

    svg = to_svg(assembly_drawing(parse(BREAKOUT_LINE)))
    assert "End A breakout: fiber leg 1 m, power leg 3 m" in svg
    assert "End B breakout: fiber leg 0.5 m, power leg 2 m" in svg
