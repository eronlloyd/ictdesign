"""Reading markups from PDFs, the punch list and report, and ``ictutils markups`` (#444)."""

import io
import json
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.draw import Drawing, Meta, Rect
from ictdesign.draw.pdf import pdf_pages
from ictdesign.markups import (
    COLUMNS,
    MarkupError,
    add_markup,
    crop_png,
    label_pages,
    markup_kind,
    pdf_date,
    punch_list,
    read_markups,
    report_pdf,
    rows,
    sample_pdf,
    summary,
    to_csv,
    to_json,
)


def blank(w_mm=279.4, h_mm=215.9, pages=1) -> bytes:
    return pdf_pages([Drawing(view=(0, 0, w_mm, h_mm), units="mm").add(Rect(1, 1, 5, 5))
                      for _ in range(pages)], invariant=True)  # fmt: skip


def edit(pdf: bytes, fn) -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    fn(w)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_sample_reads_back_everything_it_was_given():
    [m] = read_markups(sample_pdf())
    assert (m.sheet, m.page, m.kind, m.subtype, m.intent) == ("T-101", 0, "cloud", "Polygon",
                                                              "PolygonCloud")  # fmt: skip
    assert m.author == "J. Reviewer" and m.subject == "Cloud"
    assert m.columns == ("Open", "Telecom")
    assert m.color == "#ff0000"
    assert m.created == datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
    assert [(r.author, r.state, r.state_model) for r in m.replies] == [
        ("E. Designer", "Accepted", "Review")
    ]
    assert m.status == "Accepted" and not m.open
    assert m.box_mm == pytest.approx((30, 40, 60, 30), abs=0.01)
    assert m.center_mm == pytest.approx((60, 55), abs=0.01)
    assert len(m.points_mm) == 4 and m.points_mm[0] == pytest.approx((30, 40), abs=0.01)
    assert len(m.id) == 16


def test_the_same_call_gives_the_same_file():
    assert sample_pdf() == sample_pdf()


@pytest.mark.parametrize("rotate", [0, 90, 180, 270])
def test_places_on_a_rotated_page_come_back_as_shown(rotate):
    pdf = edit(blank(), lambda w: w.pages[0].rotate(rotate))
    pdf = add_markup(pdf, 0, kind="rectangle", box_mm=(20, 30, 40, 10), text="x")
    [m] = read_markups(pdf)
    assert m.box_mm == pytest.approx((20, 30, 40, 10), abs=0.01)
    from PIL import Image

    img = Image.open(io.BytesIO(crop_png(pdf, m, dpi=72, pad_mm=0)))
    assert img.size == pytest.approx((40 / 25.4 * 72, 10 / 25.4 * 72), abs=2)


def test_a_crop_box_and_user_unit_move_the_sheet():
    def crop(w):
        w.pages[0].cropbox.lower_left = (72, 72)

    pdf = add_markup(edit(blank(), crop), 0, kind="ellipse", box_mm=(10, 10, 20, 20))
    assert read_markups(pdf)[0].box_mm == pytest.approx((10, 10, 20, 20), abs=0.01)
    [m] = read_markups(pdf)
    assert m.box_pt[0] == pytest.approx(72 + 10 / 25.4 * 72, abs=0.01)

    def unit(w):
        w.pages[0][NameObject("/UserUnit")] = FloatObject(2)

    [m] = read_markups(edit(pdf, unit))
    assert m.box_mm[2] == pytest.approx(40, abs=0.01)


@pytest.mark.parametrize("kind", ["cloud", "rectangle", "ellipse", "callout", "text", "note",
                                  "highlight"])  # fmt: skip
def test_every_kind_written_reads_back_as_itself(kind):
    pdf = add_markup(blank(), 0, kind=kind, box_mm=(50, 50, 30, 20), text="Check")
    [m] = read_markups(pdf)
    assert m.kind == kind
    assert m.text == "Check" and m.status == "" and m.open


def test_sheet_names_come_from_destinations_then_labels_then_numbers():
    pdf = label_pages(blank(pages=3), ["", "E-201"])

    def dest(w):
        w.add_named_destination("T-101", 0)

    pdf = edit(pdf, dest)
    for i in range(3):
        pdf = add_markup(pdf, i, box_mm=(10, 10, 10, 10), text=str(i))
    assert [m.sheet for m in read_markups(pdf)] == ["T-101", "E-201", "3"]


def test_a_sheet_set_pdf_names_its_pages_by_sheet_number():
    from ictdesign.draw.sheets import Project, Sheet, SheetSet, View

    plan = Drawing(view=(0, 0, 1000, 800), units="mm").add(Rect(0, 0, 1000, 800))
    sheets = [
        Sheet("T-101", "Plan", [View(plan, (20, 20, 200, 160), "fit", "Plan")]),
        Sheet("T-501", "Details", [View(plan, (20, 20, 200, 160), "fit", "Detail")]),
    ]
    pdf = SheetSet(Project("Job"), sheets, paper="ANSI D").pdf()
    n = len(PdfReader(io.BytesIO(pdf)).pages)
    for i in range(n):
        pdf = add_markup(pdf, i, box_mm=(50, 50, 20, 20), text="x")
    assert [m.sheet for m in read_markups(pdf)] == ["T-000", "T-001", "T-101", "T-501"]


def test_links_popups_and_replies_are_not_markups():
    d = Drawing(view=(0, 0, 100, 100), units="mm")
    d.add(Rect(10, 10, 20, 20, meta=Meta(href="https://www.ictdesign.dev/")))
    pdf = pdf_pages([d])
    assert read_markups(pdf) == []
    pdf = add_markup(pdf, 0, box_mm=(10, 10, 20, 20), text="a", status="Completed")
    assert len(read_markups(pdf)) == 1


def raw_annot(pdf: bytes, **entries) -> bytes:
    def add(w):
        page = w.pages[0]
        a = DictionaryObject({NameObject("/Type"): NameObject("/Annot"),
                              NameObject("/Rect"): ArrayObject([FloatObject(v) for v in
                                                               (100, 100, 200, 150)])})  # fmt: skip
        for k, v in entries.items():
            a[NameObject("/" + k)] = v
        annots = page.get("/Annots")
        annots = annots.get_object() if annots is not None else ArrayObject()
        annots.append(w._add_object(a))
        page[NameObject("/Annots")] = annots

    return edit(pdf, add)


def test_rich_text_layers_and_unknown_entries():
    ocg = DictionaryObject({NameObject("/Type"): NameObject("/OCG"),
                            NameObject("/Name"): TextStringObject("Review")})  # fmt: skip
    stroke = ArrayObject([FloatObject(v) for v in (100, 100, 150, 120)])
    rc = TextStringObject("<body><p>First <b>line</b></p><p>Second</p></body>")
    pdf = raw_annot(blank(), Subtype=NameObject("/Ink"), RC=rc, OC=ocg,
                    InkList=ArrayObject([stroke]), BSIFoo=NumberObject(3))  # fmt: skip
    [m] = read_markups(pdf)
    assert m.kind == "pen" and m.text == "First line\nSecond" and m.layer == "Review"
    assert m.id == "p1-1" and ("BSIFoo", "3") in m.raw and len(m.points_mm) == 2


def test_marked_states_and_comment_replies_leave_the_status_alone():
    pdf = add_markup(blank(), 0, box_mm=(10, 10, 20, 20), text="a", status="Rejected")
    [m] = read_markups(pdf)

    def reply(w, **kv):
        page = w.pages[0]
        parent = page["/Annots"][0]
        a = DictionaryObject({NameObject("/Type"): NameObject("/Annot"),
                              NameObject("/Subtype"): NameObject("/Text"),
                              NameObject("/Rect"): page["/Annots"][0].get_object()["/Rect"],
                              NameObject("/IRT"): parent})  # fmt: skip
        for k, v in kv.items():
            a[NameObject("/" + k)] = TextStringObject(v)
        page["/Annots"].get_object().append(w._add_object(a))

    pdf = edit(pdf, lambda w: reply(w, T="X", Contents="Why?", CreationDate="D:20270101"))
    pdf = edit(pdf, lambda w: reply(w, T="Y", State="Marked", StateModel="Marked",
                                   CreationDate="D:20270102"))  # fmt: skip
    [m] = read_markups(pdf)
    assert m.status == "Rejected" and [r.author for r in m.replies][-2:] == ["X", "Y"]


def test_kinds_dates_and_colors():
    assert markup_kind("/Square", cloudy=True) == "cloud"
    assert markup_kind("Line", "LineDimension") == "measurement"
    assert markup_kind("FreeText") == "text" and markup_kind("Ink") == "pen"
    assert markup_kind("Whatever") == "whatever"
    assert pdf_date("D:2026") == datetime(2026, 1, 1)
    assert pdf_date("D:20260102030405Z").tzinfo is UTC
    assert pdf_date("D:20260102030405+05'30'").utcoffset() == timedelta(hours=5, minutes=30)
    assert pdf_date("D:20261399") is None and pdf_date("") is None
    pdf = raw_annot(
        blank(),
        Subtype=NameObject("/Square"),
        C=ArrayObject([FloatObject(0), FloatObject(1), FloatObject(0), FloatObject(0)]),
    )
    assert read_markups(pdf)[0].color == "#ff00ff"
    gray = raw_annot(blank(), Subtype=NameObject("/Square"), C=ArrayObject([FloatObject(0.5)]))
    assert read_markups(gray)[0].color == "#808080"
    assert UTC is UTC


def test_errors_say_what_is_wrong(tmp_path):
    with pytest.raises(MarkupError, match="Not a PDF"):
        read_markups(b"hello")
    with pytest.raises(MarkupError, match="Cannot read"):
        read_markups(tmp_path / "missing.pdf")
    with pytest.raises(MarkupError, match="Unknown markup kind"):
        add_markup(blank(), kind="sticker", box_mm=(0, 0, 1, 1))
    with pytest.raises(MarkupError, match="no page 3"):
        add_markup(blank(), 2, box_mm=(0, 0, 1, 1))
    with pytest.raises(MarkupError, match="width and height"):
        add_markup(blank(), box_mm=(0, 0, 0, 1))
    with pytest.raises(MarkupError, match="labels"):
        label_pages(blank(), ["a", "b"])
    [m] = read_markups(sample_pdf())
    with pytest.raises(MarkupError, match="no page"):
        crop_png(blank(), m.__class__(**{**{f: getattr(m, f) for f in m.__slots__}, "page": 4}))


def marked() -> bytes:
    pdf = add_markup(sample_pdf(), 0, kind="callout", box_mm=(150, 120, 50, 15),
                     text="Label the tray.", author="A. Checker")  # fmt: skip
    return add_markup(pdf, 0, kind="rectangle", box_mm=(200, 30, 40, 30), text="Rated wall?",
                      author="A. Checker", status="Rejected", status_by="E. Designer")  # fmt: skip


def test_punch_list_rows_csv_and_json():
    ms = read_markups(marked())
    rs = rows(ms)
    assert [r["number"] for r in rs] == [1, 2, 3] and set(rs[0]) == set(COLUMNS)
    assert rs[1]["status"] == "Open" and rs[0]["replies"] == "E. Designer: Accepted"
    assert rs[0]["columns"] == "Open | Telecom"
    assert to_csv(ms).count("\n") == 4
    assert json.loads(json.dumps(to_json(ms)))[0]["replies"][0]["state"] == "Accepted"
    s = summary(ms)
    assert (s["markups"], s["open"], s["by_author"]["A. Checker"]) == (3, 1, 2)
    assert "Label the tray." in punch_list(ms)


def test_report_pdf_is_a_repeatable_punch_list():
    pdf = marked()
    report = report_pdf(pdf, title="Sample")
    assert report == report_pdf(pdf, title="Sample")
    r = PdfReader(io.BytesIO(report))
    assert r.metadata.producer == "ictdesign.dev" and r.metadata.title == "Sample"
    text = "".join(p.extract_text() for p in r.pages)
    assert "3 markups, 1 open" in text and "Sheet T-101" in text and "Rated wall?" in text
    assert len(report_pdf(pdf, crops=False)) < len(report)
    assert "No markups found." in PdfReader(io.BytesIO(report_pdf(blank()))).pages[0].extract_text()


def test_command_line(tmp_path):
    f = tmp_path / "set.pdf"
    f.write_bytes(marked())
    out, err = io.StringIO(), io.StringIO()
    assert main(["markups", str(f)], out, err) == PASS
    assert "3 markups, 1 open, on 1 sheet" in out.getvalue()
    out = io.StringIO()
    assert main(["markups", str(f), "--open", "--json"], out, err) == PASS
    data = json.loads(out.getvalue())
    assert data["summary"]["markups"] == 1 and data["markups"][0]["author"] == "A. Checker"
    assert data["markups"][0]["number"] == 2  # its number in the file, not in the list
    assert main(["markups", str(f), "--fail-on-open"], io.StringIO(), err) == FAIL
    assert main(["markups", str(f), "--author", "J. Reviewer", "--fail-on-open"],
                io.StringIO(), err) == PASS  # fmt: skip
    args = ["markups", str(f), "--pdf", str(tmp_path / "r.pdf"), "--csv", str(tmp_path / "r.csv"),
            "--crops", str(tmp_path / "crops"), "--sheet", "T-101"]  # fmt: skip
    assert main(args, io.StringIO(), err) == PASS
    assert (tmp_path / "r.pdf").read_bytes().startswith(b"%PDF")
    assert sorted(p.name for p in (tmp_path / "crops").iterdir())[0] == "T-101-001.png"
    err = io.StringIO()
    assert main(["markups", str(tmp_path / "nope.pdf")], io.StringIO(), err) == USAGE
    (tmp_path / "bad.pdf").write_text("nope")
    assert main(["markups", str(tmp_path / "bad.pdf")], io.StringIO(), err) == USAGE
    assert "Not a PDF" in err.getvalue()


# --- flattened markups ------------------------------------------------------------------------

from ictdesign.markups import find_flattened, flatten  # noqa: E402


def black_callout() -> bytes:
    return add_markup(sample_pdf(), 0, kind="callout", box_mm=(150, 120, 50, 15),
                      text="Label the tray.", author="A. Checker", color="black")  # fmt: skip


def test_flatten_burns_markups_in_and_keeps_links():
    d = Drawing(view=(0, 0, 279.4, 215.9), units="mm")
    d.add(Rect(10, 10, 20, 20, meta=Meta(href="https://www.ictdesign.dev/")))
    pdf = add_markup(pdf_pages([d]), 0, box_mm=(50, 50, 20, 20), text="x", status="Accepted")
    flat = flatten(pdf)
    assert read_markups(flat) == []
    annots = PdfReader(io.BytesIO(flat)).pages[0]["/Annots"]
    assert [a.get_object()["/Subtype"] for a in annots] == ["/Link"]
    assert flatten(blank()) == flatten(blank())  # nothing to burn in: still a PDF


def test_flattened_markups_found_by_color():
    [m] = find_flattened(flatten(sample_pdf()))
    assert (m.kind, m.sheet, m.number, m.id) == ("flattened", "T-101", 1, "p1-f1")
    x, y, w, h = m.box_mm
    assert 26 < x < 30 and 36 < y < 40 and 60 < w < 70 and 30 < h < 40  # the cloud and bumps
    assert m.open and m.raw == (("found", "by color"),)
    # the rack under it is black: not markup; a black callout is missed by color alone
    assert len(find_flattened(flatten(black_callout()))) == 1


def test_flattened_markups_found_against_the_clean_copy():
    flat = flatten(black_callout())
    cloud, callout = find_flattened(flat, clean=sample_pdf(marked=False))
    assert callout.text == "Label the tray." and cloud.text == ""
    assert callout.box_mm == pytest.approx((150, 120, 50, 15), abs=1.5)
    assert callout.box_pt[0] == pytest.approx(150 / 25.4 * 72, abs=5)
    assert find_flattened(sample_pdf(marked=False), clean=sample_pdf(marked=False)) == []
    assert find_flattened(sample_pdf()) == []  # live markups are read_markups' to find


@pytest.mark.parametrize("rotate", [90, 270])
def test_flattened_on_a_rotated_page(rotate):
    pdf = add_markup(edit(blank(), lambda w: w.pages[0].rotate(rotate)), 0, kind="rectangle",
                     box_mm=(20, 30, 40, 10))  # fmt: skip
    [m] = find_flattened(flatten(pdf))
    assert m.box_mm == pytest.approx((20, 30, 40, 10), abs=1.5)


def test_flattened_options_and_errors():
    flat = flatten(black_callout())
    assert find_flattened(flat, pages=[]) == []
    assert find_flattened(flat, min_mm=80) == []
    with pytest.raises(MarkupError, match="no page 2"):
        find_flattened(flat, pages=[1])
    with pytest.raises(MarkupError, match="clean copy has no page 2"):
        find_flattened(flatten(add_markup(blank(pages=2), 1, box_mm=(5, 5, 5, 5))), clean=blank())
    with pytest.raises(MarkupError, match="another size"):
        find_flattened(flat, clean=blank(w_mm=200))


def test_command_line_finds_flattened_markups(tmp_path):
    (tmp_path / "clean.pdf").write_bytes(sample_pdf(marked=False))
    flat = add_markup(flatten(black_callout()), 0, kind="note", box_mm=(220, 150, 10, 10),
                      text="Still open")  # fmt: skip
    (tmp_path / "flat.pdf").write_bytes(flat)
    out = io.StringIO()
    args = ["markups", str(tmp_path / "flat.pdf"), "--clean", str(tmp_path / "clean.pdf"),
            "--json", "--pdf", str(tmp_path / "r.pdf")]  # fmt: skip
    assert main(args, out, io.StringIO()) == PASS
    found = json.loads(out.getvalue())["markups"]
    assert [(m["kind"], m["number"]) for m in found] == [("note", 1), ("flattened", 2),
                                                         ("flattened", 3)]  # fmt: skip
    out = io.StringIO()
    assert main(["markups", str(tmp_path / "flat.pdf"), "--flattened"], out, io.StringIO()) == 0
    assert "2 markups, 2 open" in out.getvalue()
    err = io.StringIO()
    args = ["markups", str(tmp_path / "flat.pdf"), "--clean", str(tmp_path / "none.pdf")]
    assert main(args, io.StringIO(), err) == USAGE and "cannot read" in err.getvalue()


@pytest.mark.parametrize("rotate", [90, 270])
def test_a_sheet_turned_after_issue_is_compared_with_the_clean_copy_turned(rotate):
    # Revu sets /Rotate when a reviewer turns a sheet; the clean copy is still upright
    flat = edit(flatten(black_callout()), lambda w: w.pages[0].rotate(rotate))
    found = find_flattened(flat, clean=sample_pdf(marked=False))
    assert sorted(m.text for m in found) == ["", "Label the tray."]  # order turns with it


def test_a_pasted_picture_reads_as_an_image():
    from ictdesign.markups import markup_kind

    assert markup_kind("/Square", "/SquareImage") == "image"


@pytest.mark.parametrize("kind", ["text", "callout"])
@pytest.mark.parametrize("rotate", [90, 180, 270])
def test_a_markups_words_read_upright_on_a_turned_page(rotate, kind):
    from PIL import Image, ImageChops, ImageStat

    def shown(pdf):
        pdf = add_markup(pdf, 0, kind=kind, box_mm=(50, 60, 60, 20), text="UPRIGHT")
        return Image.open(io.BytesIO(crop_png(pdf, read_markups(pdf)[0], dpi=72))).convert("L")

    upright = shown(blank())
    size = (279.4, 215.9) if rotate == 180 else (215.9, 279.4)
    turned = shown(edit(blank(*size), lambda w: w.pages[0].rotate(rotate))).resize(upright.size)
    assert ImageStat.Stat(ImageChops.difference(upright, turned)).mean[0] < 0.05


def test_a_flattened_highlight_is_found_by_its_color():
    pdf = add_markup(sample_pdf(marked=False), kind="highlight", box_mm=(30, 80, 200, 8))
    [m] = find_flattened(flatten(pdf))
    assert m.box_mm == pytest.approx((30, 80, 200, 8), abs=1.5)


@pytest.mark.parametrize("fill", ["#fff7e0", "#fffbe6", "#eef6e8", "#e8f1fb"])
def test_a_pale_tint_or_a_thin_yellow_line_is_not_a_highlight(fill):
    d = Drawing(view=(0, 0, 279.4, 215.9), units="mm")
    d.add(Rect(20, 20, 100, 60, fill=fill), Rect(20, 100, 100, 0.4, fill="#ffff99"))
    assert find_flattened(pdf_pages([d])) == []


def test_a_dimension_can_carry_its_scale():
    pdf = add_markup(blank(), kind="dimension", points_mm=[(20, 20), (100, 20)], scale=50)
    [m] = read_markups(pdf)
    assert (m.kind, m.text) == ("measurement", "4.00 m")
    a = PdfReader(io.BytesIO(pdf)).pages[0]["/Annots"][0].get_object()
    x0, _, x1, _ = (float(v) for v in a["/L"])
    assert (x1 - x0) * float(a["/Measure"]["/X"][0]["/C"]) == pytest.approx(4, rel=1e-4)
    for bad in ({"kind": "line", "scale": 50}, {"kind": "dimension", "scale": -1}):
        with pytest.raises(MarkupError, match="scale"):
            add_markup(blank(), points_mm=[(20, 20), (100, 20)], **bad)
