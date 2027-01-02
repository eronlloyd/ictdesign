"""An architect's whole model read, added to and written back: the building's own objects keep
their class, GlobalId, place, openings and containment (#945)."""

import re
from dataclasses import replace

import pytest

from ictdesign.ifc.model import Element, Geometry, added_parts

from .ifc_room import needs_ifc

pytestmark = needs_ifc

SQUARE = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))


def building(schema="IFC4X3_ADD2"):
    """Two stories in meters, on a site that is turned and off the origin: a wall with a door in
    its opening, a slab with a hole, a leaning roof panel, a room with a pump contained in it, a
    pad on the site, a sign on the building and a parapet on the upper story."""
    import ifcopenshell
    import ifcopenshell.api as api

    f = ifcopenshell.file(schema=schema)
    new = f.create_entity

    def root(cls, name, **kw):
        return api.run("root.create_entity", f, ifc_class=cls, name=name, **kw)

    def d(*v):
        return new("IfcDirection", tuple(map(float, v)))

    def put(obj, at, above=None, x=(1, 0, 0), z=(0, 0, 1)):
        place = new("IfcAxis2Placement3D", new("IfcCartesianPoint", tuple(map(float, at))), d(*z),
                    d(*x))  # fmt: skip
        obj.ObjectPlacement = new("IfcLocalPlacement", above and above.ObjectPlacement, place)

    project = root("IfcProject", "Hut")
    api.run("unit.assign_unit", f, units=[new("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
    model = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=model)  # fmt: skip

    def block(cls, name, size, at, on, **kw):
        e = root(cls, name)
        put(e, at, on, **kw)
        ring = [new("IfcCartesianPoint", (x * size[0], y * size[1])) for x, y in SQUARE]
        area = new("IfcArbitraryClosedProfileDef", "AREA", None,
                   new("IfcPolyline", [*ring, ring[0]]))  # fmt: skip
        solid = new("IfcExtrudedAreaSolid", area, None, d(0, 0, 1), float(size[2]))
        rep = new("IfcShapeRepresentation", body, "Body", "SweptSolid", [solid])
        e.Representation = new("IfcProductDefinitionShape", None, None, [rep])
        return e

    site, hut = root("IfcSite", "Field"), root("IfcBuilding", "Hut")
    ground, upper = root("IfcBuildingStorey", "Ground"), root("IfcBuildingStorey", "Upper")
    site.RefLatitude, site.RefElevation = (40, 2, 16), 112.5
    put(site, (100, 200, 0), x=(0.6, 0.8, 0))
    put(hut, (5, 5, 0), site)
    put(ground, (0, 0, 0.5), hut)
    put(upper, (1, 0, 4), hut)
    for holder, parts in ((project, [site]), (site, [hut]), (hut, [ground, upper])):
        api.run("aggregate.assign_object", f, products=parts, relating_object=holder)

    wall = block("IfcWall", "W1", (6, 0.2, 3), (0, 0, 0), ground)
    hole = block("IfcOpeningElement", "Hole", (1, 0.4, 2.1), (2, -0.1, 0), wall)
    door = block("IfcDoor", "D1", (1, 0.05, 2.1), (0, 0.1, 0), hole)
    door.OverallWidth, door.OverallHeight = 1.0, 2.1
    api.run("feature.add_feature", f, feature=hole, element=wall)
    api.run("feature.add_filling", f, opening=hole, element=door)
    slab = block("IfcSlab", "S1", (6, 4, 0.2), (0, 0, -0.2), ground)
    shaft = block("IfcOpeningElement", "Shaft", (0.5, 0.5, 0.4), (5, 3, -0.1), slab)
    api.run("feature.add_feature", f, feature=shaft, element=slab)
    roof = block("IfcRoof", "R1", (6, 4, 0.1), (0, 0, 3), ground, z=(0, -0.28, 0.96))
    room = block("IfcSpace", "1", (5, 3, 3), (0.2, 0.2, 0), ground)
    yard = block("IfcSpace", "Yard", (9, 9, 3), (0, 20, 0), site)
    pump = block("IfcPump", "P1", (0.5, 0.5, 1), (1, 1, 0), room)
    pad = block("IfcSlab", "Pad", (2, 2, 0.15), (10, 0, 0), site)
    sign = block("IfcBuildingElementProxy", "Sign", (1, 0.1, 0.5), (0, -1, 2), hut)
    parapet = block("IfcWall", "W2", (4, 0.2, 1), (0, 0, 0), upper)
    api.run("aggregate.assign_object", f, products=[room], relating_object=ground)
    api.run("aggregate.assign_object", f, products=[yard], relating_object=site)
    for holder, parts in ((ground, [wall, door, slab, roof]), (upper, [parapet]), (site, [pad]),
                          (hut, [sign]), (room, [pump])):  # fmt: skip
        api.run("spatial.assign_container", f, products=parts, relating_structure=holder)
    pset = api.run("pset.add_pset", f, product=site, name="Pset_SiteCommon")
    api.run("pset.edit_pset", f, pset=pset, properties={"Reference": "F-1"})
    return f


def facts(f):
    """What is to be the same after: for each object its class, name, what holds it, what it cuts
    or fills, and the corners of the box around it in the world, in mm."""
    import ifcopenshell.geom
    import ifcopenshell.util.element as ue

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    out = {}
    for o in f.by_type("IfcProduct"):
        said = [o.is_a(), o.Name]
        for rel, end in (("ContainedInStructure", "RelatingStructure"),
                         ("VoidsElements", "RelatingBuildingElement"),
                         ("FillsVoids", "RelatingOpeningElement")):  # fmt: skip
            said.append([getattr(r, end).GlobalId for r in getattr(o, rel, ())])
        up = ue.get_aggregate(o)
        said.append(up and up.GlobalId)
        if o.Representation:
            v = ifcopenshell.geom.create_shape(settings, o).geometry.verts
            said.append([round(edge(v[k::3]) * 1000) for k in range(3) for edge in (min, max)])
        out[o.GlobalId] = said
    return out


def valid(f):
    import ifcopenshell.validate

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log, express_rules=True)
    assert log.statements == []


def again(f, *added, **kw):
    import ifcopenshell

    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import model_to_ifc

    model = from_ifc(f, whole=True, **kw)
    model.elements += added
    return ifcopenshell.file.from_string(model_to_ifc(model, issued="2027-01-01").to_string())


@pytest.mark.parametrize("schema", ["IFC4", "IFC4X3_ADD2"])
@pytest.mark.parametrize("story", ["Ground", "Upper"])
def test_the_same_building_comes_out(schema, story):
    f = building(schema)
    out = again(f, story=story)
    valid(out)
    assert facts(out) == facts(f)
    assert out.by_type("IfcProject")[0].GlobalId == f.by_type("IfcProject")[0].GlobalId
    site, door = out.by_type("IfcSite")[0], out.by_type("IfcDoor")[0]
    assert (site.RefLatitude, site.RefElevation) == ((40, 2, 16), 112500)
    assert (door.OverallWidth, door.OverallHeight) == (1000, 2100)
    import ifcopenshell.util.element as ue

    assert ue.get_pset(site, "Pset_SiteCommon", "Reference") == "F-1"


def test_what_is_added_stands_on_the_story_that_was_read():
    f = building()
    rack = Element("rack:R1", "IfcFurniture", "TECHNICALCABINET", "", "R1", (1000, 1000, 0),
                   geometry=(Geometry("box", box=(0, 0, 0, 600, 1000, 2000)),))  # fmt: skip
    out = again(f, rack, story="Ground")
    valid(out)
    was, now = facts(f), facts(out)
    (new,) = now.keys() - was.keys()
    assert {k: v for k, v in now.items() if k != new} == was
    ground = next(s for s in f.by_type("IfcBuildingStorey") if s.Name == "Ground")
    assert now[new][2] == [ground.GlobalId]


def test_a_wall_is_cut_once_or_twice_to_the_same_shape():
    """With the kernel the wall comes back cut already, and its opening still says so."""
    import ifcopenshell.geom

    f = building()

    def volume(f):
        from ifcopenshell.util.shape import get_volume

        wall = next(w for w in f.by_type("IfcWall") if w.Name == "W1")
        return get_volume(ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), wall)
                          .geometry)  # fmt: skip

    assert volume(f) == pytest.approx(6 * 0.2 * 3 - 1 * 0.2 * 2.1)
    assert volume(again(f)) == pytest.approx(volume(f))
    cut = again(f, kernel=True)
    valid(cut)
    assert volume(cut) == pytest.approx(volume(f)) and facts(cut) == facts(f)


def test_one_story_keeps_its_site_building_and_place():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import model_to_ifc

    f = building()
    out = model_to_ifc(from_ifc(f, story="Ground"), issued="2027-01-01")
    valid(out)
    was, now = facts(f), facts(out)
    for cls in ("IfcSite", "IfcBuilding"):
        assert out.by_type(cls)[0].GlobalId == f.by_type(cls)[0].GlobalId
    walls = [w.GlobalId for w in out.by_type("IfcWall")]
    assert len(walls) == 1 and now[walls[0]] == was[walls[0]]
    assert len(out.by_type("IfcRelVoidsElement")) == 2 and out.by_type("IfcPump")


def test_the_parts_you_added_are_not_the_building():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import model_to_ifc

    model = from_ifc(building(), whole=True)
    model.elements.append(Element("rack:R1", "IfcFurniture", "NOTDEFINED", "", "R1", (0, 0, 0)))
    out = model_to_ifc(added_parts(model), issued="2027-01-01")
    assert [e.Name for e in out.by_type("IfcElement")] == ["R1"]
    assert len(out.by_type("IfcBuildingStorey")) == 1


def test_an_opening_whose_wall_is_gone_is_not_written():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import model_to_ifc

    model = from_ifc(building(), whole=True)
    model.elements[:] = [e for e in model.elements if e.name != "W1"]
    out = model_to_ifc(model, issued="2027-01-01")
    valid(out)
    assert [o.Name for o in out.by_type("IfcOpeningElement")] == ["Shaft"]


def test_a_standard_case_is_written_as_the_plain_class():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import model_to_ifc

    model = from_ifc(building("IFC4"), whole=True)
    model.elements[0] = replace(model.elements[0], ifc_class="IfcWallStandardCase")
    out = model_to_ifc(model, issued="2027-01-01")
    valid(out)
    assert not out.by_type("IfcWallStandardCase")


def test_a_door_type_keeps_what_its_class_asks_for():
    import ifcopenshell.api as api

    f = building()
    kind = api.run("root.create_entity", f, ifc_class="IfcDoorType", name="Single")
    kind.PredefinedType, kind.OperationType = "DOOR", "SINGLE_SWING_LEFT"
    api.run("type.assign_type", f, related_objects=f.by_type("IfcDoor"), relating_type=kind)
    out = again(f)
    valid(out)
    assert out.by_type("IfcDoorType")[0].OperationType == "SINGLE_SWING_LEFT"


def test_writing_it_twice_gives_the_same_bytes():
    f = building()
    once, twice = again(f), again(again(f))
    guids = re.compile(r"'[0-3][\w$]{21}'")
    assert once.to_string() == again(f).to_string()
    assert sorted(guids.findall(once.to_string())) == sorted(guids.findall(twice.to_string()))
