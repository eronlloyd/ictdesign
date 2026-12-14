"""parts.assembly: part and assembly types, occurrences, explode and the bill of materials."""

import json

import pytest

from ictdesign.cabling.assemblies import assembly
from ictdesign.cabling.build import parse
from ictdesign.parts.assembly import (
    AssemblyError,
    AssemblyType,
    Line,
    Occurrence,
    PartType,
    Placement,
    bom,
    explode,
    parent_key,
    part_key,
)
from ictdesign.serialize import dumps, from_dict, json_schema, loads, to_dict
from ictdesign.spaces import keys

ROD = PartType("generic:rod-m10", "M10 threaded rod", "rod", unit="m")
STRUT = PartType("generic:strut-41", "41 mm strut channel", "strut")
NUT = PartType("generic:nut-m10", "M10 nut and washer", "nut", level="hardware")
TRAPEZE = AssemblyType("generic:trapeze-600", "Trapeze support, 600 mm tray", "support", (
    Line(STRUT),
    Line(ROD, 1.8),
    Line(NUT, 8),
), ifc_class="IfcElementAssembly", ifc_predefined="SUPPORTINGASSEMBLY")  # fmt: skip


def test_placement_turns_then_moves():
    # A quarter turn counterclockwise in plan (y south) takes east to north.
    assert Placement(0, 0, 0, 90).then(Placement(100, 0)) == Placement(0, -100, 0, 90)
    assert Placement(10, 20, 30, 270).then(Placement(0, 0, 5, 180)) == Placement(10, 20, 35, 90)


def test_explode_keys_and_quantities():
    occ = Occurrence("pathway:Ladder A:1:support:1", TRAPEZE, Placement(1000, 500, 2700))
    parts = explode(occ)
    assert [(o.key, o.quantity, o.parent) for o in parts] == [
        ("pathway:Ladder A:1:support:1", 1, ""),
        ("pathway:Ladder A:1:support:1/strut:1", 1, "pathway:Ladder A:1:support:1"),
        ("pathway:Ladder A:1:support:1/rod:1", 1.8, "pathway:Ladder A:1:support:1"),
        ("pathway:Ladder A:1:support:1/nut:1", 8, "pathway:Ladder A:1:support:1"),
    ]
    assert all(o.at == occ.at for o in parts)
    assert [parent_key(o.key) for o in parts] == ["", *[occ.key] * 3]


def test_nested_assemblies_multiply_down():
    rack_row = AssemblyType("generic:two-trapezes", "Two trapezes", "support",
                            (Line(TRAPEZE, 2, at=(Placement(0), Placement(1500))),))  # fmt: skip
    parts = explode(Occurrence("x", rack_row))
    assert [o.key for o in parts if o.type == STRUT] == ["x/support:1/strut:1",
                                                        "x/support:2/strut:1"]  # fmt: skip
    assert [o.at.x_mm for o in parts if o.type == STRUT] == [0, 1500]
    # Two of a hardware-level kit are counted, not placed: their parts carry the count.
    kit = AssemblyType("generic:hanger-kit", "Hanger kit", "kit", (Line(NUT, 4),), level="hardware")
    parts = explode(Occurrence("y", AssemblyType("generic:z", "Z", "z", (Line(kit, 2),))))
    assert [(o.key, o.quantity) for o in parts] == [("y", 1), ("y/kit:1", 2), ("y/kit:1/nut:1", 8)]


def test_bom_sums_by_slug_in_level_order():
    rows = bom([Occurrence(f"s{i}", TRAPEZE) for i in range(3)])
    assert rows == [
        (3, "each", "generic:strut-41", "41 mm strut channel", "element"),
        (5.4, "m", "generic:rod-m10", "M10 threaded rod", "element"),
        (24, "each", "generic:nut-m10", "M10 nut and washer", "hardware"),
    ]
    assert bom([Occurrence("s", TRAPEZE)], levels=("hardware",)) == [(8, *rows[2][1:])]


def test_bom_refuses_one_slug_counted_two_ways():
    other = PartType("generic:nut-m10", "M10 nut", "nut", unit="m", level="hardware")
    asm = AssemblyType("generic:mix", "Mix", "kit", (Line(NUT), Line(other)))
    with pytest.raises(AssemblyError, match="counted two ways"):
        bom([Occurrence("m", asm)])


@pytest.mark.parametrize(("kwargs", "message"), [
    ({"kind": "Splice Kit"}, "kind"),
    ({"level": "bolt"}, "level"),
    ({"unit": "ft"}, "unit"),
    ({"slug": ""}, "slug"),
])  # fmt: skip
def test_part_type_checks(kwargs, message):
    with pytest.raises(AssemblyError, match=message):
        PartType(**{"slug": "generic:x", "name": "X", "kind": "x", **kwargs})


def test_line_and_assembly_checks():
    with pytest.raises(AssemblyError, match="more than 0"):
        Line(STRUT, 0)
    with pytest.raises(AssemblyError, match="one placement"):
        Line(STRUT, 2, at=(Placement(),))
    with pytest.raises(AssemblyError, match="one placement"):
        Line(NUT, 1, at=(Placement(),))  # hardware is counted, not placed
    with pytest.raises(AssemblyError, match="role"):
        Line(STRUT, role="Strut")
    with pytest.raises(AssemblyError, match="at least one line"):
        AssemblyType("generic:empty", "Empty", "kit", ())
    inner = AssemblyType("generic:loop", "Loop", "kit", (Line(STRUT),))
    with pytest.raises(AssemblyError, match="contains itself"):
        AssemblyType("generic:loop", "Loop", "kit", (Line(inner),))
    with pytest.raises(AssemblyError, match="key"):
        Occurrence("", STRUT)


def test_part_keys():
    assert part_key("rack:A01", "rail", 1) == "rack:A01/rail:1"
    assert parent_key("rack:A01/rail:1/screw:3") == "rack:A01/rail:1"
    assert parent_key("pathway:Ladder A/B:1") == ""
    assert keys.part_key is part_key and keys.parent_key is parent_key
    with pytest.raises(AssemblyError):
        part_key("rack:A01", "Rail", 1)
    with pytest.raises(AssemblyError):
        part_key("rack:A01", "rail", 0)


def test_assembly_type_round_trips():
    data = to_dict(TRAPEZE)
    assert data["format"] == "ictdesign.assembly-type"
    assert from_dict(data) == TRAPEZE
    assert loads(dumps(TRAPEZE)) == TRAPEZE
    assert AssemblyType.from_dict(json.loads(json.dumps(TRAPEZE.to_dict()))) == TRAPEZE
    schema = json_schema("assembly-type")
    assert "AssemblyType" in schema["$defs"] and "PartType" in schema["$defs"]


def test_cable_assembly_parts_breakout_and_power():
    trunk = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
    rows = bom([Occurrence("cable:T1", trunk)])
    assert rows == [
        (5, "m", "generic:cable-smf-os2", "smf-os2 cable", "element"),
        (1, "each", "generic:plug-mpo-8-apc-pinned", "MPO-8/APC/pinned plug", "accessory"),
        (8, "each", "generic:plug-lc-upc", "LC/UPC plug", "accessory"),
        (1, "each", "generic:furcation-8-legs", "Furcation kit, 8 legs", "accessory"),
    ]
    hybrid = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 16 AWG Cu, 50 m")
    by_slug = {r[2]: r for r in bom([Occurrence("cable:H", hybrid)])}
    assert by_slug["generic:conductor-16awg-cu-solid"][0] == 100  # two conductors, 50 m each
    # Each plug is placed (one occurrence apiece); the cable is one occurrence by length.
    parts = explode(Occurrence("cable:C", assembly("lc-lc-duplex-om4-2m")))
    plugs = [f"cable:C/plug:{n}" for n in range(1, 5)]
    assert [o.key for o in parts] == ["cable:C", *plugs, "cable:C/cable:1"]
