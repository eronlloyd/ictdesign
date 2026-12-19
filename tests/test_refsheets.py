"""Reference sheets: each is drawn from the library, the same way every time, and checked
against the model it draws (#328).

Each sheet is pinned twice: the SHA-256 of its SVG on each of its formats
(``tests/visual/refsheets/digests.json``), so any change to its output shows up, and a golden
PNG (``tests/visual/refsheets/<slug>.png``), so a reviewer sees what changed. When a change is
meant to change a sheet, regenerate both and review them in the pull request::

    ICTDESIGN_UPDATE_GOLDEN=1 uv run pytest tests/test_refsheets.py
"""

import doctest
import importlib
import importlib.util
import io
import json
import os
from pathlib import Path

import pytest

import ictdesign.refsheets as refsheets_package
from ictdesign.copper.pinouts import pinout
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.parts.plugs import TONE_LABELS, plugs
from ictdesign.refsheets import (
    FORMATS,
    SHEETS,
    DataSheetError,
    DataTable,
    Field,
    ReferenceSheet,
    ReferenceSheetError,
    connectors,
    layout,
    poe,
    polarity,
    rj45,
    sheet,
)
from ictdesign.refsheets.connector_types import FAMILIES, family, return_loss_db, title
from ictdesign.refsheets.connectors import facts

# The package re-exports the fiber_cables() function under the module's own name.
fiber_cables = importlib.import_module("ictdesign.refsheets.fiber_cables")
data_module = importlib.import_module("ictdesign.refsheets.data")
fiber_colors = importlib.import_module("ictdesign.refsheets.fiber_colors")
connector_types = importlib.import_module("ictdesign.refsheets.connector_types")
form_factors_sheet = importlib.import_module("ictdesign.refsheets.form_factors")

HERE = Path(__file__).parent / "visual" / "refsheets"
DIGESTS = HERE / "digests.json"
REVISIONS = HERE / "revisions.json"
UPDATE = os.environ.get("ICTDESIGN_UPDATE_GOLDEN") == "1"
VERSION, YEAR = "test", "2026"  # in the footer, so a release doesn't change the pins
WIDTH_PX = 960
LEVEL, TOLERANCE = 64, 0.002


def _body() -> Drawing:
    return Drawing(view=(0, 0, 100, 50)).add(Rect(0, 0, 100, 50, fill="#257de0"),
                                             Text(50, 25, "body", 8))  # fmt: skip


def _sheet(**kw) -> ReferenceSheet:
    args = {"slug": "demo", "title": "Demo", "body": _body(), "alt": "A blue box.",
            "sources": ("Drawn for the test",)} | kw  # fmt: skip
    return ReferenceSheet(**args)


# --- the layout ------------------------------------------------------------------------------


@pytest.mark.parametrize("name", list(FORMATS))
def test_each_format_is_its_size_and_fits_the_body(name):
    f = FORMATS[name]
    d = _sheet().page(name)
    assert d.view == (0.0, 0.0, f.width_mm, f.height_mm)
    x0, y0, x1, y1 = d.bounds()
    assert x0 >= -1e-6 and y0 >= -1e-6 and x1 <= f.width_mm + 1e-6 and y1 <= f.height_mm + 1e-6


def test_social_formats_are_their_size_in_pixels():
    sizes = {n: (f.width_px, f.height_px) for n, f in FORMATS.items()}
    assert sizes["square"] == (1080, 1080)
    assert sizes["portrait"] == (1080, 1350)
    assert sizes["wide"] == (1920, 1080)
    assert sizes["card"] == (1200, 630)


def test_a_sheet_needs_alt_text_sources_and_known_formats():
    with pytest.raises(ReferenceSheetError, match="alt text"):
        _sheet(alt=" ")
    with pytest.raises(ReferenceSheetError, match="source"):
        _sheet(sources=())
    with pytest.raises(ReferenceSheetError, match="No format 'poster'"):
        _sheet(formats=("poster",))


def test_the_page_says_what_is_still_to_be_verified():
    def texts(s):
        return " ".join(t.text for t, _, _ in s.page("wide").walk() if isinstance(t, Text))

    assert "To be verified" not in texts(_sheet())
    assert "To be verified against IEEE 802.3 (#82)." in texts(_sheet(verify=("IEEE 802.3 (#82)",)))


def test_alt_text_is_the_svg_description():
    assert b"<desc>A blue box.</desc>" in _sheet().svg("square", version=VERSION, year=YEAR)


def test_too_much_text_for_the_body_is_refused():
    with pytest.raises(ReferenceSheetError, match="too little room"):
        _sheet(notes=("A long note. " * 2000,)).page("card")


def test_check_finds_text_too_small_for_the_format():
    tiny = Drawing(view=(0, 0, 1000, 100)).add(Text(500, 50, "tiny", 4))
    (problem,) = _sheet(body=tiny).check("square")
    assert "under 11 px" in problem.message and "'tiny'" in problem.message


def test_the_same_sheet_gives_the_same_bytes():
    a, b = _sheet(), _sheet()
    assert a.svg("wide", version=VERSION, year=YEAR) == b.svg("wide", version=VERSION, year=YEAR)
    assert a.digest("wide", version=VERSION, year=YEAR) == b.digest(
        "wide", version=VERSION, year=YEAR
    )
    pytest.importorskip("reportlab")
    assert a.pdf(version=VERSION, year=YEAR) == b.pdf(version=VERSION, year=YEAR)


def test_the_sheet_credits_ictdesign_dev_and_its_license_in_its_footer_and_files():
    svg = _sheet().svg("wide", version="9.9", year="2031")
    footer = "Drawn with ictdesign.dev 9.9  ·  © 2031 ictdesign.dev · CC BY 4.0"
    assert f">{footer}</text>".encode() in svg
    assert b"<dc:creator>Drawn with ictdesign.dev 9.9</dc:creator>" in svg
    assert b"<dc:rights>\xc2\xa9 2031 ictdesign.dev \xc2\xb7 CC BY 4.0</dc:rights>" in svg
    assert b'<cc:license rdf:resource="https://creativecommons.org/licenses/by/4.0/"/>' in svg
    pytest.importorskip("reportlab")
    pdf = _sheet().pdf(version="9.9", year="2031")
    assert b"Drawn with ictdesign.dev 9.9" in pdf
    assert b"https://creativecommons.org/licenses/by/4.0/" in pdf


def test_the_pdf_names_ictdesign_dev_as_its_producer_and_author():
    pytest.importorskip("reportlab")
    pdf = _sheet().pdf(version="9.9", year="2031")
    assert b"/Producer (ictdesign.dev)" in pdf and b"/Author (ictdesign.dev)" in pdf


def test_the_footer_and_data_carry_the_revision():
    s = _sheet(revision=3)
    assert b"Reference sheet: demo \xc2\xb7 r3</text>" in s.svg("wide")
    doc = json.loads(_sheet(revision=3, data=()).data_json())
    assert (doc["revision"], doc["pages"]) == (3, 1)
    with pytest.raises(ReferenceSheetError, match="count from 1"):
        _sheet(revision=0)


def test_a_sheet_of_several_pages_prints_them_all():
    two = _sheet(more=(_body(),), lede="Only on the first page.")
    assert two.pages == 2
    first, second = two.page("wide"), two.page("wide", number=2)
    assert "Reference sheet: demo · r1 · page 1 of 2" in _texts(first)
    assert "Reference sheet: demo · r1 · page 2 of 2" in _texts(second)
    assert "Only on the first page." in _texts(first)
    assert "Only on the first page." not in _texts(second)
    assert two.digest("wide") != _sheet(lede="Only on the first page.").digest("wide")
    with pytest.raises(ReferenceSheetError, match="has 2 page"):
        two.page("wide", number=3)
    pytest.importorskip("reportlab")
    assert two.pdf().count(b"/Type /Page\n") + two.pdf().count(b"/Type /Page ") >= 2


def test_portrait_paper_formats():
    from ictdesign.refsheets import FORMATS

    assert (FORMATS["letter-portrait"].width_mm, FORMATS["letter-portrait"].height_mm) == (
        215.9,
        279.4,
    )
    assert [f for f, v in FORMATS.items() if v.paper] == [
        "letter",
        "a4",
        "letter-portrait",
        "a4-portrait",
    ]
    d = _sheet(formats=("letter-portrait",)).page()
    assert d.view == (0.0, 0.0, 215.9, 279.4)


def test_the_default_year_is_the_release_year_and_a_sheet_can_set_its_own_notice():
    import ictdesign
    from ictdesign.refsheets import YEAR, notice

    assert YEAR == ictdesign.__release_date__[:4]
    assert _sheet().notice_text() == notice() == f"© {YEAR} ictdesign.dev · CC BY 4.0"
    own = _sheet(notice="© 2026 Example Corp · all rights reserved",
                 license_url="https://example.com/terms")  # fmt: skip
    svg = own.svg("wide")
    assert "© 2026 Example Corp · all rights reserved".encode() in svg
    assert b"CC BY" not in svg and b"https://example.com/terms" in svg


def test_unknown_sheet():
    with pytest.raises(
        ReferenceSheetError, match="No sheet 'nope'; use one of rj45-pinouts, connector-field-guide"
    ):
        sheet("nope")


# --- every sheet -----------------------------------------------------------------------------


@pytest.mark.parametrize("slug", list(SHEETS))
def test_every_sheet_reads_on_each_of_its_formats(slug):
    s = sheet(slug)
    assert s.slug == slug and s.sources and s.alt
    for f in s.formats:
        assert s.check(f) == [], f


@pytest.mark.parametrize("slug", list(SHEETS))
def test_every_sheet_is_pinned_by_its_digest(slug):
    s = sheet(slug)
    got = {f: s.digest(f, version=VERSION, year=YEAR) for f in s.formats}
    pinned = json.loads(DIGESTS.read_text()) if DIGESTS.exists() else {}
    if UPDATE:
        HERE.mkdir(parents=True, exist_ok=True)
        pinned[slug] = got
        DIGESTS.write_text(json.dumps(dict(sorted(pinned.items())), indent=2) + "\n")
        pytest.skip(f"Pinned {slug}.")
    assert pinned.get(slug) == got, (f"{slug} changed; if that is meant, regenerate with "
                                     "ICTDESIGN_UPDATE_GOLDEN=1 and review it.")  # fmt: skip


@pytest.mark.parametrize("slug", list(SHEETS))
def test_a_changed_sheet_has_a_new_revision(slug):
    """``revisions.json`` keeps each sheet's revision and the digest it had: a sheet whose
    drawing changes must raise its ``revision``, so a printed copy can be told from the new."""
    s = sheet(slug)
    got = s.digest(s.formats[0], version=VERSION, year=YEAR)
    known = json.loads(REVISIONS.read_text()) if REVISIONS.exists() else {}
    was = known.get(slug)
    if was and was["digest"] != got:
        assert s.revision > was["revision"], (
            f"{slug} changed: raise its revision above r{was['revision']} (then regenerate with "
            "ICTDESIGN_UPDATE_GOLDEN=1)")  # fmt: skip
    elif was:
        assert s.revision == was["revision"], f"{slug}: revision changed but the sheet didn't"
    if UPDATE:
        known[slug] = {"revision": s.revision, "digest": got}
        REVISIONS.write_text(json.dumps(dict(sorted(known.items())), indent=2) + "\n")
        pytest.skip(f"Recorded r{s.revision} of {slug}.")
    assert was, f"{slug} has no recorded revision: regenerate with ICTDESIGN_UPDATE_GOLDEN=1"


@pytest.mark.parametrize("slug", list(SHEETS))
def test_every_sheet_looks_as_it_did(slug, tmp_path):
    pytest.importorskip("PIL")
    from PIL import Image, ImageChops

    from ictdesign.draw.diff import raster_overlay

    s = sheet(slug)
    img = Image.open(io.BytesIO(s.png(s.formats[0], version=VERSION, year=YEAR, width_px=WIDTH_PX)))
    img = img.convert("RGB")
    golden = HERE / f"{slug}.png"
    if UPDATE:
        HERE.mkdir(parents=True, exist_ok=True)
        img.save(golden, optimize=True)
        pytest.skip(f"Wrote {golden.name}.")
    want = Image.open(golden).convert("RGB")
    assert want.size == img.size
    mask = ImageChops.difference(want, img).convert("L")
    share = sum(mask.histogram()[LEVEL + 1 :]) / (img.width * img.height)
    if share > TOLERANCE:
        img.save(tmp_path / f"{slug}.png")
        raster_overlay(want, img).save(tmp_path / f"{slug}-overlay.png")
        pytest.fail(f"{slug}: {share:.2%} of pixels changed; drawn in {tmp_path}")


def _sheets_and_item_sheets():
    for slug in SHEETS:
        s = sheet(slug)
        yield s
        yield s.item_sheet(s.items()[0])


@pytest.mark.parametrize("s", list(_sheets_and_item_sheets()), ids=lambda s: s.slug)
def test_every_sheets_body_stacks_over_the_page_background(s):
    # #350: a body on layer "0" went under the background on every sheet but PoE's.
    for f in s.formats:
        tree = s.page(f).layer_tree()
        assert tree[0].name == "frame", f


@pytest.mark.parametrize("slug", list(SHEETS))
def test_every_sheets_pdf_shows_its_body(slug, tmp_path):
    # The PNG writer draws in drawing order, so only the layered outputs (SVG, PDF) hid it.
    pytest.importorskip("reportlab")
    pytest.importorskip("PIL")
    import shutil
    import subprocess

    from PIL import Image

    if not shutil.which("pdftoppm"):
        pytest.skip("needs pdftoppm (poppler) to rasterize the PDF")
    s = sheet(slug)
    (tmp_path / "s.pdf").write_bytes(s.pdf("letter", version=VERSION, year=YEAR))
    subprocess.run(["pdftoppm", "-png", "-r", "40", "-singlefile", str(tmp_path / "s.pdf"),
                    str(tmp_path / "s")], check=True)  # fmt: skip
    img = Image.open(tmp_path / "s.png").convert("L")
    w, h = img.size
    body = img.crop((w // 10, int(h * 0.4), w - w // 10, int(h * 0.6)))
    lo, hi = body.getextrema()
    assert hi - lo > 64, f"{slug}: the middle of the PDF page is blank"


def test_every_pinned_sheet_still_exists():
    pinned = json.loads(DIGESTS.read_text())
    items = {f"{slug}/{sheet(slug).items()[0]}" for slug in SHEETS}
    assert set(pinned) == set(SHEETS) | items
    assert {p.stem for p in HERE.glob("*.png")} == set(SHEETS)


# --- each sheet against its model ------------------------------------------------------------


def _texts(d: Drawing) -> list[str]:
    return [t.text for t, _, _ in d.walk() if isinstance(t, Text)]


def test_rj45_sheet_shows_the_model():
    s = sheet("rj45-pinouts")
    texts = _texts(s.page("wide"))
    for scheme in ("T568A", "T568B"):
        for p in pinout(scheme):
            assert f"{p.label}, pair {p.pair}" in texts
    poe_b = [p.pin for p in pinout("T568B", poe="alternative-b") if p.dc]
    assert poe_b == [4, 5, 7, 8]
    assert "Alternative B puts DC + on pins 4, 5 and DC − on pins 7, 8" in s.alt
    assert any(t.startswith("To be verified against ANSI/TIA-568.2-D") for t in texts)


def test_connector_field_guide_shows_each_plug_and_its_cited_facts():
    s = sheet("connector-field-guide")
    texts = _texts(s.page("wide"))
    for p in plugs().values():
        assert p.name in texts
        assert all(f in texts for f in facts(p))
        assert p.source in " ".join(s.sources)
    assert "One 1.25 mm ferrule" in facts(plugs()["lc"])
    assert "8 contacts, 1.02 mm apart" in facts(plugs()["8p8c"])
    assert all(label in texts and label.lower() in s.alt for label in TONE_LABELS.values())


def test_connector_types_sheet_shows_every_plug_both_polishes_and_the_profiles():
    from ictdesign.parts.joins import join
    from ictdesign.parts.plugs import polishes

    s = sheet("connector-types")
    texts = _texts(s.page("wide"))
    for p in plugs().values():
        assert title(p) in texts and p.standard in texts and FAMILIES[family(p)] in texts
        assert all(f in texts for f in facts(p))
        assert p.source in s.sources
    fiber = sum(family(p) != "copper" for p in plugs().values())
    assert texts.count("UPC") == fiber + 1 and texts.count("APC") == fiber + 1  # + the panel
    lc = join("lc-adapter")
    for po in polishes().values():
        assert return_loss_db(po) == lc.mated_return_loss(po.slug == "pc", po.slug)
        assert f"Mated return loss ≥ {return_loss_db(po):g} dB" in texts
    assert "8° angled face" in texts and "APC, angled physical contact, 8° angled face" in s.alt
    assert s.item("cs")[1]["ferrule_pitch_mm"] == 3.8
    assert s.item("apc")[1]["return_loss_db"] == 60
    assert s.item("st")[1]["standard"] == "IEC 61754-2"
    # MTP is an MPO-compatible connector, drawn as MPO and named with it (#365)
    assert "MPO and MTP" in texts and "MTP is compatible with MPO" in " ".join(s.notes)
    assert "removable housing" in s.alt and "removable housing" in str(s.item("mpo")[1]["variants"])


@pytest.mark.parametrize(
    "module",
    [
        refsheets_package,
        layout,
        data_module,
        rj45,
        connectors,
        connector_types,
        poe,
        polarity,
        fiber_cables,
        fiber_colors,
        form_factors_sheet,
    ],
)
def test_module_doctests(module):
    assert doctest.testmod(module).failed == 0


def test_poe_sheet_shows_the_model():
    from ictdesign.copper.poe import power_class, pse_type
    from ictdesign.power.poe import allocated_w

    s = sheet("poe-at-a-glance")
    texts = _texts(s.page("wide"))
    for n in range(1, 9):
        c = power_class(n)
        assert f"Class {n}" in texts and f"{c.pd_w:g}" in texts and f"{c.pse_w:g}" in texts
    for n in range(1, 5):
        assert pse_type(n).name in texts
    assert f"{round(allocated_w(3, 'Type 1'), 1):g} W" in texts  # Type 1's port max
    assert "Class 8 90 W and 71.3 W" in s.alt


def test_mpo_polarity_sheet_shows_each_method_as_traced():
    from ictdesign.cabling.polarity import method
    from ictdesign.refsheets.polarity import heading, summary

    s = sheet("mpo-polarity")
    texts = _texts(s.page("portrait"))
    for name in ("A", "B", "C"):
        ch = method(name)
        assert heading(name) in texts and not ch.problems()
        assert summary(ch) in s.alt
    assert "Ports reach 1 → 6, 2 → 5, 3 → 4, 4 → 3, 5 → 2, 6 → 1" in summary(method("B"))
    assert texts.count("✓") == 3 * 6


def test_fiber_cables_sheet_shows_every_cable_as_its_data_sheet_gives_it():
    from ictdesign.cabling.constructions import cables

    s = sheet("fiber-cables")
    texts = _texts(s.page("wide"))
    for c in cables():
        assert f"{c.od_mm:g} mm · {c.fibers_per_mm2:.1f} fibers/mm²" in texts
        assert c.source in s.sources
        assert f"{c.od_mm:g} mm, {c.fibers_per_mm2:.1f} fibers per square millimeter" in s.alt
    assert "6912 fibers, 29.8 mm" in texts and "9.9 fibers/mm²" in texts
    assert s.lede.startswith("Rollable ribbon packs up to 8 times")


# --- the data behind each sheet --------------------------------------------------------------

DATA = Path(__file__).parent.parent / "docs" / "howto" / "data"


def _table(rows=({"id": "a", "name": "A", "w": 1.5, "source": "Test"},), **kw) -> DataTable:
    fields = (Field("name", "Name"), Field("w", "Power", "W"))
    args = {"name": "things", "title": "Things", "name_field": "name", "fields": fields,
            "rows": rows} | kw  # fmt: skip
    return DataTable(**args)


def test_a_data_table_needs_ids_sources_and_known_fields():
    with pytest.raises(DataSheetError, match="not an item id"):
        _table(rows=({"id": "Not An Id", "source": "Test"},))
    with pytest.raises(DataSheetError, match="no source"):
        _table(rows=({"id": "a"},))
    with pytest.raises(DataSheetError, match="no field color"):
        _table(rows=({"id": "a", "color": "blue", "source": "Test"},))
    with pytest.raises(DataSheetError, match="repeats an item id"):
        _table(rows=({"id": "a", "source": "Test"}, {"id": "a", "source": "Test"}))
    with pytest.raises(DataSheetError, match="no field 'title'"):
        _table(name_field="title")
    with pytest.raises(DataSheetError, match="across its tables"):
        _sheet(data=(_table(), _table(name="others")))


def test_a_data_table_writes_values_as_a_reader_and_as_csv_see_them():
    t = _table(rows=({"id": "a", "name": "A", "w": 1.5, "source": "Test, 2026"},
                     {"id": "b", "name": "B", "source": "Test"}))  # fmt: skip
    assert [t.text(t.rows[0], f) for f in t.fields] == ["A", "1.5 W"]
    assert t.text(t.rows[1], t.fields[1]) == ""
    assert t.csv() == b'id,name,w,source\na,A,1.5,"Test, 2026"\nb,B,,Test\n'
    flag = DataTable("f", "F", "name", (Field("name", "N"), Field("on", "On")),
                     ({"id": "x", "name": "X", "on": True, "source": "T"},))  # fmt: skip
    assert flag.csv().splitlines()[1] == b"x,X,true,T"
    assert flag.text(flag.rows[0], flag.fields[1]) == "Yes"


def test_items_are_found_by_id_and_have_a_path():
    s = _sheet(data=(_table(),))
    assert s.items() == ["a"] and s.item_path("a") == "demo/a"
    assert s.table().name == "things" and s.data_csv() == s.table("things").csv()
    with pytest.raises(DataSheetError, match="no item 'z'; use one of a"):
        s.item("z")
    with pytest.raises(DataSheetError, match="no table 'nope'"):
        s.table("nope")


@pytest.mark.parametrize("slug", list(SHEETS))
def test_every_sheet_carries_its_data(slug):
    s = sheet(slug)
    ids = s.items()
    assert s.data and ids and len(ids) == len(set(ids))
    for t in s.data:
        assert len({f.name for f in t.fields}) == len(t.fields)
        assert all(r["source"] for r in t.rows)
        assert len(t.csv().decode().splitlines()) == len(t.rows) + 1
    raw = s.data_json(version=VERSION, year=YEAR)
    assert raw == sheet(slug).data_json(version=VERSION, year=YEAR)
    doc = json.loads(raw)
    assert doc["sheet"] == slug and doc["rights"] == f"© {YEAR} ictdesign.dev · CC BY 4.0"
    assert doc["creator"] == f"Drawn with ictdesign.dev {VERSION}"
    assert doc["verify"] == list(s.verify) and doc["sources"] == list(s.sources)
    paths = [i["path"] for t in doc["tables"] for i in t["items"]]
    assert paths == [s.item_path(i) for i in ids] == [f"{slug}/{i}" for i in ids]


@pytest.mark.parametrize("slug", list(SHEETS))
def test_every_item_has_a_data_sheet_that_reads_on_paper(slug):
    s = sheet(slug)
    for i in s.items():
        item = s.item_sheet(i)
        _t, row = s.item(i)
        assert item.slug == f"{slug}/{i}" and item.kind == "Data sheet"
        assert item.sources == (row["source"],) and item.verify == s.verify
        assert item.data[0].rows == (row,)
        texts = _texts(item.page("letter"))
        assert f"Data sheet: {slug}/{i} · r{s.revision}" in texts
        for f in item.formats:
            assert item.check(f) == [], (i, f)


@pytest.mark.parametrize("slug", list(SHEETS))
def test_each_sheets_first_item_sheet_is_pinned_by_its_digest(slug):
    s = sheet(slug)
    item = s.item_sheet(s.items()[0])
    got = {f: item.digest(f, version=VERSION, year=YEAR) for f in item.formats}
    pinned = json.loads(DIGESTS.read_text()) if DIGESTS.exists() else {}
    if UPDATE:
        pinned[item.slug] = got
        DIGESTS.write_text(json.dumps(dict(sorted(pinned.items())), indent=2) + "\n")
        pytest.skip(f"Pinned {item.slug}.")
    assert pinned.get(item.slug) == got, f"{item.slug} changed; regenerate and review it."


def test_the_docs_data_files_are_the_library_s():
    want: set[str] = set()
    for slug in SHEETS:
        s = sheet(slug)
        path = DATA / f"{slug}.json"
        doc = json.loads(path.read_text())
        assert path.read_bytes() == s.data_json(version=doc["version"], year=doc["year"]), (
            f"{path.name} is stale: run scripts/refsheet_data.py"
        )
        want.add(path.name)
        for t in s.data:
            csv_path = DATA / f"{slug}-{t.name}.csv"
            assert csv_path.read_bytes() == t.csv(), f"{csv_path.name} is stale"
            want.add(csv_path.name)
    assert {p.name for p in DATA.iterdir()} == want


def _refsheet_data():
    root = Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "refsheet_data", root / "scripts/refsheet_data.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_sheet_has_a_category():
    for slug in SHEETS:
        s = sheet(slug)
        assert s.category, f"{slug} needs a category for the Resources page"
        assert s.item_sheet(s.items()[0]).category == s.category


def test_the_resources_page_is_the_library_s():
    """docs/resources/index.md lists every sheet at the version it names
    (``scripts/refsheet_data.py`` rewrites it)."""
    rd = _refsheet_data()
    index = rd.RESOURCES / "index.md"
    version, year, date = rd.stamp(index.read_text())
    assert index.read_text() == rd.page(version, year, date), (
        "docs/resources/index.md is stale: run scripts/refsheet_data.py"
    )
    for slug in SHEETS:
        s = sheet(slug)
        assert f"#### {s.title}\n\nr{s.revision} · {s.pages} page" in index.read_text()


def test_the_downloads_are_drawn_in_the_docs_build_not_committed():
    """The PDF, PNG and SVG downloads are built by the docs workflow and ignored by git, so a
    release doesn't rewrite them in the repository (#417)."""
    import subprocess

    root = Path(__file__).resolve().parent.parent
    tracked = subprocess.run(["git", "ls-files", "docs/resources/sheets"], cwd=root,
                             capture_output=True, text=True, check=False).stdout  # fmt: skip
    assert tracked == ""
    assert "docs/resources/sheets/" in (root / ".gitignore").read_text()
    workflow = (root / ".github/workflows/docs.yml").read_text()
    assert workflow.index("refsheet_data.py --downloads") < workflow.index("zensical build")
    assert "refsheet_data.py --zip" in (root / ".github/workflows/github-release.yml").read_text()


def test_each_sheet_s_downloads_are_named_on_the_page():
    from PIL import Image

    rd = _refsheet_data()
    text = (rd.RESOURCES / "index.md").read_text()
    s = sheet("poe-at-a-glance")
    files = rd.sheet_files(s, VERSION, YEAR)
    assert sorted(files) == ["poe-at-a-glance-a4.pdf", "poe-at-a-glance-letter.pdf",
                             "poe-at-a-glance.png", "poe-at-a-glance.svg"]  # fmt: skip
    for name in files:
        assert f"](sheets/{name})" in text
    best = refsheets_package.FORMATS[s.formats[0]]
    with Image.open(io.BytesIO(files["poe-at-a-glance.png"])) as img:
        assert img.size == (best.width_px, best.height_px)


def test_the_release_zip_holds_every_sheet_s_pdfs(tmp_path, monkeypatch):
    import zipfile

    rd = _refsheet_data()
    monkeypatch.setattr(rd, "SHEETS", {"poe-at-a-glance": SHEETS["poe-at-a-glance"]})
    path = tmp_path / "sheets.zip"
    names = rd.write_zip(path, "1.2.3", "2031")
    assert names == ["ictdesign-1.2.3-sheets/poe-at-a-glance-letter.pdf",
                     "ictdesign-1.2.3-sheets/poe-at-a-glance-a4.pdf"]  # fmt: skip
    with zipfile.ZipFile(path) as z:
        assert z.namelist() == names
        assert z.read(names[0]) == sheet("poe-at-a-glance").pdf("letter", version="1.2.3",
                                                                year="2031")  # fmt: skip


def test_the_resources_page_carries_the_notice_for_its_year():
    rd = _refsheet_data()
    text = rd.page("1.2.3", "2031", "2031-01-02")
    assert "© 2031 ictdesign.dev · CC BY 4.0" in text
    assert "drawn by ictdesign 1.2.3 (2031-01-02)" in text
    assert rd.stamp(text) == ("1.2.3", "2031", "2031-01-02")
    with pytest.raises(ValueError):
        rd.stamp("# Resources\n")


def test_sheet_data_is_the_model_s():
    from ictdesign.cabling.constructions import cable
    from ictdesign.copper.poe import power_class, pse_type

    poe = sheet("poe-at-a-glance")
    for row in poe.table("classes").rows:
        c = power_class(int(str(row["id"]).removeprefix("class-")))
        assert (row["pse_w"], row["pd_w"], row["four_pair"]) == (c.pse_w, c.pd_w, c.four_pair)
    assert poe.item("type-1")[1]["port_max_w"] == 15.4
    assert poe.item("type-4")[1]["max_class"] == pse_type(4).max_class == 8
    for row in sheet("fiber-cables").table().rows:
        c = cable(str(row["id"]))
        assert row["od_mm"] == c.od_mm and row["fibers"] == c.fibers and row["name"] == c.label
    for row in sheet("connector-field-guide").table().rows:
        p = plugs()[str(row["id"])]
        assert row["name"] == p.name and row["source"] == p.source
    assert sheet("connector-field-guide").item("f")[1]["conductor_mm"] == 1.0
    pins = sheet("rj45-pinouts").table().rows
    assert [r["t568b_wire"] for r in pins] == [p.label for p in pinout("T568B")]
    assert [r["id"] for r in pins if r["poe_alternative_b"]] == ["pin-4", "pin-5", "pin-7", "pin-8"]
    assert sheet("mpo-polarity").item("method-a")[1]["problems"] == "None"


def test_fiber_color_code_sheet_shows_the_code_as_the_model_gives_it():
    from ictdesign.cabling.splices import FiberCable, color_of, colors, strand

    s = sheet("fiber-color-code")
    texts = _texts(s.page("wide"))
    for k, (name, abbr, _) in enumerate(colors()):
        assert name in texts and abbr in texts and str(k + 1) in texts
    assert {"13–24: black stripe", "25–36: orange stripe", "37–48: green stripe"} <= set(texts)
    found = strand(FiberCable("x", 144), 37)
    assert (found.tube, found.tube_color, found.color) == (4, "Brown", "Blue")
    assert "Tube 4 (brown) opened" in texts
    assert "in tube 4, brown, and is the blue fiber in it" in s.alt
    rows = s.table("positions").rows
    assert len(rows) == 48
    assert all((r["color"], r["stripe"] or "") == color_of(int(r["position"])) for r in rows)
    assert s.item("position-20")[1]["stripe"] == "Yellow"  # black takes a yellow stripe
    assert s.item("jacket-mmf-om5")[1]["color"] == "Lime green"


# --- spacing ---------------------------------------------------------------------------------

TEXT_GAP = 1.5  # between two separate pieces of text, as between lines


def _apart(parts, inner_w, inner_h, where, x=13.0, y=7.0):
    """Every part's box is inside the cell by its margin, and clear of every other part's by
    GAP (graphics) or TEXT_GAP (two pieces of text)."""
    from ictdesign.refsheets.connectors import GAP, PAD, extent

    boxes = [(extent(*p), all(isinstance(i, Text) for i in p)) for p in parts]
    eps = 1e-6
    for (x0, y0, x1, y1), _ in boxes:  # the cell's corner is at (x, y)
        assert x0 >= x + PAD - eps and x1 <= x + inner_w - PAD + eps, where
        assert y0 >= y + PAD - eps and y1 <= y + inner_h - GAP + eps, where
    for i, (a, text_a) in enumerate(boxes):
        for b, text_b in boxes[i + 1 :]:
            gap = max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])
            want = TEXT_GAP if text_a and text_b else GAP
            assert gap >= want - eps, f"{where}: {a} and {b} are {gap:.2f} apart"


@pytest.mark.parametrize("module", ["connectors", "connector_types"])
def test_connector_sheets_keep_a_clear_gap_between_everything_in_a_cell(module):
    m = importlib.import_module(f"ictdesign.refsheets.{module}")
    for p in plugs().values():
        _apart(m.cell_parts(p, 13, 7), m.CELL_W - 6, m.CELL_H - 6, f"{module}: {p.slug}")


def test_the_polish_panel_keeps_a_clear_gap_too():
    w = 2 * connector_types.CELL_W - 6
    _apart(connector_types.polish_parts(13, 7, w), w, connector_types.CELL_H - 6, "polishes")


def test_form_factor_sheet_draws_every_module_once_and_lists_every_form_factor():
    from ictdesign.draw import Dim, Use
    from ictdesign.parts.formfactors import form_factors

    s = sheet("pluggable-form-factors")
    texts = _texts(s.body)
    groups = form_factors_sheet.groups()
    assert [len(g) for g in groups] == [6, 2, 4, 3, 1, 1, 1]
    uses = [it.component.name for it in s.body.items if isinstance(it, Use)]
    assert len(uses) == 3 * len(groups)  # top, side and front of each module, once
    for f in form_factors().values():
        assert any(t.startswith(f"{f.name}: ") for t in texts), f.name
        assert s.item(f.slug)[1]["width_mm"] == f.width_mm
    dims = [it.text for it in s.body.items if isinstance(it, Dim)]
    for g in groups:
        assert f"{g[0].length_mm:g}" in dims and f"{g[0].height_mm:g}" in dims
    assert "QSFP28: 4 × 25G = 100G · SFF-8636 · to 5 W and declared above" in texts
    assert "blue" in s.notes[0]


def test_link_card_is_1200_by_630_with_the_notice_in_its_footer_and_metadata():
    from PIL import Image

    from ictdesign.draw import Drawing, Rect, Text
    from ictdesign.refsheets import LinkCard

    body = Drawing(view=(0, 0, 100, 50)).add(Rect(0, 0, 100, 50, fill="#257de0"))
    card = LinkCard("A blue box", body, kicker="ictdesign blog · Milestones", year="2025")
    d = card.page()
    assert d.view == (0.0, 0.0, 300.0, 157.5)
    texts = [it.text for it, _, _ in d.walk() if isinstance(it, Text)]
    assert "© 2025 ictdesign.dev · CC BY 4.0" in texts
    assert {"ictdesign blog · Milestones", "A blue box", "www.ictdesign.dev"} <= set(texts)
    # the body is fitted to the right of the title, inside the card
    blue = [
        it for it, _, _ in d.walk() if isinstance(it, Rect) and it.fill == "#257de0" and it.y > 5
    ]
    assert len(blue) == 1 and blue[0].x > 100 and blue[0].x + blue[0].w <= 288 + 1e-6
    img = Image.open(io.BytesIO(card.png()))
    assert img.size == (1200, 630)
    assert img.text["Copyright"] == "© 2025 ictdesign.dev · CC BY 4.0"
    assert img.text["Title"] == "A blue box"
    assert card.png() == card.png()  # the same card gives the same bytes
    assert b"CC BY 4.0" in card.svg()


def test_link_card_without_a_drawing_shows_its_lede_and_rejects_an_empty_title():
    from ictdesign.draw import Text
    from ictdesign.refsheets import LinkCard, ReferenceSheetError

    d = LinkCard("Only words", lede="A lede under the title.").page()
    texts = [it.text for it, _, _ in d.walk() if isinstance(it, Text)]
    assert "A lede under the title." in texts
    with pytest.raises(ReferenceSheetError):
        LinkCard("  ")
    with pytest.raises(ReferenceSheetError, match="too long"):
        LinkCard("word " * 200).page()


def _release_tiles(n=4):
    from ictdesign.draw import Drawing, Rect
    from ictdesign.refsheets.cards import Highlight

    colors = ["#3355aa", "#f07c2a", "#12b886", "#c2255c"][:n]
    return [
        Highlight(f"Highlight {i + 1}", Drawing(view=(0, 0, 100, 60)).add(
            Rect(0, 0, 100, 60, fill=c)))
        for i, c in enumerate(colors)
    ]  # fmt: skip


@pytest.mark.parametrize("layout", ["grid", "hero", "strip"])
def test_release_card_shows_the_version_headline_and_every_highlight(layout):
    from PIL import Image

    from ictdesign.draw import Group, Text
    from ictdesign.refsheets.cards import CARD, ReleaseCard

    tiles = _release_tiles()
    card = ReleaseCard("0.6", "IFC, pathways in 3D, security and A/V", tiles, layout=layout,
                       year="2026")  # fmt: skip
    d = card.page()
    assert d.view == (0.0, 0.0, 300.0, 157.5)
    texts = [it.text for it, _, _ in d.walk() if isinstance(it, Text)]
    assert {"0.6", "ictdesign", "© 2026 ictdesign.dev · CC BY 4.0", "www.ictdesign.dev"} <= set(
        texts
    )
    assert "IFC, pathways in 3D, security and A/V" in " ".join(texts)
    for tile in tiles:
        assert tile.label in " ".join(texts)
    # every highlight's drawing is on the card, inside its margins, and none overlap
    boxes = []
    for color in ("#3355aa", "#f07c2a", "#12b886", "#c2255c"):
        (r,) = [it for it, _, _ in d.walk() if getattr(it, "fill", None) == color]
        assert 12 - 1e-6 <= r.x and r.x + r.w <= CARD.width_mm - 12 + 1e-6
        assert r.y >= 12 and r.y + r.h <= CARD.height_mm - 12
        boxes.append((r.x, r.y, r.x + r.w, r.y + r.h))
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    assert not any(isinstance(it, Group) and it.clip for it in d.items)
    img = Image.open(io.BytesIO(card.png()))
    assert img.size == (1200, 630)
    assert img.text["Author"] == "ictdesign.dev"
    assert img.text["Copyright"] == "© 2026 ictdesign.dev · CC BY 4.0"
    assert img.text["Title"] == "0.6: IFC, pathways in 3D, security and A/V"
    assert "Highlight 4" in img.text["Description"]
    assert card.png() == card.png()  # the same card gives the same bytes
    assert b"CC BY 4.0" in card.svg() and b"ictdesign.dev" in card.svg()


def test_release_card_crops_a_tile_and_rejects_what_it_cannot_lay_out():
    from dataclasses import replace

    from ictdesign.draw import Group
    from ictdesign.refsheets import ReferenceSheetError
    from ictdesign.refsheets.cards import Highlight, ReleaseCard

    tiles = _release_tiles(2)
    cropped = [replace(tiles[0], crop=(0.25, 0.25, 0.5, 0.5)), tiles[1]]
    d = ReleaseCard("1.0", "Two boxes", cropped, year="2026").page()
    (clip,) = [it.clip for it in d.items if isinstance(it, Group) and it.clip]
    (blue,) = [it for it, _, _ in d.walk() if getattr(it, "fill", None) == "#3355aa"]
    # the box's middle half fills the tile, so the whole box reaches past the clip
    assert blue.w > clip[2] and blue.x < clip[0]
    # three tiles in a grid: the third takes the whole last row
    three = ReleaseCard("1.0", "Three boxes", _release_tiles(3), year="2026").page()
    tiles_w = [it.w for it, _, _ in three.walk() if getattr(it, "fill", None) == "#ffffff"]
    assert len(tiles_w) == 3 and tiles_w[2] > 2 * tiles_w[0]
    with pytest.raises(ReferenceSheetError, match="2 to 4"):
        ReleaseCard("1.0", "One box", tiles[:1])
    with pytest.raises(ReferenceSheetError, match="2 to 4"):
        ReleaseCard("1.0", "Five boxes", _release_tiles() + tiles[:1])
    with pytest.raises(ReferenceSheetError, match="layout"):
        ReleaseCard("1.0", "Boxes", tiles, layout="collage")
    with pytest.raises(ReferenceSheetError, match="version and a headline"):
        ReleaseCard(" ", "Boxes", tiles)
    with pytest.raises(ReferenceSheetError, match="crop"):
        Highlight("Box", tiles[0].body, crop=(0.5, 0.5, 0.8, 0.2))
    with pytest.raises(ReferenceSheetError, match="label"):
        Highlight(" ", tiles[0].body)
    with pytest.raises(ReferenceSheetError, match="too long"):
        ReleaseCard("1.0", "word " * 60, tiles).page()


def test_otdr_sheet_reads_every_value_from_the_traces():
    from ictdesign.refsheets.otdr import BEND_M, picks, traces

    s = sheet("reading-an-otdr-trace")
    ts = traces()
    for nm, t in ts.items():
        for e in t.events:
            row = s.item(f"{nm}-{e.index}")[1]
            assert (row["position_m"], row["loss_db"]) == (round(e.position_m, 1), e.loss_db)
    bend = {nm: next(e.loss_db for e in t.events if abs(e.position_m - BEND_M) < 1)
            for nm, t in ts.items()}  # fmt: skip
    assert bend[1550] > bend[1310]
    texts = _texts(s.page("wide"))
    assert f"{bend[1550]:.2f} dB at 1550 nm" in s.alt and f"{bend[1310]:.2f} dB at 1310" in s.alt
    assert [t for t in texts if t[:3] in ("1. ", "2. ", "3. ", "4. ")] == [
        "1. Connection at 150 m", "2. Splice at 1,350 m", "3. Bend at 1,950 m",
        "4. End of the fiber at 2,700 m"]  # fmt: skip
    assert len(picks(ts[1310])) == 4
    assert f"{ts[1310].events[0].slope_db_per_km:g} dB/km" in s.lede


def test_fiber_reach_sheet_charts_every_pmd_as_the_model_gives_it():
    from ictdesign.optical.ethernet import pmds

    s = sheet("fiber-reach")
    for p in pmds():
        row = s.item(p.slug)[1]
        assert (row["om3_m"], row["om4_m"], row["om5_m"], row["smf_m"]) == (
            p.reach_m("om3"),
            p.reach_m("om4"),
            p.reach_m("om5"),
            p.reach_m("smf"),
        )
        assert p.name in s.alt
    texts = _texts(s.page("wide"))
    assert "400 m" in texts and "10 km" in texts
    assert s.sources[0].startswith("IEEE Std 802.3-2022, Clauses 52,")


def test_ipv4_subnetting_sheet_matches_the_calculator():
    from ictdesign.network.subnet import calculate, special_ranges
    from ictdesign.refsheets.subnetting import binary_rows

    s = sheet("ipv4-subnetting")
    for n in range(8, 33):
        r = calculate(f"10.0.0.0/{n}")
        row = s.item(f"prefix-{n}")[1]
        assert (row["netmask"], row["addresses"], row["usable_hosts"]) == (
            r.netmask,
            r.total_addresses,
            r.usable_hosts,
        )
    # hand check: /26 leaves 6 host bits, 2**6 - 2 = 62 hosts
    assert s.item("prefix-26")[1]["usable_hosts"] == 2**6 - 2
    assert [b for _, b, _ in binary_rows()] == [
        "192.168.10.77",
        "255.255.255.192",
        "192.168.10.64",
        "192.168.10.127",
    ]
    assert len(s.data[1].rows) == len(special_ranges())
    for f in s.formats:
        assert s.check(f) == []
    texts = _texts(s.page("letter-portrait"))
    assert "26 network bits" in texts and "6 host bits" in texts


def test_optical_loss_budget_sheet_shows_the_library_s_numbers():
    from ictdesign.optical.budget import PowerInput, calculate_loss, calculate_power
    from ictdesign.refsheets.loss_budget import LINK, PRESET, equations

    s = sheet("optical-loss-budget")
    loss = calculate_loss(LINK)
    power = calculate_power(PowerInput.from_preset(PRESET, attenuation_max_db=loss.total_db))
    # hand check: 0.4 dB/km x 2.5 km + 2 x 0.5 dB + 4 x 0.1 dB + 3 dB margin = 5.4 dB
    assert s.item("total")[1]["loss_db"] == round(0.4 * 2.5 + 2 * 0.5 + 4 * 0.1 + 3, 2)
    assert s.item("allowed")[1]["loss_db"] == round(power.max_attenuation_db, 2) == 6.2
    alts = [eq.alt for _, eq in equations()]
    assert alts[0].endswith("equals 5.4 dB")
    assert "−13.6 dBm" in alts[2] and "0.8 dB" in alts[3]
    assert power.passes
    for f in s.formats:
        assert s.check(f) == []


def test_copper_channel_sheet_states_the_transmission_limits():
    from ictdesign.copper.transmission import combined_cord_length_m, limits

    s = sheet("copper-channel")
    for slug in ("cat5e-channel", "cat6-permanent-link", "cat6a-channel"):
        row = s.item(slug)[1]
        category, _, link = slug.partition("-")
        lim = limits(category, link)
        assert (row["max_length_m"], row["max_connections"], row["max_mhz"]) == (
            lim.max_length_m,
            lim.max_connections,
            lim.max_mhz,
        )
    # hand check of the outlet formula: (102 - 90) / 1.5 = 8 m of 26 AWG cord
    assert combined_cord_length_m(90, 26) == 8.0
    texts = _texts(s.page("wide"))
    assert "Permanent link: at most 90 m, 3 connections" in texts
    for f in s.formats:
        assert s.check(f) == []


def test_pon_sheet_shows_every_class_and_the_worked_split():
    from ictdesign.network.pon.classes import path_classes
    from ictdesign.refsheets.pon import worked

    s = sheet("pon-at-a-glance")
    for c in path_classes():
        row = s.item(c.slug)[1]
        assert (row["min_loss_db"], row["max_loss_db"]) == c.range_db
    w = worked()
    # hand check: 1:8 (10.6 dB) and 1:4 (7.4 dB) splitters, the G.671 clause 6.6 maxima at
    # 1490 nm; 2.46 km at 0.3 dB/km, six connections at 0.5 dB, six splices at 0.1 dB and a
    # 3 dB margin
    assert round(w.loss.total_db, 2) == round(10.6 + 7.4 + 2.46 * 0.3 + 6 * 0.5 + 6 * 0.1 + 3, 2)
    assert w.passes and "25.34 dB" in s.lede
    texts = _texts(s.page("wide"))
    assert "13 to 28 dB" in texts and "20 to 35 dB" in texts
    for f in s.formats:
        assert s.check(f) == []


def test_single_pair_ethernet_sheet_reaches_match_the_loop():
    from ictdesign.power.conductors import conductor, loop_ohm
    from ictdesign.power.podl import podl_class, port

    s = sheet("single-pair-ethernet")
    # hand check, class 13: (50 V × 0.231 A − 7.7 W) / 0.231² = 72.15 Ω of loop; 18 AWG is
    # 2 × 20.948 mΩ/m out and back, so 72.15 / 0.041896 = 1,722 m, 1,720 m rounded down
    assert s.item("class-13")[1]["reach_m"] == 1720
    reach = s.item("class-12")[1]["reach_m"]
    assert port(podl_class(12), conductor("18 AWG Cu"), reach).passes
    assert not port(podl_class(12), conductor("18 AWG Cu"), reach + 20).passes
    assert round(loop_ohm(conductor("18 AWG Cu"), 1), 4) == 0.0419
    assert len(s.table("phys").rows) == 4
    for f in s.formats:
        assert s.check(f) == []
    assert "SINGLE-PAIR ETHERNET PHYS" in _texts(s.page("letter-portrait"))


def test_ups_sheet_runtime_falls_faster_than_the_load_rises():
    from ictdesign.power.batteries import runtime_min
    from ictdesign.refsheets.ups import battery

    s = sheet("ups-topologies")
    assert s.item("standby")[1]["iec_class"] == "VFD"
    assert s.item("double-conversion")[1]["static_bypass"] is True
    new8, new16 = s.item("load-8kw")[1]["new_min"], s.item("load-16kw")[1]["new_min"]
    assert new16 < new8 / 2  # the lede's claim
    # end of life: each cell must give 1.25 × the watts, so the battery lasts less
    assert s.item("load-10kw")[1]["aged_min"] < s.item("load-10kw")[1]["new_min"]
    assert s.item("load-10kw")[1]["new_min"] == round(
        runtime_min(battery(), 10_000, efficiency=0.95), 1)  # fmt: skip
    for f in s.formats:
        assert s.check(f) == []


def test_dc_plants_sheet_conductors_meet_drop_and_ampacity():
    from ictdesign.power.ampacity import size_for
    from ictdesign.power.conductors import conductor, voltage_drop_v

    s = sheet("dc-plants")
    # hand check: 24 cells × 1.75 V = 42 V at end of discharge, the window's floor is 40.5 V
    assert s.item("dc48v")[1]["eod_v"] == 42.0 and s.item("dc48v")[1]["budget_v"] == 1.5
    for row in s.table("conductors").rows:
        if row["conductor"] is None:
            continue
        c = conductor(row["conductor"])
        assert voltage_drop_v(c, row["current_a"], row["length_m"]) <= 1.5
        least = size_for(row["current_a"], continuous=True, insulation_c=75)
        assert c.size.area_mm2 >= least.size.area_mm2
    assert s.item("feed-30a-25m")[1]["conductor"] == "4 AWG"
    for f in s.formats:
        assert s.check(f) == []


def test_poe_bundle_limits_sheet_matches_max_bundle():
    from ictdesign.power.poe import bundle

    s = sheet("poe-bundle-limits")
    n = s.item("type-4-24awg-conduit")[1]["max_cables"]
    assert bundle(n, 0.96, awg=24, installed_in="conduit").passes
    assert not bundle(n + 1, 0.96, awg=24, installed_in="conduit").passes
    # conduit holds fewer cables than open air for every case
    for t in ("type-1", "type-2", "type-3", "type-4"):
        for awg in (22, 24):
            air = s.item(f"{t}-{awg}awg-air")[1]["max_cables"]
            assert s.item(f"{t}-{awg}awg-conduit")[1]["max_cables"] <= air
    for f in s.formats:
        assert s.check(f) == []


def test_power_side_by_side_sheet_reads_the_modules():
    from ictdesign.power.dc import window
    from ictdesign.power.fmp import rule

    s = sheet("power-side-by-side")
    assert [r["id"] for r in s.table("systems").rows] == [
        "poe", "podl", "class-2", "class-3", "class-4", "dc-48v", "dc-380v"]  # fmt: skip
    assert f"{rule('max-voltage-peak-v'):g} V" in s.item("class-4")[1]["voltage"]
    assert s.item("dc-380v")[1]["voltage"].startswith(f"{window('380v').min_v:g}")
    for f in s.formats:
        assert s.check(f) == []
