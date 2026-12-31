"""The sheet index: sheets by others, a column for each issue, and an index over several sheets."""

import pytest

from ictdesign.draw import Drawing, Group, Rect, Text
from ictdesign.draw.marks import MatchLine, Reference
from ictdesign.draw.revise import revise
from ictdesign.draw.sheets import (
    Column,
    Heading,
    OtherSheet,
    Project,
    Sheet,
    SheetError,
    SheetSet,
    View,
)
from ictdesign.draw.store import Revision

A = Revision("A", "2026-12-01", note="Issued for review")
B = Revision("B", "2026-12-15", note="Issued for permit")
STAIRS = OtherSheet("A-301", "Stair sections", "Example Architects", {"stair": "4"}, "2")
PLAN = OtherSheet("A-101", "Floor plan", "Example Architects")
POWER = OtherSheet("E-101", "Power plan", "Example Engineers")
BOX = (30, 30, 200, 200)


def room():
    return Drawing(units="mm").add(Rect(0, 0, 9000, 6000, stroke="#000", width=50.0))


def marked(*marks, lines=()):
    return View(room(), BOX, "1:100", "Plan", "1", marks=marks, match_lines=lines)


def sheet_set(sheets=None, paper="A1", **more):
    sheets = [Sheet("T-101", "Plan", [marked()])] if sheets is None else sheets
    return SheetSet(Project("Room"), sheets, paper, **more)


def many(n, first=1):
    """``n`` sheets of details."""
    return [Sheet(f"T-{500 + i // 90 * 100 + i % 90 + first}", f"Details {i}") for i in range(n)]


def words(page):
    return [i.text for i, _, _ in page.walk() if isinstance(i, Text)]


def page(ss, number):
    return ss.pages()[[s.number for s in ss.ordered()].index(number)]


# --- sheets by others ------------------------------------------------------------------------


def test_the_index_names_sheets_by_others_under_each_firm():
    ss = sheet_set(others=[STAIRS, POWER, PLAN])
    table = ss.index_table()
    assert table.rows[3:] == [
        Heading("By others: Example Architects"),
        ("A-101", "Floor plan", ""),
        ("A-301", "Stair sections", "2"),
        Heading("By others: Example Engineers"),
        ("E-101", "Power plan", ""),
    ]
    assert table.links == ["#T-000", "#T-001", "#T-101", "", "", "", "", ""]
    assert "A-301" in words(page(ss, "T-001"))
    assert ss.check() == []
    # they are listed, not drawn or counted
    assert [s.number for s in ss.ordered()] == ["T-000", "T-001", "T-101"]
    assert [r[0] for r in ss.index_rows()] == ["T-000", "T-001", "T-101"]


def test_a_mark_can_point_to_a_sheet_by_others():
    mark = Reference("elevation", "stair", (4000, 3000))
    line = MatchLine("stair", (0, 0), (0, 6000))
    sheets = [Sheet("T-101", "Plan", [marked(mark, lines=(line,))])]
    ss = sheet_set(sheets, others=[STAIRS])
    assert ss.check() == []
    drawn = page(ss, "T-101")
    assert {"4", "A-301", "MATCH LINE · SEE 4/A-301"} <= set(words(drawn))
    groups = [i for i, _, _ in _groups(drawn.items) if "Example Architects" in i.title]
    assert {g.title for g in groups} == {
        "Elevation 4/A-301, by Example Architects",
        "Match line, continued on 4/A-301, by Example Architects",
    }
    # there is no page to jump to
    assert {g.meta.href for g in groups} == {""}
    assert sheet_set(sheets).check()


def _groups(items):
    for i in items:
        if isinstance(i, Group):
            yield i, None, None
            yield from _groups(i.items)


def test_the_sets_own_view_wins_over_one_by_others():
    own = Sheet("T-301", "Sections", [View(room(), BOX, "1:100", "Stair", "7", ref="stair")])
    ss = sheet_set([own], others=[STAIRS])
    assert ss.targets()["stair"] == ("7", "T-301")
    assert ["used twice" in p.message for p in ss.check()] == [True]


@pytest.mark.parametrize(("others", "says"), [
    ([OtherSheet("T-101", "Plan", "Someone")], "also in the set"),
    ([PLAN, PLAN], "also listed as by Example Architects"),
    ([OtherSheet("A-301", "Stairs", "Someone", {"s": ""})], "no view number"),
])  # fmt: skip
def test_the_check_reports_what_would_mislead(others, says):
    mark = Reference("elevation", "s", (4000, 3000))
    marks = (mark,) if "s" in others[0].views else ()
    ss = sheet_set([Sheet("T-101", "Plan", [marked(*marks)])], others=others)
    assert [says in p.message for p in ss.check()] == [True]


def test_a_sheet_by_others_needs_a_number_and_a_firm():
    with pytest.raises(SheetError):
        OtherSheet("A-101", "Plan", "")


# --- a column for each issue -----------------------------------------------------------------


def issued(**more):
    return sheet_set([Sheet("T-101", "Plan", revisions=("A",)),
                      Sheet("T-102", "Details", revisions=("B",)),
                      Sheet("T-103", "Racks")],
                     revisions=[A, B], index_issues=True, **more)  # fmt: skip


def test_the_index_marks_the_sheets_sent_at_each_issue():
    ss = issued(others=[PLAN])
    table = ss.index_table()
    assert [c.heading for c in table.columns] == ["Sheet", "Sheet title", "Rev", "A", "B"]
    rows = {r[0]: r[2:] for r in table.rows if not isinstance(r, Heading)}
    assert rows["T-101"] == ("A", "●", "")
    assert rows["T-102"] == ("B", "", "●")
    assert rows["T-103"] == ("B", "●", "●")
    assert rows["A-101"] == ("", "", "")
    assert table.notes == ["A: 2026-12-01 · Issued for review", "B: 2026-12-15 · Issued for permit"]
    assert ss.check() == []


def test_a_set_issued_again_gets_its_next_column():
    old = sheet_set([Sheet("T-101", "Plan")], revisions=[A], index_issues=True)
    new = sheet_set([Sheet("T-101", "Plan"), Sheet("T-102", "Racks")], index_issues=True)
    rows = {r[0]: r[3:] for r in revise(old, new, B).set.index_table().rows}
    assert rows["T-101"] == ("●", "")
    assert rows["T-102"] == ("", "●")


def test_the_index_is_as_before_without_issues_or_others():
    ss = sheet_set(revisions=[A, B])
    table = ss.index_table()
    assert table.columns == [Column("Sheet", 22), Column("Sheet title", 86),
                             Column("Rev", 12, "middle")]  # fmt: skip
    assert table.notes == []


# --- a long index ----------------------------------------------------------------------------


@pytest.mark.parametrize("paper", ["A3", "A1", "ARCH D"])
@pytest.mark.parametrize("n", [20, 60, 200])
def test_a_long_index_goes_on_over_more_sheets(paper, n):
    ss = sheet_set(many(n), paper, others=[PLAN, POWER], revisions=[A, B], index_issues=True)
    numbers = [s.number for s in ss.ordered()]
    assert len(numbers) == len(set(numbers))
    pages = dict(zip(numbers, ss.pages(), strict=True))
    index = [k for k in numbers if "index" in pages[k].title.lower()]
    listed = [w for k in index for w in words(pages[k])]
    assert set(numbers) | {"A-101", "E-101"} <= set(listed)
    assert [p for p in ss.check() if p.kind in ("off-page", "text-overlap")] == []


def test_the_sheets_the_index_goes_on_over_take_free_numbers():
    ss = sheet_set([*many(200), Sheet("T-002", "Notes")], "A3")
    first, second = ss.ordered()[1:3]
    assert (first.number, second.number) == ("T-001", "T-003")
    assert second.title == "Sheet index (continued)"
    assert ss.pages()[2].title == "T-003 Sheet index (continued)"
    links = ss.index_table().links
    assert "#T-003" in links


def test_an_index_with_notes_keeps_clear_of_them():
    index = Sheet("T-001", "Sheet index", notes=["Read with the specifications."])
    ss, plain = sheet_set([index, *many(60)], "A3"), sheet_set(many(60), "A3")
    assert len(ss.ordered()) > len(plain.ordered())
    assert [p for p in ss.check() if p.kind in ("text-overlap", "off-page")] == []


def test_the_cover_points_to_an_index_too_long_for_it():
    ss = sheet_set(many(120), "A3")
    assert "SHEET INDEX: SEE T-001" in words(page(ss, "T-000"))
    assert "SHEET INDEX" in words(page(sheet_set(), "T-000"))


def test_an_index_with_no_number_left_runs_off_its_sheet():
    ss = sheet_set(many(300), "A3", index_number="T-099", cover=False)
    assert len([s for s in ss.ordered() if "index" in s.title.lower()]) == 1
    assert "off-page" in {p.kind for p in ss.check()}


def test_an_index_on_its_own_paper_names_each_sheets_paper():
    index = Sheet("T-001", "Sheet index", paper="A1")
    ss = sheet_set([index, Sheet("T-101", "Plan")], "A3")
    drawn = words(page(ss, "T-001"))
    assert (drawn.count("A3"), drawn.count("A1")) == (2, 1)
