"""Floor layouts and saved versions carried by a drawing (``draw.embed``, ``versions``)."""

import base64
import json
from dataclasses import replace

import pytest

from ictdesign import api, cli, package, serialize, versions
from ictdesign.design import Design, add_rack, cross_connect, move, place
from ictdesign.draw.dxf import read_parts, to_dxf
from ictdesign.draw.embed import EmbedError, mask, read_design, record_id, strip_design
from ictdesign.draw.pdf import pdf_file
from ictdesign.draw.png import png_file
from ictdesign.draw.recover import designs_in, recover
from ictdesign.draw.stamp import DesignStamp, design_id
from ictdesign.draw.svg import svg_file
from ictdesign.routing.tray_records import example, layout_of
from ictdesign.spaces.floor import floor_plan

FLOOR = layout_of(example())
RACKS = place(add_rack(Design("Level 1"), "A", "generic-4-post-42u"), "A",
              "fiber-enclosure-1u", 40, name="FP-A1")  # fmt: skip
SHEET = cross_connect(RACKS).drawing()
WRITERS = {
    "svg": svg_file,
    "pdf": pdf_file,
    "dxf": to_dxf,
    "png": lambda d, **k: png_file(d, width_px=800, **k),
}


def kept(*models):
    """A package with an issue C01, by a named person."""
    p = package.package("Level 1", *(models or (RACKS, FLOOR)))
    return versions.save(p, "C01", purpose="For construction", date="2026-12-10", by="Sam")


@pytest.mark.parametrize("kind", WRITERS)
def test_a_floor_layout_reads_back(kind):
    back = read_design(WRITERS[kind](floor_plan(FLOOR), design=FLOOR))
    assert back.design == FLOOR and back.matches and back.version is None
    assert floor_plan(back.design) == floor_plan(FLOOR)


@pytest.mark.parametrize("kind", WRITERS)
def test_a_drawing_says_which_issue_it_shows(kind):
    p = kept()
    carried = versions.for_drawing(p, "C01")
    back = read_design(WRITERS[kind](SHEET, design=carried))
    issue = versions.find(p, "C01")
    assert back.version == issue and back.matches
    assert back.design == RACKS and back.records == (RACKS, FLOOR, issue)
    assert back.id == issue.id.removeprefix("sha256:")[:12]
    assert back.version.said == "issue C01, for construction, 2026-12-10, by Sam"


def test_every_sheet_of_an_issue_has_the_versions_id():
    p = kept()
    whole, floor = versions.for_drawing(p, "C01"), versions.for_drawing(p, "C01", "layout")
    assert floor == (FLOOR, versions.find(p, "C01"))
    assert record_id(whole) == record_id(floor) == design_id(floor) != record_id(FLOOR)
    assert DesignStamp.of(floor).id == read_design(svg_file(SHEET, design=whole)).id
    assert {t.design for t in read_parts(to_dxf(SHEET, design=floor))} == {record_id(floor)}


def test_a_version_goes_only_with_what_it_holds():
    p = kept()
    issue = versions.find(p, "C01")
    changed = move(RACKS, "FP-A1", 30)
    for wrong in ((changed, issue), (issue,), (RACKS, issue, issue)):
        with pytest.raises(EmbedError, match="for_drawing"):
            svg_file(SHEET, design=wrong)
    with pytest.raises(EmbedError, match="leave the version out"):
        svg_file(SHEET, design=[mask(RACKS, ["FP-A1"]), issue])


def test_for_drawing_refuses_what_is_not_there():
    p = kept(RACKS)
    with pytest.raises(versions.VersionError, match="no layout: it has design"):
        versions.for_drawing(p, "C01", "layout")
    with pytest.raises(versions.VersionError, match="no version"):
        versions.for_drawing(p, "C02")
    photo = versions.save(package.Package("x", {}, {"photo.jpg": b"1"}), "C01")
    with pytest.raises(versions.VersionError, match="no records"):
        versions.for_drawing(photo, "C01")


def test_what_changed_since_the_sheet_was_issued():
    p = kept()
    sheet = pdf_file(SHEET, design=versions.for_drawing(p, "C01"))
    p = p.replace(move(RACKS, "FP-A1", 36))
    said = versions.diff(versions.at(p, read_design(sheet).version.name), p)
    assert [c.message for c in said] == ["FP-A1 moves from U40 to U36 in rack A."]


@pytest.mark.parametrize("kinds", [(), ("layout",)])
def test_a_stripped_sheet_is_tied_to_its_issue(tmp_path, kinds):
    p = kept()
    package.save(p.replace(move(RACKS, "FP-A1", 30)), tmp_path / "l1.ict")
    dxf = strip_design(to_dxf(SHEET, design=versions.for_drawing(p, "C01", *kinds)))
    r = recover(dxf, known=designs_in(tmp_path))
    assert r.source.name == "l1.ict, version C01"
    assert r.source.model == versions.for_drawing(p, "C01")
    whole = recover(svg_file(SHEET, design=versions.for_drawing(p, "C01")))
    assert "as issue C01, for construction" in whole.advice


def test_a_bare_floor_plan_is_guessed_by_its_names():
    bare = strip_design(to_dxf(floor_plan(FLOOR), design=FLOOR), parts=True)
    racks = [replace(r, rack=replace(r.rack, name=f"R-{r.rack.name}")) for r in FLOOR.racks]
    named = replace(FLOOR, racks=racks)
    assert recover(bare, known={"other": named}).known == ()
    drawn = strip_design(to_dxf(floor_plan(named), design=named), parts=True)
    found = recover(drawn, known={"floor": named}).known
    assert [(k.name, k.by) for k in found] == [("floor", "names")]


def run(*argv):
    import io

    out, err = io.StringIO(), io.StringIO()
    return cli.main([str(a) for a in argv], out=out, err=err), out.getvalue(), err.getvalue()


def test_ictutils_says_the_issue_and_opens_it(tmp_path):
    p = kept()
    pdf = tmp_path / "sheet.pdf"
    pdf.write_bytes(pdf_file(SHEET, design=versions.for_drawing(p, "C01")))
    code, out, _ = run("design", pdf, "-o", tmp_path / "back.ict")
    assert code == 0
    assert "  Shows: issue C01, for construction, 2026-12-10, by Sam\n" in out
    assert "  Holds: layout: 20 racks, 6 pathways" in out
    assert package.load(tmp_path / "back.ict").records == versions.at(p, "C01").records
    said = json.loads(run("design", pdf, "--json")[1])["designs"][0]
    assert said["version"]["id"] == versions.find(p, "C01").id
    assert said["version"]["kind"] == "issue" and len(said["records"]) == 2
    pdf.write_bytes(pdf_file(SHEET, design=versions.for_drawing(p, "C01", "layout")))
    assert run("design", pdf, "-o", tmp_path / "floor.json")[0] == 0
    assert serialize.load(tmp_path / "floor.json") == FLOOR


def test_an_agent_is_told_the_issue():
    p = kept(RACKS)
    data = base64.b64encode(pdf_file(SHEET, design=versions.for_drawing(p, "C01"))).decode()
    got = api.design_from_drawing(data)
    assert got["ok"] and got["records"] == []
    assert got["version"]["name"] == "C01" and got["version"]["purpose"] == "For construction"
    assert "version" not in api.design_from_drawing(svg_file(SHEET, design=RACKS).decode())
