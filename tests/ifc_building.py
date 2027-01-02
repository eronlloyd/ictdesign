"""A building with several data halls, as an architect's tool writes one, built with plain
IfcOpenShell and no library code (#994).

In meters, y north. Level 1 has two halls, 20 by 12, with a 0.3 wall between them; a column stands
in that wall, reaching 0.1 into each hall, and a door joins the halls through it. Each hall has a
column of its own and a door in its outer wall. North of them are two storerooms, both named
Storage, with a door in the wall between those. Level 2, 5 m up, has one hall over the first.
"""

from __future__ import annotations


def building(schema: str = "IFC4", spaces: bool = True, *,
             slabs=(("Slab 1", -0.3, -6.6, 40.6, 12.3),), more=()):  # fmt: skip
    """``slabs`` are those of level 1, by name and corners; ``more`` holds other boxes on it, each
    with its class first and its height last."""
    import ifcopenshell
    import ifcopenshell.api as api
    import numpy as np

    f = ifcopenshell.file(schema=schema)
    new = f.create_entity
    if schema == "IFC2X3":  # every object says who made it
        who, firm = new("IfcPerson", None, "Architect"), new("IfcOrganization", None, "Architect")
        new("IfcPersonAndOrganization", who, firm)
        new("IfcApplication", firm, "1", "Another tool", "Another tool")
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Campus A")
    api.run("unit.assign_unit", f, units=[new("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    up = project
    for cls in ("IfcSite", "IfcBuilding"):
        e = api.run("root.create_entity", f, ifc_class=cls, name="Campus A")
        api.run("aggregate.assign_object", f, products=[e], relating_object=up)
        up = e

    def level(name, z):
        e = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=name)
        api.run("aggregate.assign_object", f, products=[e], relating_object=up)
        m = np.eye(4)
        m[2, 3] = z
        api.run("geometry.edit_object_placement", f, product=e, matrix=m)

        def box(cls, name, x0, y0, x1, y1, high, bottom=0.0, long="", mark=""):
            """A box from its corners as plan coordinates have them: y south."""
            o = api.run("root.create_entity", f, ifc_class=cls, name=name)
            middle = new("IfcCartesianPoint", ((x1 - x0) / 2, (y1 - y0) / 2))
            at = new("IfcAxis2Placement2D", middle)
            profile = new("IfcRectangleProfileDef", "AREA", None, at, x1 - x0, y1 - y0)
            solid = new("IfcExtrudedAreaSolid", profile, None,
                        new("IfcDirection", (0.0, 0.0, 1.0)), high)  # fmt: skip
            shape = new("IfcShapeRepresentation", body, "Body", "SweptSolid", (solid,))
            o.Representation = new("IfcProductDefinitionShape", None, None, (shape,))
            m = np.eye(4)
            m[:3, 3] = (x0, -y1, z + bottom)
            api.run("geometry.edit_object_placement", f, product=o, matrix=m)
            if cls == "IfcSpace":
                o.LongName = long or None
                api.run("aggregate.assign_object", f, products=[o], relating_object=e)
            else:
                api.run("spatial.assign_container", f, products=[o], relating_structure=e)
            if mark:
                ps = api.run("pset.add_pset", f, product=o, name="Identity Data")
                api.run("pset.edit_pset", f, pset=ps, properties={"Mark": mark})
            return o

        return box

    one = level("Level 1", 0.0)
    for slab in slabs:
        one("IfcSlab", *slab, 0.2, bottom=-0.2)
    for box in more:
        one(*box)
    if spaces:
        one("IfcSpace", "101", 0.0, 0.0, 20.0, 12.0, 4.0, long="Data hall 1")
        one("IfcSpace", "102", 20.3, 0.0, 40.3, 12.0, 4.0, long="Data hall 2")
        one("IfcSpace", "103", 0.0, -6.3, 20.0, -0.3, 3.0, long="Storage")
        one("IfcSpace", "104", 20.3, -6.3, 40.3, -0.3, 3.0, long="Storage")
    one("IfcWall", "North wall", -0.3, -0.3, 40.6, 0.0, 4.0)
    one("IfcWall", "South wall", -0.3, 12.0, 40.6, 12.3, 4.0)
    one("IfcWall", "West wall", -0.3, 0.0, 0.0, 12.0, 4.0)
    one("IfcWall", "East wall", 40.3, 0.0, 40.6, 12.0, 4.0)
    one("IfcWall", "Wall between", 20.0, 0.0, 20.3, 12.0, 4.0)
    one("IfcWall", "Store wall", 20.0, -6.3, 20.3, -0.3, 3.0)
    one("IfcColumn", "Column B2", 19.9, 5.9, 20.4, 6.4, 4.0)
    one("IfcColumn", "Column B1", 9.8, 5.9, 10.2, 6.3, 4.0)
    one("IfcColumn", "Column B3", 30.1, 5.9, 30.5, 6.3, 4.0)
    one("IfcDoor", "Double door", 0.0 - 0.3, 1.0, 0.0, 2.8, 2.1, mark="1-1")
    one("IfcDoor", "Double door", 40.3, 1.0, 40.6, 2.8, 2.1, mark="2-1")
    one("IfcDoor", "Double door", 20.0, 9.0, 20.3, 10.8, 2.1, mark="1-2")
    one("IfcDoor", "Single door", 20.0, -1.4, 20.3, -0.4, 2.1, mark="S-1")
    duct = "IfcFlowSegment" if schema == "IFC2X3" else "IfcDuctSegment"
    one(duct, "Main duct", 2.0, 3.0, 38.0, 3.6, 0.5, bottom=3.2)
    two = level("Level 2", 5.0)
    two("IfcSlab", "Slab 2", -0.3, -0.3, 20.3, 12.3, 0.2, bottom=-0.2)
    if spaces:
        two("IfcSpace", "201", 0.0, 0.0, 20.0, 12.0, 3.5, long="Data hall 3")
    two("IfcColumn", "Column B1", 9.8, 5.9, 10.2, 6.3, 3.5)
    two("IfcDoor", "Double door", -0.3, 7.0, 0.0, 8.8, 2.1, mark="3-1")
    return f
