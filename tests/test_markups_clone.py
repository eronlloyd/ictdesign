"""Copying the markups of one set onto others: ``clone_markups`` and ``ictutils markups clone``."""

import io
import json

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
    StreamObject,
    TextStringObject,
)

from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.draw import Drawing, Rect
from ictdesign.draw.pdf import pdf_pages
from ictdesign.markups import (
    MarkupError,
    add_markup,
    clone_markups,
    flatten,
    label_pages,
    page_png,
    read_markups,
    sample_pdf,
)

W, H = 279.4, 215.9
BOXED = ("cloud", "rectangle", "ellipse", "callout", "text", "note", "highlight")
THROUGH = {"/Line": "/L", "/PolyLine": "/Vertices", "/Polygon": "/Vertices", "/Ink": "/InkList"}
PT = 72 / 25.4


def through(pdf: bytes, subtype: str, points_mm, **more) -> bytes:
    """The PDF with a markup through points on an upright page, as an editor writes it."""

    def add(w):
        page = w.pages[0]
        points = [v for x, y in points_mm for v in (x * PT, float(page.mediabox.height) - y * PT)]
        rect = (min(points[::2]), min(points[1::2]), max(points[::2]), max(points[1::2]))
        rect = ArrayObject(FloatObject(v + d) for v, d in zip(rect, (-2, -2, 2, 2), strict=True))
        coords = ArrayObject(FloatObject(v) for v in points)
        look = StreamObject()
        path = [f"{x} {y} {'l' if n else 'm'}" for n, (x, y)
                in enumerate(zip(points[::2], points[1::2], strict=True))]  # fmt: skip
        look.set_data(" ".join(["1 0 0 RG 2 w", *path, "S"]).encode())
        look[NameObject("/Subtype")] = NameObject("/Form")
        look[NameObject("/BBox")] = rect
        a = DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject(subtype),
            NameObject("/Rect"): rect, NameObject("/NM"): TextStringObject(f"{subtype}{points_mm}"),
            NameObject(THROUGH[subtype]): ArrayObject([coords]) if subtype == "/Ink" else coords,
            NameObject("/BS"): DictionaryObject({NameObject("/W"): FloatObject(2)}),
            NameObject("/AP"): DictionaryObject({NameObject("/N"): w._add_object(look)}),
            **{NameObject(f"/{k}"): v for k, v in more.items()}})  # fmt: skip
        if "/Annots" not in page:
            page[NameObject("/Annots")] = ArrayObject()
        page["/Annots"].append(w._add_object(a))

    return edit(pdf, add)


def sheets(*names, w_mm=W, h_mm=H, turn=0) -> bytes:
    pdf = pdf_pages([Drawing(view=(0, 0, w_mm, h_mm), units="mm") for _ in names], invariant=True)
    return edit(label_pages(pdf, list(names)), lambda w: [p.rotate(turn) for p in w.pages])


def edit(pdf: bytes, fn) -> bytes:
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    fn(w)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def every_kind() -> bytes:
    pdf = sheets("T-101")
    for n, kind in enumerate(BOXED):
        pdf = add_markup(pdf, kind=kind, box_mm=(15 + 62 * (n % 4), 20 + 40 * (n // 4), 45, 18),
                         text=f"No. {n}", author="A. Checker",
                         status="Accepted" if n % 2 else "")  # fmt: skip
    for n, subtype in enumerate(THROUGH):
        x = 15 + 42 * n
        points = [(x, 140), (x + 30, 150), (x + 10, 180)][: 2 if subtype == "/Line" else 3]
        pdf = through(pdf, subtype, points)
    return pdf


def ink(png: bytes, size=None):
    from PIL import Image

    image = Image.open(io.BytesIO(png)).convert("L")
    return image.resize(size) if size else image


def differ(a, b) -> float:
    from PIL import ImageChops, ImageStat

    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def test_every_kind_is_copied_whole():
    marked = every_kind()
    done = clone_markups(marked, sheets("T-101"))
    assert read_markups(done.pdf) == read_markups(marked)
    assert len(done.copied) == len(BOXED) + len(THROUGH) and done.left == ()
    assert page_png(done.pdf, 0) == page_png(marked, 0)


def test_pages_are_paired_by_sheet_number_not_by_order():
    marked = add_markup(sheets("T-101", "T-102"), 1, box_mm=(20, 30, 40, 20), text="Here")
    done = clone_markups(marked, sheets("T-100", "T-101", "T-101A", "T-102"))
    [m] = read_markups(done.pdf)
    assert (m.page, m.sheet, m.text) == (3, "T-102", "Here")
    done = clone_markups(marked, sheets("T-100", "T-101", "T-102"), by="page")
    assert [m.sheet for m in read_markups(done.pdf)] == ["T-101"]
    done = clone_markups(marked, sheets("T-101"), by="page")
    assert [why for _, why in done.left] == ["no page 2 in the other set"]


def test_pages_with_the_same_number_are_paired_in_order():
    marked = add_markup(sheets("T-101", "T-101"), 1, box_mm=(20, 30, 40, 20))
    assert [m.page for m in read_markups(clone_markups(marked, sheets("T-101", "T-101")).pdf)] == [
        1
    ]


def test_sheets_can_have_another_number():
    marked = add_markup(sheets("T-101", "T-102"), 0, box_mm=(20, 30, 40, 20))
    marked = add_markup(marked, 1, box_mm=(20, 30, 40, 20))
    done = clone_markups(marked, sheets("T-201", "T-102"), sheets={"T-101": "T-201"})
    assert [m.sheet for m in read_markups(done.pdf)] == ["T-201", "T-102"]
    with pytest.raises(MarkupError, match="no sheet T-301"):
        clone_markups(marked, sheets("T-201"), sheets={"T-101": "T-301"})
    with pytest.raises(MarkupError, match="no sheet T-109"):
        clone_markups(marked, sheets("T-201"), sheets={"T-109": "T-201"})


def test_cloning_again_adds_nothing_and_markups_already_on_the_set_stay():
    other = add_markup(sheets("T-101"), box_mm=(200, 150, 20, 20), text="Mine", author="B")
    marked = every_kind()
    once = clone_markups(marked, other)
    assert read_markups(once.pdf)[0].text == "Mine"
    again = clone_markups(marked, once.pdf)
    assert again.copied == () and {why for _, why in again.left} == {"already there"}
    assert read_markups(again.pdf) == read_markups(once.pdf)


def test_a_markup_with_no_id_is_known_again_too():
    def unnamed(w):
        for a in w.pages[0]["/Annots"]:
            a.get_object().pop("/NM", None)

    marked = edit(sample_pdf(), unnamed)
    once = clone_markups(marked, sample_pdf(marked=False))
    assert len(once.copied) == 1
    assert clone_markups(marked, once.pdf).copied == ()


def test_only_the_markups_asked_for_and_without_their_replies():
    marked = every_kind()
    wanted = [m for m in read_markups(marked) if m.text == "No. 1" or m.kind == "pen"]
    done = clone_markups(marked, sheets("T-101"), markups=wanted, replies=False)
    assert [(m.kind, m.status, m.replies) for m in read_markups(done.pdf)] == [
        ("rectangle", "", ()), ("pen", "", ())]  # fmt: skip


@pytest.mark.parametrize("scale", [0.5, 2.0])
def test_a_half_size_set_gets_them_scaled(scale):
    marked = every_kind()
    done = clone_markups(marked, sheets("T-101", w_mm=W * scale, h_mm=H * scale))
    for a, b in zip(read_markups(marked), read_markups(done.pdf), strict=True):
        assert b.box_mm == pytest.approx([v * scale for v in a.box_mm], abs=0.05)
        for p, q in zip(a.points_mm, b.points_mm, strict=True):
            assert q == pytest.approx([v * scale for v in p], abs=0.05)
    first = ink(page_png(marked, 0, dpi=72))
    assert differ(first, ink(page_png(done.pdf, 0, dpi=72 / scale), first.size)) < 0.6


@pytest.mark.parametrize("before", [0, 90])
@pytest.mark.parametrize("turn", [90, 180, 270])
def test_a_page_turned_another_way_shows_the_same(turn, before):
    def page(rotate):
        size = (W, H) if rotate in (0, 180) else (H, W)
        return sheets("T-101", w_mm=size[0], h_mm=size[1], turn=rotate)

    marked = page(before)
    for n, kind in enumerate(("cloud", "text", "ellipse")):
        marked = add_markup(marked, kind=kind, box_mm=(30, 30 + 40 * n, 60, 20), text="UP")
    if not before:
        marked = through(marked, "/Line", [(200, 40), (240, 90)])
    done = clone_markups(marked, page(turn))
    for a, b in zip(read_markups(marked), read_markups(done.pdf), strict=True):
        assert b.box_mm == pytest.approx(a.box_mm, abs=0.02)
    first = ink(page_png(marked, 0))
    assert differ(first, ink(page_png(done.pdf, 0), first.size)) < 0.5


def test_a_sheet_of_another_shape_is_left_out():
    marked = add_markup(sheets("T-101"), box_mm=(20, 30, 40, 20))
    done = clone_markups(marked, sheets("T-101", w_mm=400))
    assert done.copied == () and read_markups(done.pdf) == []
    assert "another shape" in done.left[0][1]


def test_a_measurement_keeps_its_real_length_on_a_half_size_set():
    meters = DictionaryObject({NameObject("/U"): TextStringObject("m"),
                               NameObject("/C"): FloatObject(0.05)})  # fmt: skip
    scale = DictionaryObject({NameObject("/X"): ArrayObject([meters])})
    marked = through(sheets("T-101"), "/Line", [(20, 20), (60, 20)], Measure=scale)
    done = clone_markups(marked, sheets("T-101", w_mm=W / 2, h_mm=H / 2))

    def length(pdf):
        a = PdfReader(io.BytesIO(pdf)).pages[0]["/Annots"][0].get_object()
        x0, _, x1, _ = (float(v) for v in a["/L"])
        return (x1 - x0) * float(a["/Measure"]["/X"][0]["/C"])

    assert length(done.pdf) == pytest.approx(length(marked), rel=1e-4)


def test_pop_ups_pieces_and_layers_come_along():
    def dress(w):
        page = w.pages[0]
        cloud = page["/Annots"][0]
        layer = w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/OCG"),
            NameObject("/Name"): TextStringObject("Review")}))  # fmt: skip
        cloud.get_object()[NameObject("/OC")] = layer
        rect = ArrayObject(NumberObject(v) for v in (300, 300, 400, 400))
        window = w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Popup"),
            NameObject("/Rect"): rect, NameObject("/Parent"): cloud}))  # fmt: skip
        cloud.get_object()[NameObject("/Popup")] = window
        leader = w._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/PolyLine"), NameObject("/Rect"): rect,
            NameObject("/IRT"): cloud, NameObject("/RT"): NameObject("/Group")}))  # fmt: skip
        page["/Annots"].extend([window, leader])

    marked = edit(sample_pdf(), dress)
    target = sheets("T-101")
    done = clone_markups(marked, target, replies=False)
    [m] = read_markups(done.pdf)
    assert m.layer == "Review" and m.status == ""
    reader = PdfReader(io.BytesIO(done.pdf))
    annots = {str(a.get_object()["/Subtype"]): a for a in reader.pages[0]["/Annots"]}
    assert set(annots) == {"/Polygon", "/Popup", "/PolyLine"}
    cloud = annots["/Polygon"]
    assert annots["/Popup"].get_object().raw_get("/Parent") == cloud
    assert annots["/PolyLine"].get_object().raw_get("/IRT") == cloud
    # one page in the file still: nothing dragged the first set's pages along
    assert sum(getattr(reader.get_object(n), "get", {}.get)("/Type") == "/Page"
               for n in range(1, len(reader.xref[0]) + 1) if n in reader.xref[0]) == 1  # fmt: skip
    layers = reader.trailer["/Root"]["/OCProperties"]["/OCGs"]
    assert [str(g.get_object()["/Name"]) for g in layers] == ["Review"]


def test_the_command_line_clones_to_many_sets(tmp_path):
    (tmp_path / "sets").mkdir()
    for name in ("b1.pdf", "b2.pdf"):
        (tmp_path / "sets" / name).write_bytes(sheets("T-101"))
    marked = tmp_path / "marked.pdf"
    marked.write_bytes(add_markup(sheets("T-101", "T-102"), 0, box_mm=(20, 30, 40, 20), text="A"))
    out = io.StringIO()
    args = ["markups", "clone", str(marked), str(tmp_path / "sets"), "--out", str(tmp_path / "o")]
    assert main([*args, "--json"], out, io.StringIO()) == PASS
    assert [s["copied"] for s in json.loads(out.getvalue())["sets"]] == [1, 1]
    for name in ("b1.pdf", "b2.pdf"):
        assert [m.text for m in read_markups(tmp_path / "o" / name)] == ["A"]
        assert read_markups(tmp_path / "sets" / name) == []
    marked.write_bytes(add_markup(marked.read_bytes(), 1, box_mm=(20, 30, 40, 20)))
    out = io.StringIO()
    assert main([*args, "--fail-on-left"], out, io.StringIO()) == FAIL
    assert "T-102 no. 1: no sheet T-102 in the other set" in out.getvalue()


@pytest.mark.parametrize(("extra", "said"), [
    (["--out", "sets"], "written over"),
    (["--out", "o", "--rename", "T-101"], "OLD=NEW"),
    (["--out", "o", "--author", "Nobody"], "no such markups"),
    (["--out", "o", "--rename", "T-101=T-900"], "no sheet T-900"),
])  # fmt: skip
def test_the_command_line_says_what_is_wrong(tmp_path, monkeypatch, extra, said):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sets").mkdir()
    (tmp_path / "sets" / "a.pdf").write_bytes(sheets("T-101"))
    (tmp_path / "m.pdf").write_bytes(add_markup(sheets("T-101"), box_mm=(20, 30, 40, 20)))
    err = io.StringIO()
    assert main(["markups", "clone", "m.pdf", "sets", *extra], io.StringIO(), err) == USAGE
    assert said in err.getvalue() and not (tmp_path / "o").exists()


def test_what_cannot_be_copied():
    assert clone_markups(flatten(sample_pdf()), sheets("T-101")).copied == ()
    with pytest.raises(MarkupError, match="by sheet or by page"):
        clone_markups(sample_pdf(), sheets("T-101"), by="title")

    locked = edit(sheets("T-101"), lambda w: w.encrypt("secret", algorithm="RC4-128"))
    with pytest.raises(MarkupError, match="encrypted"):
        clone_markups(sample_pdf(), locked)


def test_a_drawing_under_the_markups_is_untouched():
    plan = pdf_pages([Drawing(view=(0, 0, W, H), units="mm").add(Rect(9, 9, 50, 50))])
    plan = label_pages(plan, ["T-101"])
    done = clone_markups(sample_pdf(), plan)
    before, after = (PdfReader(io.BytesIO(p)).pages[0].get_contents() for p in (plan, done.pdf))
    assert before.get_data() == after.get_data()
