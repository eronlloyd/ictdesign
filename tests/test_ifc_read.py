"""Reading IFC files back (ifc.read): the library's own files come back as the layout and plant
they were written from, and write again to the same bytes; any file reads as an IfcModel."""

import dataclasses as dc
import doctest

import pytest

from ictdesign.ifc import read
from ictdesign.ifc.guid import global_id
from ictdesign.ifc.model import Geometry, ifc_model

from .ifc_room import needs_ifc, room

ISSUED = "2026-12-13"


@needs_ifc
def test_doctests():
    assert doctest.testmod(read).failed == 0


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_library_s_own_file_writes_back_to_the_same_bytes(schema, tmp_path):
    from ictdesign.ifc.write import write_ifc

    first = tmp_path / "room.ifc"
    write_ifc(*room()[:1], first, plant=room()[1], schema=schema, issued=ISSUED)
    layout, plant = read.layout_from_ifc(first)
    again = tmp_path / "again" / "room.ifc"
    again.parent.mkdir()
    write_ifc(layout, again, plant=plant, schema=schema, issued=ISSUED)
    assert again.read_bytes() == first.read_bytes()


@needs_ifc
def test_what_comes_back():
    from ictdesign.ifc.write import to_ifc

    lay, plant = room()
    back, bplant = read.to_layout(read.from_ifc(to_ifc(lay, plant, issued=ISSUED)))
    assert back.name == "Telecom room"
    fl = back.floor
    assert (fl.name, fl.code, fl.ceiling_mm, fl.elevation_mm) == ("TR 1.01", "1TR", 3200, 0)
    assert [(k.name, k.kind, set(k.outline)) for k in fl.keepouts] == [
        ("Column C3", "column", {(5500, 0), (6000, 0), (6000, 500), (5500, 500)})
    ]
    assert [(s.kind, s.name, s.ceiling_mm) for s in back.spaces] == [
        ("telecommunications-room", "TR-1", None)
    ]
    assert back.pathways == lay.pathways
    assert [(p.rack.name, p.x_mm, p.y_mm, p.facing, p.space.name) for p in back.racks] == [
        (p.rack.name, p.x_mm, p.y_mm, p.facing, p.space.name) for p in lay.racks
    ]
    assert [d.device_type for p in back.racks for d in p.rack.devices] == [
        d.device_type for p in lay.racks for d in p.rack.devices
    ]  # the custom switch too
    assert [(c.label, c.cable_type, c.a_terminations, c.b_terminations)
            for c in bplant.cables] == [(c.label, c.cable_type, c.a_terminations,
                                         c.b_terminations) for c in plant.cables]  # fmt: skip


def _expected(m):
    """The model as the reader gives it back: keys become GlobalIds, solids meshes."""
    from ictdesign.ifc.write import _mesh, _with_id

    def k(key):
        return f"ifc:{global_id(key)}" if key else ""

    def geo(g):
        if g.kind == "disk":
            return g
        pts, faces = _mesh(g)
        return Geometry("mesh", points=tuple(tuple(round(float(c), 6) + 0.0 for c in p)
                                             for p in pts),
                        faces=tuple((tuple(o), tuple(tuple(h) for h in hs))
                                    for o, hs in faces))  # fmt: skip

    def el(e, spatial=False):
        return dc.replace(e, key=k(e.key), type_key=k(e.type_key), parent=k(e.parent),
                          space=k(e.space), systems=tuple(map(k, e.systems)),
                          assigned_to=tuple(map(k, e.assigned_to)),
                          supports=tuple(map(k, e.supports)), tag="" if spatial else e.tag,
                          geometry=tuple(geo(g) for g in e.geometry),
                          psets=tuple((n, p) for n, p in _with_id(e.key, e.psets) if p),
                          ports=tuple(dc.replace(p, key=k(p.key)) for p in e.ports))  # fmt: skip

    types = [dc.replace(t, key=k(t.key), geometry=tuple(geo(g) for g in t.geometry),
                        psets=tuple((n, p) for n, p in t.psets if p)) for t in m.types]  # fmt: skip
    return ([el(e, True) for e in m.spaces], types, [el(e) for e in m.elements],
            [dc.replace(s, key=k(s.key)) for s in m.systems],
            [(k(a), k(b)) for a, b in m.connections])  # fmt: skip


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_model_reads_back_as_it_was_written(schema):
    from ictdesign.ifc.write import model_to_ifc

    m = ifc_model(*room(), schema=schema)
    r = read.from_ifc(model_to_ifc(m, issued=ISSUED))
    assert (r.schema, r.project, r.site, r.building, r.story, r.elevation_mm) == (
        schema,
        m.project,
        m.site,
        m.building,
        m.story,
        m.elevation_mm,
    )
    assert r.story_key == f"ifc:{global_id(m.story_key)}"
    assert r.story_psets == m.story_psets
    spaces, types, elements, systems, connections = _expected(m)
    assert r.spaces == spaces
    assert r.types == types
    assert r.elements == elements
    assert r.systems == systems
    assert r.connections == connections


@needs_ifc
def test_a_model_read_from_a_file_writes_back_with_its_global_ids():
    import ifcopenshell.validate

    from ictdesign.ifc.write import model_to_ifc, to_ifc

    f = to_ifc(*room(), issued=ISSUED)
    g = model_to_ifc(read.from_ifc(f), issued=ISSUED)
    for cls in ("IfcElement", "IfcSpace", "IfcDistributionPort", "IfcTypeProduct",
                "IfcDistributionSystem"):  # fmt: skip
        assert {e.GlobalId for e in g.by_type(cls)} == {e.GlobalId for e in f.by_type(cls)}, cls
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(g, log, express_rules=True)
    assert log.statements == []


def _foreign():
    """A small file another tool might write: meters, an extruded tray, no ICT_ sets."""
    import ifcopenshell
    import ifcopenshell.guid

    f = ifcopenshell.file(schema="IFC4")

    def gid():
        return ifcopenshell.guid.compress("0" * 31 + str(len(f.by_type("IfcRoot")) % 10))

    def place(rel, xyz):
        return f.create_entity("IfcLocalPlacement", rel, f.create_entity(
            "IfcAxis2Placement3D", f.create_entity("IfcCartesianPoint", xyz)))  # fmt: skip

    m = f.create_entity("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")
    ctx = f.create_entity("IfcGeometricRepresentationContext", None, "Model", 3, 1e-5,
                          f.create_entity("IfcAxis2Placement3D",
                                          f.create_entity("IfcCartesianPoint",
                                                          (0.0, 0.0, 0.0))))  # fmt: skip
    project = f.create_entity(
        "IfcProject",
        gid(),
        Name="Other",
        RepresentationContexts=[ctx],
        UnitsInContext=f.create_entity("IfcUnitAssignment", [m]),
    )
    site_pl = place(None, (0.0, 0.0, 0.0))
    site = f.create_entity("IfcSite", gid(), Name="S", ObjectPlacement=site_pl)
    bldg = f.create_entity(
        "IfcBuilding", gid(), Name="B", ObjectPlacement=place(site_pl, (0.0, 0.0, 0.0))
    )
    story_pl = place(bldg.ObjectPlacement, (0.0, 0.0, 3.0))
    story = f.create_entity(
        "IfcBuildingStorey", gid(), Name="Level 2", ObjectPlacement=story_pl, Elevation=3.0
    )
    profile = f.create_entity("IfcRectangleProfileDef", "AREA", None, None, 0.3, 0.1)
    solid = f.create_entity(
        "IfcExtrudedAreaSolid", profile, None, f.create_entity("IfcDirection", (0.0, 0.0, 1.0)), 2.0
    )
    body = f.create_entity("IfcShapeRepresentation", ctx, "Body", "SweptSolid", [solid])
    tray = f.create_entity("IfcCableCarrierSegment", gid(), Name="Tray 1",
                           ObjectPlacement=place(story_pl, (1.5, 2.0, 2.4)),
                           Representation=f.create_entity("IfcProductDefinitionShape", None,
                                                          None, [body]),
                           PredefinedType="CABLETRAYSEGMENT")  # fmt: skip
    width = f.create_entity(
        "IfcPropertySingleValue",
        "Width",
        None,
        f.create_entity("IfcPositiveLengthMeasure", 0.3),
        None,
    )
    pset = f.create_entity("IfcPropertySet", gid(), Name="Other_Tray", HasProperties=[width])
    f.create_entity(
        "IfcRelDefinesByProperties", gid(), RelatedObjects=[tray], RelatingPropertyDefinition=pset
    )
    f.create_entity("IfcRelAggregates", gid(), RelatingObject=project, RelatedObjects=[site])
    f.create_entity("IfcRelAggregates", gid(), RelatingObject=site, RelatedObjects=[bldg])
    f.create_entity("IfcRelAggregates", gid(), RelatingObject=bldg, RelatedObjects=[story])
    f.create_entity(
        "IfcRelContainedInSpatialStructure", gid(), RelatedElements=[tray], RelatingStructure=story
    )
    return f


@needs_ifc
def test_a_file_from_another_tool_reads_in_millimeters():
    m = read.from_ifc(_foreign())
    assert (m.schema, m.project, m.story, m.elevation_mm) == ("IFC4", "Other", "Level 2", 3000)
    (tray,) = m.elements
    assert (tray.ifc_class, tray.predefined, tray.name) == (
        "IfcCableCarrierSegment",
        "CABLETRAYSEGMENT",
        "Tray 1",
    )
    assert tray.origin == (1500.0, 2000.0, 2400.0)
    assert all(type(v) is float for v in tray.origin + tray.x_axis)  # not numpy's
    assert tray.psets == (("Other_Tray", (("Width", ("IfcPositiveLengthMeasure", 300.0)),)),)
    (g,) = tray.geometry  # the extrusion, in mm: its profile first, then the far end
    assert g.kind == "mesh" and len(g.points) == 8 and len(g.faces) == 6
    assert g.points[:4] == ((-150.0, -50.0, 0.0), (150.0, -50.0, 0.0), (150.0, 50.0, 0.0),
                            (-150.0, 50.0, 0.0))  # fmt: skip
    assert g.points[4] == (-150.0, -50.0, 2000.0)
    layout, plant = read.to_layout(m)
    assert (layout.pathways, layout.racks, plant) == ([], [], None)


@needs_ifc
def test_what_cannot_be_read_is_refused(tmp_path):
    from ictdesign.ifc.write import to_ifc

    with pytest.raises(read.IfcReadError, match="Level 9"):
        read.from_ifc(to_ifc(*room(), issued=ISSUED), story="Level 9")
    bad = tmp_path / "bad.ifc"
    bad.write_text("not an IFC file", encoding="utf-8")
    with pytest.raises(read.IfcReadError, match=r"bad\.ifc"):
        read.read_ifc(bad)
    m = read.from_ifc(to_ifc(*room(), issued=ISSUED))
    m.types = [dc.replace(t, psets=tuple((n, tuple(p for p in ps if p[0] != "Definition"))
                                         for n, ps in t.psets)) for t in m.types]  # fmt: skip
    with pytest.raises(read.IfcReadError, match="switch-48-ports"):
        read.to_layout(m)


def hall():
    """Two rows in a computer room with cold aisle containment and an ICT pathway zone over
    the room."""
    from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, Space, rect
    from ictdesign.spaces.hall import Containment, CoordinationZone
    from ictdesign.spaces.racks import Rack, rack_type

    cab = "generic-cabinet-42u-600x1070"
    lay = Layout(Floor("Hall 1", rect(0, 0, 9000, 7000), ceiling_mm=4200), name="Hall")
    cr = Space("computer-room", "CR-1", rect(0, 0, 9000, 7000))
    lay.spaces.append(cr)
    a, b = RackGroup("a", "Row A"), RackGroup("b", "Row B")
    lay.row([Rack(rack_type(cab), name=f"A{i:02d}") for i in range(1, 4)], (2000, 1500),
            facing="south", group=a, space=cr)  # fmt: skip
    lay.row([Rack(rack_type(cab), name=f"B{i:02d}") for i in range(1, 4)], (2000, 3770),
            facing="north", group=b, space=cr)  # fmt: skip
    lay.pathways.append(Pathway("Tray", ((1500, 3170), (5000, 3170)), elevation_mm=2700,
                                product="generic:ladder-12x4"))  # fmt: skip
    lay.containment.append(Containment("a", "b", "cold", height_mm=2200))
    lay.zones += [CoordinationZone.over(cr, 2600, 3200),
                  CoordinationZone("Sprinkler mains", "sprinkler", 3600, 4000,
                                   rect(0, 6000, 9000, 600))]  # fmt: skip
    return lay


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_containment_and_zones_write_validate_and_read_back(schema):
    import ifcopenshell.validate

    from ictdesign.ifc.write import to_ifc

    f = to_ifc(hall(), schema=schema, issued=ISSUED)
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []
    (proxy,) = [e for e in f.by_type("IfcBuildingElementProxy")
                if e.ObjectType == "AISLECONTAINMENT"]  # fmt: skip
    assert proxy.Name == "Cold aisle containment"
    zones = f.by_type("IfcSpatialZone")
    assert [z.Name for z in zones] == ["CR ICT pathway zone", "Sprinkler mains"]
    assert {z.PredefinedType for z in zones} == (
        {"RESERVATION"} if schema == "IFC4X3_ADD2" else {"USERDEFINED"})  # fmt: skip
    back, _ = read.to_layout(read.from_ifc(f))
    assert [(c.a, c.b, c.kind, c.height_mm) for c in back.containment] == [
        ("a", "b", "cold", 2200.0)
    ]
    assert back.zones[0].parent is back.spaces[0] and back.zones[1].parent is None
    assert to_ifc(back, schema=schema, issued=ISSUED).to_string() == f.to_string()
