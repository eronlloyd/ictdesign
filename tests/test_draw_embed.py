"""Designs embedded in PDF and SVG files (draw.embed): what comes back, what a changed drawing
or damaged data does, and that a stripped file holds nothing of the design."""

import io
import json
import random

import pytest

from ictdesign.design import Design, add_rack, add_space, connect, place
from ictdesign.draw import Drawing, Meta, Rect, Text
from ictdesign.draw import embed as em
from ictdesign.draw.pdf import pdf_file, pdf_pages
from ictdesign.draw.sheets import Project, SheetSet
from ictdesign.draw.store import Revision, svg_with_model
from ictdesign.draw.svg import svg_file, to_svg
from ictdesign.network.topology import Topology

SECRET = "ZEBRA-7"


def design(name="Level <1> & “up”") -> Design:
    d = add_space(Design(name), "TR-1")
    d = add_rack(d, "A", "generic-4-post-42u", space="TR-1")
    d = place(d, "A", "fiber-enclosure-1u", 40, name=SECRET)
    d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
    return connect(d, f"{SECRET} 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")


def page(n=1) -> Drawing:
    return Drawing(view=(0, 0, 200, 100), title=f"Sheet {n}", anchor=f"T-10{n}").add(
        Rect(10, 10, 40, 20 + n, stroke="#000", meta=Meta(id="rack-A", kind="rack")),
        Text(100, 50, f"Page {n}", 4))  # fmt: skip


def everything_in(pdf: bytes) -> bytes:
    """Every object of a PDF, reachable or not, with its streams unpacked."""
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    out = [pdf]
    for i in range(1, reader.trailer["/Size"]):
        o = reader.get_object(i)
        out.append(repr(o).encode())
        if hasattr(o, "get_data"):
            out.append(o.get_data())
    return b"\n".join(out)


# --- SVG


@pytest.mark.parametrize("packed", [False, True])
def test_svg_round_trip(packed):
    d = design()
    svg = svg_file(page(), design=d, packed=packed, metadata={"title": "x"})
    back = em.read_design(svg)
    assert back.design == d and back.matches is True
    assert svg == svg_file(page(), design=d, packed=packed, metadata={"title": "x"})
    assert (SECRET.encode() in svg) is not packed


def test_svg_is_unchanged_without_a_design():
    assert svg_file(page()) == em.strip_design(svg_file(page(), design=design()))
    assert em.read_design(svg_file(page())) is None


def test_a_name_cannot_end_the_metadata_element():
    d = design("</metadata><script>alert(1)</script> ]]>")
    svg = svg_file(page(), design=d)
    assert b"<script" not in svg
    assert em.read_design(svg).design == d
    assert em.strip_design(svg) == svg_file(page())


def test_svg_matches_after_an_editor_saves_it_and_not_after_an_edit():
    svg = svg_file(page(), design=design()).decode()
    again = svg.replace("<g", '<g id="g12"').replace("><rect", ">\n  <rect")
    assert em.read_design(again).matches is True
    assert em.read_design(svg.replace("Page 1<", "Page 2<")).matches is False


def test_svg_strip_takes_out_a_stored_drawing_too():
    d = page().add(Text(5, 5, "</metadata> x", 3))
    out = em.strip_design(svg_with_model(d, Revision("B")))
    assert b"ictdesign-model" not in out and out == svg_file(d)


def test_changed_or_damaged_design_is_refused():
    svg = svg_file(page(), design=design()).decode()
    with pytest.raises(em.EmbedError, match="doesn't match its hash"):
        em.read_design(svg.replace('"position":40', '"position":41'))
    with pytest.raises(em.EmbedError, match="schema 2"):
        em.read_design(svg.replace('embedded","schema":1', 'embedded","schema":2'))
    packed = svg_file(page(), design=design(), packed=True).decode()
    at = packed.index('base64">') + 8
    with pytest.raises(em.EmbedError, match="damaged"):
        em.read_design(packed[:at] + packed[at + 40 :])
    with pytest.raises(em.EmbedError, match="document type"):
        em.read_design("<!DOCTYPE svg><svg/>")
    pytest.importorskip("pypdf")
    with pytest.raises(em.EmbedError, match="Not a PDF that can be read"):
        em.read_design(b"%PDF-1.7 cut short")
    for other in (b"plain text", b"\xff\xfe\x00"):
        with pytest.raises(em.EmbedError, match="Not a PDF, an SVG, a DXF or a PNG"):
            em.read_design(other)


def test_a_packed_design_that_unpacks_to_too_much_is_refused(monkeypatch):
    svg = svg_file(page(), design=design(), packed=True)
    monkeypatch.setattr(em, "MAX_BYTES", 100)
    with pytest.raises(em.EmbedError, match="more than 100"):
        em.read_design(svg)


# --- PDF


@pytest.mark.parametrize("compress", [True, False])
def test_pdf_round_trip(compress):
    pytest.importorskip("pypdfium2")
    d, topo = design(), Topology("lab")
    pdf = pdf_pages([page(1), page(2)], design=[d, topo], part_map=True, compress=compress,
                    invariant=True)  # fmt: skip
    back = em.read_design(pdf)
    assert back.records == (d, topo) and back.matches is True
    assert (b'"ZEBRA-7"' in pdf) is not compress
    from ictdesign.markups import check_integrity, read_part_map

    assert len(read_part_map(pdf).pages) == 2
    assert check_integrity(pdf) == []


def test_pdf_file_and_sheet_set_carry_a_design(tmp_path):
    pytest.importorskip("pypdfium2")
    d = design()
    (tmp_path / "a.pdf").write_bytes(pdf_file(page(), design=d))
    assert em.read_design(tmp_path / "a.pdf").design == d
    ss = SheetSet(Project("P"), [], index_number="")
    assert em.read_design(ss.pdf(design=d)).matches is True
    assert em.read_design(ss.pdf()) is None


def test_pages_share_one_copy():
    pytest.importorskip("pypdfium2")
    r = random.Random(1)
    d = Design("".join(chr(r.randint(33, 126)) for _ in range(20_000)))
    pages = [page(n) for n in range(1, 6)]
    more = len(pdf_pages(pages, design=d)) - len(pdf_pages(pages))
    assert more < 30_000


def test_a_page_taken_out_still_carries_the_design():
    pypdf = pytest.importorskip("pypdf")
    pytest.importorskip("pypdfium2")
    a, b = design("A"), design("B")
    one = pdf_pages([page(1), page(2)], design=a, part_map=True)
    two = pdf_pages([page(3)], design=b)
    w = pypdf.PdfWriter()
    w.add_page(pypdf.PdfReader(io.BytesIO(one)).pages[1])
    out = io.BytesIO()
    w.write(out)
    assert pypdf.PdfReader(io.BytesIO(out.getvalue())).attachments == {}
    back = em.read_design(out.getvalue())
    assert back.design == a and back.matches is True

    w.add_page(pypdf.PdfReader(io.BytesIO(two)).pages[0])
    out = io.BytesIO()
    w.write(out)
    both = em.read_designs(out.getvalue())
    assert [(e.design.name, e.matches) for e in both] == [("A", True), ("B", True)]
    with pytest.raises(em.EmbedError, match="2 designs"):
        em.read_design(out.getvalue())
    assert em.read_designs(em.strip_design(out.getvalue())) == []


def test_an_edited_page_does_not_match():
    pytest.importorskip("pypdfium2")
    import pypdf

    from ictdesign.markups import add_markup

    pdf = pdf_pages([page()], design=design())
    marked = add_markup(pdf, 0, kind="rectangle", box_mm=(10, 10, 40, 20), text="Move this")
    assert em.read_design(marked).matches is True  # a markup is not the drawing
    w = pypdf.PdfWriter(clone_from=io.BytesIO(pdf))
    w.pages[0].merge_page(pypdf.PdfReader(io.BytesIO(pdf_pages([page(5)]))).pages[0])
    out = io.BytesIO()
    w.write(out)
    assert em.read_design(out.getvalue()).matches is False


def test_strip_leaves_nothing_of_the_design_in_a_pdf():
    pytest.importorskip("pypdfium2")
    d = design()
    pdf = pdf_pages([page(1), page(2)], design=d, part_map=True)
    assert SECRET.encode() in everything_in(pdf)
    out = em.strip_design(pdf)
    assert em.read_design(out) is None
    held = everything_in(out)
    assert SECRET.encode() not in held and b"ictdesign-design" not in held
    from ictdesign.markups import read_part_map

    assert read_part_map(out) == read_part_map(pdf)
    bare = em.strip_design(pdf, parts=True)
    assert read_part_map(bare) is None and b"rack-A" not in everything_in(bare)


# --- models


def test_only_models_that_can_be_saved():
    with pytest.raises(em.EmbedError, match="MODELS"):
        svg_file(page(), design=object())
    with pytest.raises(em.EmbedError, match="at least one"):
        svg_file(page(), design=[])


def test_the_document_credits_the_producer():
    doc = json.loads(em.document(design()))
    assert doc["producer"] == "ictdesign.dev" and doc["schema"] == 1
    assert "drawing" not in doc


def test_mask_keeps_cables_on_their_devices():
    d = em.mask(design(), [SECRET, "A2"])
    assert [v.name for v in d.racks[0].devices] == ["MASKED-1", "FP-MASKED-2"]
    assert d.cables == ("MASKED-1 1-2 to FP-MASKED-2 1-2, lc-lc-duplex-om4-2m",)
    assert SECRET.encode() not in svg_file(page(), design=d)
    assert em.mask(design(), ["ZEBRA-70", "ZEBR"]) == design()
    with pytest.raises(em.EmbedError, match="empty"):
        em.mask(design(), [" "])


def test_inline_svg_is_as_before():
    assert "metadata" not in to_svg(page())
