"""The design stamp (draw.stamp): what its code holds, that it reads back from a PDF, an SVG and
a scan, and how a sheet set shows it."""

import io

import pytest

from ictdesign.design import Design, add_rack
from ictdesign.draw import Drawing
from ictdesign.draw import stamp as st
from ictdesign.draw.embed import read_design
from ictdesign.draw.sheets import Project, Sheet, SheetError, SheetSet
from ictdesign.draw.svg import svg_file

URL = "https://files.example.com/hall-2"
pytest.importorskip("segno")


def design() -> Design:
    return add_rack(Design("Level 1"), "A", "generic-4-post-42u")


def page(stamp) -> Drawing:
    return Drawing(view=(0, 0, 100, 60)).add(*stamp.block(10, 10, 60))


def scanned(pdf: bytes, dpi: int, angle: float = 0.0, blur: float = 0.0) -> bytes:
    pdfium = pytest.importorskip("pypdfium2")
    from PIL import ImageFilter

    image = pdfium.PdfDocument(pdf)[0].render(scale=dpi / 72).to_pil().convert("L")
    image = image.rotate(angle, fillcolor=255, expand=True).filter(ImageFilter.GaussianBlur(blur))
    out = io.BytesIO()
    image.save(out, "JPEG", quality=60)
    return out.getvalue()


def test_the_link_carries_the_id_after_the_address():
    s = st.DesignStamp("3f9a12cd88e0", URL)
    assert s.label == "ict-3f9a-12cd-88e0"
    assert s.link == URL + "#ict=3f9a12cd88e0"
    assert st.DesignStamp(s.id, URL + "#rev-b").link == URL + "#rev-b&ict=3f9a12cd88e0"
    assert st.DesignStamp(s.id).link == s.label
    for link in (URL, URL + "#rev-b"):
        assert st._parse(st.DesignStamp(s.id, link).link) == (s.id, link)


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "#T-101", "mailto:a@example.com", "x y"])
def test_a_stamp_links_only_to_a_web_address(bad):
    with pytest.raises(st.StampError):
        st.DesignStamp("3f9a12cd88e0", bad)


def test_the_id_follows_the_design():
    d = design()
    assert st.design_id(d) == st.design_id([d]) == read_design(svg_file(Drawing(), design=d)).id
    assert st.design_id(d) != st.design_id(Design("Level 1"))
    with pytest.raises(st.StampError):
        st.DesignStamp("3F9A")
    with pytest.raises(st.StampError):
        st.design_id([])


def test_a_code_too_dense_to_scan_is_refused():
    with pytest.raises(st.StampError, match="needs 27"):
        st.DesignStamp("3f9a12cd88e0", "https://example.com/" + "x" * 180).draw()
    with pytest.raises(st.StampError, match="too long for a QR code"):
        st.DesignStamp("3f9a12cd88e0", "https://example.com/" + "x" * 3000).draw()
    with pytest.raises(st.StampError, match="doesn't fit"):
        st.DesignStamp("3f9a12cd88e0").block(0, 0, 40)


def test_the_shapes_cover_exactly_the_dark_squares():
    rows = st._matrix(URL)
    covered = {(c + i, r + j) for c, r, w, h in st._runs(rows) for i in range(w) for j in range(h)}
    assert covered == {(c, r) for r, row in enumerate(rows) for c, on in enumerate(row) if on}


def test_read_from_an_svg_without_the_reader():
    s = st.DesignStamp.of(design(), URL + "?a=1&b=2")
    assert st.read_stamps(svg_file(page(s))) == [st.FoundStamp(s.id, s.url)]
    assert st.read_stamps(svg_file(page(st.DesignStamp(s.id)))) == [st.FoundStamp(s.id)]
    assert st.read_stamps(svg_file(Drawing())) == []


def test_read_from_a_pdf_and_from_scans():
    pytest.importorskip("zxingcpp")
    from ictdesign.draw.pdf import pdf_pages

    s = st.DesignStamp.of(design(), URL)
    pdf = pdf_pages([Drawing(view=(0, 0, 100, 60)), page(s)])
    assert st.read_stamps(pdf) == [st.FoundStamp(s.id, URL, 1, True)]
    pdf = pdf_pages([page(s)])
    for scan in (scanned(pdf, 100), scanned(pdf, 150, 1.3, 0.8), scanned(pdf, 200, 90)):
        assert st.read_stamps(scan) == [st.FoundStamp(s.id, URL, 0, True)]


def test_other_codes_are_passed_over():
    pytest.importorskip("zxingcpp")
    import segno

    out = io.BytesIO()
    segno.make("https://example.com/").save(out, kind="png", scale=8)
    assert st.read_stamps(out.getvalue()) == []
    with pytest.raises(st.StampError, match="Not a PDF"):
        st.read_stamps(b"nothing")


@pytest.mark.parametrize("paper", ["ARCH D", "ANSI B", "A3"])
def test_every_title_block_shows_the_stamp(paper):
    d = design()
    ss = SheetSet(Project("P", notice="© 2026"), [Sheet("T-101", "Plan"), Sheet("T-102", "Racks")],
                  paper=paper, stamp=st.DesignStamp.of(d, URL))  # fmt: skip
    pages = ss.pages()
    assert not [p for p in ss.check(pages) if p.kind == "stamp"]
    for p in pages:
        assert [f.id for f in st.read_stamps(svg_file(p))] == [ss.stamp.id]


def test_a_title_block_with_no_room_says_so():
    many = Project("P", address="\n".join(["Street"] * 60))
    ss = SheetSet(many, [Sheet("T-101", "Plan")], paper="ANSI B", cover=False, index_number="",
                  stamp=st.DesignStamp.of(design()))  # fmt: skip
    assert [p.kind for p in ss.check() if p.kind == "stamp"] == ["stamp"]


def test_a_set_refuses_to_embed_another_design_than_its_stamp():
    pytest.importorskip("pypdfium2")
    d = design()
    ss = SheetSet(Project("P"), [Sheet("T-101", "Plan")], stamp=st.DesignStamp.of(d, URL))
    assert read_design(ss.pdf(design=d)).id == ss.stamp.id
    with pytest.raises(SheetError, match="another design"):
        ss.pdf(design=Design("Other"))
