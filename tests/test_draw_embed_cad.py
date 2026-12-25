"""A design carried in a DXF and a PNG (``draw.embed``, ``draw.dxf.read_parts``)."""

import io

import ezdxf
import pytest
from ezdxf import xref
from PIL import Image

from ictdesign.design import Design, add_rack, connect, cross_connect, place
from ictdesign.draw import Drawing, Meta, Rect
from ictdesign.draw.drawing import Transform
from ictdesign.draw.dxf import read_parts, to_dxf
from ictdesign.draw.embed import (
    DXF_KEY,
    PNG_KEY,
    EmbedError,
    read_design,
    read_designs,
    record_id,
    strip_design,
)
from ictdesign.draw.png import png_file, png_files
from ictdesign.draw.shapes import Circle, Component, Dim, Earth, Group, Line, Text, Use


def _design(name: str = "Lével ^J <1>") -> Design:
    d = add_rack(Design(name), "A", "generic-4-post-42u")
    d = place(d, "A", "fiber-enclosure-1u", 40, name="FP-A1")
    d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
    return connect(d, "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")


@pytest.fixture(scope="module")
def design() -> Design:
    return _design()


@pytest.fixture(scope="module")
def dxf(design) -> bytes:
    return to_dxf(cross_connect(design).drawing(), design=design)


@pytest.fixture(scope="module")
def png(design) -> bytes:
    return png_file(cross_connect(design).drawing(), dpi=60, design=design)


def _open(data: bytes):
    return ezdxf.read(io.StringIO(data.decode("utf-8")))


def _save(doc) -> bytes:
    out = io.StringIO()
    doc.write(out)
    return out.getvalue().encode("utf-8")


def test_a_dxf_opens_as_its_design(design, dxf):
    back = read_design(dxf)
    assert back.design == design and back.matches is True
    assert back.id == record_id(design)
    assert not _open(dxf).audit().errors


def test_nothing_is_embedded_unless_asked(design):
    plain = to_dxf(cross_connect(design).drawing())
    assert read_design(plain) is None and read_parts(plain) == []
    assert DXF_KEY.encode() not in plain and b"ICTDESIGN" not in plain


@pytest.mark.parametrize("version", ["R2000", "R2007", "R2018"])
def test_a_dxf_saved_again_still_matches(design, dxf, version):
    doc = _open(dxf)
    doc.dxfversion = version
    out = io.BytesIO()
    text = io.TextIOWrapper(out, encoding=doc.output_encoding, errors="dxfreplace")
    doc.write(text)
    text.flush()
    back = read_design(out.getvalue())
    assert back.design == design and back.matches is True


def test_an_edited_dxf_does_not_match(dxf):
    doc = _open(dxf)
    doc.modelspace().query("LWPOLYLINE")[0].translate(1, 0, 0)
    assert read_design(_save(doc)).matches is False


def test_every_kind_of_entity_matches_after_a_round_trip(design):
    part = Component("a panel", (Rect(0, 0, 1, 1, meta=Meta("P-1")), Text(0, 0, "é ^ %%d {x}", 1)))
    d = Drawing().add(
        Group((Circle(3, 3, 1 / 3), Rect(0, 0, 1 / 3, 2, rx=0.1)), Transform.rotate(33.3)),
        Use(part, Transform.translate(1 / 3, 0.1) @ Transform.rotate(20)),
        Use(part, Transform.scale(-1, 1)),
        Dim(0, 0, 10 / 3, 0, "3^J", 2),
        Text(1 / 3, 1 / 7, "two\nlines \\U+00e9", 1, rotate=30),
        Text(1 / 3, 1 / 7, "\\U+00e9", 1),
        Line(0, 0, 1 / 3, 1 / 7, arrow="end"),
        Earth(0, 0, 5, 5),
    )
    data = to_dxf(d, design=design)
    assert read_design(data).matches is True
    assert [(p.id, p.block) for p in read_parts(data)] == [("P-1", "a_panel")]


def test_windows_line_ends_are_read_and_stripped(design, dxf):
    crlf = dxf.replace(b"\n", b"\r\n")
    assert read_design(crlf).design == design
    assert read_design(strip_design(crlf)) is None


def test_stripping_a_dxf_takes_out_only_the_design(dxf):
    bare = strip_design(dxf)
    assert read_design(bare) is None and DXF_KEY.encode() not in bare
    assert not _open(bare).audit().errors
    assert len(read_parts(bare)) == len(read_parts(dxf)) > 0
    left = iter(dxf.split(b"\n"))
    assert all(line in left for line in bare.split(b"\n"))  # the same lines, in the same order


def test_stripping_the_parts_too(dxf):
    bare = strip_design(dxf, parts=True)
    assert read_parts(bare) == [] and read_design(bare) is None
    assert not _open(bare).audit().errors
    assert len(_open(bare).modelspace()) == len(_open(dxf).modelspace())


def test_parts_name_the_innermost_part_and_the_design(design):
    inner = Group((Circle(0, 0, 1),), meta=Meta("port-1", "port"))
    panel = Meta.of("d-0", "device", name="FP-A1", note="a=b", long="x" * 300)
    d = Drawing().add(Group((inner, Rect(0, 0, 9, 9)), meta=panel))
    d.add(Rect(0, 0, 1, 1), Rect(0, 0, 1, 1, meta=Meta("x" * 300)))
    d.add(Rect(0, 0, 1, 1, meta=Meta("two\nlines")))
    parts = read_parts(to_dxf(d, design=design))
    assert [(p.id, p.kind, p.type) for p in parts] == [
        ("port-1", "port", "CIRCLE"),
        ("d-0", "device", "LWPOLYLINE"),
    ]
    assert parts[1].data == (("name", "FP-A1"), ("note", "a=b"))
    assert {p.design for p in parts} == {record_id(design)}


def test_parts_copied_to_another_drawing_keep_their_names(dxf):
    new = ezdxf.new("R2018")
    xref.load_modelspace(_open(dxf), new)
    data = _save(new)
    assert read_design(data) is None  # the design belongs to the file, not to its entities
    assert len(read_parts(data)) == len(read_parts(dxf))


def test_damaged_and_unreadable_cad_files(dxf):
    doc = _open(dxf)
    record = doc.rootdict[DXF_KEY]
    record.reset([(1, record.tags[0].value)])
    with pytest.raises(EmbedError, match="cut short"):
        read_design(_save(doc))
    record.reset([(1, "not base64!")])
    with pytest.raises(EmbedError, match="damaged"):
        read_design(_save(doc))
    with pytest.raises(EmbedError, match="DWG"):
        read_design(b"AC1032\0\0\0")
    with pytest.raises(EmbedError, match="binary DXF"):
        read_design(b"AutoCAD Binary DXF\r\n\x1a\0")
    with pytest.raises(EmbedError, match="Not a DXF"):
        read_parts(b"hello")


def test_a_png_opens_as_its_design(design, png):
    back = read_design(png)
    assert back.design == design and back.matches is True
    plain = png_file(cross_connect(design).drawing(), dpi=60)
    assert strip_design(png) == plain and read_design(plain) is None


def test_a_png_packed_again_without_loss_still_matches(design, png):
    """As optipng does: other compression and color type, the same pixels, its text kept."""
    img = Image.open(io.BytesIO(png)).convert("RGB")
    out = io.BytesIO()
    img.save(out, "PNG", compress_level=1)
    from ictdesign.draw import embed

    chunk = next(c for c in embed._chunks(png) if embed._is_design(png, c))
    again = out.getvalue()
    at = next(a for kind, a, _ in embed._chunks(again) if kind == b"IDAT")
    again = again[:at] + png[chunk[1] : chunk[2]] + again[at:]
    assert read_design(again).matches is True
    img.putpixel((5, 5), (255, 0, 0))
    out = io.BytesIO()
    img.save(out, "PNG")
    other = out.getvalue()
    at = next(a for kind, a, _ in embed._chunks(other) if kind == b"IDAT")
    assert read_design(other[:at] + png[chunk[1] : chunk[2]] + other[at:]).matches is False


def test_png_options_and_many_files(design):
    d = cross_connect(design).drawing()
    pages = png_files([d, d], workers=1, dpi=40, palette=True, text={"Title": "A"}, design=design)
    for page in pages:
        assert read_design(page).matches is True
        assert Image.open(io.BytesIO(page)).text["Title"] == "A"


def test_a_damaged_png(png):
    with pytest.raises(EmbedError, match="cut short"):
        read_design(png[:200])
    at = png.index(PNG_KEY.encode()) + len(PNG_KEY) + 5
    bad = png[: at + 8] + bytes(b ^ 0xFF for b in png[at + 8 : at + 40]) + png[at + 40 :]
    with pytest.raises(EmbedError, match="damaged"):
        read_design(bad)


def test_two_designs_in_one_png(design, png):
    from ictdesign.draw import embed

    both = embed.into_png(png, _design("Level 2"))
    assert {e.design.name for e in read_designs(both)} == {design.name, "Level 2"}
    with pytest.raises(EmbedError, match="2 designs"):
        read_design(both)
