"""PDF comments as XFDF: ``read_xfdf``, ``to_xfdf``, ``compare_xfdf`` and ``ictutils markups``."""

import io
import json
from dataclasses import replace
from xml.etree import ElementTree as ET

import pytest

pytest.importorskip("pypdf")
pytest.importorskip("pypdfium2")
pytest.importorskip("reportlab")

from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject

from ictdesign.cli import PASS, USAGE, main
from ictdesign.draw import Drawing, Meta, Rect
from ictdesign.draw.pdf import pdf_pages
from ictdesign.markups import (
    MarkupError,
    Reply,
    add_markup,
    compare_xfdf,
    label_pages,
    locate,
    markup_from_json,
    read_markups,
    read_part_map,
    read_xfdf,
    rows,
    sample_pdf,
    to_json,
    to_xfdf,
)

W, H = 279.4, 215.9
BOXED = ("cloud", "rectangle", "ellipse", "callout", "text", "note", "highlight", "stamp")
THROUGH = ("line", "arrow", "dimension", "polyline", "polygon", "pen")


def edit(pdf: bytes, fn) -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    fn(w)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def every_kind(turn: int = 0) -> bytes:
    pdf = pdf_pages([Drawing(view=(0, 0, W, H), units="mm")], invariant=True)
    pdf = edit(label_pages(pdf, ["T-101"]), lambda w: w.pages[0].rotate(turn))
    for n, kind in enumerate(BOXED):
        pdf = add_markup(pdf, kind=kind, box_mm=(15 + 40 * (n % 4), 20 + 40 * (n // 4), 35, 18),
                         text=f"No. {n} <&> \u00b1", author="A. Checker",
                         status="Accepted" if n % 2 else "",
                         points_mm=[(20, 110)] if kind == "callout" else ())  # fmt: skip
    for n, kind in enumerate(THROUGH):
        x = 15 + 30 * n
        pdf = add_markup(pdf, kind=kind, points_mm=[(x, 140), (x + 20, 150), (x + 10, 180)][
            : 2 if kind in ("line", "arrow", "dimension") else 3], text="1.2 m")  # fmt: skip
    return pdf


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_every_kind_goes_out_and_comes_back(turn):
    pdf = every_kind(turn)
    ours = read_markups(pdf)
    theirs = read_xfdf(to_xfdf(ours, pdf), pdf)
    assert len(theirs) == len(BOXED) + len(THROUGH)
    for a, b in zip(ours, theirs, strict=True):
        assert b.box_mm == pytest.approx(a.box_mm, abs=0.01)
        assert [tuple(p) for p in b.points_mm] == [pytest.approx(p, abs=0.01) for p in a.points_mm]
        same = {"box_mm": a.box_mm, "box_pt": a.box_pt, "points_mm": a.points_mm, "raw": a.raw}
        assert replace(b, **same) == a
    assert compare_xfdf(to_xfdf(ours, pdf), pdf).changed == ()


FROM_AN_EDITOR = b"""<?xml version="1.0" encoding="UTF-8"?>
<xfdf xmlns="http://ns.adobe.com/xfdf/" xml:space="preserve"><annots>
<square page="0" rect="72,500,172,540" color="#FF0000" name="a" title="Lee" subject="Rectangle"
 date="D:20261227133000-05'00'" flags="print"><contents>Wider?</contents></square>
<text page="0" rect="0,0,0,0" name="b" title="Ana" inreplyto="a"><contents>Yes</contents></text>
<text page="0" rect="0,0,0,0" name="c" title="Lee" inreplyto="b" state="Completed"
 statemodel="Review"><contents>Completed</contents></text>
<freetext page="0" rect="200,400,300,430" name="d" intent="FreeTextCallout"
 callout="150,380,200,410"><contents-richtext><body xmlns="http://www.w3.org/1999/xhtml">
<p>Label <b>this</b></p></body></contents-richtext></freetext>
<line page="0" rect="10,10,60,60" start="10,10" end="60,60" head="None" tail="ClosedArrow"/>
<ink page="0" rect="10,10,60,60"><inklist><gesture>10,10;20,30</gesture>
<gesture>40,40;60,60</gesture></inklist></ink>
<link page="0" rect="1,1,2,2"/><popup page="0" rect="1,1,2,2"/>
</annots><f href="set.pdf"/></xfdf>"""


def test_a_file_as_other_editors_write_it():
    found = read_xfdf(FROM_AN_EDITOR, sample_pdf())
    assert [m.kind for m in found] == ["rectangle", "callout", "arrow", "pen"]
    asked, callout, _, pen = found
    assert (asked.sheet, asked.author, asked.status) == ("T-101", "Lee", "Completed")
    assert asked.created is None and asked.modified.isoformat() == "2026-12-27T13:30:00-05:00"
    assert [r.text for r in asked.replies] == ["Yes", "Completed"]  # a reply to a reply too
    assert callout.text == "Label this" and len(callout.points_mm) == 2
    assert len(pen.points_mm) == 4


def test_without_the_pdf_the_place_on_the_sheet_is_left_empty():
    [m, *_] = read_xfdf(FROM_AN_EDITOR)
    assert m.sheet == "1" and m.box_pt == (72, 500, 172, 540)
    assert m.box_mm == (0, 0, 0, 0) and m.points_mm == ()
    assert [rows([m])[0][k] for k in ("x_mm", "y_mm", "width_mm", "height_mm")] == [""] * 4


def test_a_reply_goes_back_to_its_markup():
    pdf = sample_pdf()
    [m] = read_markups(pdf)
    out = to_xfdf([replace(m, replies=(*m.replies, Reply("E", "Done.", state="Completed")))], pdf,
                  name="set.pdf")  # fmt: skip
    root = ET.fromstring(out)
    last = root[0][-1]
    assert last.attrib["inreplyto"] == m.id and last.attrib["statemodel"] == "Review"
    assert root[1].attrib["href"] == "set.pdf"
    assert compare_xfdf(out, pdf).changed[0][1].status == "Completed"


def test_what_one_has_and_the_other_does_not():
    pdf = sample_pdf()
    [cloud] = read_markups(pdf)
    more = add_markup(pdf, kind="note", box_mm=(200, 30, 6, 6), text="New")
    new = read_markups(more)[1]
    found = compare_xfdf(to_xfdf([new], pdf), pdf)
    assert (found.added[0].text, found.missing, found.changed) == ("New", (cloud,), ())
    x0, y0, x1, y1 = cloud.box_pt
    moved = replace(cloud, box_pt=(x0 + 9, y0, x1 + 9, y1),
                    points_mm=tuple((x + 3.175, y) for x, y in cloud.points_mm))  # fmt: skip
    assert len(compare_xfdf(to_xfdf([moved], pdf), pdf).changed) == 1


def test_markups_with_no_id_are_known_by_what_they_are():
    def unnamed(w):
        w.pages[0]["/Annots"][0].get_object().pop("/NM")

    pdf = edit(sample_pdf(), unnamed)
    found = compare_xfdf(to_xfdf(read_markups(pdf), pdf), pdf)
    assert (found.added, found.missing, found.changed) == ((), (), ())


@pytest.mark.parametrize(("data", "said"), [
    (b'<!DOCTYPE xfdf [<!ENTITY a "b">]><xfdf><annots/></xfdf>', "document type"),
    ('<?xml version="1.0" encoding="UTF-16"?><!DOCTYPE xfdf SYSTEM "file:///etc/passwd"><xfdf/>'
     .encode("utf-16"), "document type"),
    (b"<html/>", "starts with <html>"),
    (b"not xml", "Not an XFDF file"),
    (b'<xfdf><annots><square rect="1,2,3,4"/></annots></xfdf>', "which page"),
    (b'<xfdf><annots><square page="0" rect="1,x,3,4"/></annots></xfdf>', "isn't numbers"),
    (b'<xfdf><annots><square page="7" rect="1,2,3,4"/></annots></xfdf>', "page 8"),
])  # fmt: skip
def test_files_that_are_refused(data, said):
    with pytest.raises(MarkupError, match=said):
        read_xfdf(data, sample_pdf())


def test_a_file_that_is_too_large(monkeypatch, tmp_path):
    monkeypatch.setattr("ictdesign.markups.xfdf.MAX_BYTES", 100)
    (tmp_path / "a.xfdf").write_bytes(FROM_AN_EDITOR)
    for source in (FROM_AN_EDITOR, tmp_path / "a.xfdf"):
        with pytest.raises(MarkupError, match="over"):
            read_xfdf(source)


def test_a_loop_of_replies_ends():
    data = (b'<xfdf><annots><text page="0" name="a" inreplyto="b"/>'
            b'<text page="0" name="b" inreplyto="a"/></annots></xfdf>')  # fmt: skip
    assert len(read_xfdf(data)) == 2


@pytest.mark.parametrize("backwards", [False, True])
def test_a_callouts_second_leader_is_not_a_reply(backwards):
    """Open PDF Studio draws it as a polyline on the callout, with nothing to say."""
    d = Drawing(view=(0, 0, W, H), units="mm")
    for n, x in enumerate((20, 200), 1):
        d.add(Rect(x, 150, 30, 20, meta=Meta(id=f"rack-{n}", kind="rack")))
    pdf = pdf_pages([d], part_map=True)
    pdf = add_markup(pdf, kind="callout", box_mm=(100, 40, 60, 15), text="Both of these",
                     points_mm=[(35, 160)])  # fmt: skip

    def second(w):
        page = w.pages[0]
        k = 72 / 25.4
        path = [(215, 160), (160, 50)][:: -1 if backwards else 1]
        points = ArrayObject(FloatObject(v) for x, y in path for v in (x * k, (H - y) * k))
        rect = ArrayObject(FloatObject(v * k) for v in (160, H - 160, 215, H - 50))
        page["/Annots"].append(w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Vertices"): points,
            NameObject("/Subtype"): NameObject("/PolyLine"), NameObject("/Rect"): rect,
            NameObject("/IRT"): page["/Annots"][0]})))  # fmt: skip

    pdf = edit(pdf, second)
    [m] = read_markups(pdf)
    assert m.replies == () and m.leaders_mm[0][0] == pytest.approx((215, 160), abs=0.01)
    assert {p for p, _ in locate(m, read_part_map(pdf)).parts} == {"rack-1", "rack-2"}
    assert markup_from_json(json.loads(json.dumps(to_json([m])[0]))) == m


def test_the_command_line(tmp_path):
    pdf, back = tmp_path / "set.pdf", tmp_path / "back.xfdf"
    pdf.write_bytes(sample_pdf())
    assert main(["markups", str(pdf), "--xfdf", str(back)], io.StringIO(), io.StringIO()) == PASS
    assert ET.parse(back).getroot()[-1].attrib["href"] == "set.pdf"
    out = io.StringIO()
    assert main(["markups", str(back), "--on", str(pdf), "--crops", str(tmp_path / "c")], out,
                io.StringIO()) == PASS  # fmt: skip
    assert "Move rack A01" in out.getvalue() and (tmp_path / "c" / "T-101-001.png").exists()
    assert main(["markups", str(back)], io.StringIO(), io.StringIO()) == PASS
    back.write_bytes(FROM_AN_EDITOR)
    out = io.StringIO()
    args = ["markups", str(back), "--on", str(pdf), "--compare"]
    assert main(args, out, io.StringIO()) == PASS
    assert "4 only in the XFDF file" in out.getvalue() and "1 only in the PDF" in out.getvalue()
    out = io.StringIO()
    assert main([*args, "--json"], out, io.StringIO()) == PASS
    assert len(json.loads(out.getvalue())["added"]) == 4
    for bad in (["markups", str(back), "--compare"], ["markups", str(pdf), "--on", str(pdf)]):
        assert main(bad, io.StringIO(), io.StringIO()) == USAGE
