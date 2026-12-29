"""What changed between two issues of a drawing set (#1231)."""

import csv
import io
import json

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")
pytest.importorskip("reportlab")

from pypdf import PdfReader, PdfWriter

from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.pdf import pdf_pages
from ictdesign.markups import (
    MarkupError,
    add_markup,
    diff_sets,
    label_pages,
    read_markups,
)

W, H = 279.4, 215.9
RACK = Rect(40, 40, 30, 20, stroke="#000", width=0.35)
CRAC = Rect(150, 100, 40, 30, stroke="#000", width=0.35)


def page(*more, number="", w=W, h=H) -> Drawing:
    sheet = Drawing(view=(0, 0, w, h), units="mm")
    sheet.add(Rect(8, 8, w - 16, h - 16, stroke="#000", width=0.5), RACK, *more)
    return sheet.add(Text(w - 30, h - 20, number, 8)) if number else sheet


def pdf(*pages, names=()) -> bytes:
    made = pdf_pages(list(pages), invariant=True)
    return label_pages(made, list(names)) if names else made


def edit(data: bytes, change) -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    change(w)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def statuses(found) -> list[tuple[str, str]]:
    return [(s.sheet, s.status) for s in found.sheets]


def test_ink_added_removed_and_changed_with_the_words_there():
    old = pdf(page(Text(55, 90, "2 RACKS", 5), Rect(100, 40, 20, 20, stroke="#000")))
    new = pdf(page(Text(55, 90, "3 RACKS", 5), CRAC, Text(170, 115, "CRAC-1", 4)))
    [sheet] = diff_sets(old, new).sheets
    assert [(c.number, c.status, c.before, c.after) for c in sheet.changes] == [
        (1, "removed", "", ""), (2, "changed", "2 RACKS", "3 RACKS"),
        (3, "added", "", "CRAC-1")]  # fmt: skip
    assert sheet.changes[2].box_mm == pytest.approx((150, 100, 40, 30), abs=1.1)
    assert sheet.changes[1].message == 'Changed: "2 RACKS" to "3 RACKS"'


def test_color_is_a_change_and_a_pale_fill_is_found():
    old = pdf(page(Rect(100, 40, 20, 20, stroke="#d00000", width=1)))
    new = pdf(page(Rect(100, 40, 20, 20, stroke="#0000d0", width=1),
                   Rect(100, 120, 30, 30, stroke="none", fill="#c0c0c0")))  # fmt: skip
    [sheet] = diff_sets(old, new).sheets
    assert [c.status for c in sheet.changes] == ["changed", "added"]


def test_a_hairline_is_found():
    hairline = Rect(100, 100, 40, 0.0001, stroke="#000", width=0.09)
    assert len(diff_sets(pdf(page()), pdf(page(hairline))).sheets[0].changes) == 1


def test_the_same_set_and_a_hair_of_movement_are_no_change():
    old = pdf(page(CRAC))
    assert diff_sets(old, old).changed == ()
    nudged = pdf(page(Rect(150.1, 100.1, 40, 30, stroke="#000", width=0.35)))
    assert diff_sets(old, nudged).changed == ()
    moved = pdf(page(Rect(152, 100, 40, 30, stroke="#000", width=0.35)))
    assert [s.status for s in diff_sets(old, moved).sheets] == ["changed"]


def test_an_inserted_sheet_is_added_and_the_rest_keep_their_pairs():
    a, b, c = page(), page(CRAC), page(Text(90, 90, "NOTES", 6))
    old = pdf(a, b, c, names=("T-101", "T-102", "T-103"))
    new = pdf(a, page(Text(90, 90, "DETAILS", 6)), b, names=("T-101", "T-101A", "T-102"))
    found = diff_sets(old, new)
    assert statuses(found) == [("T-101", "same"), ("T-101A", "added"), ("T-102", "same"),
                               ("T-103", "removed")]  # fmt: skip
    assert [(s.old_page, s.new_page) for s in found.sheets] == [(0, 0), (None, 1), (1, 2),
                                                                (2, None)]  # fmt: skip
    assert found.summary().splitlines()[0] == "Sheets: 0 changed, 1 added, 1 removed, 2 the same"


def test_pages_without_names_are_paired_by_the_number_in_the_title_block():
    tags = [Text(60 + 30 * n, 170, f"R-{n:03}", 4) for n in range(4)]  # smaller: not the sheet's
    old = pdf(page(*tags, number="T1.01"), page(CRAC, *tags, number="T1.02"))
    new = pdf(page(*tags, number="T1.00"), page(*tags, number="T1.01"),
              page(CRAC, *tags, number="T1.02"))  # fmt: skip
    assert statuses(diff_sets(old, new)) == [("T1.00", "added"), ("T1.01", "same"),
                                             ("T1.02", "same")]  # fmt: skip


def test_pages_with_no_number_at_all_are_paired_by_their_words():
    def words(*said):
        return page(*(Text(90, 60 + 12 * n, w, 5) for n, w in enumerate(said)))

    first, last = words("general", "notes", "scope"), words("rack", "elevations", "row")
    old = pdf(first, last)
    new = pdf(first, words("grounding", "riser", "busbar"), last)
    assert statuses(diff_sets(old, new)) == [("1", "same"), ("2", "added"), ("3", "same")]
    assert [s.status for s in diff_sets(old, new, by="page").sheets] == ["same", "changed", "added"]
    bare = pdf(page(), page(CRAC))
    assert [s.status for s in diff_sets(bare, bare).sheets] == ["same", "same"]  # in their order


def test_a_renumbered_sheet():
    old, new = pdf(page(), names=("T-101",)), pdf(page(CRAC), names=("T-201",))
    assert statuses(diff_sets(old, new)) == [("T-101", "removed"), ("T-201", "added")]
    found = diff_sets(old, new, sheets={"T-101": "T-201"})
    assert statuses(found) == [("T-201", "changed")]
    assert "T-201 (was T-101): changed" in found.summary()
    with pytest.raises(MarkupError, match="old set has no sheet T-9"):
        diff_sets(old, new, sheets={"T-9": "T-201"})
    with pytest.raises(MarkupError, match="new set has no sheet T-9"):
        diff_sets(old, new, sheets={"T-101": "T-9"})


def test_a_place_to_leave_out_from_either_corner():
    old = pdf(page(Text(W - 30, H - 20, "2026-11-02", 5)))
    new = pdf(page(Text(W - 30, H - 20, "2026-12-28", 5)))
    assert diff_sets(old, new).changed
    assert not diff_sets(old, new, ignore_mm=[(-60, -30, 60, 30)]).changed
    assert not diff_sets(old, new, ignore_mm=[(W - 60, H - 30, 60, 30)]).changed


def test_places_to_leave_out_by_sheet_and_several_on_one():
    old = pdf(page(), page(), names=("T-101", "T-102"))
    new = pdf(*[page(CRAC, Text(60, 150, "NEW", 6))] * 2, names=("T-101", "T-102"))
    crac, note = (145, 95, 50, 40), (45, 140, 30, 20)

    def left(masks):
        return [len(s.changes) for s in diff_sets(old, new, ignore_mm=masks).sheets]

    assert left(()) == [2, 2] and left([crac, note]) == [0, 0]
    assert left({"T-101": [crac, note]}) == [0, 2]
    assert left({"": [note], "T-102": [crac]}) == [1, 0]
    with pytest.raises(MarkupError, match="new set has no sheet T-9"):
        diff_sets(old, new, ignore_mm={"T-9": [crac]})


def test_a_half_size_set_a_turned_page_and_another_shape():
    full = pdf(page(CRAC))

    def half(w):
        w.pages[0].scale_by(0.5)

    assert diff_sets(full, edit(full, half)).changed == ()
    more = edit(pdf(page(CRAC, Rect(100, 40, 20, 20, stroke="#000", width=0.5))), half)
    [change] = diff_sets(full, more).sheets[0].changes
    assert change.box_mm == pytest.approx((50, 20, 10, 10), abs=1.1)  # on the new sheet
    turned = edit(full, lambda w: w.pages[0].rotate(90))
    assert diff_sets(full, turned).changed == ()
    square = diff_sets(full, pdf(page(w=200, h=200)))
    assert [s.status for s in square.sheets] == ["not compared"]
    assert (
        "different shapes" in square.summary()
        and len(PdfReader(io.BytesIO(square.pdf())).pages) == 2
    )


def test_live_markups_are_not_a_change():
    clean = pdf(page())
    marked = add_markup(clean, kind="cloud", box_mm=(100, 100, 40, 20), text="Check this")
    assert diff_sets(clean, marked).changed == ()


def test_the_pdf_shows_old_in_blue_and_new_in_red_with_a_cloud_on_each():
    from ictdesign.markups.read import _render

    old = pdf(page(Rect(100, 40, 20, 20, stroke="none", fill="#000")), page(), page(CRAC),
              names=("T-101", "T-102", "T-103"))  # fmt: skip
    new = pdf(page(Rect(150, 40, 20, 20, stroke="none", fill="#000")), page(),
              names=("T-101", "T-102"))  # fmt: skip
    found = diff_sets(old, new)
    drawn = found.pdf(dpi=60, old_name="a.pdf", new_name="b.pdf")
    assert drawn == found.pdf(dpi=60, old_name="a.pdf", new_name="b.pdf")
    reader = PdfReader(io.BytesIO(drawn))
    assert list(reader.page_labels) == ["T-101", "T-103"]  # T-102 is the same
    assert reader.metadata["/Producer"] == "ictdesign.dev"
    assert "Only in a.pdf" in reader.pages[0].extract_text()
    assert [(m.sheet, m.kind, m.color) for m in read_markups(drawn)] == [
        ("T-101", "cloud", "#1f5fd1"), ("T-101", "cloud", "#d7263d")]  # fmt: skip
    image = _render(drawn, 0, 1.0, (0, 0, 0, 0)).convert("RGB")
    at = [image.getpixel((round(x * 72 / 25.4), round(50 * 72 / 25.4))) for x in (110, 160)]
    assert at == [(0x1F, 0x5F, 0xD1), (0xD7, 0x26, 0x3D)]
    same = PdfReader(io.BytesIO(diff_sets(old, old).pdf()))
    assert "No sheet changed" in same.pages[0].extract_text()


def test_the_new_set_with_a_cloud_on_each_change():
    old = pdf(page(), page(), names=("T-101", "T-102"))
    new = pdf(page(), page(CRAC), names=("T-101", "T-102"))
    [m] = read_markups(diff_sets(old, new).marked(author="A. Checker"))
    assert (m.sheet, m.kind, m.text, m.author) == ("T-102", "cloud", "Added", "A. Checker")
    assert m.box_mm == pytest.approx((148, 98, 44, 34), abs=1.1)
    assert diff_sets(new, diff_sets(old, new).marked()).changed == ()  # the drawing is as it was


def test_a_new_border_does_not_take_in_what_is_inside_it():
    inside = Rect(100, 100, 10, 10, stroke="#000")
    old = pdf(page())
    new = pdf(page(Rect(20, 20, 230, 170, stroke="#000", width=0.5), inside))
    assert len(diff_sets(old, new).sheets[0].changes) == 2


@pytest.mark.parametrize(("was", "now"), [("2400", "2450"), ("-48 V", "48 V"), ("12.5", "125")])
def test_one_character_of_small_text(was, now):
    labels = [Text(200, 60, s, 1.8, anchor="end") for s in (was, now)]
    [change] = diff_sets(*(pdf(page(s)) for s in labels)).sheets[0].changes
    assert (change.before, change.after) == (was, now)


def test_the_same_words_cut_into_lines_another_way_are_no_change():
    from ictdesign.markups.setdiff import _reworded

    whole, cut = [("AB CD", (10, 10, 20, 3))], [("AB", (10, 10, 8, 3)), ("CD", (22, 10, 8, 3))]
    assert _reworded(whole, cut) == []
    assert _reworded(whole, [("AB", (10, 10, 8, 3)), ("CE", (22, 10, 8, 3))])


@pytest.mark.parametrize("turn", [0, 90, 270])
@pytest.mark.parametrize("by_mm", [0.1, 1.3])
def test_a_drawing_plotted_out_of_place_is_no_change(by_mm, turn):
    from pypdf import Transformation

    names = [Text(60 + 25 * n, 90, f"R-{n:02}", 4) for n in range(6)]
    old, new = pdf(page(CRAC, *names)), pdf(page(*names))

    def move(w):
        w.pages[0].add_transformation(Transformation().translate(by_mm * 72 / 25.4, 0))
        w.pages[0].rotate(turn)

    assert diff_sets(old, edit(old, move)).changed == ()
    found = diff_sets(old, edit(new, move))
    assert [c.status for c in found.sheets[0].changes] == ["removed"]
    assert len(read_markups(found.pdf())) == 1


def test_a_large_change_is_split_where_that_leaves_out_empty_paper():
    def solid(x, y, w, h):
        return Rect(x, y, w, h, stroke="none", fill="#000")

    across, down = solid(20, 80, 230, 10), solid(100, 80, 10, 115)  # a T, one tray into another
    [sheet] = diff_sets(pdf(page()), pdf(page(across, down))).sheets
    bar, stem = (c.box_mm for c in sheet.changes)
    assert bar == pytest.approx((20, 80, 230, 10), abs=1.5)
    assert stem == pytest.approx((100, 90, 10, 105), abs=1.5)
    small = solid(20, 80, 60, 5), solid(40, 80, 5, 60)
    assert len(diff_sets(pdf(page()), pdf(page(*small))).sheets[0].changes) == 1


def test_what_it_refuses():
    good = pdf(page())
    with pytest.raises(MarkupError, match="Not a PDF"):
        diff_sets(good, b"no")
    with pytest.raises(MarkupError, match="'sheet' or 'page'"):
        diff_sets(good, good, by="name")
    with pytest.raises(MarkupError, match="above 0"):
        diff_sets(good, good, dpi=0)
    with pytest.raises(MarkupError, match="encrypted"):
        diff_sets(good, edit(good, lambda w: w.encrypt("secret", algorithm="RC4-128")))


def test_the_command_line(tmp_path):
    old, new = tmp_path / "old.pdf", tmp_path / "new.pdf"
    old.write_bytes(pdf(page(), page(), names=("T-101", "T-102")))
    new.write_bytes(pdf(page(CRAC), names=("T-201",)))

    def run(*args):
        out, err = io.StringIO(), io.StringIO()
        code = main(["markups", "diff", str(old), str(new), *map(str, args)], out, err)
        return code, out.getvalue(), err.getvalue()

    drawn, marked, table = (tmp_path / n for n in ("d.pdf", "m.pdf", "c.csv"))
    code, text, _ = run(
        "--rename", "T-101=T-201", "--pdf", drawn, "--marked", marked, "--csv", table
    )
    assert code == PASS and "T-201 (was T-101): changed\n  1. Added\n" in text
    assert "T-102: removed" in text
    assert len(read_markups(drawn)) == len(read_markups(marked)) == 1
    rows = list(csv.DictReader(io.StringIO(table.read_text())))
    assert [(r["sheet"], r["change"], r["old_page"]) for r in rows] == [
        ("T-201", "added", "1"), ("T-102", "sheet removed", "2")]  # fmt: skip
    code, text, _ = run("--by", "page", "--ignore=145,95,50,40", "--json", "--fail-on-change")
    data = json.loads(text)
    assert code == FAIL and [s["status"] for s in data["sheets"]] == ["same", "removed"]
    one = ("--rename", "T-101=T-201", "--ignore", "T-201:145,95,50,40", "--ignore=-5,-5,5,5")
    assert "T-201 (was" not in run(*one)[1]
    for bad, why in ((("--rename", "T-101"), "OLD=NEW"), (("--ignore", "1,2"), "X,Y,W,H"),
                     (("--pdf", new), "one of the sets"),
                     (("--rename", "T-9=T-201"), "no sheet T-9")):  # fmt: skip
        code, _, err = run(*bad)
        assert code == USAGE and why in err
