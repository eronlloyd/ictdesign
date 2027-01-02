"""An architect's and MEP engineer's model as the site a layout is planned on (#354, step 15)."""

from __future__ import annotations

import pytest

from .ifc_room import needs_ifc

pytestmark = needs_ifc


@pytest.fixture(scope="module")
def site():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout

    from .ifc_architect import architect

    return site_layout(from_ifc(architect()))


@pytest.mark.parametrize("schema", ["IFC4X3_ADD2", "IFC4"])
def test_the_architects_model_is_valid_ifc(schema):
    import ifcopenshell.validate

    from .ifc_architect import architect

    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(architect(schema), log, express_rules=True)
    assert log.statements == []


def test_floor_and_rooms_come_from_the_slab_and_the_spaces(site):
    fl = site.floor
    assert (fl.name, fl.elevation_mm, fl.ceiling_mm) == ("Level 2", 3500.0, 3000.0)
    assert fl.bounds == (0.0, -6000.0, 10000.0, 0.0)  # the slab, y south as a layout has it
    tr, elec = site.spaces
    assert (tr.kind, tr.name, tr.area_m2, tr.ceiling_mm) == (
        "telecommunications-room", "101", 24.0, None)  # fmt: skip
    assert len(tr.outline) == 6  # L-shaped, not its hull
    assert (elec.kind, elec.area_m2, elec.ceiling_mm) == ("electrical-room", 6.0, 2700.0)
    assert elec.outline[0] == (6000.0, 0.0)  # the profile's own placement, then the space's


def test_columns_walls_shafts_and_ducts_are_keepouts(site):
    ks = {k.name: k for k in site.floor.keepouts}
    assert {n: k.kind for n, k in ks.items()} == {
        "S1": "shaft", "Column C2": "column", "Wall W1": "wall", "Duct D1": "duct"}  # fmt: skip
    assert ks["Column C2"].outline == ((1800.0, -800.0), (2200.0, -800.0), (2200.0, -1200.0),
                                       (1800.0, -1200.0))  # fmt: skip
    assert ks["Column C2"].on_floor and ks["Wall W1"].on_floor
    duct = ks["Duct D1"]  # a horizontal extrusion: its footprint is the hull
    assert (duct.on_floor, duct.z_min_mm, duct.z_max_mm) == (False, 2400.0, 2800.0)
    from ictdesign.spaces.floor import Layout

    assert isinstance(site, Layout) and site.racks == []  # the existing cabinet is not read


def test_an_existing_tray_is_a_pathway_along_its_long_side(site):
    (w,) = site.pathways
    assert (w.name, w.points, w.width_mm, w.depth_mm, w.elevation_mm) == (
        "Tray T1", ((5000.0, -500.0), (5000.0, -3500.0)), 300.0, 100.0, 2400.0)  # fmt: skip
    assert (w.kind, w.service, w.carrier) == ("overhead", "telecom", "ventilated")
    from ictdesign.pathways.components import components

    assert [c.kind for c in components(site) if c.kind == "segment"] == ["segment"]


def test_rows_are_packed_in_the_real_room_clear_of_its_column_and_shaft(site):
    from ictdesign.geometry.plan import boxes_overlap, grow_box
    from ictdesign.spaces.floor import pack
    from ictdesign.spaces.racks import Rack, rack_type

    tr = site.spaces[0]
    rack = Rack(rack_type("generic-cabinet-42u-600x1070"))
    rows = pack(site, rack, space=tr)
    assert sum(c.count for c in rows) > 0
    column = next(k for k in site.floor.keepouts if k.kind == "column")
    cb = grow_box(column.outline[0] + column.outline[2], 0)
    for c in rows:
        for b in c.boxes():
            assert tr.holds(b) and not boxes_overlap(b, cb)


def test_kinds_name_rooms_and_drift_compares_them_with_a_plan():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout
    from ictdesign.planning import Requirement, compose
    from ictdesign.planning.fit import drift

    from .ifc_architect import architect

    site = site_layout(from_ifc(architect()), kinds={"Telecom Room": "mda"})
    assert site.spaces[0].kind == "mda"
    plan = compose(Requirement("Edge", system="dgx-b200", sus=1, availability="F2"))
    found = drift(plan, site, rooms={"MDA-1": site.spaces[0]})
    assert "MDA-1 takes 24 m² laid out, more than the 20 m² the plan gives it." in [
        p.message for p in found
    ]  # and every planned row is still to place
    assert "Row A of MDA-1: 0 racks placed, 2 planned." in [p.message for p in found]


def test_other_shapes_are_read_with_the_kernel(tmp_path):
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_from_ifc, site_layout

    from .ifc_architect import architect

    f = architect()
    col = next(e for e in f.by_type("IfcColumn"))
    block = f.create_entity("IfcBlock", f.create_entity(
        "IfcAxis2Placement3D", f.create_entity("IfcCartesianPoint", (-0.2, -0.2, 0.0)),
        None, None), 0.4, 0.4, 3.0)  # fmt: skip
    rep = col.Representation.Representations[0]
    rep.RepresentationType, rep.Items = "CSG", (f.create_entity("IfcCsgSolid", block),)
    assert "Column C2" not in {k.name for k in site_layout(from_ifc(f)).floor.keepouts}
    path = tmp_path / "architect.ifc"
    f.write(str(path))
    ks = {k.name: k for k in site_from_ifc(path).floor.keepouts}
    column = ks["Column C2"]  # the kernel's triangles, and their hull
    assert column.outline == ((1800.0, -800.0), (2200.0, -800.0), (2200.0, -1200.0),
                              (1800.0, -1200.0))  # fmt: skip
    assert (column.z_min_mm, column.z_max_mm) == (0.0, None)


def test_a_site_writes_to_ifc_and_draws(site):
    from ictdesign.ifc.write import to_ifc
    from ictdesign.spaces.floor import floor_plan

    assert to_ifc(site, issued="2026-12-13").by_type("IfcCableCarrierSegment")
    assert floor_plan(site).items


def test_the_architects_global_ids_are_kept_through_a_rename_and_an_export():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout
    from ictdesign.ifc.write import to_ifc
    from ictdesign.spaces.floor import floor_plan

    from .ifc_architect import architect

    f = architect()
    room = next(s for s in f.by_type("IfcSpace") if s.Name == "101")
    tray = f.by_type("IfcCableCarrierSegment")[0]
    site = site_layout(from_ifc(f))
    assert site.spaces[0].source_id == f"ifc:{room.GlobalId}"
    assert site.pathways[0].source_id == f"ifc:{tray.GlobalId}"
    out = to_ifc(site, issued="2026-12-13")
    assert out.by_guid(room.GlobalId).is_a("IfcSpace")
    assert out.by_guid(tray.GlobalId).is_a("IfcCableCarrierSegment")
    room.Name = "1.01"  # the next issue of the model renumbers the room
    renamed = site_layout(from_ifc(f))

    def ids(lay):
        return {s.meta.id for s in floor_plan(lay).items
                if getattr(s, "meta", None) and s.meta.kind == "space"}  # fmt: skip

    rooms = {f"ifc:{s.GlobalId}" for s in f.by_type("IfcSpace") if s.Name != "S1"}
    assert ids(renamed) == ids(site) == rooms


@pytest.mark.parametrize(("mark", "name"), [("204A", "204A"), ("", "Wall W1")])
def test_a_door_is_named_by_its_number_when_the_model_has_one(mark, name):
    """The architect's wall read as a door, with and without the ``Mark`` Revit writes."""
    from dataclasses import replace

    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout

    from .ifc_architect import architect

    model = from_ifc(architect())
    sets = (("Identity Data", (("Mark", ("IfcLabel", mark)),)),)
    model.elements = [replace(e, ifc_class="IfcDoor", psets=sets) if e.ifc_class == "IfcWall"
                      else e for e in model.elements]  # fmt: skip
    doors = [k.name for k in site_layout(model).floor.keepouts if k.kind == "door"]
    assert doors == [name]


DOOR_ROWS = [
    # the x axis of the door's placement, its operation, and the hinge's side and the way it opens
    ((1.0, 0.0), "SINGLE_SWING_LEFT", ("west", "north")),
    ((1.0, 0.0), "SINGLE_SWING_RIGHT", ("east", "north")),
    ((-1.0, 0.0), "SINGLE_SWING_LEFT", ("east", "south")),
    ((0.0, 1.0), "SINGLE_SWING_LEFT", ("south", "west")),
    ((0.0, -1.0), "SINGLE_SWING_RIGHT", ("south", "east")),
    ((1.0, 0.0), "DOUBLE_DOOR_SINGLE_SWING", ("both", "north")),
    ((1.0, 0.0), "DOUBLE_SWING_LEFT", ("", "")),  # it swings both ways
    ((1.0, 0.0), "SLIDING_TO_LEFT", ("", "")),
    ((0.8, 0.6), "SINGLE_SWING_LEFT", ("", "")),  # in a slanted wall
]


def door_model(x_axis, operation, *, on_type=False, schema="IFC4X3_ADD2"):
    """The architect's model with one door 0.9 m wide, its swing on itself or on its type."""
    import ifcopenshell.api as api

    from .ifc_architect import architect

    f = architect(schema)
    new = f.create_entity
    story = next(s for s in f.by_type("IfcSpatialStructureElement") if s.Name == "Level 2")
    door = api.run("root.create_entity", f, ifc_class="IfcDoor", name="D1")
    at = new("IfcAxis2Placement3D", new("IfcCartesianPoint", (2.0, 2.0, 0.0)),
             new("IfcDirection", (0.0, 0.0, 1.0)), new("IfcDirection", (*x_axis, 0.0)))  # fmt: skip
    door.ObjectPlacement = new("IfcLocalPlacement", story.ObjectPlacement, at)
    pts = [new("IfcCartesianPoint", p) for p in ((0.0, 0.0), (0.9, 0.0), (0.9, 0.1), (0.0, 0.1))]
    line = new("IfcPolyline", pts + pts[:1])
    leaf = new("IfcExtrudedAreaSolid", new("IfcArbitraryClosedProfileDef", "AREA", None, line),
               None, new("IfcDirection", (0.0, 0.0, 1.0)), 2.1)  # fmt: skip
    body = next(c for c in f.by_type("IfcGeometricRepresentationSubContext")
                if c.ContextIdentifier == "Body")  # fmt: skip
    door.Representation = new("IfcProductDefinitionShape", None, None, (
        new("IfcShapeRepresentation", body, "Body", "SweptSolid", (leaf,)),))  # fmt: skip
    api.run("spatial.assign_container", f, products=[door], relating_structure=story)
    if on_type:
        kind = api.run("root.create_entity", f, ifc_class="IfcDoorType", name="Flush")
        kind.OperationType = operation
        door.OperationType = "NOTDEFINED"
        api.run("type.assign_type", f, related_objects=[door], relating_type=kind)
    else:
        door.OperationType = operation
    return f


@pytest.mark.parametrize(("x_axis", "operation", "swing"), DOOR_ROWS)
def test_a_door_swings_as_its_operation_says(x_axis, operation, swing):
    """IFC's door opens toward its own y axis, its left and right as seen looking that way."""
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout

    lay = site_layout(from_ifc(door_model(x_axis, operation)))
    (door,) = [k for k in lay.floor.keepouts if k.kind == "door"]
    assert (door.hinge, door.opens) == swing


def test_a_door_takes_its_swing_from_its_type_and_is_drawn_open():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.site import site_layout
    from ictdesign.spaces.door_swings import leaves
    from ictdesign.spaces.floor import floor_plan

    lay = site_layout(from_ifc(door_model((1.0, 0.0), "SINGLE_SWING_LEFT", on_type=True)))
    (door,) = [k for k in lay.floor.keepouts if k.kind == "door"]
    (leaf,) = leaves(door)
    # 2 m east and 2 m north of the corner, in a wall 100 mm thick: it opens to the north
    assert (leaf.hinge, leaf.closed, leaf.open) == ((2000, -2100), (2900, -2100), (2000, -3000))
    assert any(getattr(p, "style", "") == "door-swing-leaf" for p, *_ in floor_plan(lay).walk())
