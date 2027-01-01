"""The notice on every drawing of a planned hall, and a word for each part of its file (I1 to I4 of
the test catalog of #994)."""

import io
import json
import re
from importlib import resources

import pypdf
import pytest

from ictdesign.cli import main
from ictdesign.conventions import glossary
from ictdesign.draw import Drawing, Rect, Text
from ictdesign.draw.parts import leaf_shapes
from ictdesign.planning.floor.hall_file import example_texts
from ictdesign.refsheets.layout import LICENSE_URL, credited, notice

MORE = """
[power]
rack_systems = {"GPU*" = "dgx-gb200"}
it_kw = {"*" = 10}
[[buildout.phase]]
pods = [1, 2]
[[buildout.phase]]
rest = true
[doors]
[[doors.door]]
name = "Way in"
use = ["check-in", "equipment"]
[[doors.door]]
name = "*"
use = ["emergency"]
[security]
people = 40
[structure]
"""
# The word for each table of a hall's file that names a part of a hall
WORDS = {
    "room": "hall", "pods": "pod", "assembly": "cable-assembly", "cable": "cable-assembly",
    "fabric_maps": "fabric", "scenario": "scenario", "cabinet": "cabinet", "trays": "row-tray",
    "containment": "closed-aisle", "doors": "door-swing", "equipment": "equipment-door",
    "grid": "floor-grid", "area": "reserved-area", "distribution": "mda", "racking": "racking",
    "ceiling": "structural-ceiling", "raised_floor": "raised-floor", "underfloor": "pathway",
    "buildout": "phase", "power": "busway", "service": "coolant-pipe", "way_in": "way-in",
    "joint": "expansion-joint", "block": "block", "block_rule": "block",
}  # fmt: skip
# And those that say how to plan, draw or check it
HOW = {
    "format", "schema", "extends", "leave_out", "name", "rules", "security", "structure",
    "cameras", "wireless", "lights", "sheets", "search", "template", "confirmed",
}  # fmt: skip


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """Everything the command writes for the example hall, with more of it planned."""
    folder = tmp_path_factory.mktemp("hall")
    text, rules = example_texts()
    (folder / "hall.toml").write_text(text + MORE, encoding="utf-8")
    (folder / "rules.toml").write_text(rules, encoding="utf-8")
    out = folder / "out"
    code = main(["hall-plan", str(folder / "hall.toml"), "-o", str(out), "--assemblies",
                 "--handoff", "--sheets", "--quiet"], out=io.StringIO())  # fmt: skip
    assert code == 0
    return out


def test_i1_every_drawing_shows_the_notice_once_and_has_it_in_its_metadata(files):
    drawn = sorted(files.glob("*.svg"))
    assert {"layout-1.svg", "layout-1-overhead.svg", "layout-1-power.svg", "layout-1-phases.svg",
            "layout-1-doors.svg", "layout-1-loads.svg"} <= {f.name for f in drawn}  # fmt: skip
    for f in drawn:
        text = f.read_text(encoding="utf-8")
        data = re.search("<metadata>.*?</metadata>", text, re.S)
        assert data and notice() in data[0] and LICENSE_URL in data[0], f.name
        assert text.replace(data[0], "").count(notice()) == 1, f.name


def test_i1_every_pdf_has_it_on_each_page_and_in_its_metadata(files):
    made = sorted(files.glob("*.pdf"))
    assert len(made) == 3
    for f in made:
        pdf = pypdf.PdfReader(f)
        assert notice() in " ".join(str(v) for v in pdf.metadata.values()), f.name
        for page in pdf.pages:
            assert page.extract_text().count(notice()) == 1, f.name


def test_i2_the_drawing_itself_stays_as_it_is():
    d = Drawing(title="Hall 1").add(Rect(0, 0, 4000, 1000)).fit(100)
    before = (d.view, list(d.items), dict(d.about))
    out = credited(d)
    assert (d.view, d.items, d.about) == before
    assert out.items[:-1] == d.items and out.about["title"] == "Hall 1"
    last = out.items[-1]
    x0, y0, x1, y1 = Drawing(items=[last]).bounds()
    x, y, wide, tall = out.view
    assert y0 >= d.view[1] + d.view[3]  # under what the drawing framed, and inside the new frame
    assert x0 >= x and x1 <= x + wide and y1 <= y + tall
    assert len(credited(out).items) == len(out.items)  # a second time adds nothing


def test_i2_a_drawing_that_shows_it_gets_no_second_one():
    d = Drawing().add(Text(0, 0, notice(), 3)).fit()
    shown = [s for s, _ in leaf_shapes(credited(d).items) if isinstance(s, Text)]
    assert len(shown) == 1 and credited(d).about["rights"] == notice()


def test_i3_circulation_and_pathway_are_told_apart():
    words = {t.slug: t for t in glossary()}
    moves, carries = words["circulation"], words["pathway"]
    assert all(w in moves.means for w in ("people", "equipment", "aisles", "corridors", "door"))
    assert "pathway" in moves.not_ and "irculation" in carries.not_ and "cables" in carries.means


def test_i3_the_terms_sheet_has_both(files):
    first = pypdf.PdfReader(files / "layout-1-handoff.pdf").pages[0].extract_text()
    assert "circulation" in first and "pathway" in first


def test_i4_every_part_of_a_halls_file_has_one_word():
    schema = json.loads((resources.files("ictdesign") / "schemas/hall-layout-1.schema.json")
                        .read_text(encoding="utf-8"))  # fmt: skip
    tables = set(schema["properties"])
    assert not WORDS.keys() & HOW
    assert tables == WORDS.keys() | HOW, "give a new table's word here and in the glossary"
    slugs = [t.slug for t in glossary()]
    names = [t.term for t in glossary()]
    assert len(set(slugs)) == len(slugs) and len(set(names)) == len(names)
    assert set(WORDS.values()) <= set(slugs)
    new = {t.slug: t for t in glossary()}
    assert all(new[s].means and new[s].not_ for s in ("block", "phase", "fabric", "scenario"))
