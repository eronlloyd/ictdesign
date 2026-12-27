"""What is left of a design in a drawing that came back (``draw.recover``)."""

import io
import json

import ezdxf
import pypdf
import pytest
from ezdxf import xref
from PIL import Image

from ictdesign import package, serialize, versions
from ictdesign.cli import FAIL, PASS, USAGE, main
from ictdesign.design import Design, add_rack, connect, cross_connect, move, place
from ictdesign.draw.dxf import to_dxf
from ictdesign.draw.embed import (
    FILE_NAME,
    EmbedError,
    pdf_carriers,
    read_design,
    record_id,
    strip_design,
)
from ictdesign.draw.pdf import pdf_pages
from ictdesign.draw.png import png_file
from ictdesign.draw.recover import LEVELS, designs_in, recover
from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
from ictdesign.draw.stamp import DesignStamp
from ictdesign.draw.svg import svg_file


def design(name="Level 1", first="FP-A1"):
    d = add_rack(Design(name), "A", "generic-4-post-42u")
    d = place(d, "A", "fiber-enclosure-1u", 40, name=first)
    d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
    return connect(d, f"{first} 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")


D = design()
SHEET = cross_connect(D).drawing()
OTHER = design("Level 9", "FP-Z9")


@pytest.fixture(scope="module")
def stamped():
    """A sheet with a stamp, its design embedded."""
    ss = SheetSet(Project("Level 1"), [], paper="ANSI B", cover=False, index_number="",
                  stamp=DesignStamp.of(D, "https://files.example.com/level-1"))  # fmt: skip
    ss.sheets = [Sheet("T-401", "Rack A", [View(SHEET, ss.area, "fit", title="Rack A")])]
    return ss, ss.pdf(design=D)


def states(r):
    return {c.name: c.state for c in r.carriers}


def test_a_file_that_kept_everything(stamped):
    r = recover(stamped[1])
    assert r.level == "design" and r.designs[0].design == D
    assert set(states(r).values()) == {"found"} and r.ids == (record_id(D),)
    assert any(p.title.startswith("FP-A1") for p in r.parts) and "Equipment" in r.layers
    assert "opens" in r.advice


def test_a_page_taken_out_of_a_set_lost_its_attachment():
    writer = pypdf.PdfWriter()
    writer.add_page(pypdf.PdfReader(io.BytesIO(pdf_pages([SHEET, SHEET], design=D))).pages[1])
    out = io.BytesIO()
    writer.write(out)
    r = recover(out.getvalue())
    assert states(r)["Attachment"] == "lost" and states(r)["Page data"] == "found"
    assert r.level == "design" and pdf_carriers(out.getvalue()) == (False, [0], 1)


def test_an_attachment_without_the_page_data():
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(pdf_pages([SHEET], design=D)))
    del writer.pages[0]["/PieceInfo"]
    out = io.BytesIO()
    writer.write(out)
    assert FILE_NAME in pypdf.PdfReader(out).attachments
    r = recover(out.getvalue())
    assert states(r)["Page data"] == "lost" and r.level == "design"


def test_a_scan_of_a_stamped_sheet(stamped):
    import pypdfium2

    page = pypdfium2.PdfDocument(stamped[1])[0].render(scale=200 / 72).to_pil().convert("L")
    out = io.BytesIO()
    page.save(out, "JPEG", quality=70)
    r = recover(out.getvalue())
    assert r.kind == "picture" and r.level == "id" and r.source is None
    assert "https://files.example.com/level-1" in r.advice
    r = recover(out.getvalue(), known={"other": OTHER, "mine": D})
    assert r.source.name == "mine" and r.source.by == "id" and [k.name for k in r.known] == ["mine"]


def test_dxf_parts_copied_to_another_drawing_still_name_the_design():
    new = ezdxf.new("R2018")
    xref.load_modelspace(ezdxf.read(io.StringIO(to_dxf(SHEET, design=D).decode())), new)
    text = io.StringIO()
    new.write(text)
    r = recover(text.getvalue().encode(), known={"mine": D})
    assert states(r)["Design record"] == "lost" and r.level == "parts"
    assert r.source.model == D
    assert ("name", "FP-A1") in next(p for p in r.parts if p.kind == "device").data


def test_a_bare_dxf_is_matched_by_its_names():
    bare = strip_design(to_dxf(SHEET, design=D), parts=True)
    r = recover(bare, known={"other": OTHER, "mine": D, "rack": cross_connect(D).racks[0]})
    assert r.level == "drawing" and r.source is None and not r.ids
    assert [(k.name, k.by, k.share) for k in r.known] == [("mine", "names", 1.0),
                                                          ("other", "names", 0.5)]  # fmt: skip
    assert "100% of the names in mine" in r.advice
    assert "takeoff" in recover(bare).advice
    longer = design("Level 1", "FP-A1-X")  # FP-A1 is on the sheet, FP-A1-X isn't
    assert recover(bare, known={"longer": longer}).known[0].share == 0.5


def test_an_svg_and_a_picture_with_nothing():
    r = recover(strip_design(svg_file(SHEET, design=D)))
    assert r.level == "parts" and r.layers and "named" in r.advice
    assert ("name", "FP-A1") in next(p for p in r.parts if p.kind == "device").data
    out = io.BytesIO()
    Image.new("L", (300, 200), 255).save(out, "PNG")
    r = recover(out.getvalue())
    assert r.level == "picture" and "drawn again" in r.advice
    png = png_file(SHEET, dpi=50, design=D)
    assert recover(png).level == "design" and states(recover(png))["Text field"] == "found"


def test_a_damaged_or_edited_design_is_said():
    svg = svg_file(SHEET, design=D)
    r = recover(svg.replace(b'"Level 1"', b'"Level 2"'))
    assert states(r)["Metadata"] == "damaged" and r.level == "parts"
    r = recover(svg.replace(b"FP-A1</text>", b"FP-B9</text>"))
    assert "changed after it went in" in r.advice


def test_the_report_reads_as_text_and_levels_are_known(stamped):
    text = str(recover(stamped[1]))
    assert "Attachment" in text and text.splitlines()[-1].startswith("The whole design opens")
    assert recover(stamped[1]).level in LEVELS


def test_files_it_cannot_read():
    for data in (b"hello", b"%PDF-1.7 cut", b"<svg", b"  0\nSECTION\nnope"):
        with pytest.raises(EmbedError):
            recover(data)


def test_designs_in_a_folder_with_their_versions(tmp_path):
    p = versions.save(package.package("L1", D), "For permit", date="2026-12-01")
    p = p.replace(move(D, "FP-A2", 30))
    (tmp_path / "sub").mkdir()
    package.save(p, tmp_path / "sub" / "l1.ict")
    serialize.save(OTHER, tmp_path / "other.json")
    (tmp_path / "junk.json").write_text("{}")
    (tmp_path / "bad.ict").write_bytes(b"no")
    found = designs_in(tmp_path)
    whole = "sub/l1.ict, version For permit"
    part = f"{whole} (design.ict.json)"
    assert set(found) == {"other.json", "sub/l1.ict", whole, part}
    issued = recover(to_dxf(SHEET, design=D), known=found).source
    assert issued.name == part and issued.model == D
    with pytest.raises(EmbedError, match="There is no"):
        designs_in(tmp_path / "none")


def test_from_the_command_line(tmp_path):
    def run(*argv):
        out, err = io.StringIO(), io.StringIO()
        return main(["design", *map(str, argv)], out, err), out.getvalue(), err.getvalue()

    f, known = tmp_path / "a.dxf", tmp_path / "designs"
    known.mkdir()
    serialize.save(D, known / "mine.json")
    f.write_bytes(strip_design(to_dxf(SHEET, design=D)))
    code, out, _ = run(f, "--recover")
    assert code == FAIL and "Look for ict-" in out
    code, out, _ = run(f, "--known", known, "--json")
    said = json.loads(out)
    assert code == PASS and said["known"] == [{"name": "mine.json", "by": "id", "share": 1.0}]
    assert said["level"] == "parts" and any(p["data"].get("name") == "FP-A1" for p in said["parts"])
    code, out, _ = run(f, "--known", known, "--known", known / "mine.json")
    assert code == PASS and "designs" in out
    assert run(f, "--recover", "--strip", tmp_path / "b.dxf")[0] == USAGE
    assert run(f, "--known", tmp_path / "none")[0] == USAGE


def test_a_signed_svg_still_opens_and_strips():
    """C2PA content credentials put their manifest first in the same ``<metadata>``."""
    svg = svg_file(SHEET, design=D).decode()
    signed = svg.replace("<svg ", '<svg xmlns:c2pa="http://c2pa.org/manifest" ', 1)
    start = 'data-encoding="json">'
    signed = signed.replace(start, start + "<c2pa:manifest>AAAA</c2pa:manifest>", 1)
    assert "c2pa:manifest>AAAA" in signed
    back = read_design(signed)
    assert back.design == D and back.matches is True
    bare = strip_design(signed)
    assert read_design(bare) is None and b"FP-A1 1-2 to" not in bare
