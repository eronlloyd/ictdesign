"""IFC models of a telecom room: the pure model (ifc.model, ifc.mapping) and the IFC files
written through IfcOpenShell (ifc.write), checked with IfcOpenShell's own validation."""

import doctest

import pytest

from ictdesign.ifc import mapping, model
from ictdesign.ifc.mapping import ENUMERATIONS, resolve
from ictdesign.ifc.model import IfcModelError, ifc_model
from ictdesign.spaces.floor import Pathway

from .ifc_room import needs_ifc, room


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
    assert count["IfcCableCarrierSegment"] == 5  # 2 + 1 runway runs, 2 conduit lengths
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
        g = to_ifc(*_goldens().layout(), schema=schema, issued="2026-12-13")  # has conduit
        seen = 0
        for ps in [*f.by_type("IfcPropertySet"), *g.by_type("IfcPropertySet")]:
            if not ps.Name.startswith("Pset_"):
                continue
            t = templates.get_by_name(ps.Name)
            assert t is not None, ps.Name
            props = {p.Name: p for p in t.HasPropertyTemplates}
            for v in ps.HasProperties:
                assert v.Name in props, (ps.Name, v.Name)
                if props[v.Name].TemplateType == "P_ENUMERATEDVALUE":  # PSE001
                    want_enum = props[v.Name].Enumerators
                    assert v.is_a("IfcPropertyEnumeratedValue"), (ps.Name, v.Name)
                    assert v.EnumerationReference.Name == want_enum.Name
                    assert [e.wrappedValue for e in v.EnumerationReference.EnumerationValues] == [
                        e.wrappedValue for e in want_enum.EnumerationValues
                    ]
                    seen += 1
                    continue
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
    write_ifc(*room()[:1], path, plant=room()[1])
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


def test_the_model_view_draws_the_room():
    from ictdesign.draw import Polygon, Polyline, to_svg
    from ictdesign.ifc import view

    assert doctest.testmod(view).failed == 0
    d = view.model_view(ifc_model(*room()))
    fills = {s.fill for s in d.items if isinstance(s, Polygon) and s.fill}
    assert len(fills) > 10  # faces shaded by the way they face
    cables = [s for s in d.items if isinstance(s, Polyline)]
    assert cables and to_svg(d) == to_svg(view.model_view(ifc_model(*room())))


def _goldens():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).parents[1] / "scripts" / "ifc_goldens.py"
    spec = importlib.util.spec_from_file_location("ifc_goldens", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_segments_carry_their_fill_and_load():
    g = _goldens()
    m = ifc_model(*g.layout())
    fills = {e.name: dict(ps) for e in m.elements for n, ps in e.psets if n == "ICT_PathwayFill"}
    assert fills == {"Runway, run 1.1": {
        "CableCount": ("IfcInteger", 2), "Fill": ("IfcRatioMeasure", 0.0079),
        "FillLimit": ("IfcRatioMeasure", 0.5), "Basis": ("IfcLabel", "TIA-569 / BICSI practice"),
        "Passes": ("IfcBoolean", True), "CableLoad": ("IfcMassPerLengthMeasure", 0.119),
        "WorkingLoad": ("IfcMassPerLengthMeasure", 74.408),
        "SupportSpan": ("IfcPositiveLengthMeasure", 1524.0)}}  # fmt: skip


@needs_ifc
@pytest.mark.parametrize("name", ["pathways-ifc4x3.ifc", "pathways-ifc4.ifc"])
def test_the_writer_matches_its_golden_files(name):
    """``python scripts/ifc_goldens.py`` rewrites them; review the change like code."""
    g = _goldens()
    golden = (g.FOLDER / name).read_text(encoding="utf-8")
    assert g.masked(g.text(g.SCHEMAS[name])) == g.masked(golden)
    assert "ictdesign.dev <version>" in g.masked(golden)
    import ifcopenshell
    import ifcopenshell.validate

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(ifcopenshell.file.from_string(golden), log, express_rules=True)
    assert log.statements == []


def _edges_by_position(points, faces):
    used = {}
    for outer, holes in faces:
        for loop in (outer, *holes):
            ids = [tuple(points[i]) for i in loop]
            for a, b in zip(ids, [*ids[1:], ids[0]], strict=True):
                used[a, b] = used.get((a, b), 0) + 1
    return used


def test_closed_face_sets_are_watertight():
    """buildingSMART rule GEM001: a face set marked Closed uses each edge once each way."""
    from ictdesign.ifc.write import _closed, _mesh

    g = _goldens()
    shells = [geo for e in ifc_model(*g.layout()).elements for geo in e.geometry
              if geo.kind != "disk"]  # fmt: skip
    assert shells
    for geo in shells:
        points, faces = _mesh(geo)
        used = _edges_by_position(points, faces)
        assert all(a != b for a, b in used)  # no point repeated in a row
        assert _closed(points, faces) == all(
            n == 1 and used.get((b, a)) == 1 for (a, b), n in used.items()
        )
        assert _closed(points, faces), geo.kind
    # a mesh with a point repeated in a row, or an open one, is not Closed
    square = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)]
    assert not _closed(square, [([0, 1, 2, 3], [])])
    assert not _closed([*square, (1, 1, 0)], [([0, 1, 4, 2, 3], []), ([3, 2, 1, 0], [])])


def test_fitting_walls_are_as_high_as_the_rails_and_waterfalls_curve_down():
    import dataclasses as dc

    from ictdesign.pathways.components import WATERFALL_LIP_MM

    g = _goldens()
    lay = g.layout()[0]
    lay.pathways[:2] = [dc.replace(w, product="generic:ladder-12x4")  # ladder tray
                        for w in lay.pathways[:2]]  # fmt: skip
    m = ifc_model(lay)
    tee = next(e for e in m.elements if e.ifc_class == "IfcCableCarrierFitting"
               and e.name.startswith("Tee"))  # fmt: skip
    walls = [geo for geo in tee.geometry[1:] if geo.kind == "prism"]
    assert walls and {geo.dz for geo in walls} == {101.6}
    fall = next(e for e in m.elements if e.name.startswith("Waterfall"))
    (sheet,) = fall.geometry
    assert sheet.kind == "mesh"
    xs, zs = [p[0] for p in sheet.points], [p[2] for p in sheet.points]
    assert min(xs) == 0.0 and max(xs) == WATERFALL_LIP_MM
    assert max(zs) == 0.0 and min(zs) == -WATERFALL_LIP_MM
    assert len(set(zs)) > 10  # a curve, not a box


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_files_follow_the_buildingsmart_rules_on_types_and_deprecations(schema):
    """OJT001: a typed occurrence leaves PredefinedType to its type; IFC102: no values IFC 4.3
    deprecates; QTY001: standard quantity sets are base quantities."""
    from ictdesign.ifc.write import to_ifc

    f = to_ifc(*room(), schema=schema, issued="2026-12-13")
    for rel in f.by_type("IfcRelDefinesByType"):
        if (rel.RelatingType.PredefinedType or "NOTDEFINED") != "NOTDEFINED":
            assert {getattr(o, "PredefinedType", None) for o in rel.RelatedObjects} == {None}
    for q in f.by_type("IfcElementQuantity"):
        assert q.MethodOfMeasurement == ("BaseQuantities" if q.Name.startswith("Qto_") else None)
    fittings = {e.PredefinedType for e in f.by_type("IfcCableCarrierFittingType")}
    (story,) = f.by_type("IfcBuildingStorey")
    if schema == "IFC4X3_ADD2":
        assert fittings <= {"BEND", "CONNECTOR", "JUNCTION", "TRANSITION", "USERDEFINED"}
        assert story.Elevation is None
        assert {s.PredefinedType for s in f.by_type("IfcSpace")} <= {"SPACE", None}
        proxies = f.by_type("IfcBuildingElementProxy")
        assert proxies and {(p.PredefinedType, p.ObjectType) for p in proxies} == {
            ("USERDEFINED", "KEEPOUT")
        }
    else:
        assert story.Elevation is not None


@needs_ifc
def test_racks_and_cables_carry_their_phase():
    """A rack's and a cable's status become the IFC phase in Status of their Pset_*Common."""
    import dataclasses as dc

    import ifcopenshell.util.element

    from ictdesign.ifc.model import PHASES
    from ictdesign.ifc.write import to_ifc

    lay, plant = room()
    lay.racks[0] = dc.replace(lay.racks[0], status="deprecated")
    plant.cables[0] = dc.replace(plant.cables[0], status="planned")
    f = to_ifc(lay, plant, issued="2026-12-13")
    phases = {}
    for e in [*f.by_type("IfcFurniture"), *f.by_type("IfcCableSegment")]:
        psets = ifcopenshell.util.element.get_psets(e, psets_only=True)
        common = {"IfcFurniture": "Pset_FurnitureTypeCommon",
                  "IfcCableSegment": "Pset_CableSegmentTypeCommon"}[e.is_a()]  # fmt: skip
        ict = psets["ICT_Rack" if e.is_a("IfcFurniture") else "ICT_Cable"]["Status"]
        (phase,) = psets[common]["Status"]  # an enumerated value: a list of one
        assert phase == PHASES[ict]
        phases.setdefault(e.is_a(), set()).add(phase)
    assert phases == {"IfcFurniture": {"DEMOLISH", "NEW"},
                      "IfcCableSegment": {"NEW", "EXISTING"}}  # fmt: skip


def test_a_concave_face_faces_the_way_its_winding_says():
    """A vertical bend's side wall is a concave ring whose first three corners turn against
    the ring as a whole; the 3D view still finds which way it faces, so the wall is drawn."""
    import math

    from ictdesign.ifc.view import _normal

    # a band round a quarter arc in the x-z plane, starting along its inside (concave) arc
    inner = [(math.cos(a) * 300, 0.0, math.sin(a) * 300) for a in (0.0, 0.4, 0.8, 1.2, 1.5708)]
    outer = [(math.cos(a) * 400, 0.0, math.sin(a) * 400) for a in (1.5708, 1.2, 0.8, 0.4, 0.0)]
    ring = inner + outer
    (x0, _, z0), (x1, _, z1), (x2, _, z2) = ring[:3]
    first_three = (z1 - z0) * (x2 - x0) - (x1 - x0) * (z2 - z0)
    nx, ny, nz = _normal(ring)
    assert first_three < 0 < ny, "the first corners turn against the ring; Newell's does not"
    assert nx == nz == 0


def test_vertical_bends_are_drawn_solid_in_the_3d_view():
    from dataclasses import replace

    from ictdesign.draw import Polygon
    from ictdesign.ifc.model import ifc_model
    from ictdesign.ifc.view import model_view
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    lay = Layout(Floor("TR", rect(0, 0, 8000, 5000), ceiling_mm=3600))
    lay.pathways += [
        Pathway("Upper", ((500, 1000), (5000, 1000)), 304.8, 3400, product="generic:ladder-12x4"),
        Pathway("Lower", ((5000, 1000), (7500, 1000)), 304.8, 2400, product="generic:ladder-12x4"),
    ]
    m = ifc_model(lay)
    bend = next(e for e in m.elements if e.key.endswith(":top"))
    d = model_view(replace(m, elements=[bend]), azimuth_deg=10, elevation_deg=15, labels=False)
    walls = [s for s in d.items if isinstance(s, Polygon) and len(s.points) > 8]
    assert walls, "the bend's side walls (rings of many points) are drawn"
