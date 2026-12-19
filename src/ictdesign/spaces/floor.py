"""Floor plans: the floor, its grids and spaces, and racks placed on it in rows.

A ``Floor`` comes first, before any rack: its outline, what nothing may stand on (``Keepout``:
columns, shafts, door swings, electrical gear), how much load it carries (``Structure``), its
heights, and its ``Grid``\\s: a raised-floor tile grid lettered and numbered as TIA-606 locates
racks (``AJ05``), and the building's column grid. ``Floor.area_m2`` and ``net_area_m2`` give the
areas, and ``capacity`` finds the rows a rack type fits in, with its clearances, before any
rack is placed.

``Space`` marks a functional area as TIA-942 and TIA-569 name them (an MDA, HDA, ZDA or EDA,
an entrance room, a telecommunications room or enclosure, a work area): an outline on the
floor, with heights for a volume. ``RackGroup`` and ``RackRole`` organize racks as NetBox does,
with its status, tenant, tags and facility ID on each ``PlacedRack``.

A ``Layout`` holds the floor, its spaces, its pathways and the placed racks. ``Layout.row``
places a row of racks side by side, facing one way, as one rack group; ``Layout.check`` finds
racks off the floor, on a keepout, overlapping, in another's clearance, off the tile grid, out
of line with their row, outside their space, over the floor's load rating or with no pathway
over them; ``floor_plan`` draws it all.

Plan coordinates are mm, x to the east and y to the south (down the page, as in SVG), with
north up. Racks face north, south, east or west.

>>> floor = Floor("Computer room", rect(0, 0, 9600, 7200), grids=(Grid(),))
>>> floor.area_m2
69.12
>>> floor.grids[0].location(650, 1250)
'AB03'
"""

from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import floor as _floor
from math import hypot, isclose

from .._compat import alias, keywords, renamed, renamed_args
from ..draw import (
    INK,
    MUTED,
    Circle,
    Dim,
    Drawing,
    Group,
    Line,
    Meta,
    Polygon,
    Polyline,
    Rect,
    Style,
    Text,
    fit_size,
    standard_layers,
    text_width,
)
from ..errors import ICTDesignError
from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, grow_box
from ..precision import COINCIDENT_MM
from ..problems import Problem as BaseProblem
from .clearances import Clearance, zones
from .rack_views import frame
from .racks import Rack, check


class LayoutError(ICTDesignError):
    """A floor, grid, space or placed rack the library can't use."""


FACINGS = {"north": (0.0, -1.0), "south": (0.0, 1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}
STATUSES = ("planned", "reserved", "available", "active", "deprecated")  # NetBox rack status
G = 9.80665


def rect(x: float, y: float, w: float, h: float) -> tuple[Point, ...]:
    """A rectangle as an outline (clockwise on the page).

    Parameters
    ----------
    x
        The left edge.
    y
        The top edge.
    w
        The width.
    h
        The height.

    Returns
    -------
    tuple[tuple[float, float], ...]
        The outline's points.
    """
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def polygon_area(points) -> float:
    """Area of a simple polygon in the units squared (shoelace).

    Parameters
    ----------
    points
        The polygon's points.

    Returns
    -------
    float
        The area.
    """
    s = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True):
        s += x1 * y2 - x2 * y1
    return abs(s) / 2


def _inside(p: Point, poly) -> bool:
    """Point in polygon (even-odd), points on an edge counted inside."""
    x, y = p
    n = len(poly)
    hit = False
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        if (
            min(x1, x2) - COINCIDENT_MM <= x <= max(x1, x2) + COINCIDENT_MM
            and min(y1, y2) - COINCIDENT_MM <= y <= max(y1, y2) + COINCIDENT_MM
            and isclose((x2 - x1) * (y - y1), (y2 - y1) * (x - x1), abs_tol=1e-3)
        ):
            return True  # on the edge  # fmt: skip
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def _box_in(b: Box, poly) -> bool:
    """A box wholly inside a polygon: its corners and middle inside, and no polygon corner
    strictly inside it (enough for the orthogonal outlines of rooms)."""
    x0, y0, x1, y1 = b
    pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), ((x0 + x1) / 2, (y0 + y1) / 2))
    if not all(_inside(p, poly) for p in pts):
        return False
    return not any(
        x0 + COINCIDENT_MM < px < x1 - COINCIDENT_MM
        and y0 + COINCIDENT_MM < py < y1 - COINCIDENT_MM
        for px, py in poly
    )


def _cut(poly, v: float, vertical: bool) -> list[tuple[float, float]]:
    """The spans of the line x = ``v`` (``vertical``) or y = ``v`` inside a polygon."""
    hits = []
    n = len(poly)
    for i in range(n):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        a1, b1, a2, b2 = (x1, y1, x2, y2) if vertical else (y1, x1, y2, x2)
        if (a1 <= v < a2) or (a2 <= v < a1):
            hits.append(b1 + (v - a1) * (b2 - b1) / (a2 - a1))
    hits.sort()
    return list(zip(hits[::2], hits[1::2], strict=False))


# --- the floor -----------------------------------------------------------------------------


def _letters(n: int) -> str:
    """0 -> AA, 1 -> AB, 25 -> AZ, 26 -> BA: two letters, as TIA-606 grids are lettered."""
    if not 0 <= n < 26 * 26:
        raise LayoutError("A grid has at most 676 lettered lines.")
    return chr(65 + n // 26) + chr(65 + n % 26)


@renamed(origin="origin_mm", pitch="pitch_mm", pitch_y="pitch_y_mm")
@dataclass(frozen=True, slots=True)
class Grid:
    """A rectangular grid on the floor from ``origin_mm``, ``pitch_mm`` apart (``pitch_y_mm``
    across, if different). ``kind`` ``"tiles"`` is a raised-floor or planning grid, lettered along x
    from ``first`` (``AA``) and numbered along y from 1, as TIA-606 locates a rack by the tile
    under its front right corner; ``"columns"`` is a building column grid, numbered along x and
    lettered A, B, C … along y."""

    name: str = "Floor tiles"
    origin_mm: Point = (0.0, 0.0)
    pitch_mm: float = 600.0
    pitch_y_mm: float | None = None
    kind: str = "tiles"
    first: int = 0  # index of the first lettered line: 0 is AA

    def __post_init__(self):
        if self.pitch_mm <= 0 or (self.pitch_y_mm is not None and self.pitch_y_mm <= 0):
            raise LayoutError("A grid's pitch must be positive.")
        if self.kind not in ("tiles", "columns"):
            raise LayoutError("A grid's kind is tiles or columns.")

    @property
    def py(self) -> float:
        return self.pitch_y_mm or self.pitch_mm

    def cell(self, x: float, y: float) -> tuple[int, int]:
        """The cell (column, row) holding a point, from 0."""
        return (_floor((x - self.origin_mm[0]) / self.pitch_mm + 1e-9),
                _floor((y - self.origin_mm[1]) / self.py + 1e-9))  # fmt: skip

    def x_label(self, i: int) -> str:
        return _letters(self.first + i) if self.kind == "tiles" else str(i + 1)

    def y_label(self, j: int) -> str:
        if self.kind == "tiles":
            return f"{j + 1:02d}"
        return chr(65 + j) if j < 26 else _letters(j - 26)  # A … Z, then AA, AB …

    def location(self, x: float, y: float) -> str:
        """The grid location of a point: ``AB03`` for tiles (column AB, row 3), ``B-3`` for a
        column grid (the bay south-east of column line 3 and grid line B)."""
        i, j = self.cell(x, y)
        if self.kind == "tiles":
            return f"{self.x_label(i)}{self.y_label(j)}"
        return f"{self.y_label(j)}-{self.x_label(i)}"

    def point(self, location: str) -> Point:
        """The north-west corner of a tile, from its location (``AB03``)."""
        if self.kind != "tiles" or len(location) < 3 or not location[:2].isalpha():
            raise LayoutError(f"“{location}” is not a tile location such as AB03.")
        a, b = (ord(c) - 65 for c in location[:2].upper())
        i = a * 26 + b - self.first
        j = int(location[2:]) - 1
        return self.origin_mm[0] + i * self.pitch_mm, self.origin_mm[1] + j * self.py

    def snap(self, v: float, axis: int = 0) -> float:
        """The nearest grid line to ``v`` along x (``axis`` 0) or y (1)."""
        o, p = (self.origin_mm[0], self.pitch_mm) if axis == 0 else (self.origin_mm[1], self.py)
        return o + round((v - o) / p) * p

    @keywords("tol")
    def on_line(self, v: float, axis: int = 0, *, tol: float = 1.0) -> bool:
        return abs(self.snap(v, axis) - v) <= tol

    def lines(self, box: Box) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
        """The grid lines crossing ``box``: (index, x) and (index, y)."""
        x0, y0, x1, y1 = box
        i0, j0 = self.cell(x0, y0)
        i1, j1 = self.cell(x1, y1)
        xs = [(i, self.origin_mm[0] + i * self.pitch_mm) for i in range(i0, i1 + 2)]
        ys = [(j, self.origin_mm[1] + j * self.py) for j in range(j0, j1 + 2)]
        e = COINCIDENT_MM
        return ([(i, x) for i, x in xs if x0 - e <= x <= x1 + e],
                [(j, y) for j, y in ys if y0 - e <= y <= y1 + e])  # fmt: skip


@dataclass(frozen=True, slots=True)
class Keepout:
    """Where nothing may stand: a ``column``, ``shaft``, ``door`` swing, ``electrical`` gear,
    the ``working-space`` in front of it (``clearances.working_space``), cooling ``equipment``,
    or anything ``other``. With a height range above the finished floor it is overhead (or
    under the floor): a ``lighting`` fixture, a ``sprinkler`` head (``z_min_mm`` at its
    deflector), a ``duct``, a ``beam``, ``plumbing``. Only keepouts that start at the floor
    keep racks off it; the others are checked against pathways and coordination zones."""

    name: str
    outline: tuple[Point, ...]
    kind: str = "other"
    z_min_mm: float = 0.0
    z_max_mm: float | None = None  # None: up to the ceiling
    source_id: str = ""  # its id in the model it came from (spaces.keys)

    @property
    def on_floor(self) -> bool:
        return self.z_min_mm <= 0 and (self.z_max_mm is None or self.z_max_mm > 0)


@dataclass(frozen=True, slots=True)
class Structure:
    """What the floor carries: a uniformly distributed load (kN/m²), and for a raised floor the
    concentrated load one point of a tile carries (kN), the rolling load a wheel may bring
    across it (kN), its height and tile size. A rack stands on (and rolls in on) ``casters``
    points, which share its weight."""

    distributed_kn_m2: float = 7.2  # 150 lb/ft², a common rating for equipment rooms
    concentrated_kn: float | None = None
    rolling_kn: float | None = None
    raised_floor_mm: float | None = None
    tile_mm: float | None = None
    casters: int = 4
    source: str = ""


@dataclass
class Floor:
    """A floor (a NetBox location): its ``outline``, ``keepouts``, ``structure``, the clear
    ``ceiling_mm`` above the finished floor, and its ``grids`` (the first is the tile grid).
    ``elevation_mm`` puts the finished floor above the project datum and ``level`` numbers it
    (1 for the ground floor, as ``spaces.capacity.Floor.level``), for 3D models such as IFC
    (``spaces.frame``)."""

    name: str
    outline: tuple[Point, ...]
    keepouts: list[Keepout] = field(default_factory=list)
    structure: Structure = field(default_factory=Structure)
    ceiling_mm: float = 3000.0
    grids: tuple[Grid, ...] = ()
    code: str = ""  # TIA-606 floor and space, such as 1DC: racks are named 1DC.AJ06
    elevation_mm: float = 0.0  # finished floor above the project datum
    level: int | None = None

    @property
    def area_m2(self) -> float:
        return round(polygon_area(self.outline) / 1e6, 3)

    @property
    def net_area_m2(self) -> float:
        """The area less the keepouts on it."""
        kept = sum(polygon_area(k.outline) for k in self.keepouts if k.on_floor)
        return round((polygon_area(self.outline) - kept) / 1e6, 3)

    @property
    def bounds(self) -> Box:
        return bounding_box(self.outline)

    @property
    def tiles(self) -> Grid | None:
        return next((g for g in self.grids if g.kind == "tiles"), None)

    def free(self, b: Box) -> bool:
        """``b`` is on the floor and clear of every keepout."""
        return _box_in(b, self.outline) and not any(
            boxes_overlap(b, bounding_box(k.outline)) for k in self.keepouts if k.on_floor
        )


# --- spaces and rack organization ----------------------------------------------------------

SPACE_KINDS = {
    "entrance-room": ("ER", "Entrance room", "#f6e7c8"),
    "mda": ("MDA", "Main distribution area", "#dbe9f8"),
    "ida": ("IDA", "Intermediate distribution area", "#dcefe9"),
    "hda": ("HDA", "Horizontal distribution area", "#e6e1f6"),
    "zda": ("ZDA", "Zone distribution area", "#f7e1e9"),
    "eda": ("EDA", "Equipment distribution area", "#edf3dc"),
    "equipment-room": ("ER", "Equipment room", "#f6e7c8"),
    "telecommunications-room": ("TR", "Telecommunications room", "#dbe9f8"),
    "telecommunications-enclosure": ("TE", "Telecommunications enclosure", "#e6e1f6"),
    "work-area": ("WA", "Work area", "#eeeeea"),
    "computer-room": ("CR", "Computer room", "#f4f4f0"),
    "electrical-room": ("ELEC", "Electrical room", "#f8e3d4"),
    "mechanical-room": ("MECH", "Mechanical room", "#d9eef0"),
    "other": ("SUP", "Support space", "#ececec"),
}  # TIA-942 data center areas, TIA-568/569 premises spaces, then the building's other rooms


@dataclass
class Space:
    """A functional area: ``kind`` one of ``SPACE_KINDS``, an ``outline`` on the floor, and
    the volume from ``floor_mm`` to ``ceiling_mm`` above the finished floor (``None``: the
    floor's ceiling). ``parent`` nests it (an MDA inside a computer room)."""

    kind: str
    name: str
    outline: tuple[Point, ...]
    floor_mm: float = 0.0
    ceiling_mm: float | None = None
    parent: Space | None = None
    served_by: Space | None = None  # the space its cabling comes from (an HDA's MDA)
    min_area_m2: float | None = None  # a size the design or a standard sets for it
    source_id: str = ""  # its id in the model it came from (spaces.keys)

    def __post_init__(self):
        if self.kind not in SPACE_KINDS:
            raise LayoutError(f"Unknown space kind “{self.kind}”; one of {', '.join(SPACE_KINDS)}.")

    @property
    def abbreviation(self) -> str:
        return SPACE_KINDS[self.kind][0]

    @property
    def area_m2(self) -> float:
        return round(polygon_area(self.outline) / 1e6, 3)

    def holds(self, b: Box) -> bool:
        return _box_in(b, self.outline)

    def within(self, other: Space) -> bool:
        """This space is ``other`` or nested in it."""
        s: Space | None = self
        while s is not None:
            if s is other:
                return True
            s = s.parent
        return False


# Which spaces each kind may be cabled from, as TIA-942 and TIA-568 arrange them: an EDA from an
# HDA, a ZDA (on its way from an HDA) or straight from an MDA; a ZDA from an HDA or MDA; an HDA
# from an MDA or IDA; an IDA from an MDA; an MDA from the entrance room. A TR from the ER, a TE
# from a TR or the ER, a work area from a TR or TE.
SERVED_BY = {
    "eda": ("hda", "zda", "mda", "ida"),
    "zda": ("hda", "mda", "ida"),
    "hda": ("mda", "ida"),
    "ida": ("mda",),
    "mda": ("entrance-room",),
    "entrance-room": (),
    "equipment-room": ("entrance-room",),
    "telecommunications-room": ("equipment-room", "entrance-room"),
    "telecommunications-enclosure": ("telecommunications-room", "equipment-room"),
    "work-area": ("telecommunications-room", "telecommunications-enclosure"),
    "computer-room": (),
    "electrical-room": (),
    "mechanical-room": (),
    "other": (),
}


@dataclass(frozen=True, slots=True)
class RackGroup:
    """A NetBox rack group: racks placed together, such as a row or lineup."""

    slug: str
    name: str
    color: str = "#898781"


@dataclass(frozen=True, slots=True)
class RackRole:
    """A NetBox rack role: what the rack is for."""

    slug: str
    name: str
    color: str = "#898781"


@renamed(x="x_mm", y="y_mm")
@dataclass
class PlacedRack:
    """A rack on the floor: the north-west corner of its footprint at (``x_mm``, ``y_mm``),
    its front to ``facing``, and the NetBox fields that organize it."""

    rack: Rack
    x_mm: float
    y_mm: float
    facing: str = "south"
    group: RackGroup | None = None
    role: RackRole | None = None
    status: str = "planned"
    tenant: str = ""
    tags: tuple[str, ...] = ()
    facility_id: str = ""
    space: Space | None = None
    clearance: Clearance | None = None
    source_id: str = ""  # its id in the model it came from (spaces.keys)

    def __post_init__(self):
        if self.facing not in FACINGS:
            raise LayoutError(f"Facing must be one of {', '.join(FACINGS)}, not “{self.facing}”.")
        if self.status not in STATUSES:
            raise LayoutError(f"Status must be one of {', '.join(STATUSES)}.")

    @property
    def size_mm(self) -> tuple[float, float]:
        """The footprint's extent along x and y."""
        f = frame(self.rack.rack_type)
        return (f.width_mm, f.depth_mm) if self.facing in ("north", "south") else (
            f.depth_mm, f.width_mm)  # fmt: skip

    @property
    def box_mm(self) -> Box:
        """The footprint, (x0, y0, x1, y1) in mm."""
        w, h = self.size_mm
        return self.x_mm, self.y_mm, self.x_mm + w, self.y_mm + h

    size = alias("PlacedRack", "size", "size_mm")
    box = alias("PlacedRack", "box", "box_mm")

    def _axes(self) -> tuple[Point, Point, Point]:
        """Front-left corner, the direction to the rack's right and to its rear, as seen
        from in front of it."""
        fx, fy = FACINGS[self.facing]
        right = {
            "south": (1.0, 0.0),
            "north": (-1.0, 0.0),
            "east": (0.0, -1.0),
            "west": (0.0, 1.0),
        }[self.facing]  # viewer's right, looking at the front
        x0, y0, x1, y1 = self.box_mm
        corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
        fl = max(
            corners,
            key=lambda c: (c[0] * fx + c[1] * fy) * 1e6 - (c[0] * right[0] + c[1] * right[1]),
        )
        return fl, right, (-fx, -fy)

    def local(self, u: float, t: float) -> Point:
        """Plan point ``u`` mm to the rack's right of its front-left corner and ``t`` mm back."""
        (x, y), r, b = self._axes()
        return x + u * r[0] + t * b[0], y + u * r[1] + t * b[1]

    @property
    def front_right(self) -> Point:
        f = frame(self.rack.rack_type)
        return self.local(f.width_mm, 0.0)

    @property
    def front_edge(self) -> tuple[Point, Point]:
        f = frame(self.rack.rack_type)
        return self.local(0.0, 0.0), self.local(f.width_mm, 0.0)

    def zones(self) -> list[tuple[str, Box]]:
        """The clearance zones in plan, by side."""
        if not self.clearance:
            return []
        f = frame(self.rack.rack_type)
        out = []
        for z in zones(f.width_mm, f.depth_mm, self.clearance):
            a, b = self.local(z.x, z.y), self.local(z.x + z.w, z.y + z.h)
            out.append((z.side, (min(a[0], b[0]), min(a[1], b[1]),
                                 max(a[0], b[0]), max(a[1], b[1]))))  # fmt: skip
        return out

    @property
    def weight_kg(self) -> float:
        return check(self.rack).weight_kg + (self.rack.rack_type.weight_kg or 0.0)

    @property
    def load_kn_m2(self) -> float:
        """The rack's weight spread over its footprint."""
        w, h = self.size_mm
        return self.weight_kg * G / 1000 / (w * h / 1e6)


@dataclass(frozen=True, slots=True)
class Pathway:
    """A cable pathway over or under the floor: a run of ``points`` (its centerline, square
    turns), ``width_mm`` wide, its underside ``elevation_mm`` above the finished floor (negative
    under a raised floor). ``kind`` is ``overhead`` or ``underfloor``; ``service`` is
    ``telecom``, ``power`` (a busway, a power tray), kept apart by the layout's
    ``power_separation_mm``, or ``shared`` (power and telecom in one carrier, telecom cables
    allowed in it only with a ``divider``). ``depth_mm`` is its height, for sections.
    ``carrier`` (ladder, basket, runway, conduit, J-hooks and others) or a catalog ``product``
    say what is installed
    (``pathways.components``), which sweeps its bends, tees and crosses round at
    ``bend_radius_mm`` on the inside and cuts its straight runs into ``section_mm`` lengths
    (each None for the product's or carrier's usual one)."""

    name: str
    points: tuple[Point, ...]
    width_mm: float = 300.0
    elevation_mm: float = 2700.0
    kind: str = "overhead"
    service: str = "telecom"
    depth_mm: float = 100.0
    carrier: str = ""  # pathways.components.CARRIERS; "" for ladder
    product: str = ""  # a pathways.components product, such as generic:ladder-12x4
    source_id: str = ""  # its id in the model it came from (spaces.keys)
    bend_radius_mm: float | None = None  # its fittings' inside radius; None for the product's
    section_mm: float | None = None  # its straight sections' stock length; None for the usual
    divider: bool = False  # a barrier between power and telecom in a ``shared`` pathway

    def boxes(self) -> list[Box]:
        h = self.width_mm / 2
        out = []
        for (x1, y1), (x2, y2) in zip(self.points, self.points[1:], strict=False):
            out.append((min(x1, x2) - h, min(y1, y2) - h, max(x1, x2) + h, max(y1, y2) + h))
        return out


@renamed(racks="refs")
@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something in a layout that does not fit or line up: its ``kind``, a ``message`` and the
    indexes of the racks concerned (``refs``). Grid, pathway and airflow problems are
    warnings: advice rather than a mistake."""

    kind: str  # floor, keepout, overlap, clearance, grid, alignment, space, hierarchy, load,
    # pathway, separation, airflow, key, derived-height
    refs: tuple[int, ...] = ()

    def __post_init__(self):
        if self.kind in _WARNINGS and self.severity == "error":
            object.__setattr__(self, "severity", "warning")


_WARNINGS = ("grid", "pathway", "airflow", "derived-height")


@dataclass
class Layout:
    """A floor with its spaces, placed racks, pathways and perforated tiles, and (from
    ``spaces.hall``) its aisle containment, coordination zones and the heights its checks
    keep. ``check`` finds what does not fit; ``floor_plan`` draws it."""

    floor: Floor
    spaces: list[Space] = field(default_factory=list)
    racks: list[PlacedRack] = field(default_factory=list)
    pathways: list[Pathway] = field(default_factory=list)
    name: str = ""
    perforated: list[Point] = field(default_factory=list)  # perforated tiles, by a point on each
    power_separation_mm: float | None = None  # least gap between power and telecom pathways
    containment: list = field(default_factory=list)  # spaces.hall.Containment
    zones: list = field(default_factory=list)  # spaces.hall.CoordinationZone
    heights: object = None  # spaces.hall.Heights; None: its defaults
    outlets: list = field(default_factory=list)  # cabling.horizontal.Outlet
    consolidation_points: list = field(default_factory=list)  # cabling.horizontal
    devices: list = field(default_factory=list)  # cabling.devices.Device, wifi.AccessPoint
    switches: list = field(default_factory=list)  # cabling.devices.AccessSwitch
    pathway_items: list = field(default_factory=list)  # pathways.drops: drops, sleeves...
    barriers: list = field(default_factory=list)  # pathways.firestop.RatedBarrier
    systems: list = field(default_factory=list)  # pathways.systems.PathwaySystem
    bonding: list = field(default_factory=list)  # spaces.bonding.Busbar and Bond
    entrance: list = field(default_factory=list)  # spaces.entrance conduits, cables, protectors
    enclosures: list = field(default_factory=list)  # cabling.enclosures: closures, TEs, ZDAs
    risers: list = field(default_factory=list)  # spaces.backbone.Riser
    profile: str = ""  # a spaces.hall aisle profile, such as "ocp-ml"; "" checks none

    def ceiling(self, space: Space | None = None) -> float:
        """The clear height of ``space`` above the finished floor: its own ``ceiling_mm``, else
        the floor's, as every view, check and 3D export takes it."""
        if space is not None and space.ceiling_mm is not None:
            return space.ceiling_mm
        return self.floor.ceiling_mm

    def place(self, rack: Rack, x: float, y: float, **kw) -> PlacedRack:
        p = PlacedRack(rack, x, y, **kw)
        self.racks.append(p)
        return p

    @renamed_args(gap="gap_mm")
    @keywords("facing", "group", "gap_mm")
    def row(
        self,
        racks: list[Rack],
        start: Point,
        *,
        facing: str = "south",
        group: RackGroup | None = None,
        gap_mm: float = 0.0,
        **kw,
    ) -> list[PlacedRack]:
        """Racks side by side from ``start`` (the north-west corner of the row's footprint),
        eastward for a row facing north or south and southward for one facing east or west,
        ``gap_mm`` apart; each takes ``group`` and the other ``PlacedRack`` fields in ``kw``."""
        x, y = start
        out = []
        for rack in racks:
            p = self.place(rack, x, y, facing=facing, group=group, **kw)
            w, h = p.size_mm
            if facing in ("north", "south"):
                x += w + gap_mm
            else:
                y += h + gap_mm
            out.append(p)
        return out

    @keywords("status", "tag", "space")
    def select(
        self,
        group: str | None = None,
        role: str | None = None,
        *,
        status: str | None = None,
        tag: str | None = None,
        space: str | None = None,
    ) -> list[PlacedRack]:
        """Racks by group, role, status, tag or space (slugs and names)."""

        def ok(p: PlacedRack) -> bool:
            return ((group is None or (p.group and group in (p.group.slug, p.group.name)))
                    and (role is None or (p.role and role in (p.role.slug, p.role.name)))
                    and (status is None or p.status == status)
                    and (tag is None or tag in p.tags)
                    and (space is None or (p.space and space == p.space.name)))  # fmt: skip

        return [p for p in self.racks if ok(p)]

    def location(self, p: PlacedRack) -> str:
        """The rack's TIA-606 grid location: the tile under its front right corner."""
        g = self.floor.tiles
        if not g:
            return ""
        # the tile the corner rests on: a hair inside the footprint from the corner
        x, y = p.local(frame(p.rack.rack_type).width_mm - 1, 1)
        return g.location(x, y)

    def identifier(self, p: PlacedRack) -> str:
        """The rack's TIA-606 identifier: the floor's code and its grid location (``1DC.AJ06``),
        or the location alone when the floor has no code."""
        from ..identifiers import Rack as RackId
        from ..identifiers import Space as SpaceId

        loc = self.location(p)
        if not loc:
            return ""
        x = "".join(c for c in loc if c.isalpha())
        return str(RackId(x, loc[len(x) :], SpaceId(self.floor.code) if self.floor.code else None))

    def label(self, p: PlacedRack) -> str:
        return p.rack.name or self.location(p) or p.rack.label

    def perforate(self, per_rack: int = 1) -> list[Point]:
        """Perforated tiles in every cold aisle: the tiles in front of each rack, ``per_rack``
        rows deep, added to ``perforated`` and returned. Rows facing east or west get theirs
        too."""
        if not self.floor.tiles:
            raise LayoutError("Perforated tiles need a tile grid.")
        found = _perforations(self, per_rack)
        if any(p.facing in ("east", "west") for p in self.racks):
            found += [pt for pt in _swap(_perforations(_transposed(self), per_rack))
                      if pt not in found]  # fmt: skip
        self.perforated += [pt for pt in found if pt not in self.perforated]
        return found

    def check(self) -> list[Problem]:
        """Everything that does not fit or line up; ``Problem.warning`` marks advice."""
        fl = self.floor
        out: list[Problem] = []
        names = [self.label(p) for p in self.racks]
        for i, p in enumerate(self.racks):
            b = p.box_mm
            if not _box_in(b, fl.outline):
                out.append(Problem("floor", f"{names[i]} is not wholly on the floor.", (i,)))
            for k in fl.keepouts:
                if k.on_floor and boxes_overlap(b, bounding_box(k.outline)):
                    out.append(Problem("keepout", f"{names[i]} stands on {k.name}.", (i,)))
            for j in range(i + 1, len(self.racks)):
                if boxes_overlap(b, self.racks[j].box_mm):
                    out.append(Problem("overlap", f"{names[i]} overlaps {names[j]}.", (i, j)))
            for side, z in p.zones():
                hits = [names[j] for j, q in enumerate(self.racks) if j != i
                        and boxes_overlap(z, q.box_mm)]  # fmt: skip
                hits += [k.name for k in fl.keepouts
                         if k.on_floor and boxes_overlap(z, bounding_box(k.outline))]  # fmt: skip
                if hits:
                    out.append(Problem("clearance", f"{names[i]}: {side} clearance is blocked "
                                       f"by {', '.join(hits)}.", (i,)))  # fmt: skip
                elif not _box_in(z, fl.outline):
                    out.append(Problem("clearance", f"{names[i]}: {side} clearance runs past "
                                       "the floor's edge.", (i,)))  # fmt: skip
            g = fl.tiles
            if g:
                (ax, ay), _ = p.front_edge
                if (p.facing in ("north", "south") and not g.on_line(ay, 1)) or (
                    p.facing in ("east", "west") and not g.on_line(ax, 0)
                ):
                    out.append(Problem("grid", f"{names[i]}: front is not on a tile edge.", (i,)))
            if p.space and not p.space.holds(b):
                out.append(Problem("space", f"{names[i]} is not wholly in {p.space.name}.", (i,)))
            if p.load_kn_m2 > fl.structure.distributed_kn_m2:
                out.append(Problem("load", f"{names[i]}: {p.load_kn_m2:.1f} kN/m² over its "
                                   f"footprint is more than the floor's "
                                   f"{fl.structure.distributed_kn_m2:g} kN/m².", (i,)))  # fmt: skip
            telecom = [w for w in self.pathways if w.service != "power"]
            if self.pathways and not any(
                boxes_overlap(grow_box(b, 50), pb) for w in telecom for pb in w.boxes()
            ):
                out.append(Problem("pathway", f"{names[i]} has no pathway over or under it.",
                                   (i,)))  # fmt: skip
        out += self._check_more(names)
        from .hall import check_heights

        out += check_heights(self, names)
        if self.profile:
            from .hall import check_profile

            out += check_profile(self, names=names)
        groups: dict[str, list[int]] = {}
        for i, p in enumerate(self.racks):
            if p.group:
                groups.setdefault(p.group.slug, []).append(i)
        for slug, idx in groups.items():
            fronts = {round(self.racks[i].front_edge[0][1 if self.racks[i].facing in
                                                         ("north", "south") else 0])
                      for i in idx}  # fmt: skip
            facings = {self.racks[i].facing for i in idx}
            if len(fronts) > 1 or len(facings) > 1:
                out.append(Problem("alignment", f"Row {slug}: fronts are not in one line.",
                                   tuple(idx)))  # fmt: skip
        from .keys import duplicates
        from .racks import rack_height

        for slug, idx in _by_type(self.racks).items():
            h = rack_height(self.racks[idx[0]].rack.rack_type)
            if h.basis != "published":
                which = names[idx[0]] if len(idx) == 1 else f"{len(idx)} racks"
                out.append(Problem("derived-height", f"{which} ({slug}): height {h.mm:g} mm is "
                                   f"derived from {h.source}; give the rack type's "
                                   "outer_height_mm for 3D export.", tuple(idx)))  # fmt: skip
        return out + duplicates(self)

    def _check_more(self, names: list[str]) -> list[Problem]:
        """Point and rolling loads, tile seams, spaces, perforated tiles and separation."""
        fl, st = self.floor, self.floor.structure
        out: list[Problem] = []
        g = fl.tiles
        for i, p in enumerate(self.racks):
            per_caster = p.weight_kg * G / 1000 / max(st.casters, 1)
            if st.concentrated_kn and per_caster > st.concentrated_kn:
                out.append(
                    Problem(
                        "load",
                        f"{names[i]}: {per_caster:.2f} kN on each of "
                        f"{st.casters} casters is more than a tile's "
                        f"{st.concentrated_kn:g} kN concentrated load.",
                        (i,),
                    )
                )
            if st.rolling_kn and per_caster > st.rolling_kn:
                out.append(Problem("load", f"{names[i]}: {per_caster:.2f} kN a caster is more "
                                   f"than the {st.rolling_kn:g} kN rolling load; roll it in "
                                   "empty or over plates.", (i,)))  # fmt: skip
            if g:
                w = p.size_mm[0] if p.facing in ("north", "south") else p.size_mm[1]
                pitch = g.pitch_mm if p.facing in ("north", "south") else g.py
                edge = p.box_mm[0] if p.facing in ("north", "south") else p.box_mm[1]
                axis = 0 if p.facing in ("north", "south") else 1
                if abs(w / pitch - round(w / pitch)) < 1e-6 and not g.on_line(edge, axis):
                    out.append(Problem("grid", f"{names[i]} straddles a tile seam: its sides "
                                       "are off the tile lines.", (i,)))  # fmt: skip
        # spaces: overlaps, size and the cabling hierarchy
        for a, sa in enumerate(self.spaces):
            for sb in self.spaces[a + 1 :]:
                if sa.within(sb) or sb.within(sa):
                    continue
                if boxes_overlap(bounding_box(sa.outline), bounding_box(sb.outline)):
                    out.append(Problem("space", f"{sa.name} and {sb.name} overlap."))
            if sa.min_area_m2 and sa.area_m2 < sa.min_area_m2:
                out.append(Problem("space", f"{sa.name} is {sa.area_m2:g} m², less than the "
                                   f"{sa.min_area_m2:g} m² it needs."))  # fmt: skip
            allowed = SERVED_BY[sa.kind]
            sources = " or ".join(SPACE_KINDS[k][0] for k in allowed) or "no other space"
            if sa.served_by is not None and sa.served_by.kind not in allowed:
                by = sa.served_by
                out.append(Problem("hierarchy", f"{sa.name} ({sa.abbreviation}) is cabled from "
                                   f"{by.name} ({by.abbreviation}), but {sa.abbreviation}s are "
                                   f"cabled from {sources}."))  # fmt: skip
            elif sa.served_by is None and allowed and any(s.kind in allowed for s in self.spaces):
                out.append(Problem("hierarchy", f"{sa.name} ({sa.abbreviation}) has no space "
                                   "it is cabled from."))  # fmt: skip
        # perforated tiles belong in cold aisles
        cold = [box for *_, kind, _, box in self.aisles() if kind == "cold"]
        for x, y in self.perforated:
            if not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in cold):
                where = g.location(x, y) if g else f"({x:g}, {y:g})"
                out.append(Problem("airflow", f"Perforated tile {where} is not in a cold aisle."))
        # telecom kept apart from power
        if self.power_separation_mm:
            power = [w for w in self.pathways if w.service == "power"]
            telecom = [w for w in self.pathways if w.service != "power"]
            for a in telecom:
                for b in power:
                    gap = _pathway_gap(a, b)
                    if gap < self.power_separation_mm:
                        out.append(Problem("separation", f"{a.name} is {gap:g} mm from "
                                           f"{b.name}; keep {self.power_separation_mm:g} mm "
                                           "between telecom and power."))  # fmt: skip
        # rows facing each other should start and end together
        for a, b, kind, _, _ in self.aisles():
            ra = [p for p in self.racks if p.group and p.group.slug == a]
            rb = [p for p in self.racks if p.group and p.group.slug == b]
            k = 0 if ra[0].facing in ("north", "south") else 1  # the axis the rows run along
            ends_a = (min(p.box_mm[k] for p in ra), max(p.box_mm[k + 2] for p in ra))
            ends_b = (min(p.box_mm[k] for p in rb), max(p.box_mm[k + 2] for p in rb))
            if any(abs(u - v) > 1 for u, v in zip(ends_a, ends_b, strict=True)):
                out.append(Problem("alignment", f"Rows {a} and {b} across the {kind} aisle do "
                                   "not start and end together.",
                                   tuple(self.racks.index(p) for p in ra + rb)))  # fmt: skip
        return out

    def aisles(self) -> list[tuple[str, str, str, float, Box]]:
        """Aisles between neighboring rows: the two groups (the north one first, or the west
        one for rows facing east and west), ``cold`` where their fronts face each other and
        ``hot`` where their rears do, the aisle's width and its extent."""
        out = _aisles(self)
        if any(p.facing in ("east", "west") for p in self.racks):
            out += [(a, b, kind, w, (box[1], box[0], box[3], box[2]))
                    for a, b, kind, w, box in _aisles(_transposed(self))]  # fmt: skip
        return out


def _by_type(racks: list[PlacedRack]) -> dict[str, list[int]]:
    """Rack indexes by rack type (its slug, else its model), in order."""
    out: dict[str, list[int]] = {}
    for i, p in enumerate(racks):
        out.setdefault(p.rack.rack_type.slug or p.rack.rack_type.model, []).append(i)
    return out


def _aisles(layout: Layout) -> list[tuple[str, str, str, float, Box]]:
    """The aisles between rows facing north and south, as ``Layout.aisles`` gives them."""
    out = []
    rows: dict[str, list[PlacedRack]] = {}
    for p in layout.racks:
        if p.group and p.facing in ("north", "south"):
            rows.setdefault(p.group.slug, []).append(p)
    kinds = {("south", "north"): "cold", ("north", "south"): "hot"}
    for a, ra in rows.items():
        for b, rb in rows.items():
            kind = kinds.get((ra[0].facing, rb[0].facing))
            if not kind:
                continue
            ya = max(p.box_mm[3] for p in ra)
            yb = min(p.box_mm[1] for p in rb)
            x0 = max(min(p.box_mm[0] for p in ra), min(p.box_mm[0] for p in rb))
            x1 = min(max(p.box_mm[2] for p in ra), max(p.box_mm[2] for p in rb))
            if yb <= ya or x1 <= x0:
                continue
            if not any(boxes_overlap(p.box_mm, (x0, ya, x1, yb)) for p in layout.racks):
                out.append((a, b, kind, yb - ya, (x0, ya, x1, yb)))
    return out


def _perforations(layout: Layout, per_rack: int) -> list[Point]:
    """The tiles in front of each rack in the cold aisles between rows facing north and
    south, ``per_rack`` rows deep."""
    g = layout.floor.tiles
    found = []
    for _, _, kind, _, box in _aisles(layout):
        if kind != "cold":
            continue
        for p in layout.racks:
            if p.facing not in ("north", "south") or p.box_mm[2] <= box[0] or p.box_mm[0] >= box[2]:
                continue
            front_y = p.box_mm[3] if p.facing == "south" else p.box_mm[1]
            if not (box[1] - 1 <= front_y <= box[3] + 1):
                continue
            step = g.py if p.facing == "south" else -g.py
            x = p.box_mm[0] + 1
            while x < p.box_mm[2] - 1:
                for k in range(per_rack):
                    pt = (g.snap(x - g.pitch_mm / 2, 0) + g.pitch_mm / 2,
                          front_y + step * (k + 0.5))  # fmt: skip
                    if box[1] <= pt[1] <= box[3] and pt not in found:
                        found.append(pt)
                x += g.pitch_mm
    return found


def _box_gap(a: Box, b: Box) -> float:
    """The clear distance between two boxes in plan (0 where they touch or overlap)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _pathway_gap(a: Pathway, b: Pathway) -> float:
    """The clear distance between two pathways: in plan, or between their heights where one
    runs over the other."""
    plan = min(_box_gap(x, y) for x in a.boxes() for y in b.boxes())
    lo, hi = sorted((a, b), key=lambda w: w.elevation_mm)
    vertical = max(hi.elevation_mm - (lo.elevation_mm + lo.depth_mm), 0.0)
    return round(max(plan, vertical), 1)


# --- analysis before placing ------------------------------------------------------------------


@renamed(y="y_mm", x0="x0_mm", x1="x1_mm", width="width_mm", depth="depth_mm")
@dataclass(frozen=True, slots=True)
class Candidate:
    """A row a rack type fits in: its front edge at ``y_mm`` (facing ``facing``), from
    ``x0_mm`` to ``x1_mm``, holding ``count`` racks ``width_mm`` × ``depth_mm``. A row facing
    east or west runs north to south (``axis`` ``"y"``): its front is at x = ``y_mm`` and it
    spans y ``x0_mm`` to ``x1_mm``."""

    facing: str
    y_mm: float
    x0_mm: float
    x1_mm: float
    count: int
    width_mm: float = 600.0
    depth_mm: float = 1070.0
    axis: str = "x"

    def boxes(self) -> list[Box]:
        """The rack footprints the row holds."""
        back = self.facing in ("south", "east")
        y0 = self.y_mm - self.depth_mm if back else self.y_mm
        out = [
            (
                self.x0_mm + k * self.width_mm,
                y0,
                self.x0_mm + (k + 1) * self.width_mm,
                y0 + self.depth_mm,
            )
            for k in range(self.count)
        ]
        return out if self.axis == "x" else [(b[1], b[0], b[3], b[2]) for b in out]

    @property
    def front(self) -> tuple[Point, Point]:
        a, b = (self.x0_mm, self.y_mm), (self.x1_mm, self.y_mm)
        return (a, b) if self.axis == "x" else ((a[1], a[0]), (b[1], b[0]))


def _runs(
    layout: Layout,
    rack: Rack,
    c: Clearance,
    facing: str,
    y: float,
    step: float,
    space: Space | None = None,
) -> list[Candidate]:
    """The runs of floor a row facing ``facing`` with its front at ``y`` fits in."""
    fl = layout.floor
    f = frame(rack.rack_type)
    x0b, y0b, x1b, y1b = fl.bounds
    if facing == "south":
        band, foot = (y - f.depth_mm - c.rear_mm, y + c.front_mm), (y - f.depth_mm, y)
    else:
        band, foot = (y - c.front_mm, y + f.depth_mm + c.rear_mm), (y, y + f.depth_mm)
    if band[0] < y0b - COINCIDENT_MM or band[1] > y1b + COINCIDENT_MM:
        return []
    g = fl.tiles
    taken = [p.box_mm for p in layout.racks]
    cells = []
    x = x0b
    while x + step <= x1b + COINCIDENT_MM:
        cell = (x, band[0], x + step, band[1])
        rack_cell = (x, foot[0], x + step, foot[1])
        # the footprint and its clearances clear of the floor's edge, keepouts and racks
        ok = (fl.free(cell) and not any(boxes_overlap(cell, t) for t in taken)
              and (space is None or space.holds(rack_cell)))  # fmt: skip
        cells.append((x, ok))
        x += step
    out, run = [], None
    end = x  # the end of the last cell checked
    for x, ok in cells + [(end, False)]:
        if ok and run is None:
            run = x
        elif not ok and run is not None:
            start = run
            if g:  # the first rack on a tile edge
                start = g.snap(run, 0)
                start = start if start >= run - COINCIDENT_MM else start + g.pitch_mm
            n = int((x - start + COINCIDENT_MM) // f.width_mm)
            if n:
                out.append(
                    Candidate(facing, y, start, start + n * f.width_mm, n, f.width_mm, f.depth_mm)
                )
            run = None
    return out


_SWAP = {"north": "west", "west": "north", "south": "east", "east": "south"}


def _swap(points):
    return tuple((y, x) for x, y in points)


def _transposed(layout: Layout, spaces: dict | None = None) -> Layout:
    """The layout mirrored across the line x = y, so rows facing east or west become rows
    facing south or north: the row searches only run along x."""
    fl = layout.floor
    grids = tuple(
        replace(g, origin_mm=(g.origin_mm[1], g.origin_mm[0]), pitch_mm=g.py, pitch_y_mm=g.pitch_mm)
        for g in fl.grids
    )
    floor = replace(
        fl,
        outline=_swap(fl.outline),
        grids=grids,
        keepouts=[replace(k, outline=_swap(k.outline)) for k in fl.keepouts],
    )
    memo = spaces if spaces is not None else {}
    for sp in layout.spaces:
        memo[id(sp)] = replace(sp, outline=_swap(sp.outline))
    racks = [replace(p, x_mm=p.y_mm, y_mm=p.x_mm, facing=_SWAP[p.facing]) for p in layout.racks]
    return Layout(floor, list(memo.values()), racks)


def _swapped(space: Space | None, memo: dict) -> Space | None:
    if space is None:
        return None
    return memo.get(id(space)) or replace(space, outline=_swap(space.outline))


def _check_facing(facing: str):
    if facing not in FACINGS:
        raise LayoutError(f"Facing must be one of {', '.join(FACINGS)}.")


@renamed_args(step="step_mm")
@keywords("clearance", "facing", "step_mm", "space")
def capacity(
    layout: Layout,
    rack: Rack,
    *,
    clearance: Clearance | None = None,
    facing: str = "south",
    step_mm: float = 50.0,
    space: Space | None = None,
) -> list[Candidate]:
    """Every row a rack fits in with its front on a tile edge (or every ``step_mm`` without a
    tile grid), its footprint and front and rear clearance on the floor and clear of keepouts
    and racks already placed: the runs at each, and how many racks each holds, the first on a
    tile edge. With ``space``, only racks inside it. Rows facing east or west run north to
    south.

    Parameters
    ----------
    layout
        The floor layout.
    rack
        The rack to fit.
    clearance
        The clearance it keeps; none by default.
    facing
        The way the racks face.
    step_mm
        The step between tries where the floor has no tile grid.
    space
        A space to keep the racks inside.

    Returns
    -------
    list[Candidate]
        The rows found.
    """
    _check_facing(facing)
    if facing in ("east", "west"):
        memo: dict = {}
        t = _transposed(layout, memo)
        found = capacity(
            t,
            rack,
            clearance=clearance,
            facing=_SWAP[facing],
            step_mm=step_mm,
            space=_swapped(space, memo),
        )
        return [replace(c, facing=facing, axis="y") for c in found]
    fl = layout.floor
    g = fl.tiles
    pitch = g.py if g else step_mm
    y0b, y1b = fl.bounds[1], fl.bounds[3]
    y = g.snap(y0b, 1) if g else y0b
    out = []
    while y <= y1b + COINCIDENT_MM:
        out += _runs(layout, rack, clearance or Clearance(), facing, y, step_mm, space)
        y += pitch
    return out


@renamed_args(step="step_mm")
@keywords("clearance", "step_mm", "space", "axis")
def pack(
    layout: Layout,
    rack: Rack,
    *,
    clearance: Clearance | None = None,
    step_mm: float = 50.0,
    space: Space | None = None,
    axis: str = "x",
) -> list[Candidate]:
    """Rows packed from north to south in hot and cold aisle pairs: a row facing south, a cold
    aisle as wide as the front clearance, a row facing north, a hot aisle as wide as the rear
    clearance, and again, each row's front on a tile edge. Where a row does not fit at its
    place it moves south a tile at a time. With ``space``, only racks inside it. A first study
    of how many racks the floor (or the space) holds. ``axis`` ``"y"`` runs the rows north to
    south instead, facing west and east, packed from west to east.

    Parameters
    ----------
    layout
        The floor layout.
    rack
        The rack to pack.
    clearance
        The clearance it keeps; none by default.
    step_mm
        The step between tries where the floor has no tile grid.
    space
        A space to keep the racks inside.
    axis
        ``x`` for rows running east to west, ``y`` for north to south.

    Returns
    -------
    list[Candidate]
        The rows packed.
    """
    if axis == "y":
        memo: dict = {}
        t = _transposed(layout, memo)
        found = pack(t, rack, clearance=clearance, step_mm=step_mm, space=_swapped(space, memo))
        return [replace(c, facing=_SWAP[c.facing], axis="y") for c in found]
    if axis != "x":
        raise LayoutError("axis is x or y.")
    fl = layout.floor
    c = clearance or Clearance()
    f = frame(rack.rack_type)
    g = fl.tiles
    pitch = g.py if g else step_mm

    def up(v: float) -> float:
        if not g:
            return v
        s = g.snap(v, 1)
        return s if s >= v - COINCIDENT_MM else s + g.py

    y0b, y1b = fl.bounds[1], fl.bounds[3]
    y = up(y0b + c.rear_mm + f.depth_mm)  # first row's front, facing south
    facing = "south"
    out: list[Candidate] = []
    while y <= y1b + COINCIDENT_MM:
        runs = _runs(layout, rack, c, facing, y, step_mm, space)
        if not runs:
            y += pitch
            continue
        out += runs
        if facing == "south":  # across the cold aisle, a row facing north
            y, facing = up(y + c.front_mm), "north"
        else:  # across the hot aisle, a row facing south
            y, facing = up(y + 2 * f.depth_mm + c.rear_mm), "south"
    return out


# --- drawing -------------------------------------------------------------------------------

PLAN_STYLES = {
    "floor": Style(layer="spaces", fill="#ffffff", stroke=INK, width=60.0),
    "keepout": Style(layer="spaces/keepouts", fill="#c3c2b7", stroke="#52514e", width=8.0),
    "keepout-label": Style(layer="spaces/keepouts/labels", color="#52514e"),
    "keepout-working-space": Style(
        layer="spaces/keepouts",
        fill="#f08c00",
        opacity=0.18,
        stroke="#d9480f",
        width=10.0,
        dash=True,
    ),
    "keepout-equipment": Style(
        layer="spaces/keepouts", fill="#d6e4ea", stroke="#52514e", width=8.0
    ),
    "tile": Style(layer="grid", stroke="#e3e3df", width=4.0),
    "tile-label": Style(layer="grid/labels", color=MUTED),
    "column-grid": Style(layer="grid", stroke="#9b9a93", width=6.0, dash=True),
    "column-bubble": Style(layer="grid", fill="#ffffff", stroke="#52514e", width=6.0),
    "space-label": Style(layer="spaces/labels", color="#3d3c39"),
    "clearance": Style(
        layer="spaces/clearances",
        fill="#e34948",
        opacity=0.12,
        stroke="#b42318",
        width=6.0,
        dash=True,
    ),
    "cold-aisle-label": Style(layer="spaces/labels", color="#1c5aa3"),
    "hot-aisle-label": Style(layer="spaces/labels", color="#b42318"),
    "row-label": Style(layer="equipment/labels", color=INK),
    "rack": Style(layer="equipment", fill="#898781", stroke=INK, width=10.0),
    "rack-front": Style(layer="equipment", stroke=INK, width=30.0),
    "rack-label": Style(layer="equipment/labels", color="#ffffff"),
    "problem": Style(layer="checks", stroke="#b42318", width=40.0),
    "candidate": Style(
        layer="spaces/candidates", fill="#eef7ee", stroke="#1baf7a", width=8.0, dash=True
    ),
    "candidate-label": Style(layer="spaces/candidates/labels", color="#127a55"),
    "candidate-front": Style(layer="spaces/candidates", stroke="#127a55", width=30.0),
    "overhead": Style(layer="pathways", stroke="#c27c00", width=14.0, dash=True),
    "underfloor": Style(
        layer="underfloor", fill="#f1ecfb", stroke="#6250d6", width=10.0, dash=True
    ),
    "pathway-label": Style(layer="pathways/labels", color="#7a4e00"),
    "pathway-tag": Style(layer="pathways/labels", fill="#fffaf0", stroke="#c27c00", width=6.0),
    "title": Style(layer="notes", color=INK),
    "note": Style(layer="notes", color=MUTED),
    "perforated": Style(layer="grid/perforated", fill="#d4e8fb", stroke="#2a78d6", width=6.0),
    "perforation": Style(layer="grid/perforated", fill="#2a78d6"),
    "power": Style(
        layer="power", fill="#e34948", opacity=0.10, stroke="#a61e4d", width=14.0, dash=True
    ),
    "keepout-overhead": Style(
        layer="spaces/keepouts",
        fill="#868e96",
        opacity=0.12,
        stroke="#495057",
        width=8.0,
        dash=True,
    ),  # fmt: skip
    "containment": Style(
        layer="equipment/containment", fill="#2a78d6", opacity=0.06, stroke="#1c5aa3", width=24.0
    ),
    "containment-hot": Style(
        layer="equipment/containment", fill="#e34948", opacity=0.06, stroke="#b42318", width=24.0
    ),
    "section-line": Style(layer="notes", stroke=INK, width=24.0, dash=True),
    "section-bubble": Style(layer="notes", fill="#ffffff", stroke=INK, width=14.0),
    "section-arrow": Style(layer="notes", fill=INK),
    "containment-door": Style(
        layer="equipment/containment", fill="#ffffff", stroke="#1c5aa3", width=12.0
    ),
    "zone-label": Style(layer="spaces/zones/labels", color="#3d3c39"),
    "drop": Style(layer="pathways", fill="#ffffff", stroke="#c27c00", width=12.0),
    "outlet": Style(layer="cabling/outlets", fill="#ffffff", stroke=INK, width=14.0),
    "outlet-box": Style(layer="cabling/outlets", stroke=INK, width=10.0),
    "outlet-label": Style(layer="cabling/outlets/labels", color=INK),
    "outlet-problem": Style(layer="cabling/outlets", stroke="#d03b3b", width=24.0),
    "device": Style(layer="cabling/devices", fill="#ffffff", stroke="#5b3c88", width=14.0),
    "device-ap": Style(layer="cabling/devices", fill="#efe7fa", stroke="#5b3c88", width=18.0),
    "device-label": Style(layer="cabling/devices/labels", color="#5b3c88"),
    "device-tether": Style(layer="cabling/devices", stroke="#5b3c88", width=10.0, dash=True),
    "pathway-item": Style(
        layer="pathways/horizontal", fill="#ffffff", stroke="#c27c00", width=14.0
    ),
    "pathway-item-dot": Style(layer="pathways/horizontal", fill="#c27c00"),
    "pathway-item-label": Style(layer="pathways/horizontal/labels", color="#8a5800"),
    "barrier": Style(
        layer="spaces/fire-rated", stroke="#b42318", width=70.0, dash=True, opacity=0.75
    ),
    "barrier-floor": Style(layer="spaces/fire-rated", stroke="#b42318", width=30.0, dash=True),
    "barrier-label": Style(layer="spaces/fire-rated/labels", color="#b42318"),
    "firestop": Style(layer="pathways/firestop", fill="#fde3df", stroke="#b42318", width=14.0),
    "busbar": Style(layer="power/bonding", fill="#2f9e44", stroke="#1b6e2e", width=10.0),
    "bond": Style(layer="power/bonding", stroke="#2f9e44", width=22.0, dash=True),
    "bond-label": Style(layer="power/bonding/labels", color="#1b6e2e"),
    "entrance": Style(layer="pathways/entrance", stroke="#1c5aa3", width=60.0, opacity=0.8),
    "entrance-spare": Style(
        layer="pathways/entrance", stroke="#1c5aa3", width=60.0, dash=True, opacity=0.5
    ),
    "entrance-item": Style(layer="pathways/entrance", fill="#ffffff", stroke="#1c5aa3", width=16.0),
    "entrance-label": Style(layer="pathways/entrance/labels", color="#1c5aa3"),
    "enclosure": Style(layer="cabling/enclosures", fill="#e6f4f1", stroke="#0b7a6b", width=16.0),
    "enclosure-label": Style(layer="cabling/enclosures/labels", color="#0b7a6b"),
    "sizing-problem": Style(layer="checks", stroke="#d03b3b", width=50.0, dash=True),
    "sizing-label": Style(layer="checks/labels", color="#d03b3b"),
    "riser": Style(layer="pathways/risers", fill="#fff4e0", stroke="#8a5800", width=20.0),
    "riser-label": Style(layer="pathways/risers/labels", color="#8a5800"),
    "raceway": Style(layer="pathways/horizontal", stroke="#c27c00", width=60.0, opacity=0.6),
    "link": Style(layer="cabling/links", stroke="#2a78d6", width=18.0, opacity=0.7),
    "route-label": Style(layer="cabling/labels", color=INK),
    "hierarchy": Style(layer="cabling/hierarchy", stroke="#3d3c39", width=30.0),
    "hierarchy-label": Style(layer="cabling/hierarchy/labels", color="#3d3c39"),
    "north": Style(layer="notes", fill=INK),
    "scale-dark": Style(layer="notes", fill=INK),
    "scale-light": Style(layer="notes", fill="#ffffff", stroke=INK, width=6.0),
}


ROUTE_COLORS = ("#d6338a", "#0b7285", "#e8590c", "#5f3dc4", "#2b8a3e", "#1864ab")

_STATUS_COLORS = {
    "planned": "#a5c8f0",
    "reserved": "#eda100",
    "available": "#c3c2b7",
    "active": "#1baf7a",
    "deprecated": "#e34948",
}


def _zone_label(kind: str) -> str:
    from .hall import ZONE_KINDS

    return ZONE_KINDS[kind].label


def _coordination(d: Drawing, layout: Layout, sections, elevations=()) -> None:
    """Coordination zones tinted, aisle containment outlined and section lines marked."""
    if layout.zones:
        from .hall import ZONE_KINDS
    for z in layout.zones:
        color = ZONE_KINDS[z.kind].color
        d.styles[f"zone-{z.kind}"] = Style(fill=color, opacity=0.14, stroke=color, width=12.0,
                                           dash=True, layer="spaces/zones")  # fmt: skip
        band = f"{z.z_min_mm:g}–{z.z_max_mm:g} AFF"
        d.add(Polygon(z.shape, style=f"zone-{z.kind}", title=f"{z.name} · {band}"))
        bx = bounding_box(z.shape)
        d.add(Text(bx[0] + 80, bx[1] + 110, f"{z.name} · {band}", 110, anchor="start",
                   style="zone-label"))  # fmt: skip
    for c in layout.containment:
        b = c.box(layout)
        if b:
            style = "containment-hot" if c.kind == "hot" else "containment"
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=style, title=c.label))
            if c.doors:  # sliding doors across each end of the aisle, in two leaves
                for x in (b[0], b[2]):
                    mid = (b[1] + b[3]) / 2
                    for y0, y1 in ((b[1], mid - 20), (mid + 20, b[3])):
                        d.add(Rect(x - 40, y0, 80, y1 - y0, style="containment-door",
                                   title=f"{c.label}: door"))  # fmt: skip
    for sl in sections:
        (ax, ay), (bx_, by_) = sl.start, sl.end
        ux, uy = sl.direction
        lx, ly = sl.look
        d.add(Line(ax, ay, bx_, by_, style="section-line"))
        for (px, py), k in ((sl.start, -1), (sl.end, 1)):
            _bubble(d, px + k * ux * 400, py + k * uy * 400, sl.name, sl.sheet, (lx, ly))
    for em in elevations:
        racks = [p for p in layout.racks if p.group and p.group.slug == em.group]
        if not racks:
            raise LayoutError(f"No racks in group “{em.group}”.")
        b = (min(p.box_mm[0] for p in racks), min(p.box_mm[1] for p in racks),
             max(p.box_mm[2] for p in racks), max(p.box_mm[3] for p in racks))  # fmt: skip
        fx, fy = FACINGS[racks[0].facing]
        if em.face == "rear":
            fx, fy = -fx, -fy
        # a quarter of the way along the row, clear of the aisle's label at its middle
        cx = b[0] + (b[2] - b[0]) * (0.25 if fy else 0.5)
        cy = b[1] + (b[3] - b[1]) * (0.25 if fx else 0.5)
        half = ((b[2] - b[0]) * abs(fx) + (b[3] - b[1]) * abs(fy)) / 2
        mx, my = cx + fx * (half + 900), cy + fy * (half + 900)
        _bubble(d, mx, my, em.name, em.sheet, (-fx, -fy))


def _bubble(d: Drawing, cx: float, cy: float, name: str, sheet: str, look: Point) -> None:
    """A view marker: a bubble with the view's name (over its sheet, split by a line) and an
    arrow the way it looks. A bubble that names its sheet links to it (``#A-301``), so it
    jumps there in a set's PDF."""
    lx, ly = look
    parts: list = [Circle(cx, cy, 260, style="section-bubble")]
    if sheet:
        parts += [Line(cx - 260, cy, cx + 260, cy, style="section-bubble"),
                  Text(cx, cy - 115, name, 170, style="title"),
                  Text(cx, cy + 120, sheet, 110, style="title")]  # fmt: skip
    else:
        parts.append(Text(cx, cy, name, 220, style="title"))
    tx, ty = cx + lx * 430, cy + ly * 430
    parts.append(Polygon(((tx + lx * 200, ty + ly * 200), (tx - ly * 170, ty + lx * 170),
                          (tx + ly * 170, ty - lx * 170)), style="section-arrow"))  # fmt: skip
    href = _sheet_href(sheet)
    if href:
        d.add(Group(tuple(parts), title=f"View {name} on sheet {sheet}", meta=Meta(href=href)))
    else:
        d.add(*parts)


def _sheet_href(sheet: str) -> str:
    """The link to sheet ``sheet`` of a set, or ``""`` when it can't name a page."""
    from ..draw.links import LinkError, sheet_link

    try:
        return sheet_link(sheet) if sheet else ""
    except LinkError:
        return ""


class _IfcIds:
    """The IFC GlobalIds a floor plan's parts carry as ``Meta`` data (``ifc_guid``), the ones
    ``ifc.ifc_model`` gives the same parts: a rack, space or keepout has one; a pathway run
    lists its segments (or J-hooks), as a run splits where it meets a fitting."""

    def __init__(self, layout: Layout) -> None:
        self.layout = layout
        self._runs: dict[str, list[str]] | None = None
        self._systems: dict[str, dict[str, str]] | None = None

    def runs(self) -> dict[str, list[str]]:
        if self._runs is None:
            from ..ifc.guid import global_id
            from ..pathways.components import ComponentError, components
            from .keys import run_key

            self._runs = {}
            try:
                parts = components(self.layout) if self.layout.pathways else []
            except ComponentError:  # the plan still draws; ifc_model reports the problem
                parts = []
            for w in self.layout.pathways:
                for n, b in enumerate(w.boxes(), 1):
                    k = run_key(w, n)
                    self._runs[k] = [
                        global_id(c.key) for c in parts if c.pathway == w.name and (
                            c.key == k or c.key.startswith(f"{k}:") if c.kind == "segment"
                            else c.kind == "jhook" and b[0] <= c.points[0][0] <= b[2]
                            and b[1] <= c.points[0][1] <= b[3])]  # fmt: skip
        return self._runs

    def meta(self, key: str, kind: str, named: bool = True) -> Meta:
        """The part's ``Meta``: its key as the id, unless the key is only where the part is (a
        rack with no facility ID or name, keyed by its grid location), which ``draw.diff``
        must not take for who it is, so that a move is still found as one."""
        from ..ifc.guid import global_id

        runs = self.runs() if kind == "pathway" else {}
        guids = " ".join(runs.get(key, [])) if kind == "pathway" else global_id(key)
        data = {"ifc_guid": guids} if guids else {}
        if kind == "pathway" and key in self.systems():
            data.update(self.systems()[key])
        return Meta.of(key if named else "", kind, **data)

    def systems(self) -> dict[str, dict[str, str]]:
        """Each run key of a pathway in a system (``pathways.systems``): the system's name and
        service, for styles to pick by; empty when the layout has no systems."""
        if self._systems is None:
            from .keys import run_key

            self._systems = {}
            ways = {w.name: w for w in self.layout.pathways}
            for s in getattr(self.layout, "systems", ()):
                for m in s.pathways:
                    w = ways.get(m)
                    if w is None:
                        continue
                    for n in range(1, len(w.points)):
                        self._systems[run_key(w, n)] = {
                            "system": s.name,
                            "service": s.service or w.service,
                        }
        return self._systems


OUTLET_MM = 360.0  # an outlet symbol's width on the plan


def _outlets(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.outlets``: the TIA triangle, point down, at each outlet's point, boxed for
    a floor box and ringed at a ceiling, with its tag beside it."""
    from ..cabling.horizontal import check, jack_summary

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    w = OUTLET_MM
    h = w * 0.866
    for o in layout.outlets:
        x, y = o.x_mm, o.y_mm
        tri = ((x - w / 2, y - h / 2), (x + w / 2, y - h / 2), (x, y + h / 2))
        if o.mounting == "floor":
            d.add(Rect(x - w * 0.7, y - w * 0.7, w * 1.4, w * 1.4, style="outlet-box"))
        elif o.mounting == "ceiling":
            d.add(Circle(x, y, w * 0.75, style="outlet-box"))
        d.add(Polygon(tri, style="outlet", title=f"{o.tag} · {o.type.name} · {jack_summary(o)}"))
        if o.tag in flagged:
            d.add(Circle(x, y, w, style="outlet-problem"))
        d.add(Text(x + w * 0.85, y, o.tag, 140, anchor="start", style="outlet-label"))
    for c in layout.consolidation_points:
        x, y = c.x_mm, c.y_mm
        diamond = ((x, y - w * 0.7), (x + w * 0.7, y), (x, y + w * 0.7), (x - w * 0.7, y))
        d.add(
            Polygon(
                diamond, style="outlet", title=f"{c.tag} · consolidation point · {c.ports} ports"
            )
        )
        d.add(Text(x, y, "CP", 110, style="outlet-label"))
        if c.tag in flagged:
            d.add(Circle(x, y, w, style="outlet-problem"))
        d.add(Text(x + w * 0.85, y, c.tag, 140, anchor="start", style="outlet-label"))


DEVICE_MM = 420.0  # a served device's symbol width on the plan
DEVICE_LETTERS = {"phone": "T", "camera": "C", "access-control": "R", "display": "D",
                  "computer": "W", "printer": "P", "building": "B", "other": "X"}  # fmt: skip


def _devices(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.devices``: an access point as a ring marked AP, any other device as a
    square marked with its kind's letter, each tethered to its outlet when apart from it and
    ringed in red when ``cabling.devices.check`` flags it."""
    from ..cabling.devices import check

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    outlets = {o.tag: o for o in layout.outlets}
    w = DEVICE_MM
    for dv in layout.devices:
        x, y = dv.x_mm, dv.y_mm
        o = outlets.get(dv.outlet)
        if o is not None and hypot(o.x_mm - x, o.y_mm - y) > w:
            d.add(Line(x, y, o.x_mm, o.y_mm, style="device-tether"))
        t = dv.device_type
        title = f"{dv.tag} · {t.name}" + (
            f" · class {t.pd_class}" if t.pd_class is not None else ""
        )
        if dv.kind == "ap":
            d.add(Circle(x, y, w * 0.6, style="device-ap", title=title))
            d.add(Text(x, y, "AP", 150, style="device-label"))
        else:
            d.add(Rect(x - w / 2, y - w / 2, w, w, style="device", title=title))
            d.add(Text(x, y, DEVICE_LETTERS.get(dv.kind, "X"), 170, style="device-label"))
        if dv.tag in flagged:
            d.add(Circle(x, y, w * 0.95, style="outlet-problem"))
        d.add(Text(x, y + w * 0.95, dv.tag, 140, style="device-label"))


ITEM_MM = 300.0  # a horizontal pathway element's symbol size on the plan


def _pathway_items(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.pathway_items``: a drop as a dot in a ring, a sleeve or core as a ring with
    a cross (in a square through the floor), a slot as a crossed box, a poke-through as a ring
    in a square, surface raceway as a band and a pull box as a square marked PB, each ringed in
    red when ``pathways.drops.check`` flags it."""
    from ..pathways.drops import Drop, PullBox, Sleeve, SurfaceRaceway, check

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    w = ITEM_MM
    for it in layout.pathway_items:
        if isinstance(it, SurfaceRaceway):
            d.add(Polyline(tuple(it.points), style="raceway", title=f"{it.tag} · surface raceway"))
            x, y = it.points[0]
        else:
            x, y = it.x_mm, it.y_mm
        if isinstance(it, Drop):
            d.add(Circle(x, y, w / 2, style="pathway-item", title=f"{it.tag} · {it.kind} drop"))
            d.add(Circle(x, y, w / 5, style="pathway-item-dot"))
        elif isinstance(it, Sleeve):
            title = f"{it.tag} · {it.kind} through the {it.barrier}"
            if it.kind == "slot" or it.barrier == "floor":
                d.add(Rect(x - w / 2, y - w / 2, w, w, style="pathway-item", title=title))
            if it.kind != "slot":
                d.add(Circle(x, y, w * 0.4, style="pathway-item", title=title))
            if it.kind != "poke-through":
                r = w * 0.28
                d.add(Line(x - r, y - r, x + r, y + r, style="pathway-item"))
                d.add(Line(x - r, y + r, x + r, y - r, style="pathway-item"))
        elif isinstance(it, PullBox):
            d.add(Rect(x - w * 0.6, y - w * 0.6, w * 1.2, w * 1.2, style="pathway-item",
                       title=f"{it.tag} · pull box on {it.pathway}"))  # fmt: skip
            d.add(Text(x, y, "PB", 110, style="pathway-item-label"))
        if it.tag in flagged:
            d.add(Circle(x, y, w * 0.85, style="outlet-problem"))
        d.add(Text(x - w * 0.75, y - w * 0.6, it.tag, 120, anchor="end",
                   style="pathway-item-label"))  # fmt: skip


def _barriers(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.barriers``, rated walls as a dashed red band and rated floors outlined, each
    with its rating, and every penetration (``pathways.firestop.penetrations``) as a diamond
    marked FS with its tag, ringed in red when ``pathways.firestop.check`` flags it."""
    from ..pathways.firestop import check, penetrations

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    for b in layout.barriers:
        if b.kind == "wall":
            d.add(Polyline(tuple(b.points), style="barrier",
                           title=f"{b.name} · {b.rating_h:g} h"))  # fmt: skip
            (ax, ay), (bx, by) = b.points[0], b.points[1]
            mx, my = ax + (bx - ax) * 0.75, ay + (by - ay) * 0.75
            rot = 90.0 if abs(bx - ax) < abs(by - ay) else 0.0
            d.add(Text(mx + 160, my - 160, f"{b.rating_h:g} HR", 130, anchor="start",
                       rotate=rot, style="barrier-label"))  # fmt: skip
        else:
            d.add(Polygon(tuple(b.points), style="barrier-floor",
                          title=f"{b.name} · {b.rating_h:g} h floor"))  # fmt: skip
    w = ITEM_MM
    for p in penetrations(layout):
        x, y = p.x_mm, p.y_mm
        diamond = ((x, y - w * 0.7), (x + w * 0.7, y), (x, y + w * 0.7), (x - w * 0.7, y))
        d.add(Polygon(diamond, style="firestop",
                      title=f"{p.tag} · {p.category} · F {p.f_rating_h:g} h"))  # fmt: skip
        d.add(Text(x, y, "FS", 90, style="barrier-label"))
        if p.tag in flagged:
            d.add(Circle(x, y, w * 1.0, style="outlet-problem"))
        d.add(Text(x + w * 0.85, y + w * 0.6, p.tag, 120, anchor="start", style="barrier-label"))


def _bonding(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.bonding``: each busbar as a green bar marked with its role and tag, each
    bond as a dashed green line from its busbar to what it bonds, marked with its size, and
    what ``spaces.bonding.plan_check`` flags (busbars, bonds, racks and pathways) ringed in
    red."""
    from .bonding import BUSBAR_MM, bond_path, bonds, busbars, minimum_size, plan_check

    flagged = {r for p in plan_check(layout) for r in p.refs} if problems else set()
    for b in bonds(layout):
        pts = bond_path(layout, b)
        if len(pts) > 1:
            d.add(Polyline(pts, style="bond", title=f"{b.tag} · {b.kind} to {b.to}"))
            (ax, ay), (bx, by) = max(
                pairwise(pts), key=lambda s: hypot(s[1][0] - s[0][0], s[1][1] - s[0][1])
            )
            size = b.size or (minimum_size(b.kind) if b.kind in ("tbb", "panel", "steel", "rbc",
                                                                   "pathway") else "")  # fmt: skip
            text = f"{b.tag} {size}".strip()
            if b.tag in flagged:
                d.add(Circle((ax + bx) / 2, (ay + by) / 2, 220, style="outlet-problem"))
            if b.kind in ("tbb", "tbc", "bbc") and b.to not in {x.tag for x in busbars(layout)}:
                ex, ey = pts[-1]  # it leaves the plan here: up the riser or to the service
                d.add(Circle(ex, ey, 90, style="busbar", title=f"{b.tag} · {b.kind} to {b.to}"))
                d.add(Text(ex - 60, ey - 300, f"{text} to {b.to}", 100, anchor="start",
                           style="bond-label"))  # fmt: skip
                continue
            rot = 90.0 if abs(bx - ax) < abs(by - ay) else 0.0
            d.add(Text((ax + bx) / 2 + (110 if rot else 0), (ay + by) / 2 - (0 if rot else 110),
                       text, 100, rotate=rot, style="bond-label"))  # fmt: skip
    for bar in busbars(layout):
        n = bar.length_mm or BUSBAR_MM
        d.add(Rect(bar.x_mm - n / 2, bar.y_mm - 60, n, 120, style="busbar",
                   title=f"{bar.tag} · {bar.role} busbar"))  # fmt: skip
        name = bar.tag if bar.role in bar.tag else f"{bar.role} {bar.tag}"
        d.add(Text(bar.x_mm, bar.y_mm + 220, name, 120, style="bond-label"))
        if bar.tag in flagged:
            d.add(Circle(bar.x_mm, bar.y_mm, n * 0.6, style="outlet-problem"))
    for r in layout.racks:
        if layout.label(r) in flagged or (r.rack.name and r.rack.name in flagged):
            x0, y0, x1, y1 = r.box_mm
            d.add(Circle((x0 + x1) / 2, (y0 + y1) / 2, max(x1 - x0, y1 - y0) * 0.75,
                         style="outlet-problem"))  # fmt: skip
    for w in layout.pathways:
        if w.name in flagged:
            x, y = w.points[0]
            d.add(Circle(x, y, 260, style="outlet-problem"))


def _entrance(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.entrance``: each entrance conduit as a heavy blue line (dashed when spare)
    with an arrowhead at the point of entrance and its tag, a primary protector as a box marked
    P, a demarcation point as a double box marked DMARC, and what ``spaces.entrance.check``
    flags ringed in red."""
    from .entrance import Demarc, EntranceCable, EntranceConduit, Protector, check

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    flagged |= {
        k.conduit for k in layout.entrance if isinstance(k, EntranceCable) and k.tag in flagged
    }  # a cable's, at its conduit
    for it in layout.entrance:
        if isinstance(it, EntranceConduit):
            d.add(
                Polyline(
                    tuple(it.points),
                    style="entrance-spare" if it.spare else "entrance",
                    title=f"{it.tag} · {it.size} {it.conduit} entrance conduit",
                )
            )
            (ax, ay), (bx, by) = it.points[0], it.points[1]
            n = hypot(bx - ax, by - ay) or 1.0
            ux, uy = (bx - ax) / n, (by - ay) / n
            tip = (ax + ux * 350, ay + uy * 350)
            d.add(Polygon((tip, (ax - uy * 160, ay + ux * 160), (ax + uy * 160, ay - ux * 160)),
                          style="entrance-item"))  # fmt: skip
            d.add(Text(ax + ux * 500 - uy * 220, ay + uy * 500 + ux * 220, it.tag, 120,
                       style="entrance-label"))  # fmt: skip
            if it.tag in flagged:
                d.add(Circle(ax, ay, 400, style="outlet-problem"))
        elif isinstance(it, (Protector, Demarc)):
            x, y = it.x_mm, it.y_mm
            w = 700.0 if isinstance(it, Demarc) else 420.0
            d.add(Rect(x - w / 2, y - 210, w, 420, style="entrance-item",
                       title=f"{it.tag} · {it.provider}"))  # fmt: skip
            if isinstance(it, Demarc):
                d.add(Rect(x - w / 2 + 50, y - 160, w - 100, 320, style="entrance-item"))
            d.add(Text(x, y, "DMARC" if isinstance(it, Demarc) else "P", 110,
                       style="entrance-label"))  # fmt: skip
            d.add(Text(x, y + 340, it.tag, 110, style="entrance-label"))
            if it.tag in flagged:
                d.add(Circle(x, y, w * 0.8, style="outlet-problem"))


def _enclosures(d: Drawing, layout: Layout, problems: bool) -> None:
    """Draw ``layout.enclosures``: a splice closure as a rounded box marked SC, a TE as a box
    marked TE and a ZDA as a box marked ZDA, each tagged with its use against its capacity and
    ringed in red when ``cabling.enclosures.check`` flags it."""
    from ..cabling.enclosures import LETTERS, capacity, check, used

    flagged = {r for p in check(layout) if not p.warning for r in p.refs} if problems else set()
    for e in layout.enclosures:
        x, y = e.x_mm, e.y_mm
        w, h = (560.0, 360.0) if e.kind != "zda" else (620.0, 620.0)
        d.add(Rect(x - w / 2, y - h / 2, w, h, rx=120 if e.kind == "splice-closure" else 0,
                   style="enclosure", title=f"{e.tag} · {e.enclosure_type.name}"))  # fmt: skip
        d.add(Text(x, y, LETTERS[e.kind], 130, style="enclosure-label"))
        d.add(Text(x, y + h / 2 + 150, f"{e.tag} {used(layout, e)}/{capacity(e)}", 110,
                   style="enclosure-label"))  # fmt: skip
        if e.tag in flagged:
            d.add(Circle(x, y, max(w, h) * 0.8, style="outlet-problem"))


def _sizing(d: Drawing, layout: Layout) -> None:
    """Outline in red each telecommunications space ``spaces.sizing.check`` finds too small or
    serving too much, with what it needs."""
    from .sizing import check, rules, tr_size, tr_sizes

    by_name = {s.name: s for s in layout.spaces}
    seen = set()
    for p in check(layout):
        name = str(p.refs[0])
        if p.warning or name in seen:
            continue
        seen.add(name)
        s = by_name[name]
        d.add(Polygon(s.outline, style="sizing-problem", title=p.message))
        x0, _, x1, y1 = bounding_box(s.outline)
        text = {"served": "serves too much", "size": "too small"}[p.kind]
        if s.kind == "telecommunications-room":
            from .sizing import served_m2

            t = tr_size(served_m2(layout, s)) or tr_sizes()[-1]
            text += (
                f": needs {max(t.width_mm, t.depth_mm) / 1000:g} x "
                f"{min(t.width_mm, t.depth_mm) / 1000:g} m"
            )
        elif s.kind != "telecommunications-enclosure":
            text += f": needs {rules().er_min_m2:g} m² or more"
        d.add(Text((x0 + x1) / 2, y1 - 250, text, 130, style="sizing-label"))


def _risers(d: Drawing, layout: Layout) -> None:
    """Draw ``layout.risers``: each riser as a ring with a cross through it, tagged with its
    tag, pathway and size."""
    for r in layout.risers:
        x, y, w = r.x_mm, r.y_mm, 300.0
        d.add(Circle(x, y, w, style="riser", title=f"{r.tag} · riser {r.pathway}"))
        d.add(Line(x - w * 0.7, y, x + w * 0.7, y, style="riser"))
        d.add(Line(x, y - w * 0.7, x, y + w * 0.7, style="riser"))
        d.add(Text(x + w * 1.2, y - 90, f"{r.tag} · {r.pathway}", 120, anchor="start",
                   style="riser-label"))  # fmt: skip
        d.add(Text(x + w * 1.2, y + 90, f"{r.size} {r.conduit}", 100, anchor="start",
                   style="riser-label"))  # fmt: skip


def _swept_outlines(layout: Layout) -> tuple[dict[tuple[str, int], Box],
                                            list[tuple[str, str, tuple[Point, ...]]]]:  # fmt: skip
    """The plan outlines of the layout's overhead trays as installed: each straight run's box
    trimmed to the fittings at its ends, by pathway name and run (counted from 1), and each
    bend, tee and cross as its outline swept round its inside radius
    (``pathways.components.fitting_outline``), with its key and its pathway's name. A run
    with no straight segment (conduit, J-hooks) keeps its plain box."""
    from ..pathways.components import components, fitting_outline

    try:
        parts = components(layout)
    except ICTDesignError:  # a layout the pieces can't be worked out for: plain boxes
        return {}, []
    runs: dict[tuple[str, int], Box] = {}
    fittings = []
    for c in parts:
        plan = [(x, y) for x, y, *_ in c.points]
        bits = c.key.split(":")
        if c.kind == "segment" and len(plan) >= 2 and len(bits) >= 3 and bits[2].isdigit():
            name, n = c.pathway, int(bits[2])
            (x0, y0), (x1, y1) = plan[0], plan[-1]
            h = c.width_mm / 2
            if abs(y1 - y0) <= abs(x1 - x0):
                box = (min(x0, x1), min(y0, y1) - h, max(x0, x1), max(y0, y1) + h)
            else:
                box = (min(x0, x1) - h, min(y0, y1), max(x0, x1) + h, max(y0, y1))
            old = runs.get((name, n))
            runs[(name, n)] = (
                box
                if old is None
                else (
                    min(old[0], box[0]),
                    min(old[1], box[1]),
                    max(old[2], box[2]),
                    max(old[3], box[3]),
                )
            )
        elif c.kind in ("bend", "tee", "cross") and len(c.arms) >= 2:
            outline, _edges = fitting_outline(c)
            if len(outline) >= 3:
                fittings.append((c.key, c.pathway, tuple(outline)))
    return runs, fittings


@keywords(
    "clearances",
    "candidates",
    "show",
    "problems",
    "routes",
    "drops",
    "dimensions",
    "hierarchy",
    "labels",
    "title",
    "sections",
    "elevations",
    "outlets",
    "links",
    "devices",
    "pathway_items",
    "barriers",
    "bonding",
    "entrance",
    "enclosures",
    "sizing",
    "risers",
)
def floor_plan(
    layout: Layout,
    color_by: str = "role",
    *,
    clearances: bool = True,
    candidates: list[Candidate] | None = None,
    show: list[PlacedRack] | None = None,
    problems: bool = True,
    routes: list | None = None,
    drops: bool = False,
    dimensions: bool = False,
    hierarchy: bool = False,
    labels: str = "location",
    title: str | None = None,
    sections: list | None = None,
    elevations: list | None = None,
    coverage=None,
    outlets: bool = True,
    links: bool = False,
    devices: bool = True,
    pathway_items: bool = True,
    barriers: bool = True,
    bonding: bool = True,
    entrance: bool = True,
    enclosures: bool = True,
    sizing: bool = False,
    risers: bool = True,
) -> Drawing:
    """The floor plan at full size: the floor and keepouts, the tile and column grids with
    their labels, spaces tinted and labeled, overhead and underfloor pathways, clearance zones,
    racks colored by ``role``, ``group`` or ``status`` with their front marked and their grid
    location, aisle widths, ``candidates`` from ``capacity``, problems outlined, a north arrow
    and a scale bar. ``show`` limits the racks drawn (``layout.select(...)``).

    Perforated tiles and power pathways are drawn when the layout has them. ``routes`` (from
    ``spaces.routes``) are drawn with their lengths, ``drops`` marks where racks meet their
    pathways, ``dimensions`` places each row from the walls, ``hierarchy`` draws an arrow from
    each space to the space it is cabled from, and ``labels`` ``"identifier"`` names racks by
    their TIA-606 identifier (``1DC.AJ06``) instead of the grid location. ``title`` replaces
    the layout's name as the drawing's title. ``sections`` marks section lines, each a
    ``spaces.hall.SectionLine``, with bubbles and arrows the way it looks, and ``elevations``
    marks row elevations (``spaces.hall.ElevationMark``) in front of (or behind) their rows.
    Coordination zones and aisle containment (with its doors) are drawn when the layout has
    them. ``coverage`` is a radio coverage heat map to lay over the spaces, from
    ``network.wireless.heatmap.heat_layer`` worked out on the same floor.
    With ``outlets``, the layout's telecommunications outlets (``cabling.horizontal``) are
    drawn as the TIA triangle, point down, with their tags: in a square for a floor box and
    in a circle at a ceiling, and consolidation points as a diamond marked CP, each ringed in
    red when ``cabling.horizontal.check`` flags it. ``links`` draws each horizontal link's
    estimated path in plan (``cabling.horizontal.links``), from its outlet to its room.
    With ``devices``, the devices at outlets (``cabling.devices``) are drawn: an access point
    (``network.wireless.wifi``) as a ring marked AP, any other device as a square marked
    with its kind's letter, each tethered to its outlet by a dashed line and ringed in red
    when ``cabling.devices.check`` flags it. With ``pathway_items``, the horizontal pathway's
    drops, sleeves, slots, cores, poke-throughs, surface raceway and pull boxes
    (``pathways.drops``) are drawn, ringed in red when ``pathways.drops.check`` flags them.
    With ``barriers``, fire-rated walls and floors (``pathways.firestop``) are drawn with their
    ratings, and each penetration as a diamond marked FS, ringed when it has no opening.
    With ``bonding``, the busbars and bonding conductors (``spaces.bonding``) are drawn, with
    each conductor's size, and what ``spaces.bonding.plan_check`` flags is ringed in red.
    With ``entrance``, the entrance conduits, primary protectors and demarcation points
    (``spaces.entrance``) are drawn, ringed in red when ``spaces.entrance.check`` flags them.
    With ``enclosures``, splice closures, TEs and ZDAs (``cabling.enclosures``) are drawn with
    their use against their capacity, ringed in red when ``cabling.enclosures.check`` flags them.
    With ``sizing``, each telecommunications room, TE, equipment or entrance room that
    ``spaces.sizing.check`` finds too small, or serving too much, is outlined in red with what
    it needs. With ``risers``, the backbone risers (``spaces.backbone.Riser``) are drawn with
    their pathways.

    Parameters
    ----------
    layout
        The floor layout.
    color_by
        ``role``, ``group`` or ``status``.
    clearances
        Whether to draw the clearance zones.
    candidates
        Rows from ``capacity`` to draw.
    show
        The racks to draw; all by default.
    problems
        Whether to outline problems.
    routes
        Routes from ``spaces.routes`` to draw.
    drops
        Whether to mark where racks meet their pathways.
    dimensions
        Whether to place each row from the walls.
    hierarchy
        Whether to draw an arrow from each space to the space it is cabled from.
    labels
        ``location`` or ``identifier``.
    title
        The title; the layout's name by default.
    sections
        Section lines to mark.
    elevations
        Row elevations to mark.
    coverage
        A coverage heat map to lay over the spaces.
    outlets
        Whether to draw the outlets.
    links
        Whether to draw the horizontal links' estimated paths.
    devices
        Whether to draw the devices at outlets.
    pathway_items
        Whether to draw the horizontal pathway's drops, sleeves, raceway and pull boxes.
    barriers
        Whether to draw fire-rated barriers and their penetrations.
    bonding
        Whether to draw the busbars and bonding conductors.
    entrance
        Whether to draw the entrance conduits, protectors and demarcation points.
    enclosures
        Whether to draw the splice closures, TEs and ZDAs.
    sizing
        Whether to outline the telecommunications spaces too small for what they serve.
    risers
        Whether to draw the backbone risers.

    Returns
    -------
    Drawing
        The floor plan, in mm.
    """
    fl = layout.floor
    x0, y0, x1, y1 = fl.bounds
    font = 180.0
    d = Drawing(units="mm", font=font, stroke=6.0, styles=dict(PLAN_STYLES),
                layers=standard_layers(), title=title or layout.name or fl.name,
                desc=f"Floor plan of {fl.name}: {len(layout.racks)} racks.")  # fmt: skip
    d.add(Polygon(fl.outline, style="floor"))
    from .keys import keepout_key, rack_key, run_key, space_key

    ids = _IfcIds(layout)
    for s in layout.spaces:
        key = f"space-{s.kind}"
        d.styles[key] = Style(fill=SPACE_KINDS[s.kind][2], stroke="#9b9a93", width=10.0,
                              dash=True, layer="spaces")  # fmt: skip
        d.add(Polygon(s.outline, style=key, title=f"{s.abbreviation} {s.name}",
                      meta=ids.meta(space_key(s), "space")))  # fmt: skip
    if coverage is not None:
        d.add(coverage)
    for g in fl.grids:
        xs, ys = g.lines(fl.bounds)
        if g.kind == "tiles":
            for _, x in xs:
                for a, b in _cut(fl.outline, x, True):
                    d.add(Line(x, a, x, b, style="tile"))
            for _, y in ys:
                for a, b in _cut(fl.outline, y, False):
                    d.add(Line(a, y, b, y, style="tile"))
            for i, x in xs[:-1]:
                d.add(Text(x + g.pitch_mm / 2, y0 - 250, g.x_label(i), 140, style="tile-label"))
            for j, y in ys[:-1]:
                d.add(Text(x0 - 250, y + g.py / 2, g.y_label(j), 140, style="tile-label"))
    for s in layout.spaces:
        bx = bounding_box(s.outline)
        d.add(Text(bx[0] + 150, bx[1] + 220, f"{s.abbreviation} · {s.name}", 200, anchor="start",
                   style="space-label"))  # fmt: skip
        d.add(Text(bx[0] + 150, bx[1] + 470, f"{s.area_m2:g} m²", 160, anchor="start",
                   style="note"))  # fmt: skip
    racks = layout.racks if show is None else show
    if clearances:
        for p in racks:
            for _, z in p.zones():
                d.add(Rect(z[0], z[1], z[2] - z[0], z[3] - z[1], style="clearance"))
    g0 = fl.tiles
    if g0:
        for px, py in layout.perforated:
            tx, ty = g0.snap(px - g0.pitch_mm / 2, 0), g0.snap(py - g0.py / 2, 1)
            d.add(Rect(tx + 15, ty + 15, g0.pitch_mm - 30, g0.py - 30, style="perforated",
                       title=f"Perforated tile {g0.location(px, py)}"))  # fmt: skip
            for u in (0.25, 0.5, 0.75):
                for v in (0.25, 0.5, 0.75):
                    d.add(Circle(tx + u * g0.pitch_mm, ty + v * g0.py, 28, style="perforation"))
    for w in layout.pathways:
        if w.kind == "underfloor":
            style = "power" if w.service == "power" else w.kind
            for n, b in enumerate(w.boxes(), 1):
                d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=style, title=w.name,
                           meta=ids.meta(run_key(w, n), "pathway")))  # fmt: skip
    for k in fl.keepouts:
        style = f"keepout-{k.kind}" if f"keepout-{k.kind}" in d.styles else "keepout"
        if not k.on_floor:
            style = "keepout-overhead"
        d.add(Polygon(k.outline, style=style, title=k.name,
                      meta=ids.meta(keepout_key(k), "keepout")))  # fmt: skip
        if not k.on_floor:
            continue
        bx = bounding_box(k.outline)
        w, h = bx[2] - bx[0], bx[3] - bx[1]
        size = fit_size(k.name, 150, max(w, h) * 0.9, smallest=70)
        if size and min(w, h) > size * 1.4:
            d.add(Text((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2, k.name, size,
                       rotate=90.0 if h > w else 0.0, style="keepout-label"))  # fmt: skip
    for g in fl.grids:
        if g.kind != "columns":
            continue
        xs, ys = g.lines(fl.bounds)
        for i, x in xs:
            d.add(Line(x, y0 - 900, x, y1, style="column-grid"))
            d.add(Circle(x, y0 - 1150, 250, style="column-bubble"))
            d.add(Text(x, y0 - 1150, g.x_label(i), 220, style="title", layer="grid/labels"))
        for j, y in ys:
            d.add(Line(x0 - 900, y, x1, y, style="column-grid"))
            d.add(Circle(x0 - 1150, y, 250, style="column-bubble"))
            d.add(Text(x0 - 1150, y, g.y_label(j), 220, style="title", layer="grid/labels"))
    for c in candidates or ():
        for b in c.boxes():
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style="candidate"))
        (ax, ay), (bx_, by_) = c.front
        d.add(Line(ax, ay, bx_, by_, style="candidate-front"))
        mid = c.y_mm - c.depth_mm / 2 if c.facing in ("south", "east") else c.y_mm + c.depth_mm / 2
        if c.axis == "x":
            d.add(Text(c.x1_mm + 150, mid, f"{c.count} × {c.facing}", 150, anchor="start",
                       style="candidate-label"))  # fmt: skip
        else:
            d.add(Text(mid, c.x1_mm + 220, f"{c.count} × {c.facing}", 150,
                       style="candidate-label"))  # fmt: skip
    flagged = {i for pr in layout.check() if not pr.warning for i in pr.refs} if problems else set()
    for i, p in enumerate(layout.racks):
        if show is not None and p not in show:
            continue
        b = p.box_mm
        color = None
        tag = {"role": p.role, "group": p.group}.get(color_by)
        if tag:
            color = tag.color
        elif color_by == "status":
            color = _STATUS_COLORS[p.status]
        key = f"rack-{color.lstrip('#')}" if color else "rack"
        if color:
            d.styles[key] = Style(fill=color, stroke=INK, width=10.0, layer="equipment")
        label = (p.rack.name or layout.identifier(p)) if labels == "identifier" else layout.label(p)
        d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=key,
                   title=f"{label} · {p.rack.rack_type.model} · {p.status}",
                   meta=ids.meta(rack_key(layout, p), "rack",
                                 named=bool(p.facility_id or p.rack.name
                                            or p.source_id.startswith("ifc:")))))  # fmt: skip
        (ax, ay), (bx_, by_) = p.front_edge
        d.add(Line(ax, ay, bx_, by_, style="rack-front"))
        if i in flagged:
            d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style="problem"))
        w, h = b[2] - b[0], b[3] - b[1]
        size = fit_size(label, 150, min(w, h) * 0.9 if w < h else w * 0.9, smallest=60)
        rot = 90.0 if h > w else 0.0
        if size:
            d.add(Text((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, label, size, rotate=rot,
                       style="rack-label"))  # fmt: skip
    runs, fittings = _swept_outlines(layout)
    drawn: set[str] = set()
    for w in layout.pathways:  # overhead ones over the racks, outlined; every one labeled
        if w.kind == "overhead":
            style = "power" if w.service == "power" else "overhead"
            for n, plain in enumerate(w.boxes(), 1):
                b = runs.get((w.name, n), plain)  # trimmed to the fittings at its ends
                d.add(Rect(b[0], b[1], b[2] - b[0], b[3] - b[1], style=style, title=w.name,
                           meta=ids.meta(run_key(w, n), "pathway")))  # fmt: skip
            for key, name, outline in fittings:  # swept round their inside radius
                if name == w.name and key not in drawn:
                    drawn.add(key)
                    d.add(Polygon(outline, style=style, title=f"{w.name}: {key}"))
        (ax, ay), (bx_, by_) = w.points[-2], w.points[-1]
        text = f"{w.name} · {w.width_mm:g} wide · {w.elevation_mm:g} AFF"
        tw, th = text_width(text, 120) + 120, 220
        if ay == by_:  # along x: a tag over the band, at its end
            tx = bx_ - tw if bx_ >= ax else bx_
            d.add(Rect(tx, by_ - th / 2, tw, th, rx=40, style="pathway-tag"))
            d.add(Text(tx + 60, by_, text, 120, anchor="start", style="pathway-label"))
        else:  # along y: a tag over the band, at its end, read upward
            ty = by_ if by_ >= ay else by_ + tw
            d.add(Rect(bx_ - th / 2, ty - tw, th, tw, rx=40, style="pathway-tag"))
            d.add(Text(bx_, ty - 60, text, 120, anchor="start", rotate=90.0,
                       style="pathway-label"))  # fmt: skip
    if links and layout.outlets:
        from ..cabling.horizontal import links as find_links

        for lk in find_links(layout):
            pts = [(x, y) for x, y, _ in lk.points_mm]
            plan = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
            if len(plan) > 1:
                d.add(Polyline(tuple(plan), style="link",
                               title=f"{lk.panel_port} to {lk.outlet} jack {lk.jack}: "
                                     f"about {lk.length_m:g} m"))  # fmt: skip
    if pathway_items and layout.pathway_items:
        _pathway_items(d, layout, problems)
    if barriers and layout.barriers:
        _barriers(d, layout, problems)
    if sizing:
        _sizing(d, layout)
    if risers and layout.risers:
        _risers(d, layout)
    if enclosures and layout.enclosures:
        _enclosures(d, layout, problems)
    if entrance and layout.entrance:
        _entrance(d, layout, problems)
    if bonding and layout.bonding:
        _bonding(d, layout, problems)
    if outlets and (layout.outlets or layout.consolidation_points):
        _outlets(d, layout, problems)
    if devices and layout.devices:
        _devices(d, layout, problems)
    if drops:
        from .routes import drops as find_drops

        for dr in find_drops(layout):
            if show is None or layout.racks[dr.rack] in show:
                d.add(Circle(*dr.point, 60, style="drop",
                             title=f"{layout.label(layout.racks[dr.rack])} drops from "
                                   f"{dr.pathway}, {dr.vertical_mm:g} mm"))  # fmt: skip
    for n, r in enumerate(routes or ()):
        key = f"route-{n % len(ROUTE_COLORS)}"
        d.styles[key] = Style(stroke=ROUTE_COLORS[n % len(ROUTE_COLORS)], width=45.0,
                              layer="cabling")  # fmt: skip
        d.add(Polyline(r.points, style=key,
                       title=f"{layout.label(layout.racks[r.a])} to "
                             f"{layout.label(layout.racks[r.b])}: {r.length_m:g} m"))  # fmt: skip
        b = layout.racks[r.a].box_mm
        text = f"{r.length_m:.1f} m"
        tw = text_width(text, 130) + 80
        cx, ty = (b[0] + b[2]) / 2, b[1] - 170  # a tag just north of the rack
        d.add(Rect(cx - tw / 2, ty - 110, tw, 220, rx=40, style=f"{key}-tag"))
        d.styles[f"{key}-tag"] = Style(fill="#ffffff", stroke=ROUTE_COLORS[n % len(ROUTE_COLORS)],
                                       width=14.0, layer="cabling/labels")  # fmt: skip
        d.add(Text(cx, ty, text, 130, style="route-label"))
    _coordination(d, layout, sections or (), elevations or ())
    if hierarchy:
        for sp in layout.spaces:
            if sp.served_by is None:
                continue
            a, b = bounding_box(sp.outline), bounding_box(sp.served_by.outline)
            text = f"{sp.served_by.abbreviation} → {sp.abbreviation}"
            ox = min(a[2], b[2]) - max(a[0], b[0])  # overlap along x and along y
            oy = min(a[3], b[3]) - max(a[1], b[1])
            if abs(oy) < 1 and ox > 0:  # one above the other: an arrow across their edge
                mx, ey = (max(a[0], b[0]) + min(a[2], b[2])) / 2, max(a[1], b[1])
                sgn = 1 if a[1] >= b[3] - 1 else -1
                d.add(Line(mx, ey - sgn * 600, mx, ey + sgn * 600, arrow="end", style="hierarchy"))
                d.add(Text(mx + 150, ey, text, 160, anchor="start", style="hierarchy-label"))
            elif abs(ox) < 1 and oy > 0:  # side by side
                my, ex = (max(a[1], b[1]) + min(a[3], b[3])) / 2, max(a[0], b[0])
                sgn = 1 if a[0] >= b[2] - 1 else -1
                d.add(Line(ex - sgn * 600, my, ex + sgn * 600, my, arrow="end", style="hierarchy"))
                d.add(Text(ex, my - 200, text, 160, style="hierarchy-label"))
            else:  # apart, or one inside the other: center to center
                ca = ((a[0] + a[2]) / 2, (a[1] + a[3]) / 2)
                cb = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
                d.add(Line(*cb, *ca, arrow="end", style="hierarchy"))
                d.add(Text((ca[0] + cb[0]) / 2, (ca[1] + cb[1]) / 2 - 160, text, 160,
                           style="hierarchy-label"))  # fmt: skip
    if dimensions:
        rows_: dict[str, list[PlacedRack]] = {}
        for p in racks:
            if p.group and p.facing in ("north", "south"):
                rows_.setdefault(p.group.name, []).append(p)
        for ps in rows_.values():
            bx = (min(p.box_mm[0] for p in ps), min(p.box_mm[1] for p in ps),
                  max(p.box_mm[2] for p in ps), max(p.box_mm[3] for p in ps))  # fmt: skip
            front = bx[3] if ps[0].facing == "south" else bx[1]
            yy = bx[1] + 250
            if bx[0] > x0:
                d.add(Dim(x0, yy, bx[0], yy, f"{bx[0] - x0:g}", 0, layer="equipment/dimensions"))
            if bx[2] < x1:
                d.add(Dim(bx[2], yy, x1, yy, f"{x1 - bx[2]:g}", 0, layer="equipment/dimensions"))
            d.add(
                Dim(
                    bx[2] + 150,
                    y0,
                    bx[2] + 150,
                    front,
                    f"{front - y0:g}",
                    0,
                    vertical=True,
                    layer="equipment/dimensions",
                )
            )
    for _, _, kind, width, box in layout.aisles():
        d.add(
            Dim(
                box[2] + 400,
                box[1],
                box[2] + 400,
                box[3],
                f"{width:g}",
                0,
                vertical=True,
                layer="spaces/dimensions",
            )
        )
        d.add(Text((box[0] + box[2]) / 2, (box[1] + box[3]) / 2,
                   f"{kind.upper()} AISLE · {width / 1000:g} m", 170,
                   style=f"{kind}-aisle-label"))  # fmt: skip
    groups: dict[str, list[PlacedRack]] = {}
    for p in racks:
        if p.group:
            groups.setdefault(p.group.name, []).append(p)
    for name, ps in groups.items():
        bx = (min(p.box_mm[0] for p in ps), min(p.box_mm[1] for p in ps),
              max(p.box_mm[2] for p in ps), max(p.box_mm[3] for p in ps))  # fmt: skip
        if bx[2] - bx[0] >= bx[3] - bx[1]:
            d.add(Text(bx[0] - 120, (bx[1] + bx[3]) / 2, name, 170, anchor="end",
                       style="row-label"))  # fmt: skip
        else:
            d.add(Text((bx[0] + bx[2]) / 2, bx[1] - 160, name, 170, style="row-label"))
    # dimensions, north arrow, scale bar and title
    d.add(Dim(x0, y1, x1, y1, f"{x1 - x0:g}", -900, layer="spaces/dimensions"))
    d.add(Dim(x1, y0, x1, y1, f"{y1 - y0:g}", 900, vertical=True, layer="spaces/dimensions"))
    nx, ny = x1 + 1600, y0 + 300
    d.add(Polygon(((nx, ny - 450), (nx + 220, ny + 250), (nx, ny + 120), (nx - 220, ny + 250)),
                  style="north"))  # fmt: skip
    d.add(Text(nx, ny + 500, "N", 260, style="title"))
    # legend, under the north arrow
    keys: list[tuple[str, str]] = []
    seen = set()
    for p in racks:
        tag = {"role": p.role, "group": p.group}.get(color_by)
        if tag and tag.name not in seen:
            seen.add(tag.name)
            keys.append((f"rack-{tag.color.lstrip('#')}", tag.name))
        elif color_by == "status" and p.status not in seen:
            seen.add(p.status)
            keys.append((f"rack-{_STATUS_COLORS[p.status].lstrip('#')}", p.status.capitalize()))
    if clearances and any(p.clearance for p in racks):
        keys.append(("clearance", "Clearance"))
    kinds = {w.kind for w in layout.pathways}
    keys += [(k, f"{k.capitalize()} pathway") for k in ("overhead", "underfloor") if k in kinds]
    if any(k.kind == "working-space" for k in fl.keepouts):
        keys.append(("keepout-working-space", "Electrical working space"))
    if any(k.on_floor for k in fl.keepouts):
        keys.append(("keepout", "Keepout"))
    if any(not k.on_floor for k in fl.keepouts):
        keys.append(("keepout-overhead", "Overhead keepout"))
    for kind in dict.fromkeys(z.kind for z in layout.zones):
        keys.append((f"zone-{kind}", f"{_zone_label(kind)} zone"))
    if layout.containment:
        keys.append(("containment", "Aisle containment"))
    if candidates:
        keys.append(("candidate", "Possible rack position"))
    if layout.perforated:
        keys.append(("perforated", "Perforated tile"))
    if any(w.service == "power" for w in layout.pathways):
        keys.append(("power", "Power pathway"))
    if drops:
        keys.append(("drop", "Drop-out"))
    if flagged:
        keys.append(("problem", "Problem (see check)"))
    ly = y0 + 1400
    for style, name in keys:
        d.add(Rect(nx - 220, ly, 440, 260, style=style, layer="notes"))
        d.add(Text(nx + 380, ly + 130, name, 150, anchor="start", style="note"))
        ly += 420
    sx, sy = x0, y1 + 1700
    for k in range(5):
        d.add(Rect(sx + k * 1000, sy, 1000, 120, style="scale-dark" if k % 2 == 0 else
                   "scale-light"))  # fmt: skip
        d.add(Text(sx + k * 1000, sy + 300, f"{k}", 140, style="note"))
    d.add(Text(sx + 5000, sy + 300, "5 m", 140, style="note"))
    heading = title or layout.name or fl.name
    d.add(Text(x0, y0 - 1900 if any(g.kind == "columns" for g in fl.grids) else y0 - 700,
               heading, 320, anchor="start", style="title"))  # fmt: skip
    st = fl.structure
    info = (f"Floor {fl.area_m2:g} m² gross, {fl.net_area_m2:g} m² net · rated "
            f"{st.distributed_kn_m2:g} kN/m²"
            + (f" · raised floor {st.raised_floor_mm:g} mm" if st.raised_floor_mm else "")
            + f" · ceiling {fl.ceiling_mm:g} mm")  # fmt: skip
    d.add(Text(x0 + 6000, y1 + 1760, info, 150, anchor="start", style="note"))
    return d.fit(300)


__all__ = ["LayoutError",
    "FACINGS", "SPACE_KINDS", "STATUSES", "Candidate", "Floor", "Grid", "Keepout", "Layout",
    "Pathway", "PlacedRack", "Problem", "RackGroup", "RackRole", "Space", "Structure",
    "capacity", "floor_plan", "pack", "polygon_area", "rect",
]  # fmt: skip
