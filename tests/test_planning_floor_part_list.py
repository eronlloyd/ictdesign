"""One id for each part of a hall in its drawings, IFC model, NetBox records and bill (#942)."""

import csv
from collections import Counter
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.write import model_to_ifc
from ictdesign.pathways.services import RowService, over_row
from ictdesign.pathways.trapezes import fit_trapezes
from ictdesign.planning.floor.hall_netbox import hall_netbox, import_tables
from ictdesign.planning.floor.part_list import check_ids, ids_in, part_list, part_rows
from ictdesign.planning.floor.quantities import quantities
from ictdesign.serialize import dumps
from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, Space, floor_plan, rect
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

CABINET = rack_type("generic-cabinet-42u-600x1070")


@pytest.fixture(scope="module")
def hall():
    """A pod with a row of three cabinets, two trays side by side over it and a busway."""
    out = Layout(Floor("Hall 1", rect(0, 0, 9000, 6000), ceiling_mm=4000))
    pod = Space("eda", "Pod 1", rect(1000, 1000, 6000, 4000))
    out.spaces.append(pod)
    switch = Device(device_type("switch-48-1u"), 40, name="SW-1")
    racks = [Rack(CABINET, [switch] if n == 1 else [], name=f"A-0{n}") for n in (1, 2, 3)]
    out.row(racks, (2000, 2000), group=RackGroup("row-1", "Row 1"), space=pod)
    for name, y in (("Row 1 tray", 2200), ("Row 1 power tray", 2650)):
        out.pathways.append(Pathway(name, ((1500, y), (5000, y)), elevation_mm=2700))
    return over_row(out, "Row 1", [RowService("ac-busway", 800, 3100, "track-400a")])


def test_every_output_has_the_same_ids(hall):
    model = ids_in(ifc_model(hall, hung=[t for t, _ in fit_trapezes(hall)]))
    assert len(model) == len(set(model))
    drawn, netbox, listed = (ids_in(x) for x in (floor_plan(hall), hall_netbox(hall, "hq"),
                                                 part_list(hall)))  # fmt: skip
    for shown in (drawn, netbox, listed):
        assert check_ids(shown, model) == []
    named = {"rack:A-01", "rack:A-02", "rack:A-03", "space:Pod 1", "rack-group:Row 1"}
    assert named | {"device:SW-1"} == set(netbox) and named <= set(drawn)
    assert "device:SW-1" in {*listed} & {*model}


@pytest.mark.parametrize("share", [False, True])
def test_supports_have_one_id_however_they_are_hung(hall, share):
    hung = [t for t, _ in fit_trapezes(hall, share=share)]
    model = ids_in(ifc_model(hall, hung=hung))
    listed = ids_in(part_list(hall, share=share))
    assert check_ids(listed, model) == []
    assert any(k.startswith("trapeze:") for k in listed) == share
    assert share or set(ids_in(ifc_model(hall))) <= set(model)


def test_the_file_says_each_id_once(hall):
    pytest.importorskip("ifcopenshell")
    m = ifc_model(hall)
    f = model_to_ifc(m)
    assert Counter(ids_in(f)) == Counter(ids_in(m))
    [rack] = [e for e in f.by_type("IfcFurniture") if e.Name == "A-01"]
    said = [r.RelatingPropertyDefinition for r in rack.IsDefinedBy
            if r.is_a("IfcRelDefinesByProperties")]  # fmt: skip
    [own] = [s for s in said if s.Name == "ICT_Id"]
    assert own.HasProperties[0].NominalValue.wrappedValue == "rack:A-01"


def test_a_model_read_and_written_again_keeps_its_ids(hall):
    pytest.importorskip("ifcopenshell")
    from ictdesign.ifc.read import from_ifc

    m = ifc_model(hall)
    again = model_to_ifc(from_ifc(model_to_ifc(m)))
    assert set(ids_in(again)) == set(ids_in(replace(m, groups=[])))  # rows and runs aren't read


@pytest.mark.parametrize("share", [False, True])
def test_the_list_adds_up_to_the_bill(hall, share):
    bill, listed = Counter(), Counter()
    for x in quantities(hall, share=share).lines:
        bill[x.section, x.part, x.unit] += x.quantity
    for x in part_list(hall, share=share):
        listed[x.section, x.part, x.unit] += x.quantity
    assert dict(listed) == pytest.approx(dict(bill), abs=0.05)
    assert any(part.startswith("busway:") for _, part, _ in listed)


def test_netbox_imports_the_id_of_a_row_by_its_own_name(hall):
    tables = import_tables(hall_netbox(hall, "hq"))
    head, row = tables["5-rack-groups.csv"]
    said = dict(zip(head, row, strict=True))
    assert said["name"] == "Hall 1 Row 1" and said["cf_part_id"] == "rack-group:Row 1"
    fields = {r[0]: r[3] for r in tables["1-custom-fields.csv"]}
    assert fields["part_id"] == "dcim.location,dcim.rackgroup,dcim.rack,dcim.device"


def test_ids_of_another_issue_are_found(hall):
    model = ids_in(ifc_model(hall))
    renamed = replace(hall, racks=[replace(p, rack=replace(p.rack, name=f"{p.rack.name}-B"))
                                   for p in hall.racks])  # fmt: skip
    gone = check_ids(ids_in(floor_plan(renamed)), model)
    assert {(p.kind, p.refs[0]) for p in gone} == {
        ("unknown-id", f"rack:A-0{n}-B") for n in (1, 2, 3)}  # fmt: skip
    [twice] = check_ids(["rack:A-01"], [*model, "rack:A-01"])
    assert twice.kind == "repeated-id" and "2 parts" in twice.message


def test_hall_bom_writes_the_list(hall, tmp_path, capsys):
    (tmp_path / "layout.json").write_text(dumps(hall))
    out = tmp_path / "parts.csv"
    assert main(["hall-bom", str(tmp_path / "layout.json"), "--parts", str(out)]) == 0
    assert f"Written: {out}" in capsys.readouterr().out
    rows = list(csv.DictReader(out.open(newline="")))
    assert len(rows) == len(part_rows(part_list(hall))) - 1
    assert rows[0]["id"] == "rack:A-01" and rows[0]["part"] == "generic-cabinet-42u-600x1070"


def test_a_sheet_sets_pdf_lists_the_ids_of_the_parts_it_shows():
    pytest.importorskip("pypdf")
    pytest.importorskip("reportlab")
    from ictdesign.draw import Drawing, Meta, Rect
    from ictdesign.draw.pdf import pdf_pages

    page = Drawing(view=(0, 0, 100, 60), units="mm").add(
        Rect(5, 5, 20, 20, meta=Meta("rack:A-01", "rack")),
        Rect(40, 5, 20, 20, meta=Meta("rack:A-02", "rack")))  # fmt: skip
    pdf = pdf_pages([page, page], part_map=True)
    assert ids_in(pdf) == ids_in(page) == ["rack:A-01", "rack:A-02"]
    assert [p.kind for p in check_ids(ids_in(pdf), ["rack:A-01"])] == ["unknown-id"]
    assert ids_in(pdf_pages([page])) == []
