"""``llms.txt`` is short enough to read at once, and an area's index has the rest:
scripts/docs_llms.py."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import check_docs_weight
    import docs_descriptions
    import docs_llms
finally:
    sys.path.remove(str(ROOT / "scripts"))

URL = docs_llms.SITE_URL
PAGES = {
    "Start here": ["intro/"],
    "How-to guides": ["howto/", "howto/tray-routing/", "howto/bend-radius/"],
    "API reference": ["reference/", "reference/units/", "reference/pathways/",
                      "reference/pathways/conduit/", "reference/data/", "reference/data/ups/"],
    "Design guides": ["resources/design-guides/", "resources/design-guides/telecom-room/",
                      "resources/design-guides/telecom-room/racks/"],
    "Reference sheets": ["resources/", "resources/design-guides/"],
    "Release notes": ["releases/0.6.0/"],
}  # fmt: skip


@pytest.fixture
def site(tmp_path):
    """A built site with the library's own docs behind it, its pages listed in one file."""
    text = "# ictdesign\n\n> Summary.\n"
    for section, pages in PAGES.items():
        text += f"\n## {section}\n\n"
        for page in pages:
            text += f"- [Page {page}](<{URL}{page}index.md>): What {page} covers.\n"
            (tmp_path / page).mkdir(parents=True, exist_ok=True)
            (tmp_path / page / "index.md").write_text("Text")
            (tmp_path / page / "index.html").write_text("<article>Text</article>")
    (tmp_path / "llms.txt").write_text(text)
    (tmp_path / "robots.txt").write_text("User-agent: *\n")
    return tmp_path


def test_the_front_page_links_to_an_index_for_each_area(site):
    sizes = docs_llms.split(site, ROOT / "docs")
    assert set(sizes) == {
        "llms.txt", "howto/pathways/llms.txt", "howto/cabling/llms.txt", "reference/llms.txt",
        "reference/pathways/llms.txt", "reference/data/llms.txt",
        "resources/design-guides/telecom-room/llms.txt", "releases/llms.txt",
    }  # fmt: skip
    front = (site / "llms.txt").read_text()
    assert f"- [Pathways](<{URL}reference/pathways/llms.txt>): 2 pages. Conduit, tray" in front
    # A how-to group gives its guides' titles, so an agent can tell which index to open
    assert f"- [Pathways](<{URL}howto/pathways/llms.txt>): Page howto/tray-routing/" in front
    assert (
        f"{URL}intro/index.md" in front and "reference/pathways/conduit/index.md>): W" not in front
    )
    assert front.count("resources/design-guides/index.md") == 1  # two sections match it


def test_a_module_says_how_firm_its_names_are(site):
    docs_llms.split(site, ROOT / "docs")
    index = (site / "reference/pathways/llms.txt").read_text()
    assert f"(<{URL}reference/pathways/conduit/index.md>) (stable): What" in index
    assert "(stable)" not in (site / "reference/data/llms.txt").read_text()


def test_every_page_is_still_listed_and_a_second_run_changes_nothing(site):
    docs_llms.split(site, ROOT / "docs")
    assert [p for p in check_docs_weight.problems(site) if "doesn't list" in p] == []
    front = (site / "llms.txt").read_text()
    assert docs_llms.split(site, ROOT / "docs") == {}
    assert (site / "llms.txt").read_text() == front


def test_a_long_index_gets_shorter_descriptions():
    entries = [docs_llms.Entry(f"p{i}", f"data/p{i}/", "Word " * 38 + "end.") for i in range(200)]
    text = docs_llms._index("Data files", entries, ROOT / "docs")
    assert max(len(line) for line in text.splitlines()) < 180


def test_the_module_list_links_to_pages_that_are_there():
    text = docs_llms.module_list(ROOT / "docs")
    links = docs_llms.re.findall(r"\(<" + URL + r"(\S+?)index\.md>\)", text)
    assert len(links) > 30
    assert [p for p in links if not docs_llms.source(p, ROOT / "docs")] == []
    assert ".md)" not in text  # every link is a full address


def test_the_level_is_not_a_modules_description():
    page = (
        "# `ictdesign.units`\n\n**Stable**: its names keep working.\n\nUnits written out in full.\n"
    )
    assert docs_descriptions.first_paragraph(page) == "Units written out in full."


def test_the_weight_check_follows_the_indexes(site):
    docs_llms.split(site, ROOT / "docs")
    index = site / "reference/pathways/llms.txt"
    index.write_text(index.read_text() + "x" * check_docs_weight.MAX_INDEX_KB * 1000)
    assert [p for p in check_docs_weight.problems(site) if "reference/pathways/llms.txt is" in p]
    index.unlink()
    found = check_docs_weight.problems(site)
    assert "llms.txt lists reference/pathways/llms.txt, which isn't there" in found
    front = site / "llms.txt"
    front.write_text(front.read_text() + "x" * check_docs_weight.MAX_LLMS_KB * 1000)
    assert [p for p in check_docs_weight.problems(site) if p.startswith("llms.txt is")]
