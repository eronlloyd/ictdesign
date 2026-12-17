"""The outside plant of a site as an IFC model (#670)."""

import pytest

from ictdesign.cabling.osp import Closure, Placement
from ictdesign.ifc.model import IfcModelError
from ictdesign.ifc.osp import POLE_DIAMETER_MM, osp_model, osp_to_ifc
from ictdesign.pathways.aerial import Span
from ictdesign.pathways.structures import Guy, Pole, Structure
from ictdesign.pathways.underground import DuctRoute
from ictdesign.spaces.site import Site

from .ifc_room import needs_ifc


def _site() -> Site:
    site = Site("Campus", crs="EPSG:2272", origin_m=(2690000.0, 230000.0))
    site.structures += [
        Structure("MH-1", 0, 0, "mh-4x6x7-h20", "roadway"),
        Structure("HH-2", 100000, 0, "handhole-30x48x36-t22", grade_mm=200),
        Structure("PED-1", 0, 30000, "pedestal-10x10x36"),
    ]
    site.poles += [
        Pole("P-1", 105000, 0, 12.2, guys=(Guy(7.0, 4.0, 180),)),
        Pole("P-2", 150000, 0, 12.2),
    ]
    site.pathways += [
        DuctRoute(
            "D-1",
            ((0, 0), (100000, 0)),
            a="MH-1",
            b="HH-2",
            ducts=4,
            rows=2,
            elevation_mm=-760,
            profile=((50, -300),),
        ),
        DuctRoute("D-2", ((100000, 0), (105000, 0)), a="HH-2", b="P-1", elevation_mm=-610),
        Span("S-1", ((105000, 0), (150000, 0)), a="P-1", b="P-2", heights_m=(7.0, 7.0)),
    ]
    site.cables.append(Placement("F-1", "loose-tube-144", ("D-1", "D-2", "S-1")))
    site.closures.append(Closure("SC-1", "HH-2"))
    return site


def _classes(m):
    return {e.key: (e.ifc_class, e.predefined, e.object_type) for e in m.elements}


def test_classes_per_schema():
    new = _classes(osp_model(_site()))
    assert new["structure:MH-1"] == ("IfcDistributionChamberElement", "MANHOLE", "")
    assert new["structure:HH-2"][1] == "INSPECTIONCHAMBER"
    assert new["structure:PED-1"][:2] == ("IfcJunctionBox", "DATA")
    assert new["pole:P-1"] == ("IfcMember", "POST", "")
    assert new["pole:P-1/guy:1"] == ("IfcMember", "STRUCTURALCABLE", "GUY")
    assert new["span:S-1"] == ("IfcCableCarrierSegment", "CATENARYWIRE", "CATENARYWIRE")
    assert new["duct:D-1:B2"][:2] == ("IfcCableCarrierSegment", "CONDUITSEGMENT")
    assert new["cable:F-1"][:2] == ("IfcCableSegment", "OPTICALCABLESEGMENT")
    old = _classes(osp_model(_site(), schema="IFC4"))
    assert old["pole:P-1/guy:1"] == ("IfcMember", "USERDEFINED", "GUY")
    assert old["span:S-1"][1:] == ("USERDEFINED", "CATENARYWIRE")
    assert old["cable:F-1"][1:] == ("USERDEFINED", "OPTICALCABLESEGMENT")


def test_ducts_follow_the_profile_and_formation():
    m = osp_model(_site())
    a1, b1 = m.element("duct:D-1:A1"), m.element("duct:D-1:B1")
    (g,) = a1.geometry
    zs = [p[2] for p in g.path]
    assert len(g.path) == 3 and zs[1] < zs[0]  # dips 300 mm at 50 m
    assert zs[0] - zs[1] == pytest.approx(300)
    assert b1.geometry[0].path[0][2] < zs[0]  # row B below row A
    assert a1.geometry[0].path[0][1] != m.element("duct:D-1:A2").geometry[0].path[0][1]


def test_strand_sags_between_its_poles_and_the_cable_runs_through_everything():
    m = osp_model(_site())
    path = m.element("span:S-1").geometry[0].path
    assert path[0][2] == pytest.approx(7000) and path[-1][2] == pytest.approx(7000)
    assert min(p[2] for p in path) < 7000 - 100
    cable = m.element("cable:F-1")
    assert cable.assigned_to == ("duct:D-1:A1", "duct:D-2:A1", "span:S-1")
    cp = cable.geometry[0].path
    assert cp[0][0] == pytest.approx(0) and cp[-1][0] == pytest.approx(150000)
    pole = m.element("pole:P-1").geometry[0]
    assert pole.radius == POLE_DIAMETER_MM / 2 and pole.path[0][2] < 0 < pole.path[1][2]


def test_site_properties_and_name_clash():
    m = osp_model(_site())
    assert m.building == "" and dict(m.story_psets[0][1])["Crs"] == ("IfcLabel", "EPSG:2272")
    site = _site()
    site.closures.append(Closure("MH-1", "HH-2"))
    with pytest.raises(IfcModelError, match="MH-1 names a"):
        osp_model(site)
    with pytest.raises(IfcModelError, match="Schema is one of"):
        osp_model(_site(), schema="IFC2X3")


@needs_ifc
@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_file_validates_and_stands_on_the_site(schema):
    import ifcopenshell.validate

    f = osp_to_ifc(_site(), schema=schema, issued="2026-12-16T00:00:00")
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []
    assert [r.RelatingStructure.is_a() for r in f.by_type("IfcRelContainedInSpatialStructure")] == [
        "IfcSite"
    ]
    assert not f.by_type("IfcBuilding") and len(f.by_type("IfcJunctionBox")) == 2
    again = osp_to_ifc(_site(), schema=schema, issued="2026-12-16T00:00:00")
    assert f.to_string() == again.to_string()


def test_model_view_labels_structures_and_poles_at_site_scale():
    from ictdesign.ifc.view import model_view

    d = model_view(osp_model(_site()))
    labels = {i.text: i.size for i in d.items if type(i).__name__ == "Text"}
    site = _site()
    assert {s.tag for s in site.structures} | {p.tag for p in site.poles} <= set(labels)
    assert all(size > 140.0 for size in labels.values())


@needs_ifc
def test_a_site_model_reads_back_from_the_site():
    from ictdesign.ifc.read import from_ifc

    m = osp_model(_site())
    back = from_ifc(osp_to_ifc(_site(), issued="2026-12-16T00:00:00"))
    assert (back.site, back.building, back.story) == ("Campus", "", "")
    assert [(e.ifc_class, e.predefined, e.name) for e in back.elements] == [
        (e.ifc_class, e.predefined, e.name) for e in m.elements
    ]
    mh = next(e for e in back.elements if e.name == "HH-2")
    assert mh.origin == (100000.0, 0.0, 200.0)
