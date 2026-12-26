"""Markups of a design on a PDF for somebody else, and what they send back (#1031)."""

import io
from datetime import UTC, datetime

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, FloatObject, NameObject, TextStringObject

from ictdesign.draw import Drawing, Rect
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.markups import MarkupError, Reply, add_markup, page_png, read_markups, sample_pdf
from ictdesign.markups.design import DesignMarkup, DesignMarkups, MarkupReply
from ictdesign.markups.handoff import answers, mark_up, view_ref

WHEN = "2026-12-20T15:00:00+00:00"
LATER = datetime(2026, 12, 21, 9, 30, tzinfo=UTC)


def sheets() -> bytes:
    """A room on one sheet and a rack of it on the next."""
    s = SheetSet(Project("TR-1", stamps=()), [], "ANSI B", cover=False, index_number="")
    room = Drawing(view=(0, 0, 4000, 3000)).add(Rect(600, 600, 600, 1070))
    rack = Drawing(view=(-100, 0, 800, 2200)).add(Rect(0, 0, 600, 2134))
    s.sheets.append(Sheet("T-401", "Room", [View(room, s.area, title="Room", ref=view_ref())]))
    s.sheets.append(Sheet("T-402", "R1", [View(rack, s.area, ref=view_ref("R1"))]))
    return s.pdf()


def mark(number: int, kind: str, *points, **more) -> DesignMarkup:
    more = {"comment": f"About the {kind}", "by": "Sam", "date": WHEN, "to": "others"} | more
    return DesignMarkup(number, kind, points, **more)


A, B, C = (800.0, 900.0), (2200.0, 1500.0), (1500.0, 2400.0)
EVERY = DesignMarkups((
    mark(1, "dot", A), mark(2, "cloud", A, B), mark(3, "rectangle", A, B, fill="#ffd800"),
    mark(4, "highlight", A, B), mark(5, "callout", A, B), mark(6, "arrow", A, B),
    mark(7, "pen", A, B, C), mark(8, "dimension", A, (2200.0, 900.0)), mark(9, "text", A),
    mark(10, "stamp", A, comment="Approved as noted"), mark(11, "line", A, B, weight=2),
    mark(12, "ellipse", A, B, fill="#d6231f"), mark(13, "polyline", A, B, C),
    mark(14, "polygon", A, B, C, color="#1c6b3a"), mark(15, "count", A, B, C),
    mark(16, "dot", (300.0, 500.0), rack="R1"), mark(17, "angle", A, (800.0, 2400.0), C),
    mark(18, "cloud-callout", A, B, (3000.0, 2300.0)),
))  # fmt: skip


def edit(pdf: bytes, page: int, name: str, **entries) -> bytes:
    """The file after a viewer changed one annotation, or deleted it."""
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    annots = w.pages[page]["/Annots"]
    at = next(i for i, a in enumerate(annots) if a.get_object().get("/NM") == name)
    if not entries:
        del annots[at]
    for key, value in entries.items():
        annots[at].get_object()[NameObject(f"/{key}")] = value
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_every_kind_goes_out_as_what_it_is_and_nothing_comes_back_as_new():
    pdf = mark_up(sheets(), EVERY.markups)
    found = {m.id: m for m in read_markups(pdf)}
    kinds = [found[f"ictdesign-{n}"].kind for n in range(1, 19)]
    assert kinds == ["note", "cloud", "rectangle", "highlight", "callout", "arrow", "pen",
                     "measurement", "text", "stamp", "line", "ellipse", "polyline", "polygon",
                     "ellipse", "note", "polyline", "cloud"]  # fmt: skip
    assert found["ictdesign-16"].sheet == "T-402"
    assert found["ictdesign-8"].text.startswith("55 1/8 in\n")
    assert found["ictdesign-15"].text == "3 counted\nAbout the count"
    assert {"ictdesign-15.1", "ictdesign-15.2"} <= set(found)
    # straight up from its corner, and straight along: a right angle
    assert found["ictdesign-17"].text == "90.0°\nAbout the angle"
    assert (found["ictdesign-18.1"].kind, found["ictdesign-18.1"].text) == (
        "callout", "About the cloud-callout")  # fmt: skip
    assert found["ictdesign-14"].color == "#1c6b3a"
    got = answers(pdf, EVERY)
    assert (got.replies, got.new, got.reworded, got.moved, got.missing) == ((), (), (), (), ())
    assert page_png(pdf, 0) != page_png(sheets(), 0)  # a viewer draws them as they are given


def test_the_replies_there_were_go_along_and_only_new_ones_come_back():
    ask = mark(3, "cloud", A, B, replies=(MarkupReply("Alex", "I think so", date=WHEN),
                                          MarkupReply("Alex", "", "done", WHEN)))  # fmt: skip
    sent = DesignMarkups((ask,), last=9)
    pdf = mark_up(sheets(), sent.markups)
    [m] = read_markups(pdf)
    assert [(r.author, r.text, r.state) for r in m.replies] == [
        ("Alex", "I think so", ""), ("Alex", "Marked done", "Completed")]  # fmt: skip
    assert answers(pdf, sent).replies == ()


def replied(pdf: bytes, *replies: Reply) -> bytes:
    """A reply that a viewer adds to the first markup."""
    from ictdesign.markups import write

    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    write.add_to(w, 0, kind="note", box_mm=(50, 50, 5, 5), text="See above", author="Lee",
                 created=LATER, id="LEE1", replies=replies)  # fmt: skip
    annots = w.pages[0]["/Annots"]
    first = annots[0]
    for a in list(annots)[-len(replies) :]:
        a.get_object()[NameObject("/IRT")] = first
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_answers_and_new_markups_come_back_once():
    sent = DesignMarkups((mark(2, "cloud", A, B),))
    back = replied(mark_up(sheets(), sent.markups),
                   Reply("Lee", "Fine by us", LATER, id="X1"),
                   Reply("Lee", "", LATER, "Accepted", id="X2"),
                   Reply("Lee", "No door there", LATER, "Rejected", id="X3"))  # fmt: skip
    back = add_markup(back, 1, kind="arrow", points_mm=[(100, 60), (130, 90)], text="Lower",
                      author="Lee", created=LATER)  # fmt: skip
    got = answers(back, sent, name=lambda n: f"{n} (PDF)")
    assert [(n, r.by, r.text, r.status) for n, r in got.replies] == [
        (2, "Lee (PDF)", "Fine by us", ""), (2, "Lee (PDF)", "Accepted", "done"),
        (2, "Lee (PDF)", "No door there", "waiting")]  # fmt: skip
    note, arrow = got.new
    assert (note.number, note.kind, note.rack, note.date) == (3, "dot", "", LATER.isoformat())
    assert (arrow.number, arrow.kind, arrow.rack, arrow.comment) == (4, "arrow", "R1", "Lower")
    # Its two ends are 30 mm apart each way on the sheet, whatever scale that is.
    (x0, y0), (x1, y1) = arrow.points_mm
    assert x1 - x0 == pytest.approx(y1 - y0, abs=1) and x1 > x0

    from dataclasses import replace

    kept = replace(sent.markups[0], replies=tuple(r for _, r in got.replies))
    assert answers(back, DesignMarkups((kept, *got.new)), name=lambda n: f"{n} (PDF)") == \
        answers(mark_up(sheets(), ()), DesignMarkups())  # fmt: skip


def test_a_point_comes_back_where_it_was_put():
    pdf = sheets()
    [ours] = read_markups(mark_up(pdf, [mark(1, "rectangle", A, B)]))
    x, y, w, h = ours.box_mm
    theirs = add_markup(pdf, kind="cloud", box_mm=(x, y, w, h), text="Here", author="Lee")
    [cloud] = answers(theirs, DesignMarkups()).new
    for (a, b), (c, d) in zip(cloud.points_mm, (A, B), strict=True):
        assert (a, b) == (pytest.approx(c, abs=1), pytest.approx(d, abs=1))


def test_what_they_did_to_the_markups_themselves_is_told():
    pdf = mark_up(sheets(), EVERY.markups)
    now = TextStringObject("D:20261221093000Z")
    pdf = edit(pdf, 0, "ictdesign-1", Contents=TextStringObject("Other words"), M=now)
    line = next(m for m in read_markups(pdf) if m.id == "ictdesign-11")
    ends = [FloatObject(v) for v in (300, 300, 400, 400)]
    pdf = edit(pdf, 0, "ictdesign-11", L=ArrayObject(ends), M=now)
    pdf = edit(pdf, 0, "ictdesign-2")
    got = answers(pdf, EVERY)
    assert line.kind == "line"
    assert (got.reworded, got.moved, got.missing) == ((1,), (11,), (2,))


def test_a_markup_that_changed_here_meanwhile_was_not_changed_there():
    pdf = mark_up(sheets(), [mark(1, "dot", A)])
    later = DesignMarkups((mark(1, "dot", B, comment="New words"), mark(2, "dot", B)))
    got = answers(pdf, later)
    assert (got.reworded, got.moved, got.missing) == ((), (), ())


def test_one_on_a_drawing_that_is_not_in_the_file_stays_out():
    pdf = mark_up(sheets(), [mark(1, "dot", A, rack="R7"), mark(2, "dot", A, floor="Level 1")])
    assert read_markups(pdf) == []


def test_a_pdf_from_elsewhere_is_refused():
    with pytest.raises(MarkupError, match="which drawings"):
        mark_up(sample_pdf(), [])
    with pytest.raises(MarkupError, match="saved with its markups"):
        answers(sample_pdf(), DesignMarkups())


def test_a_line_needs_its_points():
    with pytest.raises(MarkupError, match="3 points or more"):
        add_markup(sample_pdf(), kind="polygon", points_mm=[(1, 1), (2, 2)])
    with pytest.raises(MarkupError, match="needs a box"):
        add_markup(sample_pdf(), kind="cloud")


def test_a_numbered_count_goes_out_with_its_labels():
    aps = mark(1, "count", A, B, symbol="access-point", label="AP-09", comment="Ceiling")
    pdf = mark_up(sheets(), [aps])
    assert [m.text for m in read_markups(pdf)] == [
        "AP-09\n2 counted: Access point\nCeiling",
        "AP-10",
    ]
    got = answers(pdf, DesignMarkups((aps,)))
    assert (got.new, got.reworded, got.moved) == ((), (), ())


def test_the_words_beside_a_cloud_can_be_changed_or_moved():
    sent = DesignMarkups((mark(18, "cloud-callout", A, B, (3000.0, 2300.0)),))
    pdf = mark_up(sheets(), sent.markups)
    said = edit(pdf, 0, "ictdesign-18.1", Contents=TextStringObject("Not here"),
                M=TextStringObject("D:20261222090000Z"))  # fmt: skip
    got = answers(said, sent)
    assert (got.reworded, got.moved, got.new, got.missing) == ((18,), (), (), ())
    silent = DesignMarkups((mark(18, "cloud-callout", A, B, (3000.0, 2300.0), comment=""),))
    assert [m.kind for m in read_markups(mark_up(sheets(), silent.markups))] == ["cloud"]
