"""A made-up mixed-use building as an architect's tool writes one, for trying the library on a
whole building: parking and services below ground, shops on the street, a floor of offices for two
tenants, and two floors of apartments.

    python examples/floor/mixed_use_building.py   # writes docs/blog/files/mixed-use-building.ifc

It is built with plain IfcOpenShell and none of the library, so reading it tests what the library
does with someone else's model. A room's number is its name and what it is called is its long name,
as Revit writes them; apartments and tenants are zones. Sizes are in meters, drawn as a plan is: x
to the east and y to the south from the north-west corner.
"""

from __future__ import annotations

from collections import defaultdict
from itertools import pairwise
from pathlib import Path

FILE = Path(__file__).resolve().parents[2] / "docs" / "blog" / "files" / "mixed-use-building.ifc"
WALL = 0.15
WIDTH, DEPTH = 48.0, 24.0
ZONES: dict[str, str] = {"N": "Northline Studio", "H": "Harbor Advisors", "R": "Corner Table",
                         "S1": "Fern & Finch", "S2": "Bay Books"}  # fmt: skip

# A room: its number, what it is called, its outline between the middles of its walls, the room or
# corridor its door leads to (a number, or "out" for the street) and its tenant or apartment.
Room = tuple[str, str, list[tuple[float, float]], str, str]


def box(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def core(n: str, hall: str) -> list[Room]:
    """The stairs, elevator, telecom room and electrical room, over each other on every floor."""
    return [
        (f"{n}S1", "Stair 1", box(20, 13.2, 23, 18), hall, ""),
        (f"{n}E1", "Elevator", box(23, 13.2, 25.4, 18), hall, ""),
        (f"{n}T1", "Telecom Room", box(25.4, 13.2, 28, 18), hall, ""),
        (f"{n}P1", "Electrical Closet", box(28, 13.2, 31, 18), hall, ""),
        (f"{n}S2", "Stair 2", box(45, 13.2, 48, 18), hall, ""),
    ]


def basement() -> list[Room]:
    return [
        ("B00", "Corridor", box(20, 10.8, 48, 13.2), "B01", ""),
        ("B01", "Parking", box(0, 0, 20, 24), "out", ""),
        ("B02", "Main Electrical Room", box(20, 0, 34, 10.8), "B00", ""),
        ("B03", "Mechanical Room", box(34, 0, 48, 10.8), "B00", ""),
        ("B04", "Main Telecom Room", box(31, 13.2, 37, 18), "B00", ""),
        ("B05", "Telecom Entrance", box(37, 13.2, 41, 18), "B00", ""),
        ("B06", "Resident Storage",
         [(41, 13.2), (45, 13.2), (45, 18), (48, 18), (48, 24), (20, 24), (20, 18), (41, 18)],
         "B00", ""),
        *core("B", "B00"),
    ]  # fmt: skip


def street() -> list[Room]:
    return [
        ("100", "Corridor", box(0, 10.8, 48, 13.2), "101", ""),
        ("101", "Lobby", box(14, 0, 19, 10.8), "out", ""),
        ("102", "Retail", box(0, 0, 14, 10.8), "out", "S1"),
        ("103", "Restaurant", box(19, 0, 34, 10.8), "out", "R"),
        ("104", "Retail", box(34, 0, 48, 10.8), "out", "S2"),
        ("105", "Kitchen", box(10, 13.2, 20, 24), "100", "R"),
        ("106", "Fitness", box(0, 13.2, 10, 24), "100", ""),
        ("107", "Package Room", box(20, 18, 31, 24), "109", ""),
        ("108", "Trash", box(31, 13.2, 38, 18), "100", ""),
        ("109", "Loading",
         [(38, 13.2), (45, 13.2), (45, 18), (48, 18), (48, 24), (31, 24), (31, 18), (38, 18)],
         "100", ""),
        *core("1", "100"),
    ]  # fmt: skip


def offices() -> list[Room]:
    return [
        ("200", "Corridor", box(0, 10.8, 48, 13.2), "", ""),
        ("201", "Open Office", box(0, 0, 21, 10.8), "200", "N"),
        ("202", "Conference Room", box(21, 0, 26, 10.8), "200", "N"),
        ("203", "Conference Room", box(26, 0, 31, 10.8), "200", "N"),
        ("204", "Training Room", box(0, 13.2, 10, 24), "200", "N"),
        ("205", "Workroom", box(10, 13.2, 20, 24), "200", "N"),
        ("206", "Break Room", box(20, 18, 31, 24), "205", "N"),
        ("210", "Reception", box(31, 5, 48, 10.8), "200", "H"),
        *[(f"21{i + 1}", "Office", box(31 + 4.25 * i, 0, 35.25 + 4.25 * i, 5), "210", "H")
          for i in range(4)],
        ("215", "Men", box(31, 13.2, 35, 18), "200", ""),
        ("216", "Women", box(35, 13.2, 39, 18), "200", ""),
        ("217", "Open Office",
         [(39, 13.2), (45, 13.2), (45, 18), (48, 18), (48, 24), (31, 24), (31, 18), (39, 18)],
         "200", "H"),
        *core("2", "200"),
    ]  # fmt: skip


def apartments(n: int) -> list[Room]:
    hall = f"{n}00"
    out: list[Room] = [(hall, "Corridor", box(0, 10.8, 48, 13.2), "", "")]

    def flat(i: int, living, bedroom, bath) -> None:
        a = f"{n}{i:02d}"
        out.append((f"{a}A", "Living / Kitchen", living, hall, a))
        out.append((f"{a}B", "Bedroom", bedroom, f"{a}A", a))
        out.append((f"{a}C", "Bath", bath, f"{a}A", a))

    for i in range(6):
        x = 8.0 * i
        flat(i + 1, box(x, 0, x + 4.4, 10.8), box(x + 4.4, 0, x + 8, 6.6),
             box(x + 4.4, 6.6, x + 8, 10.8))  # fmt: skip
    flat(7, box(4, 13.2, 10, 24), box(0, 17, 4, 24), box(0, 13.2, 4, 17))
    flat(8, [(10, 13.2), (16, 13.2), (16, 18), (20, 18), (20, 24), (10, 24)],
         box(20, 18, 25.5, 24), box(16, 13.2, 20, 18))  # fmt: skip
    flat(9, [(35, 13.2), (41, 13.2), (41, 24), (31, 24), (31, 18), (35, 18)],
         box(25.5, 18, 31, 24), box(31, 13.2, 35, 18))  # fmt: skip
    out.append((f"{n}10", "Studio",
                [(41, 13.2), (45, 13.2), (45, 18), (48, 18), (48, 24), (41, 24)], hall,
                f"{n}10"))  # fmt: skip
    return [*out, *core(str(n), hall)]


# each story: its name, the height of its floor and of its ceiling above it, and its rooms
STORIES = [
    ("Basement", -3.6, 3.0, basement()),
    ("Level 1", 0.0, 3.6, street()),
    ("Level 2", 4.5, 2.7, offices()),
    ("Level 3", 8.4, 2.6, apartments(3)),
    ("Level 4", 11.5, 2.6, apartments(4)),
    ("Roof", 14.6, 0.0, []),
]


def edges(outline):
    """An outline's sides as (vertical, where, from, to)."""
    for (x0, y0), (x1, y1) in pairwise([*outline, outline[0]]):
        if x0 == x1:
            yield True, x0, min(y0, y1), max(y0, y1)
        else:
            yield False, y0, min(x0, x1), max(x0, x1)


def wall_runs(rooms: list[Room]):
    """The walls between the rooms: sides in one line joined where they meet."""
    lines = defaultdict(list)
    for room in rooms:
        for vertical, at, a, b in edges(room[2]):
            lines[vertical, at].append((a, b))
    for (vertical, at), spans in sorted(lines.items()):
        spans.sort()
        run = list(spans[0])
        for a, b in spans[1:]:
            if a > run[1]:
                yield vertical, at, *run
                run = [a, b]
            run[1] = max(run[1], b)
        yield vertical, at, *run


def door_spot(room: Room, rooms: list[Room]):
    """The longest side a room shares with the one its door leads to, or with the street."""
    if room[3] == "out":
        sides = [e for e in edges(room[2]) if e[:2] in ((False, 0.0), (True, 0.0))]
        return max(sides, key=lambda e: e[3] - e[2])
    to = next(r for r in rooms if r[0] == room[3])
    shared = [(v, at, max(a, c), min(b, d)) for v, at, a, b in edges(room[2])
              for w, on, c, d in edges(to[2]) if (v, at) == (w, on)]  # fmt: skip
    return max(shared, key=lambda e: e[3] - e[2])


def inner(outline, by: float):
    """The outline inside its walls: each corner moved in by half a wall from both its sides."""
    n = len(outline)
    out = []
    for i, (x, y) in enumerate(outline):
        (px, py), (nx, ny) = outline[i - 1], outline[(i + 1) % n]
        # clockwise as drawn, y down: inside is on the right of each side
        for (ax, ay), (bx, by_) in (((px, py), (outline[i])), ((outline[i]), (nx, ny))):
            if ax == bx:
                x += -by if by_ > ay else by
            else:
                y += by if bx > ax else -by
        out.append((round(x, 4), round(y, 4)))
    return out


def building():
    """The building as an ``ifcopenshell.file``."""
    import ifcopenshell
    import ifcopenshell.api as api
    import ifcopenshell.guid
    import numpy as np

    f = ifcopenshell.file(schema="IFC4")
    new = f.create_entity
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Market Street")
    api.run("unit.assign_unit", f, units=[new("IfcSIUnit", None, "LENGTHUNIT", None, "METRE")])
    model = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=model)  # fmt: skip
    whole = project
    for cls, name in (("IfcSite", "Site"), ("IfcBuilding", "Market Street")):
        e = api.run("root.create_entity", f, ifc_class=cls, name=name)
        api.run("aggregate.assign_object", f, products=[e], relating_object=whole)
        whole = e
    up = new("IfcDirection", (0.0, 0.0, 1.0))
    grouped = defaultdict(list)

    for name, floor_m, ceiling_m, rooms in STORIES:
        story = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=name)
        story.Elevation = floor_m
        at = np.eye(4)
        at[2, 3] = floor_m
        api.run("geometry.edit_object_placement", f, product=story, matrix=at)
        parts, spaces = [], []

        def solid(cls, label, outline, high, bottom=0.0, into=parts, story=story):
            e = api.run("root.create_entity", f, ifc_class=cls, name=label)
            pts = [new("IfcCartesianPoint", (float(x), float(-y))) for x, y in outline]
            ring = new("IfcPolyline", [*pts, pts[0]])
            profile = new("IfcArbitraryClosedProfileDef", "AREA", None, ring)
            place = new("IfcAxis2Placement3D", new("IfcCartesianPoint", (0.0, 0.0, bottom)))
            shape = new("IfcExtrudedAreaSolid", profile, place, up, high)
            rep = new("IfcShapeRepresentation", body, "Body", "SweptSolid", (shape,))
            e.Representation = new("IfcProductDefinitionShape", None, None, (rep,))
            here = new("IfcAxis2Placement3D", new("IfcCartesianPoint", (0.0, 0.0, 0.0)))
            e.ObjectPlacement = new("IfcLocalPlacement", story.ObjectPlacement, here)
            into.append(e)
            return e

        half = WALL / 2
        slab = solid("IfcSlab", f"Slab {name}", box(-half, -half, WIDTH + half, DEPTH + half),
                     0.25, -0.25)  # fmt: skip
        slab.PredefinedType = "FLOOR" if rooms else "ROOF"
        for number, called, outline, _, tenant in rooms:
            space = solid("IfcSpace", number, inner(outline, half), ceiling_m, into=spaces)
            space.LongName = called
            if tenant:
                grouped[tenant].append(space)
        for i, (vertical, at_m, a, b) in enumerate(wall_runs(rooms), 1):
            line = (box(at_m - half, a - half, at_m + half, b + half) if vertical else
                    box(a - half, at_m - half, b + half, at_m + half))  # fmt: skip
            solid("IfcWall", f"Wall {i}", line, ceiling_m)
        if rooms:
            for i in range(7):
                for j, y in enumerate((0.0, 10.8, 13.2, 24.0)):
                    x = min(max(8.0 * i, 0.2), WIDTH - 0.2)
                    y = min(max(y, 0.2), DEPTH - 0.2)
                    solid("IfcColumn", f"Column {'ABCD'[j]}{i + 1}",
                          box(x - 0.2, y - 0.2, x + 0.2, y + 0.2), ceiling_m)  # fmt: skip
        for room in rooms:
            if not room[3]:
                continue
            vertical, at_m, a, b = door_spot(room, rooms)
            wide = 1.8 if room[3] == "out" else 0.9
            starts = [a + 0.2 + 0.05 * k for k in range(int((b - a - wide - 0.4) * 20) + 1)]
            middle = a + 0.3 if b - a < 5 else (a + b - wide) / 2
            clear = [
                v
                for v in starts
                if vertical or all(v + wide < 8 * i - 0.2 or v > 8 * i + 0.2 for i in range(7))
            ]  # no column in it
            start = round(min(clear, key=lambda v: abs(v - middle)), 2)
            line = (box(at_m - half, start, at_m + half, start + wide) if vertical else
                    box(start, at_m - half, start + wide, at_m + half))  # fmt: skip
            door = solid("IfcDoor", "Double door" if wide > 1 else "Single door", line, 2.1)
            door.OverallWidth, door.OverallHeight = wide, 2.1
            sheet = api.run("pset.add_pset", f, product=door, name="Identity Data")
            api.run("pset.edit_pset", f, pset=sheet, properties={"Mark": room[0]})
        api.run("aggregate.assign_object", f, products=[story], relating_object=whole)
        # one at a time: IfcOpenShell takes several in no fixed order
        for e in spaces:
            api.run("aggregate.assign_object", f, products=[e], relating_object=story)
        for e in parts:
            api.run("spatial.assign_container", f, products=[e], relating_structure=story)

    for key, members in grouped.items():
        zone = api.run("root.create_entity", f, ifc_class="IfcZone",
                       name=ZONES.get(key, f"Apartment {key}"))  # fmt: skip
        api.run("group.assign_group", f, products=members, group=zone)
    # the same file every run: what a relationship holds in order, and GlobalIds from the ids
    for rel, held in (("IfcRelAggregates", "RelatedObjects"),
                      ("IfcRelContainedInSpatialStructure", "RelatedElements"),
                      ("IfcRelAssignsToGroup", "RelatedObjects")):  # fmt: skip
        for r in f.by_type(rel):
            setattr(r, held, sorted(getattr(r, held), key=lambda e: e.id()))
    for e in f.by_type("IfcRoot"):
        e.GlobalId = ifcopenshell.guid.compress(f"{0x1C7DE516 << 96 | e.id():032x}")
    f.header.file_name.name = FILE.name
    f.header.file_name.time_stamp = "2026-12-25T00:00:00"
    f.header.file_name.author = ("ictdesign.dev",)
    f.header.file_name.organization = ("© 2026 ictdesign.dev · CC BY 4.0",)
    return f


if __name__ == "__main__":
    building().write(str(FILE))
    print(f"Wrote {FILE}")
