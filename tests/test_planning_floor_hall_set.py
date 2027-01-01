"""A planned hall as one drawing set to issue (#1288)."""

import doctest
import json

import pytest

from ictdesign.draw import Text
from ictdesign.planning.floor import hall_set as module
from ictdesign.planning.floor.hall_file import example, example_texts
from ictdesign.planning.floor.hall_results import finish
from ictdesign.planning.floor.hall_set import hall_sheets
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search

from .test_planning_floor_assumptions import ROOM, plan, run  # noqa: F401 (a fixture)
from .test_planning_floor_handoff import FULL

TITLES = """
[sheets]
project = "Example data center"
number = "2027-014"
client = "Example Cloud"
date = "2027-01-15"
drawn = "AB"
checked = "CD"
approved = "EF"
issue = "Issued for coordination"
[[sheets.revision]]
name = "A"
issued = "2027-01-08"
note = "First issue"
[[sheets.revision]]
name = "B"
issued = "2027-01-15"
note = "Rows moved off the columns"
"""
MORE = """
[structure]
[security]
[cameras]
[wireless]
[lights]
[buildout]
[[buildout.phase]]
pods = [1]
[[buildout.phase]]
rest = true
"""
FULLER = (FULL + MORE).replace("\n[structure]\n", "\n")  # ROOM has a [structure] of its own


def words(page):
    return {i.text for i, _, _ in page.walk() if isinstance(i, Text)}


@pytest.fixture(scope="module")
def one():
    """The example hall and its set."""
    hall = example()
    made = finish(hall, search(**hall.request(), target_value=4).designs[:1])[0]
    return hall, made, hall_sheets(hall, made)


@pytest.fixture(scope="module")
def full(plan):  # noqa: F811 (the fixture of the other module)
    """A small hall that uses nearly everything."""
    hall, _, made = plan(ROOM + FULLER + TITLES)
    return hall, made, hall_sheets(hall, made)


def test_the_docs_example():
    assert doctest.testmod(module).failed == 0


@pytest.mark.parametrize("which", ["one", "full"])
def test_the_set_is_ready_to_issue(which, request):
    _, _, made = request.getfixturevalue(which)
    assert made.check() == []


def test_the_sheets_are_numbered_by_what_they_show(one, full):
    _, _, small = one
    assert [(s.number, s.title) for s in small.sheets] == [
        ("T-101", "Hall plan"), ("T-102", "Overhead pathways"),
        ("T-103", "Areas and orientation"), ("T-301", "Overhead section"),
        ("T-601", "Schedules"), ("T-701", "What the words mean"),
        ("T-702", "The limits it is planned to"), ("T-703", "For the architect"),
        ("T-704", "For the structural engineer"),
        ("T-705", "For the mechanical and electrical engineers"), ("T-706", "For the owner"),
        ("T-707", "For the telecom designer"),
    ]  # fmt: skip
    _, _, big = full
    titles = [s.title for s in big.sheets]
    for title in ("Camera plan", "Wireless plan", "Lighting plan", "Door hardware", "Phases",
                  "Walking distances"):  # fmt: skip
        assert title in titles, title
    numbers = [s.number for s in big.sheets]
    assert numbers == sorted(set(numbers))


def test_every_plan_and_section_is_at_a_standard_scale(full):
    _, _, made = full
    for sheet in made.sheets:
        for view in sheet.views:
            nts = sheet.number.startswith("T-5")
            assert view.resolved(made.system).nts == nts, sheet.number


def test_the_title_blocks_say_what_the_file_says(full):
    _, _, made = full
    pages = made.pages()
    assert len(pages) == len(made.sheets) + 2  # the cover and the index
    for page in pages:
        said = words(page)
        for text in ("Example data center", "2027-014", "2027-01-15", "AB", "CD", "EF", "B",
                     "ISSUED FOR COORDINATION", "Rows moved off the columns"):  # fmt: skip
            assert text in said, (page.title, text)


def test_a_file_with_no_sheets_table_uses_the_halls_name(one):
    hall, _, made = one
    assert made.project.name == hall.name
    assert (made.revisions, made.paper.name) == ([], "A1")
    assert made.project.issue == "Issued for review"


def test_the_schedules_count_every_cabinet_and_name_each_rows_ends(one):
    _, design, made = one
    (sheet,) = [s for s in made.sheets if s.number == "T-601"]
    cabinets, trays, cables = (t for t, _, _ in sheet.tables)
    assert sum(int(r[-1]) for r in cabinets.rows) == len(design.layout.racks)
    row = [p for p in design.layout.racks if p.group.name == "Row 1"]
    west, east = min(row, key=lambda p: p.x_mm), max(row, key=lambda p: p.x_mm)
    assert cabinets.rows[0][3:5] == (design.layout.label(west), design.layout.label(east))
    assert len(trays.rows) == len(design.design.cabling.fills())
    assert next(c.heading for c in cables.columns) == "Assembly"  # no fabrics in this hall
    assert [(r[0], r[-1]) for r in cables.rows] == [("MPO cord", "55,296"), ("MPO trunk", "768")]


def test_the_cabinets_names_go_where_they_dont_fit_and_the_trays_have_their_own_plan(one):
    _, _, made = one
    pages = {p.title.split()[0]: words(p) for p in made.pages()}
    assert "P01-SPINE1" not in pages["T-101"]
    assert "P01-SPINE1" in pages["T-601"]
    assert not any("AFF" in t for t in pages["T-101"])
    assert sum("AFF" in t for t in pages["T-102"]) == 28


def test_the_busways_over_a_row_share_a_tag(full):
    _, _, made = full
    tagged = words(next(p for p in made.pages() if p.title.startswith("T-102")))
    busways = [t for t in tagged if "busway" in t and "AFF" in t]
    assert len(busways) == 10 and all("busways A1 to D1" in t for t in busways)


@pytest.mark.parametrize("paper", ["A0", "ARCH D"])
def test_larger_papers(plan, paper):  # noqa: F811 (the fixture)
    hall, _, made = plan(ROOM + FULLER + f'\n[sheets]\npaper = "{paper}"\n')
    assert hall_sheets(hall, made).check() == []


@pytest.mark.parametrize("paper", ["A9", "A4"])  # none of that name, and too small
def test_a_paper_it_cant_be_on_is_said(plan, paper):  # noqa: F811 (the fixture)
    hall, _, made = plan(ROOM + f'\n[sheets]\npaper = "{paper}"\n')
    with pytest.raises(RuleError, match=r"sheets\.paper"):
        hall_sheets(hall, made)


def test_the_command_writes_the_set_and_only_when_asked(tmp_path):
    (tmp_path / "rules.toml").write_text(example_texts()[1])
    hall, folder = tmp_path / "hall.toml", tmp_path / "out"
    hall.write_text(ROOM + TITLES)
    code, said, _ = run("hall-plan", hall, "-o", folder, "--sheets", "--json", "--quiet")
    assert code == 0
    data = json.loads(said)
    file = folder / "layout-1-sheets.pdf"
    assert str(file) in data["files"] and file.read_bytes().startswith(b"%PDF")
    assert (data["sheets"]["paper"], data["sheets"]["problems"]) == ("A1", [])
    assert data["sheets"]["sheets"][0] == {"number": "T-101", "title": "Hall plan"}
    code, said, _ = run("hall-plan", hall, "-o", folder, "--quiet")
    assert not file.exists() and "Drawing set" not in said
    _, said, _ = run("hall-plan", hall, "-o", folder, "--sheets", "--quiet")
    assert "sheets on A1, with no problems found." in said


def test_the_command_says_what_the_option_needs(tmp_path):
    code, _, err = run("hall-plan", tmp_path / "hall.toml", "--sheets")
    assert code == 2 and "--sheets needs --out" in err
