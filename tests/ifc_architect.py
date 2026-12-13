"""An architect's and MEP engineer's model, as another tool writes one, built with plain
IfcOpenShell: no library code and no third-party sample file (#354, step 15).

Level 2, at 3.5 m, in meters: an L-shaped telecom room (101) and an electrical room (102),
both extruded; a riser shaft; a floor slab; a column and a wall cut by a clipping plane; a
cabinet as a mapped item of its type; a duct overhead; and an existing 300 mm cable tray along
y, modeled along its own x axis and turned, in a telecom system.
"""

from __future__ import annotations


def architect(schema: str = "IFC4X3_ADD2"):
    import ifcopenshell
    import ifcopenshell.api as api
    import ifcopenshell.guid

    f = ifcopenshell.file(schema=schema)
    new = f.create_entity
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Office")
    api.run("unit.assign_unit", f, units=[new("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    building = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Office")
    story = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Level 2")
    api.run("aggregate.assign_object", f, products=[site], relating_object=project)
    api.run("aggregate.assign_object", f, products=[building], relating_object=site)
    api.run("aggregate.assign_object", f, products=[story], relating_object=building)
    origin = new("IfcCartesianPoint", (0.0, 0.0, 0.0))
    z, x = new("IfcDirection", (0.0, 0.0, 1.0)), new("IfcDirection", (1.0, 0.0, 0.0))

    def place(obj, at=(0.0, 0.0, 0.0), x_axis=(1.0, 0.0, 0.0), relative=None):
        a = new("IfcAxis2Placement3D", new("IfcCartesianPoint", at), z,
                new("IfcDirection", x_axis))  # fmt: skip
        obj.ObjectPlacement = new("IfcLocalPlacement", relative, a)
        return obj.ObjectPlacement

    story_at = place(story, (0.0, 0.0, 3.5))
    for obj in (site, building):
        obj.ObjectPlacement = None

    def poly(points):
        pts = [new("IfcCartesianPoint", p) for p in points]
        return new("IfcArbitraryClosedProfileDef", "AREA", None,
                   new("IfcPolyline", pts + pts[:1]))  # fmt: skip

    def extruded(profile, depth, position=None, direction=(0.0, 0.0, 1.0)):
        return new("IfcExtrudedAreaSolid", profile, position, new("IfcDirection", direction),
                   depth)  # fmt: skip

    def shape(*items):
        rep = new(
            "IfcShapeRepresentation",
            body,
            "Body",
            "Clipping" if items[0].is_a("IfcBooleanResult") else "SweptSolid",
            items,
        )
        return new("IfcProductDefinitionShape", None, None, (rep,))

    def element(cls, name, items, at=(0.0, 0.0, 0.0), x_axis=(1.0, 0.0, 0.0), **kw):
        e = api.run("root.create_entity", f, ifc_class=cls, name=name, **kw)
        place(e, at, x_axis, story_at)
        e.Representation = shape(*items) if items else None
        return e

    tr = element("IfcSpace", "101", [extruded(poly([(0.0, 0.0), (6.0, 0.0), (6.0, 3.0),
                                                     (3.0, 3.0), (3.0, 5.0), (0.0, 5.0)]),
                                              3.0)])  # fmt: skip
    tr.LongName = "Telecom Room"
    elec = element("IfcSpace", "102", [extruded(new("IfcRectangleProfileDef", "AREA", None,
                                                    new("IfcAxis2Placement2D",
                                                        new("IfcCartesianPoint", (1.5, 1.0)),
                                                        None), 3.0, 2.0), 2.7)],
                   at=(6.0, 0.0, 0.0))  # fmt: skip
    elec.LongName = "Electrical"
    square = poly([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)])
    shaft = element("IfcSpace", "S1", [extruded(square, 3.0)], at=(4.0, 4.0, 0.0))
    shaft.LongName = "Riser shaft"
    for s in (tr, elec, shaft):
        api.run("aggregate.assign_object", f, products=[s], relating_object=story)

    contained = [
        element("IfcSlab", "Slab", [extruded(poly([(0.0, 0.0), (10.0, 0.0), (10.0, 6.0),
                                                   (0.0, 6.0)]), 0.2)], at=(0.0, 0.0, -0.2),
                predefined_type="FLOOR"),
        element("IfcColumn", "Column C2", [extruded(new("IfcRectangleProfileDef", "AREA", None,
                                                        None, 0.4, 0.4), 3.0)],
                at=(2.0, 1.0, 0.0)),
        element("IfcWall", "Wall W1", [new("IfcBooleanClippingResult", "DIFFERENCE",
                                           extruded(poly([(0.0, 0.0), (5.0, 0.0), (5.0, 0.2),
                                                          (0.0, 0.2)]), 3.0),
                                           new("IfcHalfSpaceSolid", new("IfcPlane",
                                               new("IfcAxis2Placement3D",
                                                   new("IfcCartesianPoint", (0.0, 0.0, 2.9)),
                                                   z, x)), False))],
                at=(0.0, 5.0, 0.0)),
        element("IfcDuctSegment", "Duct D1",
                [extruded(new("IfcCircleProfileDef", "AREA", None, None, 0.2), 4.0,
                          new("IfcAxis2Placement3D", origin, x, new("IfcDirection",
                                                                    (0.0, 1.0, 0.0))))],
                at=(0.5, 2.5, 2.6)),
        element("IfcCableCarrierSegment", "Tray T1",
                [extruded(new("IfcRectangleProfileDef", "AREA", None,
                              new("IfcAxis2Placement2D", new("IfcCartesianPoint", (0.0, 0.05)),
                                  None), 0.3, 0.1), 3.0,
                          new("IfcAxis2Placement3D", origin, x, new("IfcDirection",
                                                                    (0.0, 1.0, 0.0))))],
                at=(5.0, 0.5, 2.4), x_axis=(0.0, 1.0, 0.0),
                predefined_type="CABLETRAYSEGMENT"),
    ]  # fmt: skip
    # a cabinet as most tools write a family: its type's shape, placed as a mapped item
    cab_type = api.run("root.create_entity", f, ifc_class="IfcFurnitureType", name="Cabinet")
    cab_rep = new("IfcShapeRepresentation", body, "Body", "SweptSolid",
                  (extruded(new("IfcRectangleProfileDef", "AREA", None, None, 0.6, 1.07),
                            2.0),))  # fmt: skip
    cmap = new("IfcRepresentationMap", new("IfcAxis2Placement3D", origin, z, x), cab_rep)
    cab_type.RepresentationMaps = (cmap,)
    cab = element("IfcFurniture", "Existing cabinet", [], at=(1.0, 3.5, 0.0))
    cab.Representation = new("IfcProductDefinitionShape", None, None, (
        new("IfcShapeRepresentation", body, "Body", "MappedRepresentation",
            (new("IfcMappedItem", cmap, new("IfcCartesianTransformationOperator3D",
                                            None, None, origin, 1.0, None)),)),))  # fmt: skip
    api.run("type.assign_type", f, related_objects=[cab], relating_type=cab_type)
    api.run("spatial.assign_container", f, products=[*contained, cab], relating_structure=story)
    system = api.run("system.add_system", f, ifc_class="IfcDistributionSystem")
    system.Name, system.PredefinedType = "Telecom", "COMMUNICATION"
    api.run("system.assign_system", f, products=[contained[-1]], system=system)
    for e in f.by_type("IfcRoot"):  # the same file every run
        e.GlobalId = ifcopenshell.guid.compress(f"{e.id():032x}")
    return f
