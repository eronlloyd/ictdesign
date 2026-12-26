"""Modules in IFC: prefab copies as element assemblies, logical ones as groups (#548, phase 6)."""

import pytest

from ictdesign.ifc.model import Group
from ictdesign.modules import Module, SubModule, grid, row, stamp
from ictdesign.modules.ifc import PSET, module_ifc
from ictdesign.spaces.capacity import RackProfile
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")
AI = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, weight_kg=1400, depth_mm=1070)


def skid(prefab: bool = True) -> Module:
    return Module("skid", "Compute skid", (
        *row([Rack(CAB, name=f"R{i}") for i in range(1, 5)], (0, 0), profile=AI),
        Keepout("K", rect(0, 1200, 2400, 300))), size_mm=(2400, 1500), prefab=prefab)  # fmt: skip


def pod() -> Module:
    return Module("pod", "Pod", (
        SubModule(skid(), "S1", 0, 0), SubModule(skid(), "S2", 0, 2000, rotation_deg=180),
        Pathway("TRAY", ((0, 1750), (2400, 1750)), elevation_mm=2400,
                product="generic:runway-12")), size_mm=(2400, 3500))  # fmt: skip


def hall() -> Layout:
    return Layout(Floor("Hall", rect(0, 0, 9000, 5000), ceiling_mm=3000))


def test_prefab_copies_are_assemblies_with_their_parts_aggregated():
    m = module_ifc(hall(), [stamp(skid(), "SKID-1", (500, 500))])
    a = m.element("module:SKID-1")
    assert (a.ifc_class, a.object_type, a.type_key) == ("IfcElementAssembly", "MODULE",
                                                         "module-type:skid")  # fmt: skip
    assert a.origin == (500.0, -500.0, 0.0) and a.x_axis == (1.0, 0.0)
    assert m.elements[0] is a  # placed before the parts placed in it
    assert {e.key for e in m.elements if e.parent == "module:SKID-1"} == {
        "rack:SKID-1/R1", "rack:SKID-1/R2", "rack:SKID-1/R3", "rack:SKID-1/R4",
        "keepout:SKID-1/K"}  # fmt: skip
    [t] = [t for t in m.types if t.key == "module-type:skid"]
    assert t.ifc_class == "IfcElementAssemblyType" and m.groups == []


def test_the_copy_records_its_rollup():
    m = module_ifc(hall(), [stamp(skid(), "SKID-1", (500, 500), rotation_deg=90)])
    [(name, props)] = m.element("module:SKID-1").psets
    props = dict(props)
    assert name == PSET
    assert props["Racks"] == ("IfcInteger", 4)
    assert props["ITLoad"] == ("IfcPowerMeasure", 160000.0)
    assert props["HeatToLiquid"] == ("IfcPowerMeasure", 120000.0)  # 75 % of 160 kW
    assert props["Weight"] == ("IfcMassMeasure", 5600.0)
    assert props["Rotation"] == ("IfcPlaneAngleMeasure", 90.0)
    assert m.element("module:SKID-1").x_axis == (0.0, 1.0)  # x turned to north


def test_logical_copies_are_groups_and_nest():
    m = module_ifc(hall(), grid(pod(), 1, 2, start=(500, 500), pitch_mm=(3500, 0),
                                names="POD-{n}"))  # fmt: skip
    groups = {g.key: g for g in m.groups if g.object_type == "MODULE"}
    assert list(groups) == ["module:POD-1", "module:POD-2"]
    g = groups["module:POD-1"]
    assert isinstance(g, Group) and g.object_type == "MODULE"
    assert g.members[:2] == ("module:POD-1/S1", "module:POD-1/S2")
    assert all(k.startswith("pathway:POD-1/TRAY") for k in g.members[2:]) and g.members[2:]
    sub = m.element("module:POD-1/S2")
    assert sub.parent == "" and sub.ifc_class == "IfcElementAssembly"
    assert m.element("rack:POD-1/S2/R1").parent == "module:POD-1/S2"
    # a logical module of racks: the racks are assigned, not aggregated
    flat = module_ifc(hall(), [stamp(skid(prefab=False), "ROW-1")])
    assert flat.groups[0].members[0] == "rack:ROW-1/R1"
    assert flat.element("rack:ROW-1/R1").parent == ""


def test_a_prefab_inside_a_prefab_nests_its_assembly():
    outer = Module("block", "Block", (SubModule(skid(), "S1", 0, 0),), size_mm=(2400, 1500),
                   prefab=True)  # fmt: skip
    m = module_ifc(hall(), [stamp(outer, "B-1")])
    assert m.element("module:B-1/S1").parent == "module:B-1"
    assert m.element("rack:B-1/S1/R1").parent == "module:B-1/S1"


def test_same_copies_same_global_ids_and_layout_untouched():
    floor = hall()
    a = module_ifc(floor, [stamp(skid(), "SKID-1")])
    b = module_ifc(floor, [stamp(skid(), "SKID-1")])
    assert floor.racks == []
    assert [e.global_id for e in a.elements] == [e.global_id for e in b.elements]


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_written_file_is_valid_and_reads_back(schema):
    validate = pytest.importorskip("ifcopenshell.validate")

    from ictdesign.ifc.write import model_to_ifc

    m = module_ifc(hall(), grid(pod(), 1, 2, start=(500, 500), pitch_mm=(3500, 0),
                                names="POD-{n}"), schema=schema)  # fmt: skip
    f = model_to_ifc(m, issued="2026-12-15")
    log = validate.json_logger()
    validate.validate(f, log, express_rules=True)
    assert log.statements == []
    groups = {g.Name: g for g in f.by_type("IfcGroup") if g.is_a() == "IfcGroup"}
    assert len(groups["POD-1"].IsGroupedBy[0].RelatedObjects) == len(
        next(g for g in m.groups if g.key == "module:POD-1").members
    )
    s2 = next(a for a in f.by_type("IfcElementAssembly") if a.Name == "POD-2/S2")
    assert len(s2.IsDecomposedBy[0].RelatedObjects) == 5  # four racks and the keepout
    assert s2.IsTypedBy[0].RelatingType.Name == "Compute skid"
