"""IFC models of a telecom room: the pure model (ifc.model, ifc.mapping) and the IFC files
written through IfcOpenShell (ifc.write), checked with IfcOpenShell's own validation."""

import doctest
import importlib.util

import pytest

from ictdesign.cabling.connections import Plant
from ictdesign.ifc import mapping, model
from ictdesign.ifc.mapping import ENUMERATIONS, resolve
from ictdesign.ifc.model import IfcModelError, ifc_model
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
from ictdesign.spaces.rackbuild import parse
from ictdesign.spaces.racks import Device, DeviceType, PortTemplate, Role

HAS_IFC = importlib.util.find_spec("ifcopenshell") is not None
needs_ifc = pytest.mark.skipif(not HAS_IFC, reason="needs ifcopenshell")


def room() -> tuple[Layout, Plant]:
    """A telecom room: three cabinets under a runway with a tee, a power conduit, a column,
    panels, switches and a fiber enclosure, and copper cords and a fiber trunk between them."""
    lay = Layout(Floor("TR 1.01", rect(0, 0, 6000, 4500), ceiling_mm=3200, code="1TR",
                       keepouts=[Keepout("Column C3", rect(5500, 0, 500, 500), "column")]),
                 name="Telecom room")  # fmt: skip
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 6000, 4500))
    lay.spaces.append(tr)
    sw = DeviceType("Switch, 48-port, 1U", 1, depth_mm=450, role=Role("network", "Network"),
                    slug="switch-48-ports", front_ports=(PortTemplate("8p8c", 48),))  # fmt: skip
    a = parse("rack A01, generic-cabinet-42u-600x1070\nU42 PP-A01-1, patch-panel-24-1u\n"
              "U41 CM-A01-1, cable-manager-1u\nU40 PP-A01-2, patch-panel-24-1u")  # fmt: skip
    b = parse("rack A02, generic-cabinet-42u-600x1070\nU41 CM-A02-1, cable-manager-1u")
    b.devices += [Device(sw, 42, name="SW-A02-1"), Device(sw, 40, name="SW-A02-2")]
    c = parse("rack A03, generic-cabinet-42u-600x1070\nU42 FE-A03-1, fiber-enclosure-1u\n"
              "U20 SRV-A03-1, server-2u")  # fmt: skip
    lay.row([a, b, c], (1500, 1500), facing="south", space=tr)
    lay.pathways += [
        Pathway("Runway A", ((800, 2035), (5200, 2035)), product="generic:runway-12",
                elevation_mm=2450),
        Pathway("Runway B", ((3000, 2035), (3000, 4200)), product="generic:runway-12",
                elevation_mm=2450),
        Pathway("Feed", ((200, 300), (200, 4200)), product="conduit:emt-27", elevation_mm=2900,
                service="power"),
    ]  # fmt: skip
    plant = Plant.from_racks([p.rack for p in lay.racks])
    for i in range(1, 7):
        plant.connect([("PP-A01-1", "front", str(i))], [("SW-A02-1", "front", str(i))],
                      type="cat6a", label=f"PC-{i:02d}")  # fmt: skip
    plant.connect([("PP-A01-2", "front", "1")], [("PP-A01-1", "front", "24")], type="cat6a",
                  label="PC-LOCAL")  # fmt: skip
    plant.connect([("FE-A03-1", "rear", "MPO 1")], [("PP-A01-2", "rear", "1")], type="mmf-om4",
                  label="TRUNK-1")  # fmt: skip
    return lay, plant


def test_doctests():
    assert doctest.testmod(mapping).failed == 0
    assert doctest.testmod(model).failed == 0


def test_the_model_is_the_same_every_time_and_keys_are_unique():
    a, b = ifc_model(*room()), ifc_model(*room())
    assert a == b
    keys = [e.key for e in a.spaces + a.elements] + [t.key for t in a.types]
    keys += [p.key for e in a.elements for p in e.ports]
    assert len(keys) == len(set(keys))
    ids = [e.global_id for e in a.spaces + a.elements] + [t.global_id for t in a.types]
    assert len(ids) == len(set(ids)) and all(len(g) == 22 for g in ids)


def test_what_the_room_holds():
    m = ifc_model(*room())
    count: dict[str, int] = {}
    for e in m.elements:
        if not e.parent:  # devices and support parts are counted with what holds them
            count[e.ifc_class] = count.get(e.ifc_class, 0) + 1
    assert count["IfcFurniture"] == 3
    assert count["IfcCableSegment"] == 8
    assert count["IfcCableCarrierSegment"] == 4  # 2 + 1 runway runs, 1 conduit
    assert count["IfcCableCarrierFitting"] == 1 + 3  # the tee and a waterfall over each rack
    assert count["IfcElementAssembly"] == 8  # supports: 6 trapezes for the runway, 2 for conduit
    racks = [e for e in m.elements if e.ifc_class == "IfcFurniture"]
    assert [(e.name, e.predefined) for e in racks] == [("A01", "TECHNICALCABINET"),
                                                       ("A02", "TECHNICALCABINET"),
                                                       ("A03", "TECHNICALCABINET")]  # fmt: skip
    panel = m.element("device:PP-A01-1")
    assert (panel.ifc_class, panel.predefined, panel.object_type) == (
        "IfcCommunicationsAppliance",
        "USERDEFINED",
        "PATCHPANEL",
    )
    assert panel.parent == "rack:A01" and len(panel.ports) == 48  # 24 front, 24 rear


def test_cables_connect_device_ports_and_run_in_the_runway():
    m = ifc_model(*room())
    ports = m.ports()
    assert all(a in ports and b in ports for a, b in m.connections)
    trunk = m.element("cable:TRUNK-1")
    assert trunk.predefined == "OPTICALCABLESEGMENT"
    assert ("port:FE-A03-1:rear:MPO 1", "cable:TRUNK-1:port:a1") in m.connections
    assert trunk.assigned_to == ("pathway:Runway A:1:1",)
    local = m.element("cable:PC-LOCAL")
    assert local.assigned_to == ()  # within one cabinet


def test_ifc4_falls_back_to_userdefined():
    m = ifc_model(*room(), schema="IFC4")
    rack = m.element("rack:A01")
    assert (rack.predefined, rack.object_type) == ("USERDEFINED", "TECHNICALCABINET")
    assert m.element("cable:TRUNK-1").predefined == "USERDEFINED"
    assert resolve("IFC4", "IfcCableSegment", "CABLESEGMENT") == ("CABLESEGMENT", "")
    with pytest.raises(IfcModelError):
        ifc_model(*room(), schema="IFC2X3")


def test_duplicate_keys_are_refused():
    lay, plant = room()
    lay.pathways.append(Pathway("Runway A", ((800, 4000), (2000, 4000))))
    with pytest.raises(IfcModelError, match="Runway A"):
        ifc_model(lay, plant)


def test_a_cable_to_an_unknown_port_is_refused():
    lay, plant = room()
    plant.connect([("PP-A01-1", "front", "99")], [("SW-A02-1", "front", "48")], type="cat6a")
    with pytest.raises(IfcModelError, match="not a port"):
        ifc_model(lay, plant)


# --- written through IfcOpenShell -----------------------------------------------------------


@needs_ifc
def test_the_enumerations_are_the_schemas():
    import ifcopenshell.ifcopenshell_wrapper as w

    for schema, classes in ENUMERATIONS.items():
        s = w.schema_by_name(schema)
        for cls, values in classes.items():
            attr = next(a for a in s.declaration_by_name(cls).all_attributes()
                        if a.name() == "PredefinedType")  # fmt: skip
            real = set(attr.type_of_attribute().declared_type().enumeration_items())
            assert set(values) == real - {"USERDEFINED", "NOTDEFINED"}, (schema, cls)


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_files_are_valid_and_byte_identical(schema):
    import ifcopenshell.validate

    from ictdesign.ifc.write import to_ifc

    f = to_ifc(*room(), schema=schema, issued="2026-12-13")
    assert f.to_string() == to_ifc(*room(), schema=schema, issued="2026-12-13").to_string()
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []


@needs_ifc
def test_standard_property_sets_match_their_templates():
    import ifcopenshell.util.pset

    from ictdesign.ifc.write import to_ifc

    for schema, tname in (("IFC4X3_ADD2", "IFC4X3"), ("IFC4", "IFC4")):
        templates = ifcopenshell.util.pset.get_template(tname)
        f = to_ifc(*room(), schema=schema, issued="2026-12-13")
        seen = 0
        for ps in f.by_type("IfcPropertySet"):
            if not ps.Name.startswith("Pset_"):
                continue
            t = templates.get_by_name(ps.Name)
            assert t is not None, ps.Name
            props = {p.Name: p for p in t.HasPropertyTemplates}
            for v in ps.HasProperties:
                assert v.Name in props, (ps.Name, v.Name)
                want = props[v.Name].PrimaryMeasureType
                if want:
                    assert v.NominalValue.is_a() == want, (ps.Name, v.Name)
                seen += 1
        assert seen > 10


@needs_ifc
def test_header_credits_the_library_and_carries_a_notice(monkeypatch, tmp_path):
    from ictdesign import __version__
    from ictdesign.ifc.write import to_ifc, write_ifc

    f = to_ifc(*room(), issued="2026-12-13", notice="© 2026 Example Co.")
    h = f.header
    assert h.file_description.description == ("ViewDefinition [ReferenceView]",
                                              f"Generated by ictdesign.dev {__version__}",
                                              "© 2026 Example Co.")  # fmt: skip
    assert h.file_name.organization == ("ictdesign.dev",)
    assert h.file_name.originating_system == f"ictdesign.dev {__version__}"
    assert h.file_name.time_stamp == "2026-12-13T00:00:00"
    assert f.by_type("IfcProject")[0].Description == "© 2026 Example Co."
    assert not f.by_type("IfcOwnerHistory")
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1765584000")
    path = tmp_path / "room.ifc"
    write_ifc(*room()[:1], path, room()[1])
    text = path.read_text(encoding="utf-8")
    assert "FILE_NAME('room.ifc','2025-12-13T00:00:00'" in text


@needs_ifc
def test_relationships_in_the_file():
    from ictdesign.ifc.write import to_ifc

    f = to_ifc(*room(), issued="2026-12-13")
    by = {r.RelatingObject.Name: [o.Name for o in r.RelatedObjects]
          for r in f.by_type("IfcRelAggregates")}  # fmt: skip
    assert by["A01"] == ["PP-A01-1", "CM-A01-1", "PP-A01-2"]
    contained = f.by_type("IfcRelContainedInSpatialStructure")[0].RelatedElements
    assert not {e.Name for e in contained} & {"PP-A01-1", "Threaded rod"}  # parts are not
    port = next(p for p in f.by_type("IfcDistributionPort") if p.Name == "Rear MPO 1")
    rel = next(r for r in f.by_type("IfcRelConnectsPorts")
               if port in (r.RelatingPort, r.RelatedPort))  # fmt: skip
    other = rel.RelatedPort if rel.RelatingPort == port else rel.RelatingPort
    assert other.Nests[0].RelatingObject.Name == "TRUNK-1"
    systems = {s.Name: s.PredefinedType for s in f.by_type("IfcDistributionSystem")}
    assert systems == {"Telecommunications": "COMMUNICATION", "Electrical": "ELECTRICAL"}
    assert len(f.by_type("IfcRelConnectsPorts")) == len(ifc_model(*room()).connections)


@needs_ifc
def test_ifc4x3_stays_in_the_reference_view():
    from ictdesign.ifc.write import to_ifc

    f = to_ifc(*room(), issued="2026-12-13")
    for cls in ("IfcExtrudedAreaSolid", "IfcRelServicesBuildings", "IfcRelConnectsElements",
                "IfcRelAssignsToProduct", "IfcOwnerHistory"):  # fmt: skip
        assert not f.by_type(cls), cls
    shapes = {i.is_a() for r in f.by_type("IfcShapeRepresentation") for i in r.Items}
    assert shapes <= {"IfcPolygonalFaceSet", "IfcSweptDiskSolid", "IfcMappedItem"}
    refs = f.by_type("IfcRelReferencedInSpatialStructure")
    assert {e.Name for r in refs for e in r.RelatedElements} >= {"Telecommunications"}
    for rel in f.by_type("IfcRelAggregates"):
        parent = rel.RelatingObject
        if not parent.is_a("IfcElement"):
            continue
        for part in rel.RelatedObjects:
            assert part.ObjectPlacement.PlacementRelTo == parent.ObjectPlacement, part.Name
