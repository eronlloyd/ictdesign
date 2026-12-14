"""One table model for every schedule (#419): typed columns with units, records, grouped rows,
splits that repeat their group heading, and CSV."""

import pytest

from ictdesign.draw import Drawing, to_svg
from ictdesign.draw.shapes import Rect, Text
from ictdesign.draw.sheets import Column, Heading, SheetError, Table

ROOMS = [
    Column("Room", 20, key="name"),
    Column("Type", 30, key="type"),
    Column("Seats", 14, "end", key="seats"),
    Column("Occupant load", 22, "end", unit="people", key="occupant_load"),
    Column("Displays", 16, "end", key="displays"),
    Column("Area", 16, "end", unit="m²", key="area_m2", format=".1f"),
]


def _rooms():
    return Table.from_records("Room schedule", ROOMS, [
        {"name": "2.101", "type": "Huddle", "seats": 4, "occupant_load": 6, "displays": 1,
         "area_m2": 12.04},
        {"name": "2.102", "type": "Boardroom", "seats": 16, "occupant_load": 22, "displays": 2,
         "area_m2": 48.0},
    ])  # fmt: skip


def test_records_by_key_and_format_with_units_in_the_heading():
    t = _rooms()
    assert t.rows[0] == ("2.101", "Huddle", "4", "6", "1", "12.0")
    assert [c.label for c in t.columns][3:] == ["Occupant load (people)", "Displays", "Area (m²)"]
    assert t.csv().splitlines() == [
        "Room,Type,Seats,Occupant load (people),Displays,Area (m²)",
        "2.101,Huddle,4,6,1,12.0",
        "2.102,Boardroom,16,22,2,48.0",
    ]


def test_cells_print_none_blank_and_booleans_as_yes():
    c = Column("Rated", 10, key="rated")
    assert (c.cell(None), c.cell(True), c.cell(False), c.cell(2.50)) == ("", "yes", "", "2.5")


def test_a_column_without_a_key_cannot_read_records():
    with pytest.raises(SheetError, match="needs a key"):
        Table.from_records("x", [Column("Room", 20)], [{"Room": "1"}])


SETS = [Column("Qty", 10, "end", key="qty"), Column("Item", 60, key="item"),
        Column("Finish", 15, key="finish")]  # fmt: skip


def _sets(n=8):
    records = []
    for s in range(1, 4):
        records.append(Heading(f"Set 0{s}"))
        records += [{"qty": 3, "item": f"Hinge {i}", "finish": "652"} for i in range(n)]
    return Table.from_records("Hardware sets", SETS, records)


def test_csv_puts_each_row_under_its_group():
    lines = _sets(1).csv().splitlines()
    assert lines[0] == "Group,Qty,Item,Finish"
    assert lines[1:] == ["Set 01,3,Hinge 0,652", "Set 02,3,Hinge 0,652", "Set 03,3,Hinge 0,652"]


def test_a_split_repeats_the_group_heading_and_leaves_no_heading_alone():
    t = _sets()
    parts = t.split(t.height() / 2)
    assert len(parts) > 1
    for p in parts:
        assert not isinstance(p.rows[-1], Heading)  # never a heading at the foot of a table
    for nxt in parts[1:]:
        assert isinstance(nxt.rows[0], Heading)  # its group's heading, continued, or a new one
    assert any(r.text.endswith("(continued)") for p in parts for r in p.rows
               if isinstance(r, Heading))  # fmt: skip
    rows = [r for p in parts for r in p.rows if not isinstance(r, Heading)]
    assert len(rows) == 24 and all(p.height() <= t.height() / 2 + 1e-6 for p in parts)


def test_headings_draw_across_the_table_and_column_rules_skip_them():
    shapes = _sets(1).draw(0, 0)
    texts = [s.text for s in shapes if isinstance(s, Text)]
    assert "Set 02" in texts and "QTY" in texts
    bands = [s for s in shapes if isinstance(s, Rect) and s.fill == "#f3f2ee"]
    assert len(bands) == 3 and all(b.w == pytest.approx(85) for b in bands)
    assert to_svg(Drawing().add(*shapes)).startswith("<svg")
