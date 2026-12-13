import doctest

import pytest

from ictdesign.cabling import build, chain, hybrids, trace
from ictdesign.cabling.build import BuildError
from ictdesign.cabling.hybrids import (
    Hybrid,
    describe,
    diagnose,
    from_part_number,
    hybrid_drawing,
    parse,
    spec,
    unit_of,
)
from ictdesign.draw.svg import to_svg

LINES = [
    "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m, type B",
    "MPO-8/APC/pinned + RJ45 → 8 × LC/UPC + RJ45, OS2 + Cat6A, 20 m, type A, legs 0.5 m",
    'RJ45 + 2 × LC/UPC → RJ45 + 2 × LC/UPC, Cat6A + OM4, 15 m, type B, label "AP-12"',
    "2 × LC/UPC + F → 2 × LC/UPC + F, OS2 + rg-6, 50 m, type B, color Black",
    'SN/UPC + RJ45 → SN/UPC + RJ45, OS2 + Cat6, 10 m, type B, name "Camera drop"',
]


def test_module_doctests():
    assert doctest.testmod(hybrids).failed == 0


@pytest.mark.parametrize("line", LINES)
def test_lines_round_trip_through_the_model_and_part_number(line):
    h = parse(line)
    assert describe(h) == line
    assert parse(describe(h)) == h
    assert from_part_number(h.part_number, name=h.name, label=h.label, color=h.color) == h
    assert Hybrid.from_dict(h.to_dict()) == h


def test_units_split_by_medium():
    h = parse(LINES[2])
    assert h.kinds == ("twisted-pair", "fiber")
    assert [u.type for u in h.units] == ["cat6a", "mmf-om4"]
    assert h.units[0].polarity == "A" and h.units[1].polarity == "B"
    assert h.part_number == "RJ45+2LCU-RJ45+2LCU-C6A+OM4-15M-B"
    fan = parse(LINES[1])
    assert fan.units[0].legs is not None and fan.units[1].legs is None
    assert fan.part_number == "MPO8AM+RJ45-8LCU+RJ45-OS2+C6A-20M-A-L0.5"


def test_ascii_input():
    assert parse("2 x LC/UPC + RJ45 -> 2 x LC/UPC + RJ45, OS2 + Cat6A, 30 m") == parse(LINES[0])


@pytest.mark.parametrize(
    ("line", "message", "hint", "words"),
    [
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC, OS2 + Cat6A, 30 m",
            "End B has no plug",
            "Add its plug",
            "Cat6A",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + OM4, 30 m",
            "Two fiber cable types",
            "each medium once",
            "OM4",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2, 30 m",
            "no twisted-pair cable type",
            "+ Cat6A",
            "RJ45",
        ),
        (
            "2 × LC/APC + RJ45 → 2 × LC/UPC + RJ45, OM4 + Cat6A, 30 m",
            "Fiber unit: End A: APC",
            "UPC",
            "2 × LC/APC",
        ),
        (
            "2 × LC/UPC + RJ45/UPC → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m",
            "copper plug has no",
            "Leave the polish off",
            "RJ45/UPC",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m, legs 1 m",
            "no unit fans",
            "Leave legs out",
            "legs 1 m",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat9, 30 m",
            "not a cable type",
            "Did you mean Cat6?",
            "Cat9",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 120 m",
            "100 m channel",
            "Shorten it",
            "120 m",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + usb, 3 m",
            "can't be a hybrid's unit",
            "twisted-pair",
            "usb",
        ),
        (
            "2 × LC/UPC + RJ45 → 2 × LC/UPC + RJ45, OS2 + Cat6A, 30 m, colr Blue",
            "not an option",
            "Did you mean color?",
            "colr Blue",
        ),
    ],
)
def test_errors_point_at_the_words(line, message, hint, words):
    (e,) = diagnose(line)
    assert message in e.message and hint in e.hint
    assert line[e.span[0] : e.span[1]] == words
    with pytest.raises(BuildError):
        parse(line)


def test_a_hybrid_needs_fiber_and_one_unit_per_medium():
    cu = build.parse("RJ45 → RJ45, Cat6A, 30 m")
    coax = build.parse("F → F, RG6, 30 m")
    fiber = build.parse("2 × LC/UPC → 2 × LC/UPC, OS2, 30 m")
    with pytest.raises(ValueError, match="no fiber unit"):
        Hybrid("x", (cu, coax))
    with pytest.raises(ValueError, match="two units or more"):
        Hybrid("x", (fiber,))
    with pytest.raises(ValueError, match="one unit for each medium"):
        Hybrid("x", (fiber, fiber))
    with pytest.raises(ValueError, match="length"):
        Hybrid("x", (fiber, build.parse("RJ45 → RJ45, Cat6A, 3 m")))


def test_part_number_errors():
    for pn, match in (("2LCU-2LCU-OS2-30M-B", "joins its media"),
                      ("2LCU+RJ45-2LCU+RJ45-OS2+C9-30M-B", "not a cable type code"),
                      ("2LCU+RJ45-2LCU-OS2+C6A-30M-B", "plugs on both ends"),
                      ("2LCU+F-2LCU+F-OS2+C6A-30M-B", "needs a coax cable type")):  # fmt: skip
        with pytest.raises(ValueError, match=match):
            from_part_number(pn)


def test_assembly_lines_send_hybrids_here():
    line = LINES[0]
    with pytest.raises(BuildError, match="hybrid cable") as info:
        build.parse(line)
    assert "hybrids.parse" in info.value.hint
    assert "hybrid cable" in build.diagnose(line)[0].message
    with pytest.raises(BuildError, match="hybrid cable"):
        build.resolve("2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B")


def test_a_unit_takes_its_place_in_a_channel():
    text = f"equipment Switch, 2 × LC/UPC\nunit fiber, {LINES[0]}\nequipment AP, 2 × LC/UPC"
    ch = chain.parse(text)
    assert chain.describe(ch) == text and chain.parse(chain.describe(ch)) == ch
    fiber = ch.items[1]
    assert fiber == unit_of(parse(LINES[0]), "fiber") == parse(LINES[0]).unit("fiber")
    assert fiber.name == "Hybrid cable, OS2 + C6A, 30 m, fiber unit"
    by_pn = chain.parse(
        "equipment Switch, 2 × LC/UPC | unit fiber, "
        "2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B | equipment AP, 2 × LC/UPC"
    )
    assert by_pn.items[1].part_number == fiber.part_number
    (e,) = chain.diagnose(f"equipment Switch, 2 × LC/UPC | {LINES[0]}")
    assert "one unit of a hybrid" in e.message and e.hint.startswith("Name the unit: unit fiber")
    (e,) = chain.diagnose(f"equipment Switch, 2 × LC/UPC | unit coax, {LINES[0]}")
    assert "no coax unit" in e.message
    (e,) = chain.diagnose("equipment Switch, 2 × LC/UPC | unit power, 2LCU")
    assert "its kind" in e.message
    with pytest.raises(ValueError, match="no coax unit"):
        parse(LINES[0]).unit("coax")


def test_netbox_gets_one_cable_per_unit():
    h = parse(LINES[2])
    rows = h.to_netbox()
    assert [r["type"] for r in rows] == ["cat6a", "mmf-om4"]
    assert [r["label"] for r in rows] == ["AP-12 (twisted-pair)", "AP-12 (fiber)"]
    assert {r["custom_fields"]["ictdesign_assembly"] for r in rows} == {LINES[2]}
    assert rows[1]["profile"] == "trunk-2c1p"


def test_spec_and_drawing():
    h = parse(LINES[1])
    rows = dict(spec(h))
    assert rows["Line"] == LINES[1] and rows["Part number"] == h.part_number
    assert rows["Fiber unit"].startswith("1 × MPO-8/APC/pinned → 8 × LC/UPC")
    svg = to_svg(hybrid_drawing(h))
    assert LINES[1].replace("→", "&#8594;") in svg or "MPO-8/APC/pinned" in svg
    # each unit keeps its own cable color: yellow single-mode, gray copper
    d = hybrid_drawing(h)
    assert d.styles["fiber-cable"] != d.styles["twisted-pair-cable"]


def test_drawing_shows_one_jacket_breaking_out_into_legs():
    from ictdesign.draw import Polyline, Rect, Text, Use

    h = parse(POWER[1])  # fiber, twisted pair and power under one jacket
    d = hybrid_drawing(h)
    runs = [it for it in d.items if isinstance(it, Polyline)]
    # one jacket, carrying the line and part number, and no other cable between the breakouts
    (jacket,) = [r for r in runs if r.style == "jacket"]
    assert jacket.meta is not None and jacket.meta.kind == "hybrid"
    assert dict(jacket.meta.data)["part-number"] == h.part_number
    breakouts = [it for it in d.items if isinstance(it, Rect) and it.title.endswith("breakout")]
    assert [b.title for b in breakouts] == ["End A breakout", "End B breakout"]
    (x0, y), (x1, _) = jacket.points
    starts = {r.points[0] for r in runs if r.style != "jacket" and not r.style.endswith("edge")}
    assert (x0, y) in starts and (x1, y) in starts  # legs leave from each breakout
    # each end: two LC plugs and an RJ45 on their legs, and two bare conductors
    plugs = [it for it in d.items if isinstance(it, Use) and "unit," in it.title]
    assert len(plugs) == 6
    assert len([r for r in runs if r.style == "bare"]) == 4
    texts = [it.text for it in d.items if isinstance(it, Text)]
    assert "End A face view, 3× zoom" in texts and not any("face ×" in t for t in texts)
    assert hybrid_drawing(h, "simple").view[3] < d.view[3]  # no faces in simple detail
    with pytest.raises(ValueError, match="detailed or simple"):
        hybrid_drawing(h, "rough")


def test_trace_does_not_read_a_hybrid_as_one_assembly():
    assert trace._assembly(LINES[0]) is None


POWER = [
    "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m, type B",
    "2 × LC/APC + RJ45 → 2 × LC/APC + RJ45, OS2 + Cat6A + 2 × 12 AWG Cu stranded, 30 m, type B",
    "MPO-12/APC/pinned → 12 × LC/APC, OS2 + 2 × 2.5 mm² Cu, 80 m, type A, legs 1 m",
]


@pytest.mark.parametrize("line", POWER)
def test_power_conductors_round_trip(line):
    h = parse(line)
    assert describe(h) == line and parse(describe(h)) == h
    assert from_part_number(h.part_number) == h
    assert Hybrid.from_dict(h.to_dict()) == h


def test_power_conductors_read_power_conductors_data():
    from ictdesign.power.conductors import conductor

    h = parse(POWER[1])
    (c,) = h.conductors
    assert (c.count, c.conductor) == (2, "12awg-cu-stranded")
    assert c.spec == conductor("12 AWG Cu stranded") and c.code == "2X12AWGCUSTR"
    assert h.part_number == "2LCA+RJ45-2LCA+RJ45-OS2+C6A+2X12AWGCUSTR-30M-B"
    assert hybrids.Conductors.read("2X12AWGCUSTR") == c
    assert parse(POWER[0]).part_number == "2LCU-2LCU-OS2+2X16AWGCU-50M-B"
    assert parse(POWER[2]).conductors[0].conductor == "2-5mm2-cu-stranded"


def test_voltage_drop_over_the_cable():
    h = parse(POWER[0])
    assert h.voltage_drop_v(1.5) == 1.98
    assert h.voltage_drop_v(1.5, temperature_c=60) > 1.98
    with pytest.raises(ValueError, match="even count"):
        parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 16 AWG Cu, 50 m").voltage_drop_v(1)


def test_power_in_spec_netbox_and_drawing():
    h = parse(POWER[0])
    rows = dict(spec(h))
    assert rows["Power conductors"] == "2 × 16 AWG Cu, 13.17 Ω/km at 20 °C, 1.32 Ω out and back"
    assert h.to_netbox()[-1]["type"] == "power"
    assert "Power conductors, bare ends" in to_svg(hybrid_drawing(h))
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
        ("RJ45 → RJ45, Cat6A + 2 × 16 AWG Cu, 50 m", "no fiber unit", "Cat6A + 2 × 16 AWG Cu"),
    ],
)
def test_power_errors(line, message, words):
    (e,) = diagnose(line)
    assert message in e.message
    assert line[e.span[0] : e.span[1]] == words
