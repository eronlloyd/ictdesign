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
over them; ``floor_plan`` draws it all. ``Layout.crop`` takes one room out of a building's floor
as a layout of its own.

Plan coordinates are mm, x to the east and y to the south (down the page, as in SVG), with
north up. Racks face north, south, east or west.

>>> floor = Floor("Computer room", rect(0, 0, 9600, 7200), grids=(Grid(),))
>>> floor.area_m2
69.12
>>> floor.grids[0].location(650, 1250)
'AB03'
"""

from __future__ import annotations

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import KW_ONLY, dataclass, field, replace
from typing import TYPE_CHECKING, Any

from .._compat import renamed_args
from ..errors import ICTDesignError
from ..geometry.plan import Box, Point, bounding_box, box_inside, boxes_overlap, polygon_area, rect
from ..precision import COINCIDENT_MM, round_down
from ..problems import Problem as BaseProblem
from .building_joints import BuildingJoint
from .clearances import Clearance, zones
from .rack_views import frame
from .racks import Rack, rack_report

if TYPE_CHECKING:  # typed here, imported where used: these modules import this one
    from ..cabling.devices import AccessSwitch, Device
    from ..cabling.enclosures import Enclosure
    from ..cabling.horizontal import ConsolidationPoint, Outlet
    from ..pathways.connections import Connection
    from ..pathways.drops import Drop, PullBox, Sleeve, SurfaceRaceway
    from ..pathways.firestop import RatedBarrier
    from ..pathways.guide_lines import GuideLine
    from ..pathways.pipe_fittings import PipeFitting
    from ..pathways.services import ServiceRun
    from ..pathways.systems import PathwaySystem
    from ..pathways.tap_boxes import TapBox
    from ..references import Basis
    from ..routing.rules import Plenum
    from ..supports.racking import Racking
    from .backboards import Backboard
    from .backbone import Riser
    from .bonding import Bond, Busbar
    from .entrance import Demarc, EntranceCable, EntranceConduit, Protector
    from .hall import Containment, CoordinationZone, Heights
    from .review import Review


class LayoutError(ICTDesignError):
    """A floor, grid, space or placed rack the library can't use."""


FACINGS = {"north": (0.0, -1.0), "south": (0.0, 1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}
STATUSES = ("planned", "reserved", "available", "active", "deprecated")  # NetBox rack status
G = 9.80665
TIER_MM = 300.0  # from the underside of one tray tier to the next: room for hands


# --- the floor -----------------------------------------------------------------------------


def _letters(n: int) -> str:
    """0 -> AA, 1 -> AB, 25 -> AZ, 26 -> BA: two letters, as TIA-606 grids are lettered."""
    if not 0 <= n < 26 * 26:
        raise LayoutError("A grid has at most 676 lettered lines.")
    return chr(65 + n // 26) + chr(65 + n % 26)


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
        return (round_down((x - self.origin_mm[0]) / self.pitch_mm),
                round_down((y - self.origin_mm[1]) / self.py))  # fmt: skip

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
            return self.tile_name(i, j)
        return f"{self.y_label(j)}-{self.x_label(i)}"

    def tile_name(self, i: int, j: int) -> str:
        """The name of the tile in column ``i`` and row ``j``, both from 0."""
        return f"{self.x_label(i)}{self.y_label(j)}"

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
    a cabinet's ``rear-door`` cooler, which narrows the aisle behind it, or anything ``other``.
    With a height range above the finished floor it is overhead (or under the floor): a
    ``lighting`` fixture, a ``sprinkler`` head (``z_min_mm`` at its deflector), a ``duct``, a
    ``beam``, ``plumbing``, or a ``slab`` of the building above, which supports over it hang
    from and risers pass through its ``openings``. Only keepouts that start at the floor keep
    racks off it; the others are checked against pathways and coordination zones."""

    name: str
    outline: tuple[Point, ...]
    kind: str = "other"
    z_min_mm: float = 0.0
    z_max_mm: float | None = None  # None: up to the ceiling
    source_id: str = ""  # its id in the model it came from (spaces.keys)
    openings: tuple[tuple[Point, ...], ...] = ()  # the outlines of the holes through it
    uses: tuple[str, ...] = ()  # what a door is for, such as "check-in" (planning.floor.doors)
    access: str = ""  # who may use a door, such as "restricted"
    # which way a door swings (spaces.door_swings.hang_doors); empty when it isn't known
    hinge: str = field(default="", kw_only=True)  # the side its hinge is on, or "both"
    opens: str = field(default="", kw_only=True)  # the way it opens, such as "south"

    @property
    def leads_out(self) -> bool:
        """Whether it is a door people only leave by, which a plan's arrow points out of: its use
        is ``"emergency"``, or, when its ``uses`` aren't given, its name has the word exit or egress
        in it.

        >>> [Keepout(n, (), "door").leads_out for n in ("Exit", "Fire exit 2", "Way in")]
        [True, True, False]
        """
        if self.uses:
            return self.kind == "door" and self.uses == ("emergency",)
        words = self.name.lower().replace("-", " ").split()
        return self.kind == "door" and ("exit" in words or "egress" in words)

    @property
    def on_floor(self) -> bool:
        return self.z_min_mm <= 0 and (self.z_max_mm is None or self.z_max_mm > 0)


@dataclass(frozen=True, slots=True)
class Structure:
    """What the floor carries: a uniformly distributed load (kN/m²), and for a raised floor the
    concentrated load one point of a tile carries (kN), the rolling load a wheel may bring
    across it (kN), its height and tile size. A rack stands on (and rolls in on) ``casters``
    points, which share its weight. ``above`` is what things hang from overhead: ``steel`` beams, a
    ``concrete`` slab or a metal ``deck``; steel is assumed until it is given."""

    distributed_kn_m2: float = 7.2  # 150 lb/ft², a common rating for equipment rooms
    concentrated_kn: float | None = None
    rolling_kn: float | None = None
    raised_floor_mm: float | None = None
    tile_mm: float | None = None
    casters: int = 4
    source: str = ""
    above: str = ""


@dataclass
class Floor:
    """A floor (a NetBox location): its ``outline``, ``keepouts``, ``structure``, the clear
    ``ceiling_mm`` above the finished floor, and its ``grids`` (the first is the tile grid).
    ``elevation_mm`` puts the finished floor above the project datum and ``level`` numbers it
    (1 for the ground floor, as ``spaces.capacity.Floor.level``), for 3D models such as IFC
    (``spaces.frame``). ``joints`` are the building's expansion joints across it
    (``spaces.building_joints``)."""

    name: str
    outline: tuple[Point, ...]
    keepouts: list[Keepout] = field(default_factory=list)
    structure: Structure = field(default_factory=Structure)
    ceiling_mm: float = 3000.0
    grids: tuple[Grid, ...] = ()
    code: str = ""  # TIA-606 floor and space, such as 1DC: racks are named 1DC.AJ06
    elevation_mm: float = 0.0  # finished floor above the project datum
    level: int | None = None
    joints: tuple[BuildingJoint, ...] = ()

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
        return box_inside(b, self.outline) and not any(
            boxes_overlap(b, bounding_box(k.outline)) for k in self.keepouts if k.on_floor
        )


# --- spaces and rack organization ----------------------------------------------------------

SPACE_KINDS = {
    "entrance-room": ("ER", "Entrance room", "#f6e7c8"),
    "meet-me-room": ("MMR", "Meet-me room", "#f3dcc2"),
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
    floor's ceiling). ``parent`` nests it (an MDA inside a computer room). ``use`` says what the
    room is for (``spaces.uses``) and ``tenant`` whose it is."""

    kind: str
    name: str
    outline: tuple[Point, ...]
    floor_mm: float = 0.0
    ceiling_mm: float | None = None
    parent: Space | None = None
    served_by: Space | None = None  # the space its cabling comes from (an HDA's MDA)
    min_area_m2: float | None = None  # a size the design or a standard sets for it
    source_id: str = ""  # its id in the model it came from (spaces.keys)
    use: str = ""  # what the room is for (spaces.uses), such as office or retail
    tenant: str = ""  # the suite, shop or apartment it is part of
    block: str = ""  # which kind of pod it is, in a hall that mixes several (planning.floor.mixed)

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
        return box_inside(b, self.outline)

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
# from a TR or the ER, a work area from a TR or TE. A meet-me room (MMR), where access providers
# and tenants cross-connect in a colocation or multi-tenant building, is fed from the entrance
# room and feeds an MDA or equipment room.
SERVED_BY = {
    "eda": ("hda", "zda", "mda", "ida"),
    "zda": ("hda", "mda", "ida"),
    "hda": ("mda", "ida"),
    "ida": ("mda",),
    "mda": ("entrance-room", "meet-me-room"),
    "entrance-room": (),
    "meet-me-room": ("entrance-room",),
    "equipment-room": ("entrance-room", "meet-me-room"),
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
        return rack_report(self.rack).weight_kg + (self.rack.rack_type.weight_kg or 0.0)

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
    (each None for the product's or carrier's usual one). Where an end of it lies over or under
    the end of another in line with it, the tray climbs from one to the other at ``climb_deg``
    (30, 45, 60 or 90, straight up). With ``foot_mm`` it starts lower down: at its first point it
    comes straight up from an open end at that height, as a ladder rises from sleeves in the floor,
    and turns onto its level. ``upper`` gives the width and depth of the trays stacked over
    it along the same way, from tray tier 2 up; a tray tier not in it is as large as this one.
    ``slack_at`` puts a section with spools in a fiber raceway at each of its points, to hold the
    slack of cords. ``support_mm`` sets its supports closer together than its product needs."""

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
    climb_deg: float | None = None  # the slope to a level in line with it; None for 90
    finish: str = ""  # a key of pathways.components.MATERIALS; "" for the usual one
    fitted: tuple[str, ...] = ()  # what runs along it, of data/tray_accessories.toml: a cover...
    held_by: str = ""  # a slug of data/tray_supports.toml: a wall arm...; "" for trapezes
    corner_radii_mm: tuple[float, ...] = ()  # one inside radius for each turn, in order, where
    # they differ (pathways.arrays); () for bend_radius_mm at them all
    foot_mm: float | None = None  # the height it rises from at its first point; None: level there
    upper: tuple[tuple[float, float], ...] = ()  # width and depth of tray tier 2 and up, in mm
    slack_at: tuple[Point, ...] = ()  # where a fiber raceway has a section that holds slack
    support_mm: float | None = None  # the most between its supports; None for its product's span

    def reversed(self) -> Pathway:
        """This pathway drawn the other way: from its last point to its first.

        It takes the same way through the room. Its sections are numbered from the other end, and
        its stock lengths are laid from there.

        Returns
        -------
        Pathway
            The pathway.

        Raises
        ------
        LayoutError
            It rises from the floor (``foot_mm``), which it does at its first point.

        Examples
        --------
        >>> Pathway("Row 1 tray", ((0, 0), (6000, 0), (6000, 2000))).reversed().points
        ((6000, 2000), (6000, 0), (0, 0))
        """
        if self.foot_mm is not None:
            raise LayoutError(f"{self.name} rises from {self.foot_mm:g} mm at its first point, "
                              "so it can't be drawn from the other end.")  # fmt: skip
        return replace(self, points=self.points[::-1], corner_radii_mm=self.corner_radii_mm[::-1])

    def tray_tier(self, number: int) -> Pathway:
        """The tray of one tray tier over this one, as a pathway of its own.

        Parameters
        ----------
        number
            The tray tier, 1 for this one, the lowest.

        Returns
        -------
        Pathway
            The tray, ``TIER_MM`` over the one below it and named after both. This one for tray
            tier 1, and for one with no size of its own in ``upper``, which is as large.

        Examples
        --------
        >>> row = Pathway("Row 1 tray", ((0, 0), (6000, 0)), 600, upper=((300, 100),))
        >>> t = row.tray_tier(2)
        >>> t.name, t.width_mm, t.elevation_mm
        ('Row 1 tray, tray tier 2', 300, 3000.0)
        """
        if not 2 <= number <= len(self.upper) + 1:
            return self
        wide, deep = self.upper[number - 2]
        up_mm = self.elevation_mm + TIER_MM * (number - 1)
        return replace(self, name=f"{self.name}, tray tier {number}", width_mm=wide, depth_mm=deep,
                       elevation_mm=up_mm, upper=())  # fmt: skip

    def tray_tiers(self) -> list[Pathway]:
        """This tray and those over it that have a size in ``upper``, the lowest first."""
        if not self.upper:
            return [self]
        return [replace(self, upper=()), *(self.tray_tier(n + 2) for n in range(len(self.upper)))]

    def boxes(self) -> list[Box]:
        h = self.width_mm / 2
        out = []
        for (x1, y1), (x2, y2) in zip(self.points, self.points[1:], strict=False):
            out.append((min(x1, x2) - h, min(y1, y2) - h, max(x1, x2) + h, max(y1, y2) + h))
        return out


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something in a layout that does not fit or line up: its ``kind``, a ``message`` and what it
    concerns, by key (``keys``, as ``spaces.keys`` makes them). ``refs`` has the indexes of the
    racks concerned, which change when a rack is taken out of the layout; the keys don't. Grid,
    pathway and airflow problems are warnings: advice rather than a mistake."""

    kind: str  # floor, keepout, overlap, clearance, grid, alignment, space, hierarchy, load,
    # pathway, separation, airflow, key, derived-height
    refs: tuple[int, ...] = ()
    keys: tuple[str, ...] = field(default=(), kw_only=True)

    def __post_init__(self):
        if self.kind in _WARNINGS and self.severity == "error":
            object.__setattr__(self, "severity", "warning")


_WARNINGS = ("grid", "pathway", "airflow", "derived-height")


@dataclass(frozen=True, slots=True)
class BuildingRoom:
    """The building model a layout was planned in and which part of it: the ``file``'s name,
    never its folder, the ``sha256`` of what was in it, and the ``story`` and ``room`` by name and
    by id in the model. ``ifc.site`` gives it, ``planning.floor.recheck`` checks a layout against
    a newer model by it."""

    file: str
    sha256: str = ""
    story: str = ""
    story_id: str = ""
    room: str = ""  # "" for a whole story
    room_id: str = ""


@dataclass
class Layout:
    """A floor with its spaces, placed racks, pathways and perforated tiles, and (from
    ``spaces.hall``) its aisle containment, coordination zones and the heights its checks
    keep. ``building`` says which model and room it was planned in, and ``mirrored_from`` the
    layout it mirrors; ``turned_deg`` is how far the building is turned in it, clockwise about its
    origin (``spaces.floor_turn``). ``design.from_layout`` writes its racks, devices and
    ``patch_cables`` as a short document. ``check`` finds what does not fit; ``floor_plan`` draws
    it."""

    floor: Floor
    spaces: list[Space] = field(default_factory=list)
    racks: list[PlacedRack] = field(default_factory=list)
    pathways: list[Pathway] = field(default_factory=list)
    name: str = ""
    perforated: list[Point] = field(default_factory=list)  # perforated tiles, by a point on each
    power_separation_mm: float | None = None  # least gap between power and telecom pathways
    containment: list[Containment] = field(default_factory=list)
    zones: list[CoordinationZone] = field(default_factory=list)
    heights: Heights | None = None  # None: the defaults
    outlets: list[Outlet] = field(default_factory=list)
    consolidation_points: list[ConsolidationPoint] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)  # wifi.AccessPoint is a Device
    switches: list[AccessSwitch] = field(default_factory=list)
    pathway_items: list[Drop | Sleeve | SurfaceRaceway | PullBox] = field(default_factory=list)
    barriers: list[RatedBarrier] = field(default_factory=list)
    systems: list[PathwaySystem] = field(default_factory=list)
    bonding: list[Busbar | Bond] = field(default_factory=list)
    entrance: list[EntranceConduit | EntranceCable | Protector | Demarc] = field(
        default_factory=list
    )
    enclosures: list[Enclosure] = field(default_factory=list)  # closures, TEs, ZDAs
    risers: list[Riser] = field(default_factory=list)
    profile: str = ""  # a spaces.hall aisle profile, such as "ocp-ml"; "" checks none
    # by keyword only from here on, so that a new field never moves another
    _: KW_ONLY
    plenums: list[Plenum] = field(default_factory=list)  # air-handling spaces
    guide_lines: list[GuideLine] = field(default_factory=list)  # pathways.guide_lines.draw
    racking: list[Racking] = field(default_factory=list)  # put up with pathways.racking.put_up
    service_runs: list[ServiceRun] = field(default_factory=list)  # busbars, pipes: over_row
    connections: list[Connection] = field(default_factory=list)  # pathways.connections.connect
    tap_boxes: list[TapBox] = field(default_factory=list)  # pathways.tap_boxes.tap_boxes
    service_fittings: list[PipeFitting] = field(default_factory=list)  # risers and valves of pipes
    backboards: list[Backboard] = field(default_factory=list)  # plywood on the walls
    building: BuildingRoom | None = None  # None: the room is made up, or drawn here
    mirrored_from: str = ""  # the name of the layout it is the mirror image of
    patch_cables: list[str] = field(default_factory=list)  # lines of cabling.patching
    basis: tuple[Basis, ...] = ()  # the editions of codes and standards it is held to
    turned_deg: float = 0.0  # clockwise from how the building's model has it (spaces.floor_turn)

    def ceiling(self, space: Space | None = None) -> float:
        """The clear height of ``space`` above the finished floor: its own ``ceiling_mm``, else
        the floor's, as every view, check and 3D export takes it."""
        if space is not None and space.ceiling_mm is not None:
            return space.ceiling_mm
        return self.floor.ceiling_mm

    def copy(self) -> Layout:
        """The layout again, sharing nothing that can change: add a rack to one, or move a
        device in it, and the other stays as it was.

        ``dataclasses.replace(layout, name="B")`` keeps the same lists, so take a copy first:
        ``replace(layout.copy(), name="B")``.

        Returns
        -------
        Layout
            The copy.

        Examples
        --------
        >>> a = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)), name="A")
        >>> b = a.copy()
        >>> b.perforated.append((300, 300))
        >>> len(a.perforated), len(b.perforated)
        (0, 1)
        """
        return deepcopy(self)

    def unstacked(self) -> Layout:
        """The layout with every tray tier that has a size of its own (``Pathway.upper``) as a
        pathway of its own, for what counts trays or looks for clashes.

        Returns
        -------
        Layout
            A copy, or this one when no pathway has any.
        """
        if not any(w.upper for w in self.pathways):
            return self
        return replace(self, pathways=[t for w in self.pathways for t in w.tray_tiers()])

    @renamed_args(x="x_mm", y="y_mm")
    def place(self, rack: Rack, x_mm: float, y_mm: float, **kw: Any) -> PlacedRack:
        """Put a rack on the floor.

        Parameters
        ----------
        rack
            The rack.
        x_mm, y_mm
            The north-west corner of its footprint, in mm from the floor's origin.
        **kw
            The other fields of ``PlacedRack``: ``facing``, ``group``, ``role`` and so on.

        Returns
        -------
        PlacedRack
            The placed rack, which is now in ``racks`` too.
        """
        p = PlacedRack(rack, x_mm, y_mm, **kw)
        self.racks.append(p)
        return p

    def row(
        self,
        racks: list[Rack],
        start: Point,
        *,
        facing: str = "south",
        group: RackGroup | None = None,
        gap_mm: float = 0.0,
        **kw: Any,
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
            return bool((group is None or (p.group and group in (p.group.slug, p.group.name)))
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

    def crop(self, space: str | Space | Sequence[Point], *, name: str = "") -> Layout:
        """One room as a layout of its own, in this one's coordinates, with the walls, doors,
        columns, racks and pathways that touch it (``spaces.floor_crop``).

        Parameters
        ----------
        space
            The room: a space's name or ``source_id``, the ``Space`` itself, or an outline.
        name
            The new layout's name; the room's own when empty.

        Returns
        -------
        Layout
            The room. This layout is not changed, so a room can be cropped once for each option.
        """
        from .floor_crop import crop_layout

        return crop_layout(self, space, name=name)

    def perforate(self, per_rack: int = 1) -> list[Point]:
        """Perforated tiles in every cold aisle: the tiles in front of each rack, ``per_rack``
        rows deep, added to ``perforated`` and returned. Rows facing east or west get theirs
        too."""
        if not self.floor.tiles:
            raise LayoutError("Perforated tiles need a tile grid.")
        from .floor_capacity import _perforations, _swap, _transposed

        found = _perforations(self, per_rack)
        if any(p.facing in ("east", "west") for p in self.racks):
            found += [pt for pt in _swap(_perforations(_transposed(self), per_rack))
                      if pt not in found]  # fmt: skip
        self.perforated += [pt for pt in found if pt not in self.perforated]
        return found

    def check(self) -> list[Problem]:
        """What does not fit or line up on the floor; ``Problem.warning`` marks advice. It covers
        racks, spaces and pathways: ``review`` checks the rest too."""
        from .floor_checks import check_layout

        return check_layout(self)

    def review(self) -> Review:
        """Everything the library can check about the layout: which checks ran and what each found,
        and which were skipped and why (``spaces.review``)."""
        from .review import review

        return review(self)

    def aisles(self) -> list[tuple[str, str, str, float, Box]]:
        """Aisles between neighboring rows: the two groups (the north one first, or the west
        one for rows facing east and west), ``cold`` where their fronts face each other and
        ``hot`` where their rears do, the aisle's width and its extent."""
        from .floor_capacity import _aisles, _transposed

        out = _aisles(self)
        if any(p.facing in ("east", "west") for p in self.racks):
            out += [(a, b, kind, w, (box[1], box[0], box[3], box[2]))
                    for a, b, kind, w, box in _aisles(_transposed(self))]  # fmt: skip
        return out

    # A layout's record (``ictdesign.layout``) names its spaces and types rather than copying
    # them: ``spaces.layout_record`` writes and reads it, for ``ictdesign.serialize``.
    def _to_data(self) -> dict:
        from .layout_record import to_data

        return to_data(self)

    @classmethod
    def _from_data(cls, data: dict, path: str) -> Layout:
        from .layout_record import from_data

        return from_data(data, path)

    @classmethod
    def _json_schema(cls) -> dict:
        from .layout_record import json_schema

        return json_schema()


# The checks, the analysis before placing and the drawing live in their own modules; their
# names stay importable from here.
from .floor_capacity import Candidate, capacity, pack  # noqa: E402 (after the model they use)
from .floor_plan import floor_plan  # noqa: E402 (as above)

__all__ = ["BuildingRoom", "LayoutError",
    "FACINGS", "SPACE_KINDS", "STATUSES", "Candidate", "Floor", "Grid", "Keepout", "Layout",
    "Pathway", "PlacedRack", "Problem", "RackGroup", "RackRole", "Space", "Structure",
    "capacity", "floor_plan", "pack", "polygon_area", "rect",
]  # fmt: skip
