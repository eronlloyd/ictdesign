"""``draw.title_block``: a firm's own title block, from a file."""

import re

import pytest

from ictdesign.draw import Drawing, Group, Meta, Rect, Text
from ictdesign.draw.logos import ictdesign_logo
from ictdesign.draw.sheets import PAPER, Project, Sheet, SheetError, SheetSet, View
from ictdesign.draw.stamp import DesignStamp
from ictdesign.draw.store import Revision
from ictdesign.draw.title_block import (
    NAMES,
    TitleBlockError,
    loads_title_block,
    read_title_block,
    standard,
    standard_text,
)

HEAD = '[title_block]\nname = "Ours"\n'
JOB = '[[area]]\nlabel = "Job"\n[[area.part]]\n'


def words(shapes):
    return [i.text for i, _, _ in Drawing(items=list(shapes)).walk() if isinstance(i, Text)]


def one(block, project=None, sheet=None, paper="A2", **more):
    return SheetSet(project or Project("Hall 1"), [sheet or Sheet("T-101", "Plan")], paper,
                    cover=False, index_number="", title_block=block, **more)  # fmt: skip


def said(ss, kind="title-block"):
    return [(p.severity, p.message) for p in ss.check() if p.kind == kind]


def test_the_librarys_own_is_in_the_same_format():
    assert loads_title_block(standard_text()) == standard()
    ours, theirs = one(None).pages()[0], one(standard()).pages()[0]
    assert ours == theirs
    named = set(re.findall(r"\{(\w+)\}", standard_text()))
    assert named <= set(NAMES)


@pytest.mark.parametrize("paper", PAPER)
@pytest.mark.parametrize("side", ["right", "bottom"])
def test_one_file_works_on_every_paper(paper, side):
    text = (HEAD + f'side = "{side}"\nsize_mm = 40\n' + JOB + 'text = "{name}"\n'
            + JOB.replace("Job", "Sheet") + 'text = "{sheet_number}"\n')  # fmt: skip
    ss = one(loads_title_block(text), paper=paper)
    x, y, w, h = ss._strip
    bx, by, bw, bh = ss._paper.border
    assert (x + w, y + h) == pytest.approx((bx + bw, by + bh))
    ax, ay, aw, ah = ss.area
    assert ax + aw < x if side == "right" else ay + ah < y
    assert said(ss) == []


def test_a_block_can_name_its_papers(tmp_path):
    file = tmp_path / "ours.toml"
    file.write_text(HEAD + 'papers = ["A1"]\n' + JOB + 'text = "{name}"\n', encoding="utf-8")
    assert one(file, paper="A1").title_block == read_title_block(file)
    with pytest.raises(SheetError, match="Ours is for A1, not A2"):
        one(str(file))


def test_fields_of_ones_own_come_from_the_project_and_the_sheet():
    block = loads_title_block(HEAD + JOB + 'text = "{building} {drawn}"\n')
    project = Project("Hall 1", drawn="AB", fields={"building": "B2"})
    assert "B2 AB" in words(one(block, project).pages()[0].items)
    sheet = Sheet("T-101", "Plan", fields={"building": "B3", "drawn": "CD"})
    assert "B3 CD" in words(one(block, project, sheet).pages()[0].items)


def test_what_the_check_says_of_values():
    block = loads_title_block(
        HEAD
        + JOB
        + """show = "fields"
fields = [{ label = "Building", value = "{building}" }, { label = "Drawn", value = "{drawn}" },
          { label = "Checked", value = "{checked}", required = true }]
"""
    )
    assert said(one(block)) == [
        ("error", "The title block's field Building asks for {building}, which neither the project "
                  "nor the sheet gives."),
        ("warning", "The title block's field Checked is empty: {checked} has no value."),
    ]  # fmt: skip
    empty = one(block, Project("Hall 1", checked="AB", fields={"building": ""}))
    assert said(empty) == [
        ("warning", "The title block's field Building is empty: {building} has no value.")
    ]


def test_what_the_check_says_of_text_that_does_not_fit():
    strip = HEAD + 'side = "bottom"\nsize_mm = 20\n'
    job = JOB.replace("[[area.part]]", "width_mm = 20\n[[area.part]]") + 'text = "{name}"\n'
    narrow = loads_title_block(strip + job + '[[area]]\n[[area.part]]\ntext = "x"\n')
    long = Project("Telecommunications-building-extension")
    assert said(one(narrow, long)) == [
        ("error", "The title block's area Job is too narrow for "
                  "“Telecommunications-building-extension”.")]  # fmt: skip
    low = loads_title_block(strip + JOB + 'text = "{name}"\nsize_mm = 8\nline_mm = 12\n')
    found, *_ = said(one(low, Project("A hall " * 40)))
    assert re.match(r"The title block's area Job needs \d+ mm and has 20 mm", found[1])
    lines = loads_title_block(HEAD + JOB + 'text = "{name}"\nlines = 2\n')
    assert said(one(lines, Project("A hall " * 40))) == [
        ("error", "The job is too long for the title block, which shows its first 2 lines.")
    ]
    cell = loads_title_block(HEAD + JOB + 'show = "fields"\ncolumns = 4\n'
                             'fields = [{ label = "Job", value = "{name}" }]\n')  # fmt: skip
    assert "has no room for" in said(one(cell, long))[0][1]


def test_a_block_with_more_than_the_sheet_has_room_for():
    many = "".join(JOB + 'text = "{name}"\nsize_mm = 20\n' for _ in range(12))
    found, *_ = said(one(loads_title_block(HEAD + many)))
    assert re.match(r"The title block needs \d+ mm more than the sheet has", found[1])


def test_everything_a_part_can_show():
    shows = "".join(f'[[area]]\nwidth_mm = 60\n[[area.part]]\nshow = "{s}"\n' for s in
                    ("logo", "stamps", "revisions", "key-plan", "design-stamp"))  # fmt: skip
    block = loads_title_block(HEAD + 'side = "bottom"\nsize_mm = 45\n' + shows)
    keyplan = Drawing().add(Rect(0, 0, 9000, 6000, stroke="#000", width=80.0, meta=Meta(id="west")))
    ss = one(block, Project("Hall 1", logo=ictdesign_logo()), Sheet("T-101", "Plan",
             key_areas=("west",)), keyplan=keyplan, stamp=DesignStamp("111122223333"),
             revisions=[Revision("A", "2026-12-01", note="Issued")])  # fmt: skip
    assert ss.check() == []
    got = words(ss.pages()[0].items)
    assert {"RCDD STAMP", "REV", "Issued", "DESIGN"} <= set(got)
    # without them their areas are left out
    bare = one(block, Project("Hall 1", logo=False))
    assert "DESIGN" not in words(bare.pages()[0].items)


def test_the_scale_and_the_latest_revision():
    block = loads_title_block(HEAD + JOB + 'text = "{scale}, {revision} of {revision_date}"\n')
    plan = Drawing(units="mm").add(Rect(0, 0, 900, 600, stroke="#000"))
    views = [
        View(plan, (30, 30, 60, 60), s, "Plan", str(n)) for n, s in enumerate(("1:50", "1:20"))
    ]
    revs = [Revision("A", "2026-12-01"), Revision("B", "2026-12-30")]
    got = words(one(block, sheet=Sheet("T-101", "P", views[:1]), revisions=revs).pages()[0].items)
    assert "1:50, B of 2026-12-30" in got
    got = words(one(block, sheet=Sheet("T-101", "P", views, revisions=("A",)),
                    revisions=revs).pages()[0].items)  # fmt: skip
    assert "As noted, A of 2026-12-01" in got


def test_neighbors_with_one_link_are_linked_together():
    page = one(None, Project("Hall 1", firm="Example Co.", url="https://example.com",
                             logo=ictdesign_logo())).pages()[0]  # fmt: skip
    (linked,) = [i for i in page.items if isinstance(i, Group) and i.meta.href]
    assert (linked.title, len(linked.items)) == ("Example Co.", 2)


@pytest.mark.parametrize(("text", "why"), [
    ("nonsense", "Not TOML"),
    (JOB + 'text = "a"\n', "starts with a"),
    (HEAD, "at least one"),
    (HEAD + 'format = "x"\n' + JOB + 'text = "a"\n', "format is 'x'"),
    (HEAD + "schema = 2\n" + JOB + 'text = "a"\n', "schema 2"),
    (HEAD + 'side = "left"\n' + JOB + 'text = "a"\n', "side is one of right, bottom"),
    (HEAD + "share = 2\n" + JOB + 'text = "a"\n', "share is up to 0.5"),
    (HEAD + 'papers = "A1"\n' + JOB + 'text = "a"\n', "papers can't be 'A1'"),
    (HEAD + JOB, r"Area 1 \(Job\), part 1 has no text"),
    (HEAD + JOB + 'show = "photo"\n', "show is one of"),
    (HEAD + JOB + 'text = "a"\nrows = 2\n', "has no setting rows"),
    (HEAD + JOB + 'text = "a"\nsize_mm = "big"\n', "size_mm can't be 'big'"),
    (HEAD + JOB + 'text = "a"\nsize_mm = 0\n', "size_mm is more than 0"),
    (HEAD + JOB + 'text = "a"\nupper = 1\n', "upper can't be 1"),
    (HEAD + JOB + 'text = "a"\nlines = 0\n', "lines can't be 0"),
    (HEAD + JOB + 'text = "a"\ncolor = "red"\n', "not 'red'"),
    (HEAD + JOB + 'show = "fields"\n', "has none"),
    (HEAD + JOB + 'show = "fields"\nfields = [{ label = "A" }]\n', "has no value"),
    (HEAD + JOB + 'show = "fields"\nfields = 3\n', "list of tables"),
    (HEAD + '[[area]]\nat = "top"\n', "at is one of start, end"),
])  # fmt: skip
def test_a_file_that_cannot_be_read_says_where(text, why):
    with pytest.raises(TitleBlockError, match=why):
        loads_title_block(text)
