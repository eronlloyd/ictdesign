"""A data hall as an MEP tool writes one, built with plain IfcOpenShell and no library code:
twenty cabinets in three rows under two stacked tray tiers (#969).

In meters, y north, on a story 4 m up. Every tray is cut at its fittings, as Revit cuts one:
straight ``IfcCableCarrierSegment``\\s that stop at the box of an ``IfcCableCarrierFitting``. The
cabinets are one mapped type, their fronts on its -y side, turned half round in row B. Trays and
cabinets have family names, and their own labels in a ``Mark`` property.
"""

from __future__ import annotations

RADIUS = 0.3048  # the fittings' inside radius
TIERS = (2.5, 2.85)  # the underside of each tray tier above the floor
AISLE, AVENUE = 0.6096, 0.762  # 24 in and 30 in
LIP = 0.1  # from the tray's edge to the cabinet's front, for the waterfall
CABINET = (0.6, 1.07, 2.0)
ROWS = {"A": (-1.935, 1), "B": (-5.935, -1), "C": (-9.935, 1)}  # tray y; 1 faces south


def cabinets() -> dict[str, tuple[float, float, int]]:
    """Each cabinet's center and the way it faces (1 south, -1 north)."""
    out = {}
    for name, row, x in [("HDA", "A", 2.2), ("MDA", "B", 2.2)] + [
        (f"{r}{k}", r, 3.9 + k) for r in "ABC" for k in range(1, 7)
    ]:
        y, south = ROWS[row]
        front = y - south * (AISLE / 2 + LIP)
        out[name] = (x, front + south * CABINET[1] / 2, south)
    return out


def hall(schema: str = "IFC4X3_ADD2"):
    import ifcopenshell
    import ifcopenshell.api as api
    import ifcopenshell.guid

    f = ifcopenshell.file(schema=schema)
    new = f.create_entity
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Two-tier hall")
    api.run("unit.assign_unit", f, units=[new("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    building = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Building")
    story = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Level 1")
    for child, parent in ((site, project), (building, site), (story, building)):
        api.run("aggregate.assign_object", f, products=[child], relating_object=parent)
    z, x = new("IfcDirection", (0.0, 0.0, 1.0)), new("IfcDirection", (1.0, 0.0, 0.0))
    origin = new("IfcCartesianPoint", (0.0, 0.0, 0.0))

    def place(obj, at, x_axis=(1.0, 0.0, 0.0), relative=None):
        a = new("IfcAxis2Placement3D", new("IfcCartesianPoint", at), z,
                new("IfcDirection", x_axis))  # fmt: skip
        obj.ObjectPlacement = new("IfcLocalPlacement", relative, a)
        return obj.ObjectPlacement

    level = place(story, (0.0, 0.0, 4.0))

    def rep(kind, *items):
        return new("IfcShapeRepresentation", body, "Body", kind, items)

    def box(dx, dy, dz):  # centered in plan, up from its underside
        profile = new("IfcRectangleProfileDef", "AREA", None, None, dx, dy)
        return new("IfcExtrudedAreaSolid", profile, None, z, dz)

    made = []

    def element(cls, name, at, shape, x_axis=(1.0, 0.0, 0.0), mark="", **kw):
        e = api.run("root.create_entity", f, ifc_class=cls, name=name, **kw)
        place(e, at, x_axis, level)
        e.Representation = new("IfcProductDefinitionShape", None, None, (shape,))
        if mark:
            pset = api.run("pset.add_pset", f, product=e, name="Identity Data")
            api.run("pset.edit_pset", f, pset=pset, properties={"Mark": mark})
        made.append(e)
        return e

    room = element(
        "IfcSpace", "Data hall", (6.8, -6.3, 0.0), rep("SweptSolid", box(13.6, 12.6, 4.2))
    )
    made.remove(room)
    api.run("aggregate.assign_object", f, products=[room], relating_object=story)
    element("IfcSlab", "Slab", (6.8, -6.3, -0.2), rep("SweptSolid", box(13.6, 12.6, 0.2)),
            predefined_type="FLOOR")  # fmt: skip

    kind = api.run(
        "root.create_entity", f, ifc_class="IfcFurnitureType", name="Cabinet 42U 600x1070"
    )
    if schema == "IFC4X3_ADD2":
        kind.PredefinedType = "TECHNICALCABINET"
    shape = new("IfcRepresentationMap", new("IfcAxis2Placement3D", origin, z, x),
                rep("SweptSolid", box(*CABINET)))  # fmt: skip
    kind.RepresentationMaps = (shape,)
    racks = []
    for n, (name, (cx, cy, south)) in enumerate(cabinets().items()):
        same = new("IfcCartesianTransformationOperator3D", None, None, origin, 1.0, None)
        item = new("IfcMappedItem", shape, same)
        racks.append(element("IfcFurniture", f"Cabinet 42U 600x1070:{3000 + n}", (cx, cy, 0.0),
                             rep("MappedRepresentation", item), (float(south), 0.0, 0.0),
                             mark=name))  # fmt: skip
    api.run("type.assign_type", f, related_objects=racks, relating_type=kind)

    trays = []
    ids = iter(range(5000, 9000))

    def run(mark, a, b, width, height):
        name = f"Cable Tray with Fittings:Ladder:{next(ids)}"
        (ax, ay), (bx, by) = a, b
        along = abs(bx - ax) + abs(by - ay)
        turn = (1.0, 0.0, 0.0) if ay == by else (0.0, 1.0, 0.0)
        trays.append(element("IfcCableCarrierSegment", name,
                             ((ax + bx) / 2, (ay + by) / 2, height),
                             rep("SweptSolid", box(along, width, 0.1)), turn, mark,
                             predefined_type="CABLELADDERSEGMENT"))  # fmt: skip

    def fitting(px, py, dx, dy, height):  # its box, from the ends of its arms
        (x0, x1), (y0, y1) = dx, dy
        kind = "JUNCTION" if schema == "IFC4X3_ADD2" else "CROSS"
        trays.append(element("IfcCableCarrierFitting", f"Ladder fitting:{next(ids)}",
                             (px + (x0 + x1) / 2, py + (y0 + y1) / 2, height),
                             rep("SweptSolid", box(x1 - x0, y1 - y0, 0.1)),
                             predefined_type=kind))  # fmt: skip

    west, east = 3.4, 11.7
    ns, ew = AISLE / 2 + RADIUS, AVENUE / 2 + RADIUS  # a fitting's reach north-south, east-west
    a, b, c = (ROWS[r][0] for r in "ABC")
    for t, height in enumerate(TIERS, 1):
        run(f"MDA feed T{t}", (1.5, b), (west - ew, b), AISLE, height)
        fitting(west, b, (-ew, ew), (-ns, ns), height)  # a cross
        run(f"Row A T{t}", (1.5, a), (west - ew, a), AISLE, height)
        fitting(west, a, (-ew, ew), (-ns, AISLE / 2), height)  # a tee, its branch to the south
        fitting(west, c, (-AVENUE / 2, ew), (-ns, ns), height)  # a tee, its branch to the east
        run(f"West avenue T{t}", (west, a - ns), (west, b + ns), AVENUE, height)
        run(f"West avenue T{t}", (west, b - ns), (west, c + ns), AVENUE, height)
        run(f"West avenue T{t}", (west, c - ns), (west, -10.9), AVENUE, height)
        run(f"East avenue T{t}", (east, -1.0), (east, a + ns), AVENUE, height)
        run(f"East avenue T{t}", (east, a - ns), (east, b + ns), AVENUE, height)
        run(f"East avenue T{t}", (east, b - ns), (east, c + ns), AVENUE, height)
        run(f"East avenue T{t}", (east, c - ns), (east, -10.9), AVENUE, height)
        for row, y in (("A", a), ("B", b), ("C", c)):
            fitting(east, y, (-ew, AVENUE / 2), (-ns, ns), height)
            run(f"Row {row} T{t}", (west + ew, y), (7.5, y), AISLE, height)  # two sections that
            run(f"Row {row} T{t}", (7.5, y), (east - ew, y), AISLE, height)  # touch end to end
    api.run("spatial.assign_container", f, products=made, relating_structure=story)
    system = api.run("system.add_system", f, ifc_class="IfcDistributionSystem")
    system.Name, system.PredefinedType = "Telecom", "COMMUNICATION"
    api.run("system.assign_system", f, products=trays, system=system)
    for e in f.by_type("IfcRoot"):  # the same file every run
        e.GlobalId = ifcopenshell.guid.compress(f"{e.id():032x}")
    return f
