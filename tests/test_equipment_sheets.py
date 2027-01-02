"""spaces.equipment_sheets: reading spreadsheets, comparing them with the catalog, deciding."""

import csv
import io
import zipfile
from dataclasses import replace

import pytest

from ictdesign import serialize
from ictdesign.spaces.equipment_sheets import (
    SheetError,
    compare,
    read_decisions,
    read_equipment,
)
from ictdesign.spaces.rack_equipment import equipment
from ictdesign.spaces.racks import DeviceType, device_type

SERVER = device_type("server-2u")  # 2U, 27 kg, 1400 W
SHELF = equipment("power-shelf-72kw")  # 46.2 mm high, no weight


def workbook(rows, *, name="Equipment", dtd="", size=0):
    """A workbook as a spreadsheet saves one: shared strings, stored floats, gaps in the cells."""
    strings, body = [], []
    for n, row in enumerate(rows, 1):
        cells = []
        for col, v in zip("ABCDEFGH", row, strict=False):
            if v is None:
                continue
            if isinstance(v, str):
                strings.append(v)
                cells.append(f'<c r="{col}{n}" t="s"><v>{len(strings) - 1}</v></c>')
            else:
                cells.append(f'<c r="{col}{n}"><v>{v!r}</v></c>')
        body.append(f'<row r="{n}">{"".join(cells)}</row>')
    main = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    files = {
        "xl/workbook.xml": f'{dtd}<workbook {main} xmlns:r="{rel}"><sheets>'
                           f'<sheet name="Notes" sheetId="2" r:id="rId2"/>'
                           f'<sheet name="{name}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels":
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>',
        "xl/sharedStrings.xml": f"<sst {main}>" + "".join(
            f"<si><r><t>{s[:2]}</t></r><r><t>{s[2:]}</t></r></si>" for s in strings) + "</sst>",
        "xl/worksheets/sheet1.xml": f"<worksheet {main}><sheetData>{''.join(body)}</sheetData>"
                                    "</worksheet>",
        "xl/worksheets/sheet2.xml": f"<worksheet {main}><sheetData/></worksheet>",
    }  # fmt: skip
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for path, text in files.items():
            z.writestr(path, text)
        if size:
            z.writestr("xl/media/big", b"\0" * size)
    return out.getvalue()


def test_units_come_from_the_heading_or_the_cell():
    s = read_equipment(
        "Model,Depth [in],Weight_lb,Power,U\nA,30,55.5,1.2 kW,2\nB,750 mm,20 kg,90 W,1"
    )
    a, b = s.items
    assert a.values == {"depth_mm": 762, "weight_kg": 25.174, "load_w": 1200, "height_u": 2}
    assert b.values == {"depth_mm": 750, "weight_kg": 20, "load_w": 90, "height_u": 1}
    assert s.fields == ("depth_mm", "weight_kg", "load_w", "height_u") and not s.problems


def test_a_number_without_a_unit_is_reported_and_left_out():
    s = read_equipment("Model,Weight,Height\nA,25,2\nB,25 stone,2U\n")
    assert [p.kind for p in s.problems] == ["unit", "unit", "unit"]
    assert [i.values for i in s.items] == [{}, {"height_u": 2}]


def test_cells_that_are_no_value():
    s = read_equipment("Model,Qty,Weight (kg)\nA,TBD,n/a\nB,2.5,heavy\nC,3 ea,0\n,,\nTotal,,\n")
    assert [(i.name, i.quantity, i.values) for i in s.items] == [
        ("A", 1, {}), ("B", 1, {}), ("C", 3, {}), ("Total", 1, {})]  # fmt: skip
    assert [(p.refs[0], p.severity) for p in s.problems] == [
        (2, "warning"), (3, "error"), (3, "error"), (4, "error"), (6, "warning")]  # fmt: skip


def test_decimal_commas_of_a_semicolon_file():
    s = read_equipment("Model;Weight (kg);Power (W)\nA;1,234;1.400,5\nB;12,5;1400\n")
    assert [i.values for i in s.items] == [
        {"weight_kg": 1.234},
        {"weight_kg": 12.5, "load_w": 1400},
    ]
    assert read_equipment('Model,Power (W)\nA,"1,400"\n').items[0].values == {"load_w": 1400}


def test_headings():
    s = read_equipment("Project X,,\nas of May,,\nName,Mass loaded,Owner\nA,5,me\n",
                       headings={"Mass loaded": "weight (kg)"})  # fmt: skip
    assert (s.items[0].row, s.items[0].values, s.ignored) == (4, {"weight_kg": 5}, ("Owner",))
    with pytest.raises(SheetError, match="No column is headed"):
        read_equipment("a,b\n1,2\n")
    with pytest.raises(SheetError, match="Two columns give the weight"):
        read_equipment("Name,Weight (kg),Mass (lb)\nA,1,2\n")


def test_a_workbook(tmp_path):
    rows = [["Equipment list"], ["Model", None, "Weight (kg)", "Qty"],
            ["Server, 2U", None, 26.999999999999996, 3], [], ["Box", None, 1e-05, 1]]  # fmt: skip
    path = tmp_path / "list.xlsx"
    path.write_bytes(workbook(rows))
    s = read_equipment(path, sheet="Equipment")
    assert [(i.row, i.name, i.quantity) for i in s.items] == [
        (3, "Server, 2U", 3),
        (5, "Box", 1),
    ]
    assert s.items[0].values == {"weight_kg": 27} and s.name == "list.xlsx"
    assert not compare(s).differences
    with pytest.raises(SheetError, match="No column is headed"):  # the first sheet is empty
        read_equipment(path)
    with pytest.raises(SheetError, match="it has Notes, Equipment"):
        read_equipment(path, sheet="Gear")


@pytest.mark.parametrize("data", [
    b"PK\x03\x04 not a zip", workbook([["Model"]])[:-40], b"\xff\xfe\x00bad",
    workbook([["Model"]], dtd='<!DOCTYPE x [<!ENTITY a "b">]>'),
    workbook([["Model"]], size=65 * 1024 * 1024),
])  # fmt: skip
def test_files_that_are_refused(data):
    with pytest.raises(SheetError):
        read_equipment(data)


def test_a_value_agrees_to_the_digits_it_is_written_with():
    def weights(text):
        return [d.what for d in compare(read_equipment(f"Model,Weight (lb)\nserver-2u,{text}\n"),
                                        [SERVER]).differences]  # fmt: skip

    assert weights("61") == ["differs"]  # 27.7 kg, give or take 0.2
    assert weights("60") == weights("59.5") == weights("59.52") == []
    assert weights("59.4") == ["differs"]


def test_every_kind_of_difference():
    s = read_equipment(
        "Model,Part no,Height (mm),Weight (kg),Power (W)\n"
        "Server 2u,,88,30,\n"  # the name is not the same to the letter: case and marks don't count
        "power-shelf-72kw,,50,45,\n"
        ",SERVER-2U,88,31,1400\n")  # fmt: skip
    c = compare(s, [replace(SERVER, model="Server, 2U"), SHELF])
    assert {(d.slug, d.field): d.what for d in c.differences} == {
        ("server-2u", "weight_kg"): "rows disagree",
        ("power-shelf-72kw", "height_mm"): "differs",
        ("power-shelf-72kw", "weight_kg"): "not in the catalog",
        ("power-shelf-72kw", "load_w"): "in neither"}  # fmt: skip
    assert c.counts() == {"server-2u": 2, "power-shelf-72kw": 1}
    assert [p.severity for p in c.check()] == ["error", "error", "warning", "warning"]
    blank = compare(read_equipment("Model,Power (W)\nserver-2u,\n"), [SERVER])
    assert [d.what for d in blank.differences] == ["not in the sheet"]


def test_rows_of_no_part_and_aliases():
    s = read_equipment("Model,Height (U)\nServer 2 units,2\n")
    c = compare(s)
    assert not c.matched and "server-2u" in " ".join(c.suggestions[2])
    assert "is not in the catalog. The nearest:" in c.check()[0].message
    assert compare(s, aliases={"Server 2 units": "server-2u"}).counts() == {"server-2u": 1}
    with pytest.raises(SheetError, match="which is not in the catalog"):
        compare(s, aliases={"Server 2 units": "nothing"})
    twins = [SERVER, replace(SERVER, slug="other")]  # one name, two parts: neither is taken
    both = compare(read_equipment(f'Model\n"{SERVER.model}"\n'), twins)
    assert both.suggestions[2] == ("server-2u", "other")


def test_quantities_against_a_design():
    c = compare(read_equipment("Model,Qty\nserver-2u,12\n"), design={"server-2u": 10, "ups-2u": 1})
    assert [(d.slug, d.sheet_value, d.catalog_value) for d in c.differences] == [
        ("server-2u", 12, 10), ("ups-2u", 0, 1)]  # fmt: skip


def decisions(c, **choices):
    """The comparison's CSV with a person's decisions, by field, written in."""
    rows = list(csv.DictReader(io.StringIO(c.to_csv())))
    for r in rows:
        r["decision"] = choices.get(r["field"], "")
    out = io.StringIO()
    w = csv.DictWriter(out, rows[0].keys())
    w.writeheader()
    w.writerows(rows)
    return read_decisions(out.getvalue())


def test_decisions_make_the_projects_own_parts():
    s = read_equipment("Model,Height (mm),Weight (kg),Power (W)\n"
                       "server-2u,88,30,900\npower-shelf-72kw,46.2,45,\n=New box,130,8,\n",
                       name="gear.csv")  # fmt: skip
    c = compare(s, [SERVER, SHELF])
    chosen = decisions(c, weight_kg="sheet", load_w="catalog", part="add")
    parts = c.decided(chosen)
    server = parts["server-2u"]
    assert (server.weight_kg, server.maximum_draw) == (30, 1400)
    assert server.source.endswith("weight_kg from gear.csv, row 2.")
    assert parts["power-shelf-72kw"].weight_kg == 45
    new = parts["new-box"]
    assert isinstance(new, DeviceType) and (new.u_height, new.weight_kg) == (3, 8)
    assert new.source == "gear.csv, row 4"
    assert serialize.loads(serialize.dumps(new)) == new
    assert SERVER.weight_kg == 27  # the catalog is as it was
    assert c.undecided(chosen) == [] and len(c.undecided({})) == 4


def test_decisions_that_are_refused():
    c = compare(read_equipment("Model,Height (U),Weight (kg)\nserver-2u,2,30\nserver-2u,2,31\n"
                               "power-shelf-72kw,3,1\nNo height,,4\n"),
                [SERVER, SHELF])  # fmt: skip
    for key, choice, says in (
        (("server-2u", "weight_kg"), "sheet", "no single weight_kg"),
        (("server-2u", "weight_kg"), "add", "decide “sheet” or “catalog”"),
        (("power-shelf-72kw", "height_u"), "sheet", "give its height in mm"),
        (("no-height", "part"), "add", "has no height"),
        (("no-height", "part"), "sheet", "decide “add”"),
        (("server-2u", "depth_mm"), "sheet", "There is no difference in depth_mm"),
    ):
        with pytest.raises(SheetError, match=says):
            c.decided({key: choice})
    with pytest.raises(SheetError, match="not “maybe”"):
        read_decisions("part,field,decision\na,b,maybe\n")
    with pytest.raises(SheetError, match="no column field, decision"):
        read_decisions("part\na\n")


def test_a_formula_in_the_sheet_is_not_written_as_one():
    c = compare(read_equipment('Model\n"=HYPERLINK(""x"")"\n'), [SERVER])
    assert "'=HYPERLINK" in c.to_csv()
