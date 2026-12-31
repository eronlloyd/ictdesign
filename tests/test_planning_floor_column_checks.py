"""What a room's columns are in the way of, in a layout however it was made (Z6 and Z7, #994)."""

import io
import json

import pytest

from ictdesign.cli import main
from ictdesign.pathways.services import RowService, over_row
from ictdesign.planning.floor.brief_blocks import BriefBlock
from ictdesign.planning.floor.column_checks import ColumnHit, check_columns
from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
from ictdesign.planning.floor.hall_file import example, load
from ictdesign.planning.floor.hall_results import finish
from ictdesign.planning.floor.overhead import check_overhead
from ictdesign.planning.floor.search import search
from ictdesign.serialize import dumps
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, RackGroup, rect
from ictdesign.spaces.racks import Rack, rack_type

CABINET = rack_type("generic-cabinet-42u-600x1070")


def hall(*columns, size=(9000, 9000)):
    every = [Keepout(name, rect(x, y, 400, 400), "column") for name, x, y in columns]
    return Layout(Floor("Hall", rect(0, 0, *size), every, ceiling_mm=4000))


def row(layout, name, x, y, facing, n=6, grouped=True):
    layout.row([Rack(CABINET, name=f"{name}{i}") for i in range(1, n + 1)], (x, y), facing=facing,
               group=RackGroup(name, f"Row {name}") if grouped else None)  # fmt: skip


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main([*map(str, argv)], out=out, err=err, stdin=io.StringIO())
    return code, out.getvalue(), err.getvalue()


def two_rows(grouped=True):
    """Row A from y 1000 to 2070, and row B from 4070: an aisle of 2000 mm with C2 in it."""
    room = hall(("C1", 1500, 1900), ("C2", 3000, 2670), ("C3", 7000, 3000))
    row(room, "A", 1000, 1000, "south", grouped=grouped)
    row(room, "B", 1000, 4070, "north", grouped=grouped)
    return room


def test_z6_a_cabinet_on_a_column_and_an_aisle_too_narrow_beside_one():
    room = two_rows()
    # C1 (1500 to 1900, 1900 to 2300) is 100 mm into A1 (to 1600) and 170 mm deep; A2 is over it
    assert check_columns(room) == [
        ColumnHit("column C1", "A1", "cabinet", 100),
        ColumnHit("column C1", "A2", "cabinet", 170),
        ColumnHit("column C2", "The aisle between Row A and Row B", "aisle", 1000, 1200),
    ]
    assert [str(h) for h in check_columns(room)] == [
        "A1 stands 100 mm into column C1.",
        "A2 stands 170 mm into column C1.",
        "The aisle between Row A and Row B has 1,000 mm beside column C2: keep 1,200 mm.",
    ]


def test_z6_the_way_to_keep_is_the_rules_or_the_callers():
    room = two_rows()
    assert [h.kind for h in check_columns(room, beside_column_mm=1000)] == ["cabinet", "cabinet"]
    aisles = [h for h in check_columns(room, beside_column_mm=1800) if h.kind == "aisle"]
    # C1 leaves 4070 - 2300 = 1770 mm
    assert [(h.column, h.distance_mm) for h in aisles] == [("column C1", 1770), ("column C2", 1000)]


def test_z6_rows_need_no_names():
    aisle = check_columns(two_rows(grouped=False))[-1]
    assert (aisle.what, aisle.distance_mm) == (
        "The aisle between the row of A1 and the row of B1", 1000)  # fmt: skip


def test_z6_rows_that_run_the_other_way():
    room = hall(("C2", 2670, 3000))
    row(room, "A", 1000, 1000, "east")
    row(room, "B", 4070, 1000, "west")
    assert [(h.kind, h.distance_mm) for h in check_columns(room)] == [("aisle", 1000)]


def test_z6_a_tray_and_a_pipe_that_run_into_a_column():
    room = hall(("C1", 5000, 3000), ("C2", 8000, 100))
    row(room, "A", 1000, 1000, "south")
    # 300 mm wide about y = 3300: from 3150 to 3450, and C1 is from 3000 to 3400
    tray = Pathway("Cross tray", ((1000, 3300), (8000, 3300)), width_mm=300,
                   elevation_mm=3000)  # fmt: skip
    room.pathways.append(tray)
    assert check_columns(room) == [ColumnHit("column C1", "Cross tray", "pathway", 250)]
    assert str(check_columns(room)[0]) == "Cross tray runs 250 mm into column C1."
    # the pipe's middle is 740 mm behind the fronts (y = 2670), and it is 114.3 mm across
    piped = hall(("C1", 2000, 1700))
    row(piped, "A", 1000, 1600, "south")
    piped = over_row(piped, "Row A", [RowService("coolant-supply", 740, 2500, "dn100")])
    pipe = [h for h in check_columns(piped) if h.kind == "pathway"]
    assert [(h.what, round(h.distance_mm, 1)) for h in pipe] == [("Row A coolant supply", 114.3)]


def test_z6_the_command_reads_a_folder_or_one_layout(tmp_path):
    (tmp_path / "drawn.json").write_text(dumps(two_rows()))
    for given in (tmp_path, tmp_path / "drawn.json"):
        code, out, _ = run("hall-check", given, "--columns")
        assert code == 1
        assert out.splitlines() == [
            "drawn.json, 3 columns:", *(f"- {h}" for h in check_columns(two_rows()))]  # fmt: skip
    code, out, _ = run("hall-check", tmp_path, "--columns", "--json")
    found = json.loads(out)["layouts"][0]
    assert (found["columns"], [p["distance_mm"] for p in found["problems"]]) == (
        3,
        [100, 170, 1000],
    )
    code, _, err = run("hall-check", tmp_path, "--columns", "--building", "x.ifc")
    assert (code, "leave --building" in err) == (2, True)


def test_z6_the_command_reads_a_model(tmp_path):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc import ifc_model
    from ictdesign.ifc.write import model_to_ifc

    path = tmp_path / "drawn.ifc"
    path.write_text(model_to_ifc(ifc_model(two_rows())).to_string())
    code, out, _ = run("hall-check", path, "--columns")
    assert (code, out.splitlines()[0]) == (1, "drawn.ifc, 3 columns:")
    assert "A2 stands 170 mm into column C1." in out
    assert "has 1,000 mm beside column C2: keep 1,200 mm." in out


# --- Z7 -------------------------------------------------------------------------------------------


def columns(layout):
    return {k.name for k in layout.floor.keepouts if k.kind == "column"}


def the_halls(tmp_path):
    yield example()
    blocks = (BriefBlock("GPU", "dgx-gb200", count=1), BriefBlock("Helios", "amd-helios"))
    for n, more in enumerate(({}, {"blocks": blocks})):
        brief = HallBrief(45_000, 32_000, doors=(BriefDoor("west", 800), BriefDoor("east", 29_000)),
                          column_rows=2, column_bay_mm=11_000, **more)  # fmt: skip
        yield load(brief.write(tmp_path / f"{n}")[0])


def test_z7_layouts_of_the_engine_have_nothing_in_the_way(tmp_path):
    for hall_ in the_halls(tmp_path):
        rules = hall_.ruleset()
        found = search(**hall_.request(rules))
        assert found.designs
        for made in finish(hall_, found.designs, rules):
            assert columns(made.layout)
            hits = check_columns(made.layout, rules=rules)
            # Busways are laid over the rows once they stand, so one may meet a column. The plan
            # says so itself, and this check finds the same ones.
            busways = [h for h in hits if " busway " in h.what]
            assert [h for h in hits if h not in busways] == []
            said = [p.message for p in check_overhead(made.layout) if " runs into " in p.message]
            assert {f"{h.what} runs into {h.column.removeprefix('column ')}." for h in busways} == {
                m for m in said if m.split(" runs into ")[1].rstrip(".") in columns(made.layout)
                and not m.startswith("Trapeze")}  # fmt: skip


def test_z7_a_tighter_rule_finds_the_columns_the_engine_stood_rows_by():
    hall_ = example()
    rules = hall_.ruleset()
    made = finish(hall_, search(**hall_.request(rules)).designs[:1], rules)[0]
    assert {h.kind for h in check_columns(made.layout, beside_column_mm=5000)} == {"aisle"}
