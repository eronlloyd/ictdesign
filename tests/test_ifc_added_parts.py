"""A fit-out that goes back beside the building it was designed in (#947): only the parts added to
an architect's model, at their height in the building, and walls with their openings cut."""

import json
from itertools import pairwise

from ictdesign.ifc.guid import global_id
from ictdesign.ifc.igz import igz_document
from ictdesign.ifc.mesh import to_obj
from ictdesign.ifc.model import added_parts, ifc_model
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, Space, rect
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

from .ifc_architect import architect
from .ifc_room import needs_ifc

ROOM, WALL, OLD = (f"ifc:{global_id(k)}" for k in ("a room", "a wall", "a rack"))
CABINET = rack_type("generic-cabinet-42u-600x1070")


def _layout(name="Fit-out", elevation_mm=0.0):
    room = Space("telecommunications-room", "101", rect(0, 0, 5000, 4000), source_id=ROOM)
    wall = Keepout("Wall", rect(0, 0, 5000, 100), "wall", source_id=WALL)
    layout = Layout(Floor("Level 2", rect(0, 0, 5000, 4000), keepouts=[wall],
                          elevation_mm=elevation_mm), spaces=[room], name=name)  # fmt: skip
    old = Rack(CABINET, name="Theirs")
    old.devices.append(Device(device_type("patch-panel-24-1u"), 40, name="PP1"))
    layout.racks.append(PlacedRack(old, 500, 1000, "south", space=room, source_id=OLD))
    layout.racks.append(PlacedRack(Rack(CABINET, name="Ours"), 1700, 1000, "south", space=room))
    layout.pathways.append(Pathway("Tray", ((500, 3000), (4500, 3000))))
    return layout


def test_what_was_read_is_left_out_and_what_was_added_stays():
    whole = ifc_model(_layout())
    added = added_parts(whole)
    gone = {e.key for e in (*whole.elements, *whole.spaces)} - {e.key for e in added.elements}
    assert gone == {ROOM, WALL, OLD}
    # a panel added to the architect's rack is still written, where it was
    assert added.element("device:PP1") == whole.element("device:PP1")
    ours = {e.key for e in added.elements}
    assert {k for g in added.groups for k in g.members} <= ours | {g.key for g in added.groups}
    assert {t.key for t in added.types} == {e.type_key for e in added.elements if e.type_key}
    assert whole.elements != added.elements  # the model given is not changed


def test_what_connects_only_to_something_left_out_goes_too():
    from dataclasses import replace

    whole = ifc_model(_layout())
    port = next(p.key for e in whole.elements for p in e.ports)
    whole = replace(whole, connections=[(port, "ifc:elsewhere"), (port, port)])
    assert added_parts(whole).connections == [(port, port)]


def _heights(doc):
    """The lowest and highest height of the drawn shapes, in meters."""
    found = []

    def look(groups, up):
        for g in groups:
            z = up + g["xform"][14]
            shape = doc["scene"]["protos"][g["proto"]]
            found.extend(z + p[2] for f in shape["faces"] for p in f["vertices"])
            look(g.get("children", ()), z)

    look(doc["scene"]["groups"], 0.0)
    return min(found), max(found)


def test_a_story_is_at_its_height_in_the_building():
    low, high = _heights(igz_document(ifc_model(_layout())))
    up = _heights(igz_document(ifc_model(_layout(elevation_mm=3500.0))))
    assert [round(v, 6) for v in up] == [round(low + 3.5, 6), round(high + 3.5, 6)]
    obj, _ = to_obj(ifc_model(_layout(elevation_mm=3500.0)))
    assert min(float(v.split()[3]) for v in obj.splitlines() if v.startswith("v ")) == 3.5


def test_two_designs_for_one_story_are_two_documents():
    def namespace(name):
        return igz_document(ifc_model(_layout(name)))["scene"]["ifc_namespace"]

    assert namespace("Racks") == namespace("Racks") != namespace("Security")


def _with_a_door():
    """The architect's model, a 1 m wide opening for a door in its wall."""
    import ifcopenshell.api as api

    f = architect()
    wall = f.by_type("IfcWall")[0]
    hole = api.run("root.create_entity", f, ifc_class="IfcOpeningElement", name="Door opening")
    new = f.create_entity
    at = new("IfcAxis2Placement3D", new("IfcCartesianPoint", (1.0, -0.1, 0.0)))
    hole.ObjectPlacement = new("IfcLocalPlacement", wall.ObjectPlacement, at)
    profile = new("IfcRectangleProfileDef", "AREA", None,
                  new("IfcAxis2Placement2D", new("IfcCartesianPoint", (0.5, 0.2)), None),
                  1.0, 0.4)  # fmt: skip
    solid = new("IfcExtrudedAreaSolid", profile, None, new("IfcDirection", (0.0, 0.0, 1.0)), 2.1)
    body = wall.Representation.Representations[0].ContextOfItems
    hole.Representation = new("IfcProductDefinitionShape", None, None, (
        new("IfcShapeRepresentation", body, "Body", "SweptSolid", (solid,)),))  # fmt: skip
    api.run("feature.add_feature", f, feature=hole, element=wall)
    return f


def _volume_m3(mesh):
    """The volume a closed mesh holds: each face, less its holes, seen from the origin."""
    total = 0.0
    for outer, holes in mesh.faces:
        for ring in (outer, *holes):
            a, *rest = (mesh.points[i] for i in ring)
            for b, c in pairwise(rest):
                total += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0])
                          + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6  # fmt: skip
    return abs(total) / 1e9


@needs_ifc
def test_a_wall_read_with_the_kernel_has_its_door_cut_out():
    from ictdesign.ifc.read import from_ifc

    model = from_ifc(_with_a_door(), kernel=True)
    wall = next(e for e in model.elements if e.ifc_class == "IfcWall")
    (mesh,) = wall.geometry
    assert round(_volume_m3(mesh), 6) == round(5.0 * 0.2 * 2.9 - 1.0 * 0.2 * 2.1, 6)


@needs_ifc
def test_an_opening_is_not_written_as_a_thing():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import model_to_ifc

    model = from_ifc(_with_a_door(), kernel=True)
    assert any(e.ifc_class == "IfcOpeningElement" for e in model.elements)
    text = json.dumps(igz_document(model)) + to_obj(model)[0]
    assert "Wall W1" in text and "Door opening" not in text
    # in IFC it is written only as what it cuts out of its wall
    out = model_to_ifc(model)  # kept in a name: its entities don't outlive the file
    (hole,) = out.by_type("IfcOpeningElement")
    assert hole.VoidsElements[0].RelatingBuildingElement.Name == "Wall W1"
