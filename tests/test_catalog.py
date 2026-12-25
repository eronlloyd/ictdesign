import pytest

from ictdesign.cabling.assemblies import NETBOX_CABLE_TYPES, assemblies, assembly
from ictdesign.cabling.catalog import (
    INDEX_HEADER,
    check,
    from_part_number,
    index,
    index_csv,
    index_html,
    kit_bom,
    media_code,
    part_number,
    performance,
    read,
    sheets,
    spec_sheet,
    wavelengths_for,
    write,
)
from ictdesign.draw import Group
from ictdesign.draw.svg import svg_file
from ictdesign.network.topology import optic


def svg_text(d) -> str:
    return svg_file(d).decode()


SKUS = """
[catalog]
title = "Test catalog"
company = "Example Co."
date = "2026-12-06"

[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"

[[sku]]
part_number = "2LCU-2LCU-OS2-1.2KM-B"

[[sku]]
a = "mpo"
b = "lc"
a_polish = "apc"
b_polish = "upc"
pins = ""
a_pins = "pinned"
type = "smf-os2"
fibers = 8
length = 5
leg_length_m = 0.5

[[kit]]
name = "Link kit"
part_number = "KIT-1"
items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B", "lc-adapter",
         "2LCU-2LCU-OS2-3M-B"]
"""


@pytest.mark.parametrize("slug", list(assemblies()))
def test_every_generic_assembly_round_trips_through_its_part_number(slug):
    a = assembly(slug)
    b = from_part_number(part_number(a))
    assert (b.profile, b.a, b.b, b.type, b.length_m, b.polarity, b.legs) == (
        a.profile,
        a.a,
        a.b,
        a.type,
        a.length_m,
        a.polarity,
        a.legs,
    )
    assert check(a) == []


def test_media_codes_are_unique():
    codes = [media_code(t) for t in NETBOX_CABLE_TYPES]
    assert len(codes) == len(set(codes))
    assert media_code("smf-os2") == "OS2" and media_code("cat6a") == "C6A"


def test_part_numbers_name_their_fields():
    asm = from_part_number("mpo8am-8lcu-os2-5m-a-l0.5s0.1")  # any case
    assert asm.part_number == "MPO8AM-8LCU-OS2-5M-A-L0.5S0.1"
    assert asm.profile.slug == "breakout-1c8p-8c1p"
    assert (asm.a.polish, asm.a.pins, asm.legs.stagger_m) == ("apc", "pinned", 0.1)
    assert asm.name == "MPO-8/APC/pinned to 8 × LC/UPC breakout, OS2, 5 m"
    assert from_part_number("2LCU-2LCU-OS2-3M-B", name="Patch").name == "Patch"


@pytest.mark.parametrize(
    "pn",
    [
        "2LCU-2LCU-OS2-3M",
        "XX-2LCU-OS2-3M-B",
        "2LCU-2LCU-ZZ-3M-B",
        "2LCU-2LCU-OS2-3Q-B",
        "2LCU-2LCU-OS2-3M-D",
        "LC12U-LC12U-OS2-3M-B",
        "MPO8AM-8LCU-OS2-5M-A-X",
    ],
)
def test_bad_part_numbers_are_refused(pn):
    with pytest.raises(ValueError):
        from_part_number(pn)


def test_an_mpo_may_be_angled_on_multimode():
    """The NDR SR4 optics take an MPO-12/APC on OM4 (``ndr-400g-sr4`` in transceivers.toml), so
    the cord between two of them is made; an LC or SC still may not be. Its return loss is
    multimode's grade, not the single-mode APC's."""
    port = optic("ndr-400g-sr4")
    assert (port["connector"], port["fiber"], port["polish"]) == ("mpo", "mmf", "apc")
    cord = from_part_number("MPO12AF-MPO12AF-OM4-10M-B")
    assert cord.name == "MPO-12/APC/unpinned–MPO-12/APC/unpinned trunk, OM4, 10 m"
    assert check(cord) == []
    assert ("Return loss, end A", "≥ 20 dB (grade 2m)") in performance(cord)
    assert "MPO-12/APC" in svg_text(spec_sheet(cord))
    assert check(from_part_number("MPO12PF-12LCA-OM4-5M-A-L0.5"))[0].kind == "polish"


def test_check_finds_what_the_assembly_allows():
    msgs = lambda pn: [p.message for p in check(from_part_number(pn))]  # noqa: E731
    assert msgs("2LCA-2LCA-OM4-2M-B") == [
        "End A: APC is for single-mode fiber, not mmf-om4.",
        "End B: APC is for single-mode fiber, not mmf-om4.",
    ]
    assert msgs("2LC-2LC-OS2-2M-B") == [
        "End A: a fiber end needs a polish (PC, UPC or APC).",
        "End B: a fiber end needs a polish (PC, UPC or APC).",
    ]
    assert msgs("MPO12P-MPO12PF-OM4-15M-B") == ["End A: an MPO-12 plug is pinned or unpinned."]
    assert "copper" in msgs("RJ45U-RJ45-C6A-3M-A")[0]
    assert "fiber connector" in msgs("RJ45-RJ45-OS2-3M-A")[0]
    assert "100 m" in msgs("RJ45-RJ45-C6A-120M-A")[0]


def test_check_gives_shared_problems_with_kinds_and_ends():
    found = check(from_part_number("MPO12P-MPO12PF-OM4-15M-B"))
    assert [(p.kind, p.refs, p.severity, p.source) for p in found] == [
        ("pins", ("A",), "error", "catalog")
    ]
    (p,) = check(from_part_number("RJ45-RJ45-C6A-120M-A"))
    assert (p.kind, p.refs) == ("length", ())
    assert str(p) == "error (length): Twisted pair is limited to a 100 m channel (TIA-568.2)."


def test_read_builds_assemblies_kits_and_problems():
    cat = read(SKUS)
    assert (cat.title, cat.company, cat.date) == ("Test catalog", "Example Co.", "2026-12-06")
    assert [a.part_number for a in cat.assemblies] == [
        "2LCU-2LCU-OS2-3M-B",
        "2LCU-2LCU-OS2-1.2KM-B",
        "MPO8AM-8LCU-OS2-5M-A-L0.5",
    ]
    assert cat.problems == []
    kit = cat.kits[0]
    assert kit_bom(kit) == [("2LCU-2LCU-OS2-3M-B", "× 2"), ("LC adapter", "× 2"),
                            ("2LCU-2LCU-OS2-1.2KM-B", "× 1")]  # fmt: skip
    assert round(kit.channel.total_loss(1310), 2) == 2.71


def test_bad_rows_become_problems_and_the_rest_are_kept():
    cat = read("""
[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"
[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"
[[sku]]
part_number = "nonsense"
[[sku]]
a = "sn"
b = "sn"
type = "smf-os2"
fibers = 3
length = 1
polish = "upc"
[[sku]]
a = "lc"
[[kit]]
name = "No number"
items = ["lc-adapter"]
[[kit]]
name = "Mismatch"
part_number = "KIT-2"
items = ["2LCU-2LCU-OS2-3M-B", "sc-adapter"]
""")
    assert len(cat.assemblies) == 1  # the duplicate is kept once
    rows = [p.refs for p in cat.problems]
    assert rows[:3] == [(3, "nonsense"), (4, "row 4"), (5, "row 5")]
    assert "do not divide" in cat.problems[1].message
    assert "Missing field" in cat.problems[2].message
    assert any(p.refs[1] in ("No number", "kit 1") for p in cat.problems)
    assert any(p.refs[1] == "KIT-2" for p in cat.problems)
    assert cat.kits == []


def test_read_csv():
    cat = read("part_number,name\n2LCU-2LCU-OS2-3M-B,Yellow cord\n"
               ",\n", format="csv")  # fmt: skip
    assert [a.name for a in cat.assemblies] == ["Yellow cord"]
    with pytest.raises(ValueError):
        read("", format="xlsx")


def test_performance_rows():
    rows = dict(performance(from_part_number("MPO8AM-8LCU-OS2-5M-A-L0.5")))
    assert rows["Return loss, end A"] == "≥ 60 dB (grade 1)"
    assert rows["Return loss, end B"] == "≥ 45 dB (grade 2)"
    assert rows["Jacket color"] == "Yellow"
    assert rows["Connector housing"] == "Green / Blue"
    assert rows["Cable attenuation"] == "1 dB/km at 1310 and 1550 nm"
    mm = dict(performance(assembly("lc-lc-duplex-om4-2m")))
    assert mm["Insertion loss, per mated pair"].startswith("≤ 1.00 dB")
    assert mm["Cable attenuation"] == "3.5 / 1.5 dB/km at 850 / 1300 nm"
    copper = dict(performance(assembly("cat6a-8p8c-3m")))
    assert list(copper) == ["Cable diameter"]


def test_sheets_are_pages_with_the_drawing_and_title_block():
    cat = read(SKUS)
    pages = sheets(cat, page="A4")
    assert len(pages) == 4 and pages[-1].title == "KIT-1"
    d = pages[0]
    assert d.view == (0, 0, 297.0, 210.0)
    texts = [it.text for it in d.items if hasattr(it, "text")]
    assert "2LCU-2LCU-OS2-3M-B" in texts and "1 of 4" in texts and "Example Co." in texts
    assert sum(isinstance(it, Group) for it in d.items) == 1  # the assembly drawing
    assert spec_sheet(assembly("cat6a-8p8c-3m")).title == "Cat 6A patch cord, 3 m"


def test_index_and_html():
    cat = read(SKUS)
    rows = index(cat)
    assert len(rows) == 4 and len(rows[0]) == len(INDEX_HEADER)
    assert index_csv(cat).splitlines()[0].startswith("Part number,Description")
    page = index_html(cat)
    assert '<a href="sheets/KIT-1.svg">KIT-1</a>' in page and "<title>Test catalog" in page


def test_write_puts_the_catalog_in_a_folder(tmp_path):
    pytest.importorskip("reportlab")
    files = write(read(SKUS), tmp_path)
    names = sorted(p.relative_to(tmp_path).as_posix() for p in files)
    assert "catalog.pdf" in names and "index.html" in names
    assert "sheets/KIT-1.svg" in names
    pdf = (tmp_path / "catalog.pdf").read_bytes()
    assert pdf.startswith(b"%PDF") and pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page ") >= 1
    assert write(read(SKUS), tmp_path / "plain", pdf=False)[-1].suffix == ".svg"


def test_the_example_script_builds_its_catalog(tmp_path):
    import importlib.util
    from pathlib import Path

    folder = Path(__file__).resolve().parent.parent / "examples" / "catalog"
    spec = importlib.util.spec_from_file_location("make_catalog", folder / "make_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.main([str(folder / "skus.toml"), str(tmp_path)]) == 0
    assert (tmp_path / "index.html").exists()
    assert len(list((tmp_path / "sheets").glob("*.svg"))) == 6


def test_kits_are_budgeted_at_their_fibers_wavelengths():
    cat = read("""
[[kit]]
name = "OM4 kit"
part_number = "K-MM"
items = ["2LCU-2LCU-OM4-2M-B", "lc-adapter", "2LCU-2LCU-OM4-2M-B"]
[[kit]]
name = "OS2 kit"
part_number = "K-SM"
items = ["2LCU-2LCU-OS2-2M-B", "lc-adapter", "2LCU-2LCU-OS2-2M-B"]
[[kit]]
name = "Given"
part_number = "K-GIVEN"
items = ["2LCU-2LCU-OM4-2M-B"]
wavelengths_nm = [850]
""")
    assert cat.problems == []
    assert [k.wavelengths_nm for k in cat.kits] == [(850, 1300), (1310, 1550), (850,)]
    assert wavelengths_for(cat.kits[0].channel) == (850, 1300)


def test_an_assemblys_error_names_its_part_number():
    with pytest.raises(ValueError, match=r"^MPO24UF-2MPO12UF-OM4-1M-A: legs go with a breakout"):
        from_part_number("mpo24uf-2mpo12uf-om4-1m-a")
    with pytest.raises(ValueError, match=r"^Trunk: legs go with a breakout"):
        from_part_number("MPO24UF-2MPO12UF-OM4-1M-A", name="Trunk")


def test_mixed_legs_in_a_part_number():
    asm = from_part_number("MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5")
    assert asm.end_label("B") == "4 × LC/UPC + 4 × SC/UPC"
    assert asm.name == "MPO-8/APC/pinned to 4 × LC/UPC + 4 × SC/UPC breakout, OS2, 5 m"
    assert part_number(asm) == "MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5"
    assert check(asm) == []
    assert [p.message for p in check(from_part_number("MPO8AM-4LCU+4SC-OS2-5M-A-L0.5"))] == [
        "End B: a fiber end needs a polish (PC, UPC or APC)."
    ]
    assert [r for r, _ in performance(asm)].count("Return loss, end B") == 2
    with pytest.raises(ValueError, match="same positions"):
        from_part_number("MPO8AM-4LCU+2SNU-OS2-5M-A-L0.5")


HYBRIDS = """
[[sku]]
text = "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B"
label = "Camera 4"

[[sku]]
part_number = "2LCU-2LCU-OS2+2X16AWGCU-50M-B"

[[sku]]
part_number = "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B"  # the first row again, kept once

[[sku]]
part_number = "2LCU-2LCU-OS2-3M-B"

[[sku]]
text = "2 × LC/APC → 2 × LC/APC, OM4 + 2 × 16 AWG Cu, 30 m"

[[kit]]
name = "Camera feed"
part_number = "KIT-CAM-1"
items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B",
         "lc-adapter", "2LCU-2LCU-OS2-3M-B"]
"""


def test_hybrid_rows_become_assemblies_with_power():
    cat = read(HYBRIDS)
    assert [a.part_number for a in cat.assemblies] == [
        "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B", "2LCU-2LCU-OS2+2X16AWGCU-50M-B",
        "2LCU-2LCU-OS2-3M-B"]  # fmt: skip
    assert [bool(a.power) for a in cat.assemblies] == [True, True, False]
    assert cat.assemblies[0].label == "Camera 4"
    (p,) = cat.problems
    assert p.refs[0] == 5 and p.message.startswith("Fiber unit: End A: APC is for single-mode")
    assert cat.sku("KIT-CAM-1").name == "Camera feed"
    assert cat.sku("2LCU-2LCU-OS2+2X16AWGCU-50M-B") is cat.assemblies[1]
    with pytest.warns(DeprecationWarning, match="Catalog.hybrids"):
        old = cat.hybrids
    assert [h.part_number for h in old] == [a.part_number for a in cat.assemblies[:2]]
    with pytest.raises(KeyError):
        cat.sku("NOPE")


def test_a_bad_hybrid_part_number_is_a_problem():
    cat = read('[[sku]]\npart_number = "2LCU-2LCU-OS2+3X12AWGCUSTR-30M-B"\n')
    assert not cat.assemblies
    assert "come in pairs" in cat.problems[0].message
    cat = read('[[sku]]\npart_number = "2LCU+RJ45-2LCU+RJ45-OS2+C6A-30M-B"\n')
    assert not cat.assemblies
    assert "twisted-pair or coax cable is its own assembly" in cat.problems[0].message


def test_hybrids_in_the_index_and_sheets():
    cat = read(HYBRIDS)
    rows = {r[0]: r for r in index(cat)}
    assert all(len(r) == len(INDEX_HEADER) for r in rows.values())
    assert rows["2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B"][2:] == (
        "smf-os2 + 2 × 12 AWG Cu stranded", "trunk-2c1p", "2 × LC/UPC", "2 × LC/UPC", "30 m",
        "B")  # fmt: skip
    assert rows["2LCU-2LCU-OS2+2X16AWGCU-50M-B"][2] == "smf-os2 + 2 × 16 AWG Cu"
    pages = sheets(cat)
    assert [d.title for d in pages] == ["2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B",
                                        "2LCU-2LCU-OS2+2X16AWGCU-50M-B", "2LCU-2LCU-OS2-3M-B",
                                        "KIT-CAM-1"]  # fmt: skip
    svg = svg_text(pages[0])
    for text in ("Power conductors", "Performance, fiber", "1 of 4", "Camera 4"):
        assert text in svg
    assert "1.32 Ω over 50 m" in svg_text(pages[1])


def test_a_kit_counts_a_hybrid_by_its_part_number():
    cat = read(HYBRIDS)
    assert kit_bom(cat.kits[0]) == [("2LCU-2LCU-OS2-3M-B", "× 2"), ("LC adapter", "× 2"),
                                    ("2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B", "× 1")]  # fmt: skip
    hybrid = cat.kits[0].channel.items[2]
    assert hybrid.label == "Camera 4"  # from the catalog's row, not parsed again


def test_a_kit_naming_a_unit_of_a_hybrid_is_deprecated():
    old = HYBRIDS.replace('"2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B",\n',
                          '"unit fiber, 2LCU-2LCU-OS2+2X16AWGCU-50M-B",\n')  # fmt: skip
    assert old != HYBRIDS
    with pytest.warns(DeprecationWarning, match="unit fiber"):
        cat = read(old)
    assert kit_bom(cat.kits[0])[-1] == ("2LCU-2LCU-OS2+2X16AWGCU-50M-B", "× 1")


def test_hybrids_are_written_with_the_catalog(tmp_path):
    files = write(read(HYBRIDS), tmp_path, pdf=False)
    assert tmp_path / "sheets" / "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B.svg" in files
    assert "2LCU-2LCU-OS2+2X16AWGCU-50M-B" in (tmp_path / "index.csv").read_text()


def test_a_notice_is_on_every_sheet_and_in_the_pdf(tmp_path):
    """The footer credits ictdesign.dev and adds the catalog's notice, the PDF keeps it as its
    Subject, and a cable with no performance figures has no empty Performance table."""
    pypdf = pytest.importorskip("pypdf")
    cat = read(
        '[catalog]\nnotice = "© 2026 Example · CC BY 4.0"\n'
        '[[sku]]\ntext = "QSFP28 → QSFP28, aoc, 10 m"\n'
        '[[sku]]\npart_number = "2LCU-2LCU-OS2-3M-B"\n'
    )
    aoc, cord = (svg_text(d) for d in sheets(cat))
    for sheet in (aoc, cord):
        assert "Generated with ictdesign.dev. © 2026 Example · CC BY 4.0" in sheet
    assert "Performance" not in aoc
    assert "Insertion loss, per mated pair" in cord
    write(cat, tmp_path, pdf=True)
    assert pypdf.PdfReader(tmp_path / "catalog.pdf").metadata.subject == cat.notice
