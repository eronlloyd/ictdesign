"""Two made-up floors as an architect's IFC models, to try the library's readers on.

- ``apartment-floor.ifc``: a residential floor with six apartments on a corridor, two exit
  stairs, an elevator, and an IDF off the corridor.
- ``office-suite.ifc``: a tenant suite with a reception desk, seven open cubicles, three private
  offices along a wall, a TR and a large conference room.

Both have doors, windows, furniture, plumbing fixtures, named rooms and the fire ratings of the
walls that are rated; the exterior walls give none, as models often don't. The telecom rooms are
labeled in their name, long name and object type. The ratings are typical values for a sample,
not a code review. The same script gives the same file, byte for byte.

Run: ``python examples/floor/sample_floors.py [folder]`` (needs ``ictdesign[ifc]``).
"""

import sys
from pathlib import Path

from ictdesign.ifc.guid import global_id

NOTICE = "Made-up sample by ictdesign.dev · © 2026 ictdesign.dev · CC BY 4.0"
WALL_MM, DOOR_MM = 2700.0, 2134.0
COLORS = {
    "IfcWall": (0.87, 0.86, 0.82), "IfcSlab": (0.75, 0.75, 0.73), "IfcDoor": (0.55, 0.38, 0.24),
    "IfcWindow": (0.55, 0.75, 0.88), "IfcFurniture": (0.76, 0.60, 0.42),
    "IfcSystemFurnitureElement": (0.55, 0.62, 0.70), "IfcSanitaryTerminal": (0.95, 0.95, 0.97),
    "IfcElectricAppliance": (0.70, 0.72, 0.74), "IfcAudioVisualAppliance": (0.12, 0.12, 0.14),
    "IfcCommunicationsAppliance": (0.25, 0.28, 0.32),
}  # fmt: skip


class Model:
    """One story, written an entity at a time. Lengths in mm, x to the east, y to the north."""

    def __init__(self, key: str, project: str, building: str, story: str, elevation_mm: float):
        import ifcopenshell
        import ifcopenshell.api as api

        self.key, self.api = key, api
        self.f = ifcopenshell.file(schema="IFC4")
        self.project = self._new("IfcProject", project)
        self.project.Description = NOTICE
        api.run("unit.assign_unit", self.f)  # millimeters
        ctx = api.run("context.add_context", self.f, context_type="Model")
        self.body = api.run("context.add_context", self.f, context_type="Model",
                            context_identifier="Body", target_view="MODEL_VIEW",
                            parent=ctx)  # fmt: skip
        parent = self.project
        for cls, name in (("IfcSite", "Site"), ("IfcBuilding", building),
                          ("IfcBuildingStorey", story)):  # fmt: skip
            child = self._new(cls, name)
            api.run("aggregate.assign_object", self.f, products=[child], relating_object=parent)
            parent = child
        self.level = parent
        self.level.Elevation = elevation_mm
        import numpy as np

        up = np.identity(4)
        up[2, 3] = elevation_mm / 1000
        api.run("geometry.edit_object_placement", self.f, product=self.level, matrix=up)
        self.z = elevation_mm
        self.walls: list[tuple] = []
        self.styles: dict[str, object] = {}

    def _new(self, cls: str, name: str, predefined: str | None = None):
        return self.api.run("root.create_entity", self.f, ifc_class=cls, name=name,
                            predefined_type=predefined)  # fmt: skip

    def solid(self, cls, name, ring, height, *, bottom=0.0, predefined=None):
        """An element with a vertical extrusion of ``ring``, placed at the ring's own corner."""
        import numpy as np

        e = self._new(cls, name, predefined)
        x0, y0 = min(p[0] for p in ring), min(p[1] for p in ring)
        m = np.identity(4)
        m[:3, 3] = (x0 / 1000, y0 / 1000, (self.z + bottom) / 1000)
        self.api.run("geometry.edit_object_placement", self.f, product=e, matrix=m)
        pts = [self.f.create_entity("IfcCartesianPoint", (float(x - x0), float(y - y0)))
               for x, y in ring]  # fmt: skip
        line = self.f.create_entity("IfcPolyline", pts + pts[:1])
        profile = self.f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, line)
        rep = self.api.run("geometry.add_profile_representation", self.f, context=self.body,
                           profile=profile, depth=height / 1000)  # fmt: skip
        self.api.run("geometry.assign_representation", self.f, product=e, representation=rep)
        if cls in COLORS:
            self.api.run("style.assign_representation_styles", self.f, shape_representation=rep,
                         styles=[self._style(cls)])  # fmt: skip
        return e

    def _style(self, cls):
        if cls not in self.styles:
            r, g, b = COLORS[cls]
            s = self.api.run("style.add_style", self.f, name=cls.removeprefix("Ifc"))
            look = {
                "SurfaceColour": {"Name": None, "Red": r, "Green": g, "Blue": b},
                "Transparency": 0.6 if cls == "IfcWindow" else 0.0,
            }
            self.api.run("style.add_surface_style", self.f, style=s,
                         ifc_class="IfcSurfaceStyleShading", attributes=look)  # fmt: skip
            self.styles[cls] = s
        return self.styles[cls]

    def _stand(self, e):
        self.api.run("spatial.assign_container", self.f, products=[e],
                     relating_structure=self.level)  # fmt: skip

    def _pset(self, e, name, **properties):
        pset = self.api.run("pset.add_pset", self.f, product=e, name=name)
        self.api.run("pset.edit_pset", self.f, pset=pset, properties=properties)

    def room(self, name, long_name, *ring, telecom=""):
        """A room: two opposite corners, or all of them."""
        if len(ring) == 2:
            (x0, y0), (x1, y1) = ring
            ring = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        e = self.solid("IfcSpace", name, ring, WALL_MM, predefined="INTERNAL")
        e.LongName = long_name
        if telecom:
            e.ObjectType = telecom
        self.api.run("aggregate.assign_object", self.f, products=[e], relating_object=self.level)
        return e

    def zone(self, name, long_name, rooms):
        """The rooms of one dwelling, as a zone."""
        z = self._new("IfcZone", name)
        z.LongName = long_name
        for r in rooms:
            self.api.run("group.assign_group", self.f, products=[r], group=z)

    def wall(self, name, x0, y0, x1, y1, rating="", external=False):
        """A wall between two corners; without a ``rating`` the model says nothing about fire."""
        e = self.solid("IfcWall", name, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)), WALL_MM)
        self._stand(e)
        if rating:
            self._pset(e, "Pset_WallCommon", IsExternal=external, FireRating=rating)
        else:
            self._pset(e, "Pset_WallCommon", IsExternal=external)
        self.walls.append((e, x0, y0, x1, y1))

    def _hole(self, cls, name, x, y, width, height, sill, thick):
        """A door or a window centered at (x, y), in the wall that is there."""
        wall, x0, y0, x1, y1 = next(w for w in self.walls
                                    if w[1] <= x <= w[3] and w[2] <= y <= w[4])  # fmt: skip
        flat = x1 - x0 > y1 - y0
        half = width / 2
        if flat:
            box, mid = (x - half, y0, x + half, y1), (y0 + y1) / 2
            leaf = (x - half, mid - thick / 2, x + half, mid + thick / 2)
        else:
            box, mid = (x0, y - half, x1, y + half), (x0 + x1) / 2
            leaf = (mid - thick / 2, y - half, mid + thick / 2, y + half)
        if box[0] < x0 or box[1] < y0 or box[2] > x1 or box[3] > y1:
            raise ValueError(f"{name} does not fit in its wall")

        def ring(b):
            return (b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])

        void = self.solid("IfcOpeningElement", f"Opening {name}", ring(box), height, bottom=sill,
                          predefined="OPENING")  # fmt: skip
        self.api.run("feature.add_feature", self.f, feature=void, element=wall)
        if cls is None:
            return
        e = self.solid(cls, name, ring(leaf), height, bottom=sill)
        e.OverallWidth, e.OverallHeight = float(width), float(height)
        self._stand(e)
        self.api.run("feature.add_filling", self.f, opening=void, element=e)

    def door(self, name, x, y, width=915.0):
        self._hole("IfcDoor", name, x, y, width, DOOR_MM, 0.0, 45.0)

    def opening(self, name, x, y, width):
        self._hole(None, name, x, y, width, DOOR_MM, 0.0, 0.0)

    def window(self, name, x, y, width=1500.0):
        self._hole("IfcWindow", name, x, y, width, 1500.0, 900.0, 60.0)

    def put(self, cls, predefined, name, x, y, w, d, h, bottom=0.0):
        """Something that stands in a room: its southwest corner, width, depth and height."""
        ring = ((x, y), (x + w, y), (x + w, y + d), (x, y + d))
        e = self.solid(cls, name, ring, h, bottom=bottom, predefined=predefined)
        if predefined == "USERDEFINED":
            e.ObjectType = name
        self._stand(e)

    def furniture(self, predefined, name, x, y, w, d, h=750.0):
        self.put("IfcFurniture", predefined, name, x, y, w, d, h)

    def slab(self, x0, y0, x1, y1):
        ring = (x0, y0), (x1, y0), (x1, y1), (x0, y1)
        self._stand(self.solid("IfcSlab", "Floor slab", ring, 200.0, bottom=-200.0,
                               predefined="FLOOR"))  # fmt: skip

    def write(self, path: Path) -> Path:
        """Write the file, with ids and a date that are the same on every run."""
        for n, e in enumerate(sorted(self.f.by_type("IfcRoot"), key=lambda e: e.id())):
            e.GlobalId = global_id(f"sample:{self.key}:{n}")
        # IfcOpenShell keeps some lists as sets, in no fixed order.
        for e in (*self.f.by_type("IfcRelationship"), *self.f.by_type("IfcUnitAssignment")):
            for many in ("RelatedObjects", "RelatedElements", "Units"):
                if isinstance(getattr(e, many, None), tuple):
                    setattr(e, many, sorted(getattr(e, many), key=lambda x: x.id()))
        name = self.f.header.file_name
        name.name, name.time_stamp = path.name, "2026-12-25T00:00:00"
        name.organization = ("ictdesign.dev",)
        self.f.write(str(path))
        return path


def _apartment(m: Model, no: str, title: str, at, wide: float, living: float, bed: float,
               beds: int, wing: bool = False) -> None:  # fmt: skip
    """One apartment. ``at(u, v)`` gives the plan point ``u`` along the unit and ``v`` in from
    its windows; the corridor is at ``v`` = 8400. ``bed`` is how deep the bedrooms are."""

    def box(u0, v0, u1, v1):
        (xa, ya), (xb, yb) = at(u0, v0), at(u1, v1)
        return min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)

    def room(tag, name, *b):
        x0, y0, x1, y1 = box(*b)
        rooms.append(m.room(f"{no}-{tag}", f"Unit {no} {name}", (x0, y0), (x1, y1)))

    def wall(*b):
        walls.append(1)
        m.wall(f"Partition {no}-{len(walls)}", *box(*b), rating="NR")

    def put(cls, kind, name, u, v, w, d, h):
        x0, y0, x1, y1 = box(u, v, u + w, v + d)
        m.put(cls, kind, name, x0, y0, x1 - x0, y1 - y0, h)

    def chairs(*spots):
        for u, v in spots:
            put("IfcFurniture", "CHAIR", "Dining chair", u, v, 450, 450, 850)

    rooms, walls = [], []
    t = 115.0
    hall0, hall1 = bed + t, bed + t + 1100
    wet = hall1 + t
    right = living + t
    room("LIV", "Living and Kitchen", 0, 0, living, 8400)
    room("HALL", "Hall", right, hall0, wide, hall1)
    wall(living, 0, right, 8400)
    m.opening(f"{no} hall", *at(living + t / 2, (hall0 + hall1) / 2), 1000)
    each = (wide - right - t * (beds - 1)) / beds
    wall(right, bed, wide, hall0)
    for n in range(beds):
        u = right + n * (each + t)
        room(f"BR{n + 1}", f"Bedroom {n + 1}", u, 0, u + each, bed)
        if n:
            wall(u - t, 0, u, bed)
        m.door(f"D{no}-BR{n + 1}", *at(u + 700, bed + t / 2), 813)
        m.window(f"W{no}-BR{n + 1}", *at(u + each / 2, -150), 1400)
        put("IfcFurniture", "BED", "Queen bed", u + each - 2100, 900, 2050, 1525, 600)
        put("IfcFurniture", "TABLE", "Nightstand", u + each - 480, 380, 450, 450, 600)
        put("IfcFurniture", None, "Dresser", u + 50, 1000, 450, 1400, 900)
    # Baths and the laundry, between the hall and the corridor.
    split = [right, right + 2400] + ([wide - 1700 - t] if beds == 2 else [])
    wall(right, hall1, wide, wet)
    room("BATH1", "Bath 1", right, wet, right + 2400, 8400)
    wall(split[1], wet, split[1] + t, 8400)
    m.door(f"D{no}-BATH1", *at(right + 1200, hall1 + t / 2), 762)
    put("IfcSanitaryTerminal", "BATH", "Bathtub", right + 50, 7600, 1525, 760, 500)
    put("IfcSanitaryTerminal", "TOILETPAN", "Toilet", right + 1900, 7650, 450, 700, 750)
    put("IfcSanitaryTerminal", "WASHHANDBASIN", "Lavatory", right + 1850, 6400, 500, 900, 850)
    end = split[2] if beds == 2 else wide
    room("LDRY", "Laundry and Closet", split[1] + t, wet, end, 8400)
    m.door(f"D{no}-LDRY", *at((split[1] + t + end) / 2, hall1 + t / 2), 762)
    put("IfcElectricAppliance", "WASHINGMACHINE", "Stacked washer and dryer",
        split[1] + t + 50, 7600, 700, 750, 1900)  # fmt: skip
    put("IfcCommunicationsAppliance", "USERDEFINED", f"Unit {no} structured media panel",
        end - 420, 8290, 370, 100, 700)  # fmt: skip
    if beds == 2:
        wall(end, wet, end + t, 8400)
        room("BATH2", "Bath 2", end + t, wet, wide, 8400)
        m.door(f"D{no}-BATH2", *at(end + t + 850, hall1 + t / 2), 762)
        put("IfcSanitaryTerminal", "SHOWER", "Shower", wide - 1650, 7500, 1600, 850, 2000)
        put("IfcSanitaryTerminal", "TOILETPAN", "Toilet", wide - 750, 6500, 700, 450, 750)
        put("IfcSanitaryTerminal", "WASHHANDBASIN", "Lavatory", end + t + 50, 6500, 450, 600, 850)
    # Living and kitchen: sofa at the window end, kitchen along the wall by the corridor.
    m.window(f"W{no}-LIV", *at(living / 2, -150), 2000)
    put("IfcFurniture", "SOFA", "Sofa", 100, 900, 900, 2100, 800)
    put("IfcFurniture", "TABLE", "Coffee table", 1300, 1350, 600, 1200, 450)
    put("IfcFurniture", None, "Media console", living - 450, 1200, 400, 1500, 500)
    put("IfcAudioVisualAppliance", "DISPLAY", "Television", living - 100, 1300, 60, 1300, 700)
    put("IfcFurniture", "TABLE", "Dining table", 1300, 3700, 900, 1300, 750)
    chairs((800, 3750), (800, 4450), (2250, 3750), (2250, 4450))
    put("IfcFurniture", None, "Kitchen counter", 50, 5300, 635, 1100, 900)
    put("IfcElectricAppliance", "ELECTRICCOOKER", "Range", 50, 6400, 635, 762, 900)
    put("IfcFurniture", None, "Kitchen counter", 50, 7162, 635, 400, 900)
    put("IfcElectricAppliance", "FRIDGE_FREEZER", "Refrigerator", 50, 7600, 760, 750, 1750)
    m.door(f"D{no}", *at(living - 700, 8475))
    if wing:  # a second bedroom and bath behind the elevator and the IDF
        far, u = wide + 4800, wide + t
        room("HALL2", "Back Hall", u, hall0, wide + 1700, 5800)
        wall(wide, hall1, u, 5800)
        wall(wide, 0, wide + t, hall0)
        wall(wide + t, bed, far, hall0)
        room("BR2", "Bedroom 2", u, 0, far, bed)
        m.door(f"D{no}-BR2", *at(wide + 900, bed + t / 2), 813)
        m.window(f"W{no}-BR2", *at(wide + 2500, -150), 1800)
        wall(wide + 1700, hall0, wide + 1700 + t, 5800)
        room("BATH2", "Bath 2", wide + 1700 + t, hall0, far, 5800)
        m.door(f"D{no}-BATH2", *at(wide + 1700 + t / 2, hall0 + 750), 762)
        put("IfcSanitaryTerminal", "SHOWER", "Shower", far - 950, hall0 + 50, 900, 1300, 2000)
        put("IfcSanitaryTerminal", "TOILETPAN", "Toilet", far - 1500, hall0 + 50, 450, 700, 750)
        put("IfcSanitaryTerminal", "WASHHANDBASIN", "Lavatory", far - 2700, hall0 + 50, 900, 500,
            850)  # fmt: skip
        put("IfcFurniture", "BED", "Queen bed", far - 2100, 1700, 2050, 1525, 600)
        put("IfcFurniture", "TABLE", "Nightstand", far - 480, 1180, 450, 450, 600)
        put("IfcFurniture", "DESK", "Desk", u + 300, 100, 1200, 600, 750)
        put("IfcFurniture", "CHAIR", "Desk chair", u + 650, 800, 500, 500, 900)
    m.zone(f"Unit {no}", title, rooms)


def apartment_floor(folder: Path) -> Path:
    """Six apartments, three on each side of a corridor, with an IDF off the corridor."""
    m = Model("apartment", "Sample apartment building", "Building A", "Level 2", 3200.0)
    west, east, top = 2900.0, 32100.0, 18900.0
    m.slab(-300, -300, 35300, top + 300)
    m.wall("Exterior wall south", -300, -300, 35300, 0, external=True)
    m.wall("Exterior wall north", -300, top, 35300, top + 300, external=True)
    m.wall("Exterior wall west", -300, 0, 0, top, external=True)
    m.wall("Exterior wall east", 35000, 0, 35300, top, external=True)
    m.wall("Corridor wall south", 0, 8400, 35000, 8550, rating="1 HR")
    m.wall("Corridor wall north 1", west, 10350, 19100, 10500, rating="1 HR")
    m.wall("Corridor wall north 2", 24100, 10350, east, 10500, rating="1 HR")
    # At each end of the corridor, a stair to the north and a storage room to the south.
    for n, x0, side in ((1, 0, 2700), (2, 32300, 32100)):
        m.wall(f"CMU stair wall {n}", side, 10350, side + 200, top, rating="2 HR")
        m.wall(f"CMU stair front {n}", x0, 10350, x0 + 2700, 10500, rating="2 HR")
        m.room(f"ST-{n}", f"Exit Stair {n}", (x0, 10500), (x0 + 2700, top))
        m.door(f"D-ST{n}", x0 + 1350, 10425)
        m.wall(f"Storage wall {n}", side, 0, side + 200, 8400, rating="1 HR")
        m.room(f"STO-{n}", f"Tenant Storage {n}", (x0, 0), (x0 + 2700, 8400))
        m.door(f"D-STO{n}", x0 + 1350, 8475)
        m.window(f"W-COR{n}", -150 if n == 1 else 35150, 9450, 1200)
    m.room("COR", "Corridor", (0, 8550), (35000, 10350))
    # The core on the north side: an elevator and the IDF, both off the corridor.
    m.wall("CMU elevator wall 1", 19100, 10350, 19300, 13100, rating="2 HR")
    m.wall("CMU elevator wall 2", 21700, 10350, 21900, 12900, rating="2 HR")
    m.wall("CMU elevator wall 3", 19300, 12900, 21900, 13100, rating="2 HR")
    m.wall("CMU elevator front", 19300, 10350, 21700, 10500, rating="2 HR")
    m.wall("IDF wall north", 21900, 12900, 23900, 13100, rating="1 HR")
    m.wall("IDF wall south", 21900, 10350, 23900, 10500, rating="1 HR")
    m.wall("Unit separation 205/206", 23900, 10350, 24100, top, rating="1 HR")
    m.room("ELEV", "Elevator Shaft", (19300, 10500), (21700, 12900))
    m.door("D-ELEV", 20500, 10425, 1067)
    m.room("IDF-2", "IDF - Intermediate Distribution Frame (Telecom Room)", (21900, 10500),
           (23900, 12900), telecom="Telecommunications Room")  # fmt: skip
    m.door("D-IDF2", 22500, 10425)
    m.put("IfcCommunicationsAppliance", "USERDEFINED", "IDF-2 network rack 45U, 2-post",
          22800, 12100, 483, 381, 2134)  # fmt: skip
    m.put("IfcCommunicationsAppliance", "USERDEFINED", "IDF-2 fiber and cable terminals",
          23750, 10900, 150, 900, 1200, 600)  # fmt: skip
    m.wall("Unit separation 201/202", 12500, 0, 12700, 8400, rating="1 HR")
    m.wall("Unit separation 202/203", 22300, 0, 22500, 8400, rating="1 HR")
    m.wall("Unit separation 204/205", 10900, 10500, 11100, top, rating="1 HR")
    for no, x in (("201", west), ("202", 12700.0), ("203", 22500.0)):
        _apartment(m, no, f"Unit {no}, 2 bedrooms", lambda u, v, x=x: (x + u, v), 9600, 3600, 3900,
                   2)  # fmt: skip
    for no, x, wing in (("204", west, False), ("205", 11100.0, True), ("206", 24100.0, False)):
        _apartment(m, no, f"Unit {no}, {'2 bedrooms' if wing else '1 bedroom'}",
                   lambda u, v, x=x: (x + u, top - v), 8000, 4000, 4000, 1, wing)  # fmt: skip
    return m.write(folder / "apartment-floor.ifc")


def _cubicle(m: Model, n: int, x: float, y: float, up: bool) -> None:
    """A 6 ft cubicle, 1829 mm square, open to the north (``up``) or to the south."""
    size, t = 1829.0, 50.0

    def put(cls, kind, name, u, v, w, d, h):
        m.put(cls, kind, name, x + u, y + (v if up else size - v - d), w, d, h)

    system = "IfcSystemFurnitureElement"
    put(system, "PANEL", f"Cubicle {n} panel, back", 0, 0, size, t, 1350)
    put(system, "PANEL", f"Cubicle {n} panel, side", 0, t, t, size - t, 1350)
    put(system, "WORKSURFACE", f"Cubicle {n} worksurface", t, t, size - t, 700, 735)
    put(system, "WORKSURFACE", f"Cubicle {n} return worksurface", t, t + 700, 600, 700, 735)
    put("IfcFurniture", "CHAIR", f"Cubicle {n} task chair", 950, 850, 600, 600, 950)


def office_suite(folder: Path) -> Path:
    """A tenant suite: reception, open office, three private offices, a TR and a conference
    room."""
    m = Model("office", "Sample office building", "Building B", "Level 3", 8400.0)
    wide, top, t = 20000.0, 12500.0, 115.0
    m.slab(-200, -200, wide + 200, top + 200)
    m.wall("Exterior wall north", -200, top, wide + 200, top + 200, external=True)
    m.wall("Exterior wall west", -200, 0, 0, top, external=True)
    m.wall("Tenant separation east", wide, 0, wide + 200, top, rating="1 HR")
    m.wall("Building corridor wall south", -200, -200, wide + 200, 0, rating="1 HR")
    # Three private offices along the north wall, then the TR.
    line = 8900.0
    m.wall("Partition offices front", 0, line - t, 10130, line, rating="NR")
    for n, x in enumerate((0.0, 3415.0, 6830.0), start=1):
        number = f"30{n + 3}"
        m.room(number, f"Private Office {n}", (x, line), (x + 3300, top))
        if n < 3:
            m.wall(f"Partition {number}", x + 3300, line, x + 3300 + t, top, rating="NR")
        m.door(f"D{number}", x + 700, line - t / 2)
        m.window(f"W{number}", x + 1650, top + 100, 1800)
        m.furniture("DESK", "Executive desk", x + 1000, 10700, 1700, 800)
        m.furniture(None, "Desk return", x + 2100, 11500, 600, 900)
        m.furniture("CHAIR", "Task chair", x + 1300, 11600, 600, 600, 950)
        m.furniture("CHAIR", "Guest chair", x + 1100, 10000, 550, 550, 850)
        m.furniture("CHAIR", "Guest chair", x + 2050, 10000, 550, 550, 850)
        m.furniture("SHELF", "Bookcase", x + 50, 11300, 350, 1100, 1800)
        m.furniture("FILECABINET", "Lateral file cabinet", x + 2800, 9300, 450, 900, 1000)
    m.wall("TR wall west", 10130, line - 150, 10280, top, rating="1 HR")
    m.wall("TR wall south", 10280, line - 150, 13245, line, rating="1 HR")
    m.wall("TR wall east", 13245, line - 150, 13395, top, rating="1 HR")
    m.room("307", "TR - Telecom Room", (10280, line), (13245, top),
           telecom="Telecommunications Room")  # fmt: skip
    m.door("D307", 12600, line - 75)
    for n, x in enumerate((10900.0, 11600.0), start=1):
        m.put("IfcCommunicationsAppliance", "USERDEFINED", f"TR network cabinet {n}, 42U",
              x, 10500, 600, 1070, 2000)  # fmt: skip
    m.put("IfcElectricDistributionBoard", "DISTRIBUTIONBOARD", "TR panelboard", 13135, 10300, 110,
          500, 900, 900)  # fmt: skip
    # Reception in the southeast corner, the conference room north of it.
    m.wall("Partition reception west", 13280, 0, 13395, line - 150, rating="NR")
    m.wall("Partition conference south", 13395, 6385, wide, 6500, rating="NR")
    m.opening("Reception to open office", 13337, 5300, 1500)
    m.room("301", "Reception", (13395, 0), (wide, 6385))
    m.door("D301", 16700, -100, 1067)
    m.furniture("DESK", "Reception desk", 15500, 4300, 2400, 800, 1050)
    m.furniture("CHAIR", "Task chair", 16400, 5200, 600, 600, 950)
    m.furniture("SOFA", "Lobby sofa", 18950, 1200, 900, 2000, 800)
    m.furniture("TABLE", "Coffee table", 17800, 1600, 700, 1200, 450)
    m.furniture("CHAIR", "Lounge chair", 13600, 1200, 800, 800, 800)
    m.furniture("CHAIR", "Lounge chair", 13600, 2300, 800, 800, 800)
    m.room("302", "Large Conference Room", (13395, 6500), (wide, top))
    m.door("D302A", 19000, 6442)
    m.door("D302B", 13337, 7600)
    m.window("W302", 16700, top + 100, 3600)
    m.furniture("TABLE", "Conference table", 14600, 8800, 4200, 1400)
    for n in range(5):
        for y in (8150.0, 10250.0):
            m.furniture("CHAIR", "Conference chair", 14750 + 800 * n, y, 600, 600, 900)
    for x in (13950.0, 18850.0):
        m.furniture("CHAIR", "Conference chair", x, 9200, 600, 600, 900)
    m.furniture(None, "Credenza", 15600, 11950, 2200, 500, 850)
    m.put("IfcAudioVisualAppliance", "DISPLAY", "Conference display 98 in", 19900, 8400, 90, 2190,
          1250, 900)  # fmt: skip
    # The open office: seven cubicles, four and three back to back, and a print area.
    m.room("303", "Open Office", (0, 0), (13280, 0), (13280, line - 150), (10130, line - 150),
           (10130, line - t), (0, line - t))  # fmt: skip
    for n in range(4):
        _cubicle(m, n + 1, 1500 + n * 1829, 2300, up=False)
    for n in range(3):
        _cubicle(m, n + 5, 1500 + n * 1829, 4129, up=True)
    for y in (1800.0, 4800.0, 7300.0):
        m.window(f"W303-{int(y / 1000)}", -100, y, 1500)
    m.put("IfcElectricAppliance", "PHOTOCOPIER", "Copier", 12300, 700, 700, 900, 1150)
    m.furniture("FILECABINET", "Lateral file cabinet", 12800, 2300, 450, 900, 1000)
    m.furniture("FILECABINET", "Lateral file cabinet", 12800, 3250, 450, 900, 1000)
    return m.write(folder / "office-suite.ifc")


def main(folder: str | Path = ".") -> list[Path]:
    """Write both floors into a folder."""
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    return [apartment_floor(out), office_suite(out)]


if __name__ == "__main__":
    for path in main(*sys.argv[1:2]):
        print(path)
