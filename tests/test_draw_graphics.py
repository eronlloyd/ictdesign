"""Static graphics (draw.graphics, draw.pictures, draw.Picture): photos and artwork in every output,
on sheets with their credit, and kept apart from the model."""

import io
import struct
import zlib

import pytest

from ictdesign.draw import Drawing, Group, Meta, Picture, Rect, Text, Transform
from ictdesign.draw.diff import compare
from ictdesign.draw.graphics import GraphicError, credits, read_graphic
from ictdesign.draw.logos import LogoError, read_logo
from ictdesign.draw.pictures import PictureError, cleaned, media_type, size_px
from ictdesign.draw.sheets import Project, Sheet, SheetError, SheetSet, View
from ictdesign.draw.store import StoreError, dumps, from_dict, loads, to_dict
from ictdesign.draw.svg import svg_file

DETAIL = """<svg viewBox="0 0 40 20"><title>Anchor</title>
  <rect width="40" height="6" fill="#c9c9c4"/>
  <circle cx="20" cy="12" r="4" fill="#1b64be"/></svg>"""


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(wide: int = 4, high: int = 2, *extra: bytes, left=(200, 0, 0), right=(0, 0, 200)) -> bytes:
    """A picture, its left half one color and its right half another."""
    row = b"\0" + bytes(left) * (wide // 2) + bytes(right) * (wide - wide // 2)
    size = struct.pack(">IIBBBBB", wide, high, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size) + b"".join(extra)
            + chunk(b"IDAT", zlib.compress(row * high)) + chunk(b"IEND", b""))  # fmt: skip


def jpeg(wide=40, high=20, **options) -> bytes:
    image = pytest.importorskip("PIL.Image")
    img = image.new("RGB", (wide, high), (200, 0, 0))
    img.paste((0, 0, 200), (wide // 2, 0, wide, high))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=95, **options)
    return out.getvalue()


def photo(**said) -> Drawing:
    said = {"title": "Entrance", "by": "J. Doe", "license": "CC-BY-4.0", **said}
    return read_graphic(png(1200, 600), "photo", **said)


def sheets(*views: View) -> SheetSet:
    return SheetSet(Project("Example", firm="Example Design Group"),
                    [Sheet("T-501", "Details", list(views))], cover=False,
                    index_number="")  # fmt: skip


# --- the files ---------------------------------------------------------------------------------


def test_reads_kind_and_size_and_refuses_the_rest():
    assert (media_type(png()), size_px(png())) == ("image/png", (4, 2))
    assert (media_type(jpeg()), size_px(jpeg())) == ("image/jpeg", (40, 20))
    for bad in (b"GIF89a", png()[:20], jpeg()[:12]):
        with pytest.raises(PictureError):
            size_px(bad)
    with pytest.raises(PictureError, match="million"):
        size_px(png()[:16] + struct.pack(">II", 60_000, 60_000) + png()[24:])


def test_a_file_cut_short_or_changed_is_refused():
    whole = png()
    for bad in (whole[:-14], whole[:45] + b"\0\0" + whole[47:], jpeg()[:-2]):
        with pytest.raises(PictureError, match="damaged"):
            cleaned(bad)


def test_what_a_camera_wrote_is_left_out():
    image = pytest.importorskip("PIL.Image")
    exif = image.Exif()
    exif[0x010F] = "Camera maker"
    exif.get_ifd(0x8825)[1] = "N"  # where it was taken
    data = jpeg(exif=exif, comment=b"private words")
    assert b"Camera maker" in data and b"private words" in data
    out = cleaned(data)
    assert b"Exif" not in out and b"private words" not in out
    same = [image.open(io.BytesIO(d)).tobytes() for d in (out, data)]
    assert same[0] == same[1]
    noted = png(4, 2, chunk(b"tEXt", b"Comment\0private words"))
    assert cleaned(noted) == png()


def test_a_photo_taken_sideways_is_turned():
    image = pytest.importorskip("PIL.Image")
    exif = image.Exif()
    exif[0x0112] = 6  # turn it a quarter clockwise
    out = cleaned(jpeg(exif=exif))
    assert size_px(out) == (20, 40)
    top = image.open(io.BytesIO(out)).getpixel((10, 5))
    assert top[0] > 150 > top[2]  # its left half is now on top


# --- every output ------------------------------------------------------------------------------


def colors(d: Drawing, *points, **options):
    pytest.importorskip("PIL")
    from ictdesign.draw.png import png_file

    image = pytest.importorskip("PIL.Image")
    img = image.open(io.BytesIO(png_file(d, width_px=100, **options))).convert("RGB")
    return ["red" if r > 150 > b else "blue" if b > 150 > r else "white" if r > 200 else "other"
            for r, _, b in (img.getpixel(p) for p in points)]  # fmt: skip


def test_png_draws_it_where_it_is():
    d = Drawing(view=(0, 0, 100, 100)).add(Picture(20, 20, 60, 40, png(40, 20)))
    assert colors(d, (30, 40), (70, 40), (10, 40), (30, 70)) == ["red", "blue", "white", "white"]
    big = Drawing(view=(0, 0, 100, 100)).add(Picture(20, 20, 60, 40, png(900, 600)))
    assert colors(big, (30, 40), (70, 40), (10, 40)) == ["red", "blue", "white"]


def test_png_turns_mirrors_and_cuts_it():
    it = Picture(-30, -20, 60, 40, png(40, 20))
    mid = Transform.translate(50, 50)
    turned = Drawing().add(Group((it,), mid @ Transform.rotate(90)))  # counterclockwise
    assert colors(turned, (50, 70), (50, 30), (25, 50)) == ["red", "blue", "white"]
    flipped = Drawing().add(Group((it,), mid @ Transform.mirror_x()))
    assert colors(flipped, (30, 50), (70, 50)) == ["blue", "red"]
    cut = Drawing().add(Group((it,), mid, clip=(-30, -20, 30, 40)))
    assert colors(cut, (30, 50), (70, 50)) == ["red", "white"]


def test_svg_and_pdf_carry_the_file():
    import base64

    d = Drawing().add(Picture(1, 2, 30, 15, png(), title="Site", meta=Meta("p1", "static")))
    svg = svg_file(d).decode()
    assert f'href="data:image/png;base64,{base64.b64encode(png()).decode()}"' in svg
    assert '<image x="1" y="2" width="30" height="15"' in svg
    assert "<title>Site</title></image>" in svg
    assert 'data-id="p1"' in svg
    pytest.importorskip("reportlab")
    pdfium = pytest.importorskip("pypdfium2")
    from ictdesign.draw.pdf import pdf_file

    page = Drawing(view=(0, 0, 100, 100)).add(Picture(20, 20, 60, 40, jpeg()))
    img = pdfium.PdfDocument(pdf_file(page))[0].render(scale=100 / 283.46).to_pil()
    assert img.getpixel((30, 40))[0] > 150 and img.getpixel((70, 40))[2] > 150
    assert img.getpixel((30, 70)) == (255, 255, 255)
    page.add(Picture(20, 70, 30, 20, jpeg()))
    assert pdf_file(page).count(b"/Subtype /Image") == 1  # one file, however often it is drawn


def test_dxf_names_a_file_beside_it(tmp_path):
    ezdxf = pytest.importorskip("ezdxf")
    it = Picture(20, 20, 60, 40, png(40, 20), layer="static")
    d = Drawing(view=(0, 0, 100, 100)).add(
        it, Group((it,), Transform.translate(100), clip=(20, 20, 30, 100)),
        Group((it,), clip=(90, 20, 5, 5)))  # fmt: skip
    d.save(tmp_path / "sheet.dxf")
    doc = ezdxf.readfile(tmp_path / "sheet.dxf")
    assert not doc.audit().errors
    whole, cut = doc.modelspace().query("IMAGE")  # the third is wholly cut away
    name = whole.image_def.dxf.filename
    assert (tmp_path / name).read_bytes() == it.data
    assert whole.dxf.layer == cut.dxf.layer
    box = [(round(v.x, 3), round(v.y, 3)) for v in whole.boundary_path_wcs()]
    assert {min(box), max(box)} == {(20, -60), (80, -20)}
    box = [(round(v.x, 3), round(v.y, 3)) for v in cut.boundary_path_wcs()]
    assert {min(box), max(box)} == {(120, -60), (150, -20)}


def test_a_stored_drawing_holds_each_file_once():
    it = Picture(0, 0, 4, 2, png())
    d = Drawing().add(it, Group((Picture(9, 9, 4, 2, png()),)))
    text = dumps(d)
    back = loads(text)
    assert back.drawing.items == d.items and dumps(back.drawing) == text
    data = to_dict(d)
    assert list(data["pictures"]) == [it.sha256]
    data["pictures"][it.sha256] = "AAAA"
    with pytest.raises(StoreError, match="damaged"):
        from_dict(data)
    with pytest.raises(StoreError, match="not among"):
        from_dict({**data, "pictures": {}})


# --- a graphic ---------------------------------------------------------------------------------


@pytest.mark.parametrize("file", [png(96, 48), DETAIL, DETAIL.encode()])
def test_a_graphic_is_one_static_part(file):
    d = read_graphic(file, "a1", by="J. Doe", source="Sheet 4", license="CC0-1.0")
    (g,) = d.items
    assert (g.meta.id, g.meta.kind, g.layer) == ("a1", "static", "static")
    assert {d.layer_of(i, g.layer) for i in g.items} == {"static"}
    (credit,) = credits(d)
    assert credit.text == f"{g.title}: J. Doe. Source: Sheet 4. License: CC0-1.0."
    assert d.about["rights"] == credit.text
    wide = read_graphic(file, "a1", width_mm=500)
    assert wide.view == pytest.approx((0, 0, 500, 250))
    assert wide.bounds() == pytest.approx((0, 0, 500, 250), abs=51)


def test_reads_a_path_and_says_what_is_wrong(tmp_path):
    path = tmp_path / "site.png"
    path.write_bytes(png())
    assert read_graphic(path, "a").items == read_graphic(str(path), "a").items
    with pytest.raises(GraphicError, match="No such file"):
        read_graphic(tmp_path / "none.png", "a")
    with pytest.raises(GraphicError, match="PNG or JPEG"):
        read_graphic(b"GIF89a", "a")
    with pytest.raises(GraphicError, match="<text>"):
        read_graphic('<svg viewBox="0 0 1 1"><text>Hi</text></svg>', "a")
    with pytest.raises(GraphicError, match="an id"):
        read_graphic(DETAIL, "")
    with pytest.raises(GraphicError, match="more than 0"):
        read_graphic(DETAIL, "a", width_mm=0)


def test_artwork_outside_an_svgs_view_is_cut():
    (g,) = read_graphic('<svg viewBox="5 5 10 10"><circle r="9"/></svg>', "a").items
    assert g.clip == (5, 5, 10, 10)


# --- a page of a PDF ---------------------------------------------------------------------------


def paper(*marks, turned: int = 0) -> bytes:
    """A PDF with an empty page, then one 100 × 50 pt: a red box at its bottom left corner, a blue
    one at its top right, a word, a link and a note of its maker's."""
    pytest.importorskip("reportlab")
    pypdf = pytest.importorskip("pypdf")
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    c = Canvas(buffer, pagesize=(100, 50), invariant=1)
    c.showPage()
    c.setFillColorRGB(1, 0, 0)
    c.rect(0, 0, 30, 20, stroke=0, fill=1)
    c.setFillColorRGB(0, 0, 1)
    c.rect(70, 30, 30, 20, stroke=0, fill=1)
    c.drawString(35, 20, "ANCHOR")
    c.linkURL("https://example.com/", (0, 0, 9, 9))
    c.showPage()
    c.save()
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(buffer.getvalue()))
    page = writer.pages[1]
    page[pypdf.generic.NameObject("/PieceInfo")] = pypdf.generic.DictionaryObject(
        {pypdf.generic.NameObject("/Maker"): pypdf.generic.TextStringObject("private words")}
    )
    if turned:
        page.rotate(turned)
    for mark in marks:
        writer.add_annotation(1, mark)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def look(image, *points) -> list[str]:
    """The colors at points given as shares of an image's width and height."""
    found = []
    for x, y in points:
        r, g, b = image.convert("RGB").getpixel((int(x * image.width), int(y * image.height)))
        found.append("white" if min(r, g, b) > 200 else "red" if r > b else "blue")
    return found


CORNERS = ((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9))  # clockwise from the top left


@pytest.mark.parametrize("turned", [0, 90, 180, 270])
def test_a_pdf_page_is_lines_in_pdf_and_a_picture_elsewhere(turned):
    pdfium = pytest.importorskip("pypdfium2")
    image = pytest.importorskip("PIL.Image")
    from ictdesign.draw.pdf import pdf_pages
    from ictdesign.draw.png import png_file

    d = read_graphic(paper(turned=turned), "a1", page=2)
    wide, high = (50, 100) if turned % 180 else (100, 50)
    assert d.view[2:] == pytest.approx((wide * 25.4 / 72, high * 25.4 / 72))
    corners = ["white", "blue", "white", "red"]
    n = turned // 90
    expected = corners[-n:] + corners[:-n] if n else corners
    out = pdf_pages([d], invariant=True)
    page = pdfium.PdfDocument(out)[0]
    assert look(page.render(scale=2).to_pil(), *CORNERS) == expected
    assert look(image.open(io.BytesIO(png_file(d, width_px=200))), *CORNERS) == expected
    assert "ANCHOR" in page.get_textpage().get_text_range()
    assert b"/Subtype /Image" not in out
    assert out == pdf_pages([read_graphic(paper(turned=turned), "a1", page=2)], invariant=True)
    assert b"data:image/png" in svg_file(d)


def test_a_pdf_page_leaves_links_and_private_notes_behind():
    pypdf = pytest.importorskip("pypdf")
    (it,) = read_graphic(paper(), "a1", page=2).items[0].items
    alone = pypdf.PdfReader(io.BytesIO(it.pdf))
    assert len(alone.pages) == 1
    assert not {"/Annots", "/PieceInfo"} & set(alone.pages[0])
    assert b"private words" not in it.pdf and b"example.com" not in it.pdf
    (back,) = loads(dumps(Drawing().add(it))).drawing.items
    assert (back.pdf, back.data) == (it.pdf, it.data)


def test_a_pdf_page_used_twice_is_in_the_file_once():
    from ictdesign.draw.pdf import pdf_pages

    d = read_graphic(paper(), "a1", page=2, license="CC0-1.0")
    ss = sheets(View(d, (60, 60, 200, 120)), View(d, (300, 60, 200, 120), turn_deg=90))
    assert ss.check() == []  # and it is as fine as it needs to be
    assert ss.pdf().count(b"/Subtype /Form") == 1
    assert len(compare(d, read_graphic(paper(), "a1", page=1)).changes) == 1
    assert not compare(d, read_graphic(paper(), "a1", page=2)).changes
    assert pdf_pages(ss.pages())


def test_a_pdf_page_that_shows_more_than_its_own_content_is_refused():
    pypdf = pytest.importorskip("pypdf")
    from pypdf.annotations import FreeText

    note = FreeText(text="Move this", rect=(10, 10, 60, 30))
    with pytest.raises(GraphicError, match="FreeText"):
        read_graphic(paper(note), "a", page=2)
    with pytest.raises(GraphicError, match="2 pages, not page 3"):
        read_graphic(paper(), "a", page=3)
    with pytest.raises(GraphicError, match="only a PDF"):
        read_graphic(png(), "a", page=2)
    with pytest.raises(GraphicError, match="can't be read"):
        read_graphic(b"%PDF-1.7", "a")
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(paper()))
    writer.encrypt("secret")
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(GraphicError, match="protected"):
        read_graphic(out.getvalue(), "a")


def test_a_pdf_page_with_a_layer_that_is_off_is_refused():
    pytest.importorskip("pypdf")
    from ictdesign.draw import Layer
    from ictdesign.draw.pdf import pdf_file

    d = Drawing(layers={"notes": Layer(visible=True)}).add(Rect(1, 1, 5, 5, layer="notes"))
    assert read_graphic(pdf_file(d), "a").items
    d.layers["notes"] = Layer(visible=False)
    with pytest.raises(GraphicError, match="layers that are off"):
        read_graphic(pdf_file(d), "a")


# --- on a sheet --------------------------------------------------------------------------------


def test_a_view_of_one_prints_its_credit():
    ss = sheets(View(photo(), (60, 60, 200, 120), title="Entrance", number="1"))
    (page,) = ss.pages()
    assert ss.check() == []
    words = [it.text for it, _, _ in page.walk() if isinstance(it, Text)]
    assert "Entrance: J. Doe. License: CC-BY-4.0." in words
    assert "SCALE: NTS" in words
    notice = ss.project.notice_text()
    assert page.about["rights"] == f"{notice}, except: Entrance: J. Doe. License: CC-BY-4.0."
    assert "license" not in page.about  # the library's license isn't the photo's
    assert "static" in page.layers
    (part,) = [p for p in ss.part_map([page]).pages[0].parts if p.id == "photo"]
    assert (part.kind, part.view) == ("static", "1")


def test_a_sheet_without_one_is_as_it_was():
    plan = Drawing(view=(0, 0, 100, 50)).add(Rect(0, 0, 100, 50, stroke="#000"))
    ss = sheets(View(plan, (60, 60, 200, 120), title="Plan"))
    (page,) = ss.pages()
    assert page.about == ss.project.about("T-501 Details")
    assert ss.sheets[0].views[0]._foot_mm() == View.TITLE_MM


def test_a_known_width_gives_a_scale():
    view = View(photo(width_mm=5000), (60, 60, 200, 120), "1:50", title="Entrance")
    page = sheets(view).pages()[0]
    (it,) = [i for i, _, _ in page.walk() if isinstance(i, Picture)]
    assert (it.w, it.h) == pytest.approx((100, 50))
    with pytest.raises(SheetError, match="no scale"):
        sheets(View(photo(), (60, 60, 200, 120), "1:50")).pages()
    assert [p.kind for p in sheets(View(photo(), (60, 60, 200, 120), "1:50")).check()] == ["scale"]


def test_a_turned_view_turns_the_picture():
    ss = sheets(View(photo(), (60, 60, 200, 120), turn_deg=90))
    assert ss.check() == []
    (b,) = [p.box_mm for p in ss.part_map().pages[0].parts if p.id == "photo"]
    assert b[3] == pytest.approx(2 * b[2], abs=0.1)


def test_checks_ask_for_a_license_and_enough_pixels():
    small = read_graphic(png(200, 100), "small", title="Sketch")
    found = {p.kind: p for p in sheets(View(small, (60, 60, 200, 120))).check()}
    assert set(found) == {"credit", "picture"}
    assert all(p.warning for p in found.values())
    assert "Sketch has 25 pixels per inch" in found["picture"].message


def test_pens_and_thin_lines_leave_artwork_alone():
    from ictdesign.draw.pens import PenTable

    thin = read_graphic('<svg viewBox="0 0 400 200"><path d="M0 0H400" fill="none" stroke="#000"'
                        ' stroke-width="0.1"/></svg>', "a", license="CC0-1.0")  # fmt: skip
    ss = sheets(View(thin, (60, 60, 200, 120)))
    ss.pens = PenTable({"static": 0.5})
    assert not ss.check()


def test_a_changed_graphic_is_one_change():
    other = DETAIL.replace('r="4"', 'r="3"').replace('height="6"', 'height="7"')
    old, new = (read_graphic(s, "a1", title="Anchor") for s in (DETAIL, other))
    diff = compare(old, new)
    assert len(diff.changes) == 1 and "Anchor" in diff.summary()
    first, second = (read_graphic(f, "p", title="Site") for f in (png(), png(left=(0, 99, 0))))
    diff = compare(first, second)
    assert [c.status for c in diff.changes] == ["changed"]
    assert svg_file(diff.drawing())
    assert not compare(first, first).changes


# --- the SVG reader ----------------------------------------------------------------------------


def art(body: str) -> Drawing:
    return read_logo('<svg xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 30 10">'
                     f"{body}</svg>")  # fmt: skip


def test_style_sheets_win_by_how_closely_they_fit():
    css = ("<style>/* rules */ #one {fill:#111111} .b, .c {fill:#222222} rect {fill:#333333}"
           "* {stroke:none}</style>")  # fmt: skip
    box = '<rect width="1" height="1" fill="#999999" {}/>'
    d = art(css + "".join(box.format(a) for a in ('id="one" class="b"', 'class="a c"', "",
                                                  'style="fill:#444444"')))  # fmt: skip
    assert [it.fill for it in d.items] == ["#111111", "#222222", "#333333", "#444444"]


def test_use_draws_it_again():
    d = art('<defs><g id="g"><rect id="r" width="2" height="2"/></g></defs>'
            '<use href="#g" x="5"/><use xlink:href="#r" transform="translate(9 1)"/>')  # fmt: skip
    assert [min(it.points) for it in d.items] == [(5, 0), (9, 1)]


def test_lines_dashes_and_see_through_fills():
    line, box = art(
        '<g transform="scale(2)"><line x1="1" y1="1" x2="4" y2="1" stroke="#000000"'
        ' stroke-dasharray="2 1"/></g>'
        '<rect width="2" height="2" opacity="0.5" fill-opacity="50%"/>'
    ).items
    d = art('<rect width="2" height="2" opacity="0.5" fill-opacity="50%"/>')
    assert line.points == ((2, 2), (8, 2)) and line.width == 2
    assert d.style(box).opacity == 0.25
    dashed = art('<line x2="9" stroke="#000000" stroke-dasharray="2 1 3"/>')
    assert dashed.style(dashed.items[0]).pattern == (2, 1, 3, 2, 1, 3)


def test_says_all_it_cannot_draw_at_once():
    with pytest.raises(LogoError) as caught:
        art("<style>g > path {fill:red}</style><text>a</text><text>b</text><image/>"
            '<rect width="1" height="1" fill="url(#g)"/><use href="other.svg#a"/>'
            '<line x2="1" stroke="#000000" marker-end="url(#m)"/>')  # fmt: skip
    message = str(caught.value)
    for part in ("'g > path'", "<text>", "<image>", "url(#g)", "other.svg#a", "marker-end"):
        assert message.count(part) == 1, part


def test_a_file_that_uses_itself_over_and_over_is_refused():
    grow = "".join(f'<g id="g{i}">' + f'<use href="#g{i + 1}"/>' * 10 + "</g>" for i in range(9))
    with pytest.raises(LogoError, match="simpler"):
        art(f'<defs>{grow}<g id="g9"/></defs><use href="#g0"/>')
    with pytest.raises(LogoError, match="too deep"):
        art('<g id="a"><use href="#a"/></g>')
