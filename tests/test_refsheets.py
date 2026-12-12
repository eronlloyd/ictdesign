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
    ReferenceSheet,
    ReferenceSheetError,
    connectors,
    layout,
    poe,
    polarity,
    rj45,
    sheet,
)
from ictdesign.refsheets.connectors import facts

# The package re-exports the fiber_cables() function under the module's own name.
fiber_cables = importlib.import_module("ictdesign.refsheets.fiber_cables")

HERE = Path(__file__).parent / "visual" / "refsheets"
DIGESTS = HERE / "digests.json"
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


def test_every_pinned_sheet_still_exists():
    pinned = json.loads(DIGESTS.read_text())
    assert set(pinned) == set(SHEETS)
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


@pytest.mark.parametrize(
    "module", [refsheets_package, layout, rj45, connectors, poe, polarity, fiber_cables]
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
