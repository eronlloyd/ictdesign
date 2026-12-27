"""examples/sheets/su_cables.py: the sheets show what ``network.su_cables`` holds."""

import importlib.util
import sys
from pathlib import Path

import pytest

from ictdesign.draw import Text
from ictdesign.draw.legibility import check
from ictdesign.network import su_cables as data

pytest.importorskip("reportlab")
ROOT = Path(__file__).parent.parent
SLUGS = list(data.architectures())


@pytest.fixture(scope="module")
def sheets():
    spec = importlib.util.spec_from_file_location(
        "su_cable_sheets", ROOT / "examples/sheets/su_cables.py"
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    yield module
    del sys.modules[spec.name]


@pytest.fixture(scope="module")
def pages(sheets):
    return sheets.pages()


def words(page) -> list[str]:
    return [i.text for i in page.items if isinstance(i, Text)]


def test_a_sheet_for_each_architecture_and_four_more(pages):
    assert len(pages) == len(SLUGS) + 4
    names = [a.name for a in data.architectures().values()]
    assert [p.title for p in pages[1 : 1 + len(SLUGS)]] == names


def test_nothing_overlaps_or_runs_off(pages):
    assert [m.message for p in pages for m in check(p)] == []
    # and every line of text ends inside the margins
    from ictdesign.draw.text import text_width

    for p in pages:
        for t in (i for i in p.items if isinstance(i, Text) and i.anchor == "start"):
            assert t.x + text_width(t.text, t.size) <= 408.5, (p.title, t.text)


@pytest.mark.parametrize("slug", SLUGS)
def test_every_count_is_on_its_sheet(pages, slug):
    shown = words(pages[1 + SLUGS.index(slug)])
    parts = data.su_part_types()
    cords = [c for c in data.su_counts(slug) if not c.item.endswith("optic")]
    for value in {f"{c.quantity:,}" for c in cords if c.quantity is not None}:
        assert shown.count(value) == sum(f"{c.quantity:,}" == value for c in cords if c.quantity)
    assert sum(t.startswith("Basis: ") for t in shown) == len(cords)
    lines = [parts[c.part].assembly for c in cords if c.part]
    assert sorted(t for t in shown if " → " in t) == sorted(lines)
    # the optics at the foot add up to the data's
    foot = next(t for t in shown if t.startswith("Optics for one SU"))
    for part, n in data.su_parts(slug).items():
        if parts[part].kind == "optic":
            assert f"{n:,} × {parts[part].part_number}" in foot


@pytest.mark.parametrize("slug", SLUGS)
def test_what_is_not_known_is_on_the_sheet(pages, slug):
    shown = " ".join(words(pages[1 + SLUGS.index(slug)]))
    for question in data.open_questions(slug):
        assert question in shown
    counts = data.su_counts(slug)
    assert ("Part inferred" in shown) == any(c.part_status == "inferred" for c in counts)
    assert ("Not given" in shown) == any(c.quantity is None or not c.part for c in counts)


def test_the_checks_sheet_shows_nvidias_totals(pages):
    shown = words(pages[-2])
    totals = [t for s in SLUGS for t in data.published_totals(s)]
    assert sum(w in ("0", "+270", "−288") for w in shown) == len(totals) == 27
    assert shown.count("0") == 24  # the sheets reproduce these; the other three are questions


def test_cords_line_up(sheets):
    """Every cord of a sheet is drawn at one width, plugs and coil kept in proportion."""
    from ictdesign.draw import Drawing

    parts = [p for p in data.su_part_types().values() if p.assembly]
    for part in parts:
        page = sheets.Page("t", "l", 1, 1)
        page.d = Drawing(units="mm")
        sheets.draw_cord(page, part, 16.0, 50.0, 26.0)
        page.d.fit()
        x, _, w, _ = page.d.view
        assert x + w / 2 == pytest.approx(16 + 35, abs=0.6), part.slug
        assert w == pytest.approx(70, abs=2.5), part.slug


def test_pdf(sheets, pages):
    made = sheets.pdf(pages)
    assert made == sheets.pdf(pages)
    assert made.startswith(b"%PDF") and made.count(b"/Type /Page\n") in (0, len(pages))
