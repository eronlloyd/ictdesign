import doctest

import pytest

from ictdesign import ICTDesignError
from ictdesign.cabling import build
from ictdesign.cabling.assemblies import assemblies, assembly
from ictdesign.cabling.build import (
    Build,
    BuildError,
    Cable,
    Fanout,
    Plug,
    color_names,
    describe,
    diagnose,
    media_name,
    parse,
)
from ictdesign.cabling.catalog import from_part_number, part_number, read

PART_NUMBERS = [
    "2LCU-2LCU-OS2-3M-B",
    "2LCU-2LCU-OM4-2M-B",
    "SNU-SNU-OS2-2M-B",
    "MPO12PF-MPO12PF-OM4-15M-B",
    "MPO8AM-8LCU-OS2-5M-A-L0.5",
    "MPO8AM-8LCU-OS2-5M-A-L0.5S0.1",
    "MPO24PM-2MPO12PF-OM4-3M-A-L0.5",
    "RJ45-RJ45-C6A-3M-A",
    "MMC16PF-MMC16PF-OS2-10M-C",
    "2SCA-2SCA-OS2-30FT-B",
    "2SCU-2SCU-OM3-1M-B",
    "MMC16AM-MMC16AF-OS2-10M-C",
    "RJ45-RJ45-C8-2M-A",
    "RJ45-RJ45-C5E-2M-A",
    "F-F-RG6-10M-A",
    "MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5",
]


def test_the_module_examples_run():
    assert doctest.testmod(build, optionflags=doctest.ELLIPSIS).failed == 0


@pytest.mark.parametrize("slug", list(assemblies()))
def test_every_generic_assembly_round_trips_through_its_line(slug):
    a = assembly(slug)
    line = describe(a)
    b = parse(line)
    assert (b.name, b.type, b.profile, b.a, b.b, b.length, b.length_unit, b.polarity, b.legs,
            b.color, b.label) == (a.name, a.type, a.profile, a.a, a.b, a.length, a.length_unit,
                                  a.polarity, a.legs, a.color, a.label)  # fmt: skip
    assert b.part_number == part_number(a)
    assert describe(b) == line


@pytest.mark.parametrize("pn", PART_NUMBERS)
def test_line_and_part_number_say_the_same(pn):
    asm = from_part_number(pn)
    again = parse(describe(asm))
    assert again == asm
    assert from_part_number(again.part_number) == asm


@pytest.mark.parametrize(
    ("line", "slug", "pn"),
    [
        ("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B", "trunk-2c1p", "2LCU-2LCU-OS2-3M-B"),
        ("SN/UPC → SN/UPC, OS2, 2 m, type B", "single-1c2p", "SNU-SNU-OS2-2M-B"),
        ("MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 15 m, type B", "single-1c12p",
         "MPO12PF-MPO12PF-OM4-15M-B"),
        ("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m", "breakout-1c8p-8c1p",
         "MPO8AM-8LCU-OS2-5M-A-L0.5"),
        ("RJ45 → RJ45, Cat6A, 3 m", "single-1c1p", "RJ45-RJ45-C6A-3M-A"),
    ],
)  # fmt: skip
def test_the_kinds_in_the_issue(line, slug, pn):
    asm = parse(line)
    assert (asm.profile.slug, asm.part_number) == (slug, pn)
    assert describe(asm) == line if "type" in line else describe(asm) == f"{line}, type A"


def test_ascii_input_and_canonical_output():
    asm = parse("2 x lc/upc -> 2 X LC/UPC, os2, 3M, type=b")
    assert describe(asm) == "2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B"
    assert parse("2 * LC/UPC -> 2 * LC/UPC, smf-os2, 3 m, type:B") == asm


def test_polarity_defaults_and_duplex_words():
    assert parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m").polarity == "B"
    assert parse("MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 3 m").polarity == "A"
    assert parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, A-to-A").polarity == "A"
    assert parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, A-to-B").polarity == "B"
    with pytest.raises(BuildError, match="two-fiber"):
        parse("MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 3 m, A-to-B")


def test_pins_take_male_and_female():
    asm = parse("MPO-12/PC/male → MPO-12/PC/female, OM4, 3 m")
    assert (asm.a.pins, asm.b.pins) == ("pinned", "unpinned")


def test_tia_598_colors_become_hex():
    assert parse("RJ45 → RJ45, Cat6A, 3 m, color blue").color == "0072ce"
    assert parse("RJ45 → RJ45, Cat6A, 3 m, color Lime green").color == "8dc63f"
    assert parse("RJ45 → RJ45, Cat6A, 3 m, color #00FFFF").color == "00ffff"
    asm = parse("RJ45 → RJ45, Cat6A, 3 m, color 0072CE")
    assert describe(asm).endswith("color Blue")
    assert set(color_names()) >= {"Blue", "Aqua", "Yellow", "Lime green"}
    with pytest.raises(BuildError, match="Did you mean Blue"):
        parse("RJ45 → RJ45, Cat6A, 3 m, color blu")


def test_label_name_and_cable_keep_commas_in_quotes():
    asm = parse('RJ45 → RJ45, Cat6A, 3 m, label "PP-A01:12, front", name "Patch, blue"')
    assert (asm.label, asm.name) == ("PP-A01:12, front", "Patch, blue")
    assert parse(describe(asm)) == asm


def test_legs_and_stagger_in_any_unit():
    asm = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, stagger 10 cm, legs 50 cm")
    assert (asm.legs.leg_length_m, asm.legs.stagger_m) == (0.5, 0.1)
    assert describe(asm).endswith("legs 0.5 m, stagger 0.1 m")


def test_media_names():
    assert [media_name(t) for t in ("smf-os2", "mmf-om4", "smf", "cat6a", "cat5e", "cat8",
                                    "coaxial")] == ["OS2", "OM4", "SM", "Cat6A", "Cat5e",
                                                    "Cat8", "coaxial"]  # fmt: skip
    assert parse("RJ45 → RJ45, C6A, 3 m").type == "cat6a"


@pytest.mark.parametrize(
    ("line", "message", "pointed", "hint"),
    [
        ("LC/UPC LC/UPC, OS2, 3 m", "an arrow", "LC/UPC LC/UPC", "->"),
        ("LX/UPC → LC/UPC, OS2, 3 m", "“LX” is not a plug", "LX/UPC", "Did you mean LC?"),
        ("LC-2/UPC → LC/UPC, OS2, 3 m", "Only a multi-fiber plug", "LC-2/UPC", "MPO-2"),
        ("LC/UPX → LC/UPC, OS2, 3 m", "not a polish or pins", "LC/UPX", "Did you mean UPC?"),
        ("LC/UPC → LC/UPC", "cable type and the length", "", "OS2, 3 m"),
        ("2 × LC/UPC → 2 × LC/UPC, OM6, 3 m", "“OM6” is not a cable type", "OM6", "OM5"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2, three", "not a length", "three", "3 m"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, colr Blue", "not an option", "colr Blue",
         "Did you mean color?"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type D", "not a polarity", "type D", "A, B or C"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B, type A", "given twice", "type A", ""),
        ("2 × LC/UPC → LC/UPC, OS2, 3 m", "End A has 2 fibers and end B 1",
         "2 × LC/UPC → LC/UPC", "MPO-8 → 8 × LC"),
        ("MPO/PC/pinned → MPO-12/PC/pinned, OM4, 3 m", "fiber count", "MPO/PC/pinned",
         "MPO-12"),
        ("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m", "needs its legs", "8 × LC/UPC",
         "legs 0.5 m"),
        ("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, legs 1 m", "Only a breakout", "legs 1 m", ""),
        ('RJ45 → RJ45, Cat6A, 3 m, label "open', "not closed", '"open', ""),
        ("MPO-12/APC/pinned → MPO-12/APC/unpinned, OM4, 15 m", "APC is for single-mode",
         "MPO-12/APC/pinned", "Use PC or UPC"),
        ("MPO-12/PC → MPO-12/PC/pinned, OM4, 15 m", "pinned or unpinned", "MPO-12/PC",
         "Add /pinned"),
        ("LC → LC, OS2, 3 m", "needs a polish", "LC", "Add /UPC"),
        ("RJ45/UPC → RJ45, Cat6A, 3 m", "has no polish", "RJ45/UPC", "Leave the polish"),
        ("RJ45 → RJ45, OS2, 3 m", "not a fiber connector", "RJ45", "fiber plug"),
        ("LC/UPC → LC/UPC, Cat6A, 3 m", "is a fiber connector", "LC/UPC", "fiber cable"),
        ("RJ45 → RJ45, Cat6A, 120 m", "100 m channel", "120 m", "Shorten"),
    ],
)  # fmt: skip
def test_errors_point_at_the_words_and_say_how_to_fix_them(line, message, pointed, hint):
    found = diagnose(line)
    assert found, line
    e = found[0]
    assert message in e.message
    assert hint in e.hint
    if pointed:
        start, end = e.span
        assert e.text[start:end] == pointed
    with pytest.raises(BuildError) as raised:
        parse(line)
    assert raised.value.message == e.message
    assert isinstance(raised.value, ICTDesignError) and isinstance(raised.value, ValueError)


def test_an_error_prints_a_caret_under_its_words():
    e = diagnose("2 × LC/UPC → 2 × LC/UPC, OM6, 3 m")[0]
    assert str(e).splitlines() == [
        "“OM6” is not a cable type. Did you mean OM5?",
        "  2 × LC/UPC → 2 × LC/UPC, OM6, 3 m",
        "                           ^^^",
    ]


def test_diagnose_lists_every_design_problem():
    found = diagnose("MPO-12/APC → MPO-12/APC, OM4, 15 m")
    assert [e.message[:5] for e in found] == ["End A", "End A", "End B", "End B"]
    assert diagnose("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m") == []


def test_the_builder_matches_the_line():
    with Build() as b:
        b += Plug("LC", 2).upc()
        b += Cable("OS2").length(3).polarity("B")
        b += Plug("LC/UPC", 2)
    assert b.assembly() == parse("2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B")
    assert str(b) == "2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B"


def test_the_builder_makes_a_breakout_with_a_fanout():
    with Build("Fanout to LC") as b:
        b += Plug("MPO-8").apc().pinned()
        b += Cable("smf-os2").length(5).polarity("A").color("Yellow").label("T-01")
        b += Fanout(8).legs(0.5).stagger(0.1)
        b += Plug("LC").upc()
    asm = b.assembly()
    assert asm.part_number == "MPO8AM-8LCU-OS2-5M-A-L0.5S0.1"
    assert (asm.name, asm.label, asm.color) == ("Fanout to LC", "T-01", color_names()["Yellow"])
    assert parse(str(b)) == asm


def test_the_builder_copper_and_trunk():
    with Build() as b:
        b += Plug("RJ45")
        b += Cable("Cat6A").length(10, "ft")
        b += Plug("RJ45")
    assert b.assembly().part_number == "RJ45-RJ45-C6A-10FT-A"
    with Build() as b:
        b += Plug("MPO-12/PC").unpinned()
        b += Cable("OM4").length(15).polarity("B")
        b += Plug("MPO-12").pc().unpinned()
    asm, generic = b.assembly(), assembly("mpo12-trunk-om4-15m")
    assert (asm.profile, asm.a, asm.b, asm.polarity) == (generic.profile, generic.a, generic.b,
                                                         generic.polarity)  # fmt: skip
    assert asm.part_number == "MPO12PF-MPO12PF-OM4-15M-B"


def test_the_builder_checks_order_and_design():
    b = Build()
    with pytest.raises(BuildError, match="next is Plug, not Cable"):
        b += Cable("OS2")
    b += Plug("LC/APC", 2)
    with pytest.raises(BuildError, match="next is Cable"):
        b += Plug("LC")
    b += Cable("OM4").length(3)
    b += Plug("LC/APC", 2)
    with pytest.raises(BuildError, match="nothing more"):
        b += Plug("LC")
    with pytest.raises(BuildError, match="APC is for single-mode"):
        b.assembly()
    with pytest.raises(BuildError, match="needs a length"):
        _without_a_length()
    with pytest.raises(BuildError, match="not a cable type"):
        Cable("OM9")
    with pytest.raises(BuildError, match="not a plug"):
        Plug("XYZ")


def _without_a_length():
    b = Build()
    b += Plug("LC/UPC")
    b += Cable("OS2")
    b += Plug("LC/UPC")
    b.assembly()


def test_catalog_rows_take_a_line():
    cat = read("""
[[sku]]
text = "2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B"
[[sku]]
text = "MPO-12/APC/pinned → MPO-12/APC/pinned, OM4, 15 m"
[[sku]]
text = "RJ45 -> RJ45, Cat6A, 2 m"
label = "PP-1"
""")
    assert [a.part_number for a in cat.assemblies] == ["2LCU-2LCU-OS2-3M-B", "RJ45-RJ45-C6A-2M-A"]
    assert cat.assemblies[1].label == "PP-1"
    assert [p.refs[0] for p in cat.problems] == [2]
    assert "APC is for single-mode" in cat.problems[0].message


def test_resolve_takes_a_slug_a_part_number_or_a_line():
    from ictdesign.cabling.build import resolve

    assert resolve("mpo12-trunk-om4-15m") == assembly("mpo12-trunk-om4-15m")
    assert resolve("MPO8AM-8LCU-OS2-5M-A-L0.5").profile.slug == "breakout-1c8p-8c1p"
    assert resolve("RJ45 -> RJ45, Cat6A, 3 m").part_number == "RJ45-RJ45-C6A-3M-A"
    with pytest.raises(BuildError, match="No assembly “mpo12-trunk-om4-16m”") as e:
        resolve("mpo12-trunk-om4-16m")
    assert e.value.hint == "Did you mean mpo12-trunk-om4-15m?"
    with pytest.raises(BuildError, match="APC is for single-mode"):
        resolve("2LCA-2LCA-OM4-3M-B")


def test_netbox_cables_keep_the_line_in_a_custom_field():
    from ictdesign.cabling.build import NETBOX_FIELD, resolve
    from ictdesign.cabling.connections import Cable, Termination

    asm = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
    ends = (Termination("PP-A", "rear", "MPO 1"),), (Termination("PP-B", "front", "1"),)
    data = Cable(*ends, asm).to_netbox()
    assert NETBOX_FIELD == "ictdesign_assembly"
    assert data["custom_fields"] == {NETBOX_FIELD: describe(asm)}
    assert resolve(data["custom_fields"][NETBOX_FIELD]) == asm
    assert "custom_fields" not in Cable(*ends, type="smf-os2").to_netbox()


def test_trace_connections_name_an_assembly_by_line_or_part_number():
    from ictdesign.cabling import trace

    racks = [{"id": f"AD0{i}", "rack_type": "generic-cabinet-42u-600x1070",
              "devices": [{"name": f"PP-{x}", "device_type": "fiber-enclosure-1u",
                           "position": 42}]} for i, x in ((2, "A"), (3, "B"))]  # fmt: skip

    def record(ref: str) -> trace.Trace:
        return trace.Trace(
            racks=[
                trace.RackEntry(
                    r["id"], r["rack_type"], tuple(trace.Placement(**p) for p in r["devices"])
                )
                for r in racks
            ],
            connections=[trace.Connection(("PP-A rear MPO 1",), ("PP-B rear MPO 1",), ref)],
        )

    by_slug = record("mpo12-trunk-om4-15m")
    by_line = record(describe(assembly("mpo12-trunk-om4-15m")))
    by_pn = record("MPO12PF-MPO12PF-OM4-15M-B")
    for doc in (by_slug, by_line, by_pn):
        assert doc.problems() == []
        assert doc.schedule()[0]["polarity"] == "Type-B"
        assert [str(h) for h in doc.path("PP-A front 1")][-1] == "AD03-42:12"
    bad = record("MPO-12/APC/unpinned → MPO-12/PC/unpinned, OM4, 15 m").problems()
    assert [p.kind for p in bad] == ["R-2"]
    assert "End A: APC is for single-mode fiber" in bad[0].message
    assert "Use PC or UPC" in bad[0].message
    assert "No assembly “nope”" in record("nope").problems()[0].message


def test_assembly_drawings_carry_the_line_and_part_number():
    from ictdesign.cabling.assemblies import assembly_drawing
    from ictdesign.draw import to_svg

    asm = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
    d = assembly_drawing(asm)
    assert d.desc.startswith(describe(asm) + " (breakout-1c8p-8c1p).")
    svg = to_svg(d)
    assert 'data-kind="assembly"' in svg
    assert 'data-part-number="MPO8AM-8LCU-OS2-5M-A-L0.5"' in svg


def test_mixed_legs_in_a_line_and_a_build():
    line = "MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, OS2, 5 m, type A, legs 0.5 m"
    asm = parse("MPO-8/APC/pinned -> 4 x LC/UPC + 4 x SC/UPC, OS2, 5 m, legs 0.5 m")
    assert describe(asm) == line
    assert asm.part_number == "MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5"
    assert from_part_number(asm.part_number) == asm
    with Build() as b:
        b += Plug("MPO-8").apc().pinned()
        b += Cable("OS2").length(5)
        b += Fanout(8).legs(0.5)
        b += Plug("LC/UPC", 4)
        b += Plug("SC/UPC", 4)
    assert b.assembly() == asm and str(b) == line
    with Build() as b:
        b += Plug("MPO-8").apc().pinned()
        b += Cable("OS2").length(5)
        b += Fanout(8).legs(0.5)
        b += Plug("LC/UPC", 4)
        b += Plug("SC/UPC", 2)
    with pytest.raises(BuildError, match="add up to 6"):
        b.assembly()


@pytest.mark.parametrize(
    ("line", "message", "pointed"),
    [
        ("MPO-8/APC/pinned → 4 × LC/UPC + 4 × SN/UPC, OS2, 5 m, legs 0.5 m", "same positions",
         "4 × LC/UPC + 4 × SN/UPC"),
        ("MPO-8/APC/pinned → 4 × LC/UPC + 4 × LC/UPC, OS2, 5 m, legs 0.5 m", "given twice",
         "4 × LC/UPC + 4 × LC/UPC"),
        ("LC/UPC + SC/UPC → 2 × LC/UPC, OS2, 3 m", "Only end B", "LC/UPC + SC/UPC"),
        ("MPO-8/APC/pinned → 4 × LC/UPC + 4 × MPO/PC, OS2, 5 m, legs 0.5 m", "fiber count",
         "4 × MPO/PC"),
    ],
)  # fmt: skip
def test_mixed_legs_errors(line, message, pointed):
    e = diagnose(line)[0]
    assert message in e.message
    assert e.text[e.span[0] : e.span[1]] == pointed
