"""The TRACE standard's PDF is the page as it is now (scripts/standard_pdf.py)."""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import standard_pdf  # noqa: E402 (scripts/ is not a package, so its folder goes on the path first)

pypdf = pytest.importorskip("pypdf")


@pytest.fixture(scope="module")
def pdf():
    return pypdf.PdfReader(standard_pdf.OUT)


def test_the_pdf_was_made_from_the_page_as_it_is(pdf):
    page = standard_pdf.PAGE.read_text(encoding="utf-8")
    assert pdf.metadata[standard_pdf.DIGEST] == standard_pdf.digest(page), (
        "Run: uv run --with playwright python scripts/standard_pdf.py"
    )


def test_the_pdf_holds_every_rule_and_the_notice(pdf):
    text = " ".join(p.extract_text() for p in pdf.pages)
    page = standard_pdf.PAGE.read_text(encoding="utf-8")
    rules = re.findall(r"^\*\*([A-Z]+-\d+)\.", page, re.MULTILINE)
    assert len(rules) > 40
    assert [r for r in rules if f"{r}." not in text] == []
    assert re.fullmatch(r"© \d{4} ictdesign\.dev · CC BY 4\.0", pdf.metadata["/Subject"])
    assert pdf.metadata["/Producer"] == "ictdesign.dev"


def test_links_point_at_the_site():
    links = ('<a href="records.md#x">r</a><a href="../reference/index.md">i</a>'
             '<a href="#1-scope">s</a><a href="trace-0.1.schema.json">j</a>')  # fmt: skip
    assert standard_pdf.full_links(links) == (
        '<a href="https://www.ictdesign.dev/standards/records/#x">r</a>'
        '<a href="https://www.ictdesign.dev/reference/">i</a><a href="#1-scope">s</a>'
        '<a href="https://www.ictdesign.dev/standards/trace-0.1.schema.json">j</a>')  # fmt: skip
