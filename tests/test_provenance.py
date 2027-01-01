"""The design's id in every kind of output (#942)."""

import csv
import io

import pytest

from ictdesign.design import Design
from ictdesign.draw import Drawing
from ictdesign.draw.sheets import Project, Sheet, SheetSet
from ictdesign.draw.stamp import DesignStamp, StampError
from ictdesign.draw.svg import svg_file
from ictdesign.provenance import designs_of, stamped

OLD, NEW = Design("Level 1"), Design("Level 1, changed")
LABEL = DesignStamp.of(OLD).label
TEXT = 'Id,Tag,Note\noutlet:1,1,"a, b"\noutlet:2,2,\n'
DATA = {"racks": [{"name": "A"}], "vlans": [{"name": "Voice"}]}


def test_outputs_of_one_design_say_the_same_and_another_design_does_not():
    outputs = (TEXT, DATA, Drawing())
    assert {tuple(designs_of(stamped(o, OLD))) for o in outputs} == {(LABEL,)}
    assert all(designs_of(stamped(o, NEW)) != [LABEL] for o in outputs)
    assert [designs_of(o) for o in outputs] == [[], [], []]
    assert all(designs_of(stamped(stamped(o, NEW), OLD)) == [LABEL] for o in outputs)


def test_csv_keeps_its_columns_and_adds_one():
    rows = list(csv.DictReader(io.StringIO(stamped(TEXT, DesignStamp.of(OLD)))))
    assert rows[0] == {"Id": "outlet:1", "Tag": "1", "Note": "a, b", "Design": LABEL}
    for other in ("", "\n", "<svg></svg>"):
        with pytest.raises(StampError, match="heading row"):
            stamped(other, OLD)
    with pytest.raises(StampError, match="not list"):
        stamped([1], OLD)


def test_netbox_objects_get_the_id_beside_their_part():
    made = stamped(DATA, OLD)
    assert made["racks"][0]["custom_fields"] == {"part_id": "rack:A", "design_id": LABEL}
    assert made["vlans"] == DATA["vlans"] and "custom_fields" not in DATA["racks"][0]
    assert [(f["name"], f["object_types"]) for f in made["custom_fields"]] == [
        ("design_id", ["dcim.rack"]), ("part_id", ["dcim.rack"])]  # fmt: skip
    assert stamped({"vlans": DATA["vlans"]}, OLD) == {"vlans": DATA["vlans"]}


def test_files_are_read_by_path_and_by_content(tmp_path):
    svg = svg_file(stamped(Drawing(title="Plan"), OLD))
    assert f"<dc:identifier>{LABEL}</dc:identifier>".encode() in svg
    (tmp_path / "a.svg").write_bytes(svg)
    (tmp_path / "a.csv").write_text(stamped(TEXT, OLD), encoding="utf-8")
    found = [designs_of(x) for x in (svg, svg.decode(), tmp_path / "a.svg", tmp_path / "a.csv",
                                     str(tmp_path / "a.csv"))]  # fmt: skip
    assert found == [[LABEL]] * 5


def test_a_pdf_says_it_in_its_keywords():
    pytest.importorskip("reportlab")
    pytest.importorskip("zxingcpp")
    from ictdesign.draw.pdf import pdf_file, pdf_pages

    page = stamped(Drawing(title="Plan"), OLD)
    assert designs_of(pdf_file(page)) == designs_of(pdf_pages([page, page])) == [LABEL]
    both = pdf_pages([page, stamped(Drawing(), NEW)], keywords=("CC BY 4.0",))
    assert designs_of(both) == [LABEL, DesignStamp.of(NEW).label]
    assert designs_of(pdf_pages([Drawing()])) == []


def test_a_stamped_set_says_it_on_each_page_and_an_unstamped_one_does_not():
    sheets = [Sheet("T-101", "Plan")]
    pages = SheetSet(Project("P"), sheets, stamp=DesignStamp.of(OLD)).pages()
    assert [designs_of(p) for p in pages] == [[LABEL]] * len(pages)
    assert all("identifier" not in p.about for p in SheetSet(Project("P"), sheets).pages())
