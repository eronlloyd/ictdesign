"""A building with a dock, two data halls and one more upstairs, as an architect's tool writes one,
built with plain IfcOpenShell and no library code (#994).

In meters, y south. Level 1 has a dock in its northwest corner and a staging room south of it.
Corridor 1, 2.2 wide, runs along the north of both halls and Corridor 2, 1.8 wide, down the west of
the first. A freight elevator and its lobby stand in the southwest. Level 2, 5 m up, has the same
elevator, a corridor and a third hall over the first. Rooms have a number for a name and what they
are for as a long name, as Revit writes them.
"""

from __future__ import annotations

LEVEL_2 = 5.0


def dock_building(schema: str = "IFC4"):
    import ifcopenshell
    import ifcopenshell.api as api
    import numpy as np

    f = ifcopenshell.file(schema=schema)
    new = f.create_entity
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Campus B")
    api.run("unit.assign_unit", f, units=[new("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    up = project
    for cls in ("IfcSite", "IfcBuilding"):
        e = api.run("root.create_entity", f, ifc_class=cls, name="Campus B")
        api.run("aggregate.assign_object", f, products=[e], relating_object=up)
        up = e

    def level(name, z):
        e = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=name)
        api.run("aggregate.assign_object", f, products=[e], relating_object=up)
        m = np.eye(4)
        m[2, 3] = z
        api.run("geometry.edit_object_placement", f, product=e, matrix=m)

        def box(cls, name, x0, y0, x1, y1, high, bottom=0.0, long="", psets=None, slope=False):
            """A box from its corners; with ``slope`` a wedge that rises from west to east."""
            o = api.run("root.create_entity", f, ifc_class=cls, name=name)

            def point(*xyz):
                return new("IfcCartesianPoint", tuple(float(v) for v in xyz))

            if slope:  # its side, extruded from south to north
                side = [point(0, 0), point(x1 - x0, 0), point(x1 - x0, high), point(0, 0)]
                profile = new("IfcArbitraryClosedProfileDef", "AREA", None,
                              new("IfcPolyline", side))  # fmt: skip
                at = new("IfcAxis2Placement3D", point(0, 0, 0),
                         new("IfcDirection", (0.0, -1.0, 0.0)),
                         new("IfcDirection", (1.0, 0.0, 0.0)))  # fmt: skip
                deep = y1 - y0
                m = np.eye(4)
                m[:3, 3] = (x0, -y0, z + bottom)
            else:
                middle = new("IfcAxis2Placement2D", point((x1 - x0) / 2, (y1 - y0) / 2))
                profile = new("IfcRectangleProfileDef", "AREA", None, middle, x1 - x0, y1 - y0)
                at, deep = None, high
                m = np.eye(4)
                m[:3, 3] = (x0, -y1, z + bottom)
            solid = new("IfcExtrudedAreaSolid", profile, at, new("IfcDirection", (0.0, 0.0, 1.0)),
                        deep)  # fmt: skip
            shape = new("IfcShapeRepresentation", body, "Body", "SweptSolid", (solid,))
            o.Representation = new("IfcProductDefinitionShape", None, None, (shape,))
            api.run("geometry.edit_object_placement", f, product=o, matrix=m)
            if cls == "IfcSpace":
                o.LongName = long or None
                api.run("aggregate.assign_object", f, products=[o], relating_object=e)
            else:
                api.run("spatial.assign_container", f, products=[o], relating_structure=e)
            for title, values in (psets or {}).items():
                ps = api.run("pset.add_pset", f, product=o, name=title)
                api.run("pset.edit_pset", f, pset=ps, properties=values)
            return o

        return box

    def door(on, mark, *box, high):
        on("IfcDoor", f"Door {mark}", *box, high, psets={"Identity Data": {"Mark": mark}})

    one = level("Level 1", 0.0)
    one("IfcSlab", "Slab 1", -0.2, -0.2, 46.0, 26.0, 0.2, bottom=-0.2)
    for name, long, x0, y0, x1, y1, high in (
        ("101", "Dock", 0, 0, 8, 8, 4.0), ("102", "Staging", 0, 8.2, 8, 16, 3.0),
        ("103", "Corridor 1", 8.2, 0, 45.8, 2.2, 3.0),
        ("104", "Corridor 2", 8.2, 2.2, 10.0, 25.8, 3.0),
        ("105", "Data hall 1", 10.2, 2.4, 27.9, 25.8, 4.0),
        ("106", "Data hall 2", 28.1, 2.4, 45.8, 25.8, 4.0),
        ("107", "Freight elevator", 1.0, 16.2, 4.2, 19.6, 4.0),
        ("108", "Elevator lobby", 0, 19.8, 8, 25.8, 3.0),
    ):  # fmt: skip
        one("IfcSpace", name, x0, y0, x1, y1, high, long=long)
    for name, *box in (
        ("North wall", -0.2, -0.2, 46.0, 0), ("South wall", -0.2, 25.8, 46.0, 26.0),
        ("West wall", -0.2, 0, 0, 25.8), ("East wall", 45.8, 0, 46.0, 25.8),
        ("Dock south wall", 0, 8.0, 8, 8.2), ("Dock east wall", 8.0, 0, 8.2, 25.8),
        ("Staging south wall", 0, 16.0, 8, 16.2), ("Lobby north wall", 0, 19.6, 8, 19.8),
        ("Shaft east wall", 4.2, 16.2, 4.4, 19.6), ("Shaft west wall", 0.8, 16.2, 1.0, 19.6),
        ("Halls north wall", 10.0, 2.2, 45.8, 2.4), ("Hall 1 west wall", 10.0, 2.4, 10.2, 25.8),
        ("Wall between halls", 27.9, 2.4, 28.1, 25.8),
    ):  # fmt: skip
        one("IfcWall", name, *box, 4.0)
    door(one, "DK-1", -0.2, 1.0, 0, 3.4, high=3.0)
    door(one, "D-1", 8.0, 0.3, 8.2, 1.9, high=2.6)
    door(one, "D-2", 5.0, 8.0, 7.0, 8.2, high=2.6)
    door(one, "D-3", 8.0, 12.0, 8.2, 13.2, high=2.1)
    door(one, "D-4", 8.0, 21.0, 8.2, 22.8, high=2.6)
    door(one, "E-1", 1.6, 19.6, 3.6, 19.8, high=2.5)
    door(one, "1-1", 23.0, 2.2, 24.8, 2.4, high=2.6)
    door(one, "1-2", 10.0, 15.0, 10.2, 16.2, high=2.1)
    door(one, "2-1", 31.2, 2.2, 33.0, 2.4, high=2.6)
    one("IfcDuctSegment", "Supply duct", 12.0, 0.4, 45.0, 1.0, 0.4, bottom=2.55)
    one("IfcTransportElement", "Freight elevator", 1.2, 16.4, 4.0, 19.4, 9.0, psets={
        "Pset_TransportElementElevator": {"ClearWidth": 2.0, "ClearDepth": 2.8,
                                          "ClearHeight": 2.5}})  # fmt: skip
    two = level("Level 2", LEVEL_2)
    two("IfcSlab", "Slab 2", -0.2, 15.8, 28.1, 26.0, 0.2, bottom=-0.2)
    two("IfcSpace", "201", 1.0, 16.2, 4.2, 19.6, 3.5, long="Freight elevator")
    two("IfcSpace", "202", 0, 19.8, 10.0, 25.8, 3.0, long="Corridor 3")
    two("IfcSpace", "203", 10.2, 16.2, 27.9, 25.8, 3.5, bottom=0.3, long="Data hall 3")
    for name, *box in (
        ("North wall 2", -0.2, 16.0, 28.1, 16.2), ("South wall 2", -0.2, 25.8, 28.1, 26.0),
        ("West wall 2", -0.2, 16.2, 0, 25.8), ("East wall 2", 27.9, 16.2, 28.1, 25.8),
        ("Corridor north wall", 0, 19.6, 10.0, 19.8), ("Hall 3 west wall", 10.0, 16.2, 10.2, 25.8),
    ):  # fmt: skip
        two("IfcWall", name, *box, 3.5)
    door(two, "E-2", 1.6, 19.6, 3.6, 19.8, high=2.5)
    door(two, "3-1", 10.0, 21.4, 10.2, 23.2, high=2.6)
    two("IfcRamp", "Ramp 3", 6.0, 21.0, 9.6, 23.6, 0.3, slope=True)
    return f
