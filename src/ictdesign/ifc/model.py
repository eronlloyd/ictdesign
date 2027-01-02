"""A layout as an IFC model, as plain data: every decision of the IFC export, with no
dependency.

``ifc_model(layout, plant)`` turns a ``spaces.floor.Layout`` (and, optionally, the
``cabling.connections.Plant`` of its devices and cables) into an ``IfcModel``: the spatial
structure (project, site, building, story, spaces), element types, elements with their
placement, geometry, property sets and ports, the distribution systems, and the port-to-port
connections. ``ifc.write`` hands it to IfcOpenShell; tests read it directly.

Everything is in a fixed order and every object has a stable key (``spaces.keys``), from which
its GlobalId comes (``ifc.guid``), so the same layout always gives the same model:

* pathways first, through ``pathways.components``: carrier segments, fittings, waterfalls,
  supports (an assembly of rods and a strut) and J-hooks, each with ports at its ends where
  it joins the next piece;
* cabinets and racks (``IfcFurniture`` TECHNICALCABINET), with the devices racked in them
  aggregated under each one and a port for every front port, rear port and interface;
* cables between device ports, swept along their route through the pathways
  (``spaces.routes``), each with a port at each end connected to the device's port, and
  the GlobalIds of the segments it runs in (``ICT_Cable.Carriers``).

Coordinates are in millimeters in the story's frame (``spaces.frame``: x east, y north, z up
from the finished floor). A placement is an origin and the direction of its local x axis in
plan; geometry is in the element's local frame.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Runway", ((500, 1500), (3500, 1500)), elevation_mm=2400,
...                             product="generic:runway-12"))
>>> m = ifc_model(lay)
>>> for e in m.elements[:2]:
...     print(e.ifc_class, e.predefined, e.key)
IfcCableCarrierSegment CABLELADDERSEGMENT pathway:Runway:1
IfcElementAssembly SUPPORTINGASSEMBLY pathway:Runway:1:support:1
>>> m.elements[0].object_type, m.elements[0].global_id
('RUNWAY', '1bZzuaa6PN8BJpRZsGqHnb')
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError, UnknownNameError
from ..pathways import tray_supports
from ..precision import COINCIDENT_MM, IFC_DIGITS
from ..units import in_to_mm
from .guid import global_id
from .mapping import resolve

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.assemblies import Assembly
    from ..cabling.connections import Cable, Plant
    from ..draw.styles import StyleSheet
    from ..pathways.components import Component
    from ..pathways.connections import Connection
    from ..pathways.pull_status import Pull
    from ..pathways.trapezes import Trapeze
    from ..spaces.floor import Keepout, Layout, PlacedRack
    from ..spaces.raised_floor import RaisedFloor
    from ..spaces.raised_floor_bonding import BondingGrid
    from ..spaces.routes import Drop

__all__ = ["LeftOutWarning", "left_out",
           "Geometry", "Port", "Element", "ElementType", "Level", "System", "Group",
           "IfcModel",
           "IfcModelError",
           "ifc_model", "added_parts", "at_elevation", "route_text", "STYLES", "PHASES",
           "element_record", "surface"]  # fmt: skip

Point3 = tuple[float, float, float]
Value = tuple[str, Any]  # an IFC measure or value type and the value, such as ("IfcLabel", "A")


def _library_colors() -> dict[str, tuple[float, float, float, float]]:
    from ..draw.styles import builtin_style

    sheet = builtin_style("ifc")
    return {name: (*s.material.rgb(), s.material.transparency)
            for name, s in sheet.styles.items() if s.material is not None}  # fmt: skip


# Surface colors (red, green, blue, transparency), by what they show: the built-in style file
# "ifc" (data/styles/ifc.toml), which a style sheet of your own can be laid over.
STYLES: dict[str, tuple[float, float, float, float]] = _library_colors()


class IfcModelError(ICTDesignError):
    """A layout or plant that cannot be written as IFC as it stands."""


@dataclass(frozen=True, slots=True)
class Geometry:
    """One solid in an element's local frame, in mm.

    Its ``kind`` is one of:

    * ``box``: ``(x0, y0, z0, dx, dy, dz)``, a rectangle extruded up;
    * ``prism``: a plan ``outline`` extruded from ``z0`` by ``dz``;
    * ``profile_x``: a closed ``outline`` in the (y, z) plane, swept along x for ``dx``;
    * ``tube_x``: a hollow circle of ``radius`` and ``wall`` along x for ``dx``, its axis at
      height ``z0``;
    * ``disk``: a circle of ``radius`` swept along the 3D ``path``;
    * ``mesh``: ``points`` and ``faces``, each face an outer loop of point indexes and its
      holes, as ``ifc.read`` reads a tessellated solid back.
    """

    kind: str
    box: tuple[float, ...] = ()
    outline: tuple[tuple[float, float], ...] = ()
    z0: float = 0.0
    dz: float = 0.0
    dx: float = 0.0
    radius: float = 0.0
    wall: float = 0.0
    path: tuple[Point3, ...] = ()
    points: tuple[Point3, ...] = ()
    faces: tuple[tuple[tuple[int, ...], tuple[tuple[int, ...], ...]], ...] = ()


@dataclass(frozen=True, slots=True)
class Port:
    """A port on an element: its key, name, kind (``CABLE`` or ``CABLECARRIER``), flow
    direction, system and its point in the element's local frame."""

    key: str
    name: str
    kind: str = "CABLE"
    flow: str = "SOURCEANDSINK"
    system: str = "COMMUNICATION"
    at: Point3 = (0.0, 0.0, 0.0)
    description: str = ""

    @property
    def global_id(self) -> str:
        return global_id(self.key)


@dataclass(frozen=True, slots=True)
class Detail:
    """Something on a product that is too small to be an element of its own: a port, a bay, a
    handle, a vent. It is a box ``at`` its lower left front corner in the type's frame, of
    ``size`` (width, depth, height), and ``parts`` are in it or on it. ``is_open`` is a bay with
    nothing in front of it. ``key`` starts with the type's key; ``key_on`` gives it on an
    element."""

    key: str
    kind: str
    name: str
    at: Point3
    size: Point3
    is_open: bool = False
    parts: tuple[Detail, ...] = ()

    def key_on(self, type_key: str, element_key: str) -> str:
        """Its key on an element of the type: ``port:rack:A1/switch:4:12``."""
        return self.key.replace(type_key, element_key, 1)


@dataclass(frozen=True, slots=True)
class ElementType:
    """A product type: its key, IFC class and predefined type, name, property sets and, when
    its occurrences share one shape, that shape (a representation map). ``details`` are what is
    on it: an IngeTrazo file has a component for each, an IFC file the ports of its elements."""

    key: str
    ifc_class: str
    predefined: str
    object_type: str
    name: str
    psets: tuple[tuple[str, tuple[tuple[str, Value], ...]], ...] = ()
    geometry: tuple[Geometry, ...] = ()
    style: str = ""
    details: tuple[Detail, ...] = ()
    attributes: tuple[tuple[str, Any], ...] = field(default=(), kw_only=True)  # the class's own

    @property
    def global_id(self) -> str:
        return global_id(self.key)


@dataclass(frozen=True, slots=True)
class Element:
    """An element: IFC class and predefined type (resolved for the schema), its name, tag,
    placement (``origin`` and the plan direction of its x axis), geometry (its own, or its
    type's shape when ``geometry`` is empty and ``type_key`` names a type with one), property
    sets, quantities, ports, the element it is part of (``parent``) or else the space it is
    in, and the systems it belongs to."""

    key: str
    ifc_class: str
    predefined: str
    object_type: str
    name: str
    origin: Point3
    x_axis: tuple[float, float] = (1.0, 0.0)
    description: str = ""
    tag: str = ""
    type_key: str = ""
    geometry: tuple[Geometry, ...] = ()
    style: str = ""
    psets: tuple[tuple[str, tuple[tuple[str, Value], ...]], ...] = ()
    quantities: tuple[tuple[str, tuple[tuple[str, str, float], ...]], ...] = ()
    ports: tuple[Port, ...] = ()
    parent: str = ""  # the element this one is part of (IfcRelAggregates)
    space: str = ""  # the space it stands in (IfcRelReferencedInSpatialStructure)
    systems: tuple[str, ...] = ()
    assigned_to: tuple[str, ...] = ()  # carrier segments a cable runs in (ICT_Cable.Carriers)
    supports: tuple[str, ...] = ()  # segments a support holds (ICT_Support.Holds)
    attributes: tuple[tuple[str, Any], ...] = ()  # the class's own (IfcDoor.OverallWidth)
    voids: str = field(default="", kw_only=True)  # the element this opening is cut through
    fills: str = field(default="", kw_only=True)  # the opening this door or window stands in
    level: str = field(default="", kw_only=True)  # the ``Level`` it is on; "" for the story

    @property
    def global_id(self) -> str:
        return global_id(self.key)


@dataclass(frozen=True, slots=True)
class Level:
    """A site, building, story or other spatial part of a model that was read whole
    (``ifc.read.from_ifc(whole=True)``): its class, name, place in the story's frame, and the one it
    is part of."""

    key: str
    ifc_class: str
    name: str
    parent: str = ""  # "" for a part of the project itself
    origin: Point3 = (0.0, 0.0, 0.0)
    x_axis: tuple[float, float] = (1.0, 0.0)
    description: str = ""
    psets: tuple[tuple[str, tuple[tuple[str, Value], ...]], ...] = ()
    attributes: tuple[tuple[str, Any], ...] = ()

    @property
    def global_id(self) -> str:
        return global_id(self.key)


@dataclass(frozen=True, slots=True)
class System:
    """A distribution system (``IfcDistributionSystem``) that groups elements by key."""

    key: str
    name: str
    predefined: str

    @property
    def global_id(self) -> str:
        return global_id(self.key)


@dataclass(frozen=True, slots=True)
class Group:
    """A group (``IfcGroup``) of elements and other groups, by key: a logical collection that
    is not a physical whole, such as a module copy that is not built as one piece. It carries
    its own property sets; a member may be another group. A group of rooms, such as an
    apartment's or a tenant's, is an ``IfcZone`` (``ifc_class``)."""

    key: str
    name: str
    members: tuple[str, ...] = ()
    object_type: str = ""
    description: str = ""
    psets: tuple[tuple[str, tuple[tuple[str, Value], ...]], ...] = ()
    ifc_class: str = "IfcGroup"

    @property
    def global_id(self) -> str:
        return global_id(self.key)


@dataclass
class IfcModel:
    """The whole model, in the order it is written."""

    schema: str
    project: str
    site: str
    building: str
    story: str
    story_key: str
    elevation_mm: float
    spaces: list[Element] = field(default_factory=list)
    types: list[ElementType] = field(default_factory=list)
    elements: list[Element] = field(default_factory=list)
    systems: list[System] = field(default_factory=list)
    connections: list[tuple[str, str]] = field(default_factory=list)  # port keys
    zones: list[Element] = field(default_factory=list)  # IfcSpatialZone, coordination zones
    groups: list[Group] = field(default_factory=list, kw_only=True)  # IfcGroup, logical collections
    # As read from a file (ifc.read): the keys its site and building have there, where the story is
    # in plan, and, for a model read whole, the project's key and every site, building and story.
    site_key: str = field(default="", kw_only=True)
    building_key: str = field(default="", kw_only=True)
    story_at_mm: tuple[float, float] = field(default=(0.0, 0.0), kw_only=True)
    story_x_axis: tuple[float, float] = field(default=(1.0, 0.0), kw_only=True)
    project_key: str = field(default="", kw_only=True)
    levels: list[Level] = field(default_factory=list, kw_only=True)
    story_psets: tuple[tuple[str, tuple[tuple[str, Value], ...]], ...] = ()
    # how far its parts are turned, clockwise, from the building they are written back into
    turned_deg: float = field(default=0.0, kw_only=True)

    def element(self, key: str) -> Element:
        for e in self.spaces + self.elements:
            if e.key == key:
                return e
        raise UnknownNameError(f"No element {key!r} in the model.")

    def ports(self) -> dict[str, tuple[Element, Port]]:
        return {p.key: (e, p) for e in self.elements for p in e.ports}


# --- helpers ------------------------------------------------------------------------------------


def _r(v: float) -> float:
    """Rounded to 0.001 mm, so float noise never reaches the file."""
    return round(v, IFC_DIGITS) + 0.0


def _xyz(x: float, y: float, z: float) -> Point3:
    return _r(x), _r(-y), _r(z)  # plan y runs south; the model's runs north


def _dir(dx: float, dy: float) -> tuple[float, float]:
    d = math.hypot(dx, dy)
    return (round(dx / d, 9) + 0.0, round(-dy / d, 9) + 0.0) if d else (1.0, 0.0)


def _label(v: str) -> Value:
    return ("IfcLabel", v)


def _pset(name: str, *props: tuple[str, Value | None]) -> tuple[str, tuple]:
    return name, tuple((k, v) for k, v in props if v is not None and v[1] not in ("", None))


# --- pathways -----------------------------------------------------------------------------------

_SEGMENT = {"ladder": ("CABLELADDERSEGMENT", ""), "runway": ("CABLELADDERSEGMENT", "RUNWAY"),
            "ventilated": ("CABLETRAYSEGMENT", "VENTILATED"),
            "solid": ("CABLETRAYSEGMENT", "SOLID"),
            "basket": ("CABLETRAYSEGMENT", "BASKET"), "channel": ("CABLETRAYSEGMENT", "CHANNEL"),
            "wireway": ("CABLETRUNKINGSEGMENT", "WIREWAY"), "conduit": ("CONDUITSEGMENT", ""),
            "raceway": ("CABLETRUNKINGSEGMENT", "FIBERRACEWAY"),
            "jhook": ("CABLEBRACKET", "JHOOK")}  # fmt: skip
_FITTING = {"bend": ("BEND", ""), "tee": ("TEE", ""), "cross": ("CROSS", ""),
            "connector": ("CONNECTOR", ""), "reducer": ("REDUCER", ""),
            "waterfall": ("TRANSITION", "WATERFALL"),
            "blind-end": ("USERDEFINED", "BLINDEND"),
            "box-connector": ("CONNECTOR", "BOXCONNECTOR"),
            "trumpet-flare": ("USERDEFINED", "TRUMPETFLARE"),
            "end-elbow": ("BEND", "VERTICALOUTSIDE"),
            "vertical-outside-bend": ("BEND", "VERTICALOUTSIDE"),
            "vertical-inside-bend": ("BEND", "VERTICALINSIDE"),
            "vertical-tee": ("TEE", "VERTICAL")}  # fmt: skip
_SHEET_MM = 2.0  # tray sheet steel, for drawing
RAIL_MM = (38.0, 9.5)  # runway stringer, 1.5 by 3/8 in, for drawing
RUNG_MM = 25.0


_BUSHING_MM = 12.0  # how thick and how far past a sleeve a bushing is, for drawing only
_BOX_MARGIN_MM = 25.0  # a pull box's depth past its conduit each side, for drawing only


_RUNG_LIFT_MM = {"ladder": 26.0, "runway": 26.0, "basket": 6.0}  # a rung or wire under a liner
_OFF_MM = 0.001  # a cut is taken this far off a corner, so it never lands on one
STRUT_MM = 41.3  # a wall support's strut, 1-5/8 in square, for drawing
_BASKET_WIRE_MM = 5.0  # a wire basket's wire, for drawing
_VENT_MM = 40.0  # the opening between two strips of a ventilated tray's bottom, for drawing


def _ventilated(c: Component) -> bool:
    """Whether a tray's bottom has openings across it: a ventilated trough or channel."""
    return c.carrier == "ventilated" or c.product.ventilated


def _strips(lo: float, hi: float) -> list[tuple[float, float]]:
    """Where each strip of a ventilated bottom starts and ends, from ``lo`` to ``hi`` along it."""
    from ..pathways.detail import RUNG_PITCH_MM

    pitch = RUNG_PITCH_MM["ventilated"]
    n = max(1, int((hi - lo) // pitch))
    each = min(pitch, hi - lo)
    first = lo + (hi - lo - n * each) / 2 + _VENT_MM / 2
    return [(x := first + i * each, max(x, x + each - _VENT_MM)) for i in range(n)]


def _open_shape(c: Component, length: float) -> tuple[Geometry, ...]:
    """A basket's wires, or a ventilated tray's sides and the strips of its bottom."""
    from ..pathways.detail import MESH_MM

    w, d, t = c.product.width_mm, c.product.depth_mm, _SHEET_MM
    if _ventilated(c):
        sides = (Geometry("box", (0.0, _r(y), 0.0, _r(length), t, _r(d)))
                 for y in (-w / 2 - t, w / 2))  # fmt: skip
        return (*sides, *(Geometry("box", (_r(x0), _r(-w / 2), 0.0, _r(x1 - x0), _r(w), t))
                          for x0, x1 in _strips(0.0, length)))  # fmt: skip
    across, along = MESH_MM
    r = _BASKET_WIRE_MM / 2
    low, half = r, w / 2 + r
    lines = [(y, low) for y in _spread(-half, half, across)]
    lines += [(y, z) for z in _spread(low, d, across)[1:] for y in (-half, half)]
    out = [Geometry("disk", radius=r, path=((0.0, _r(y), _r(z)), (_r(length), _r(y), _r(z))))
           for y, z in lines]  # fmt: skip
    for x in _spread(along / 2, length - along / 2, along) if length > along else (length / 2,):
        ring = ((x, -half, d), (x, -half, low), (x, half, low), (x, half, d))
        out.append(Geometry("disk", radius=r, path=tuple((_r(a), _r(b), _r(z))
                                                         for a, b, z in ring)))  # fmt: skip
    return tuple(out)


def _spread(a: float, b: float, pitch: float) -> list[float]:
    """Places from ``a`` to ``b``, evenly, about ``pitch`` apart."""
    n = max(1, round((b - a) / pitch))
    return [a + (b - a) * i / n for i in range(n + 1)]


def _carrier_shape(c: Component, length: float, detail: str = "usual") -> tuple[Geometry, ...]:
    """A carrier's cross-section swept along its local x, with a basket's wires and a ventilated
    tray's openings in ``fine`` detail."""
    if detail == "fine" and (c.carrier == "basket" or _ventilated(c)):
        return _open_shape(c, length)
    w, d = c.product.width_mm, c.product.depth_mm
    if c.carrier == "conduit":
        r = c.product.outer_mm / 2
        return (Geometry("tube_x", radius=_r(r), wall=_r(r - c.product.width_mm / 2), z0=_r(r),
                         dx=_r(length)),)  # fmt: skip
    if c.carrier in ("ladder", "runway"):
        rh, rt = RAIL_MM if c.carrier == "runway" else (d, _SHEET_MM * 1.5)
        out = [
            Geometry("box", (0.0, _r(-w / 2 - rt), 0.0, _r(length), _r(rt), _r(rh))),
            Geometry("box", (0.0, _r(w / 2), 0.0, _r(length), _r(rt), _r(rh))),
        ]
        pitch = 228.6 if c.carrier == "runway" else 304.8  # 9 and 12 in rung spacing
        n = max(1, int(length // pitch))
        for i in range(n):
            x = (length - (n - 1) * pitch) / 2 + i * pitch - RUNG_MM / 2
            out.append(Geometry("box", (_r(x), _r(-w / 2), 0.0, RUNG_MM, _r(w), _r(min(rh, 25.0)))))
        return tuple(out)
    t = _SHEET_MM
    if c.carrier == "wireway":
        ring = (
            (-w / 2 - t, 0.0),
            (w / 2 + t, 0.0),
            (w / 2 + t, d + 2 * t),
            (-w / 2 - t, d + 2 * t),
        )
        inner = ((-w / 2, t), (w / 2, t), (w / 2, d + t), (-w / 2, d + t))
        hole = tuple((0.0, _r(a), _r(b)) for a, b in inner)
        return (Geometry("profile_x", outline=tuple((_r(a), _r(b)) for a, b in ring),
                         dx=_r(length), path=hole),)  # fmt: skip
    u = ((-w / 2 - t, 0.0), (w / 2 + t, 0.0), (w / 2 + t, d), (w / 2, d), (w / 2, t),
         (-w / 2, t), (-w / 2, d), (-w / 2 - t, d))  # fmt: skip
    return (Geometry("profile_x", outline=tuple((_r(a), _r(b)) for a, b in u), dx=_r(length)),)


def _mesh_bend(c: Component) -> tuple[Geometry, ...]:
    """A basket's bend, wire by wire: wires round the turn from one mouth to the other, and
    wires across it, in the fitting's own frame."""
    from ..pathways.components import fitting_outline
    from ..pathways.detail import MESH_MM

    ax = _dir(*c.arms[0])
    p = c.points[0][:2]
    sides = [[_local(ax, (q[0] - p[0], -(q[1] - p[1]))) for q in edge]
             for edge in fitting_outline(c)[1]]  # fmt: skip
    if len(sides) != 2:
        return ()
    one, other = sides
    if math.dist(one[0], other[0]) > math.dist(one[0], other[-1]):
        other = other[::-1]
    longest = max(sum(map(math.dist, e, e[1:])) for e in sides)
    n = max(2, math.ceil(longest / MESH_MM[1]))
    one, other = _evenly(one, n), _evenly(other, n)
    r = _BASKET_WIRE_MM / 2
    parts = _spread(0.0, 1.0, MESH_MM[0] / c.width_mm)
    lines = [(f, r) for f in parts]
    lines += [(f, z) for z in _spread(r, c.depth_mm, MESH_MM[0])[1:] for f in (0.0, 1.0)]

    def at(i: int, f: float, z: float) -> tuple[float, float, float]:
        (ax_, ay_), (bx, by) = one[i], other[i]
        return _r(ax_ + (bx - ax_) * f), _r(ay_ + (by - ay_) * f), _r(z)

    out = [Geometry("disk", radius=r, path=tuple(at(i, f, z) for i in range(n + 1)))
           for f, z in lines]  # fmt: skip
    out += [Geometry("disk", radius=r, path=(at(i, 0.0, c.depth_mm), at(i, 0.0, r),
                                             at(i, 1.0, r), at(i, 1.0, c.depth_mm)))
            for i in range(n + 1)]  # fmt: skip
    return tuple(out)


def _mesh_climb(c: Component) -> tuple[Geometry, ...]:
    """A basket's vertical bend, wire by wire: wires round the turn, and wires across it."""
    from ..pathways.components import vertical_outline
    from ..pathways.detail import MESH_MM

    [ring] = vertical_outline(replace(c, arms=c.arms[:1]))
    half = len(ring) // 2
    under, over = ring[:half], ring[half:][::-1]  # its bottom and its top, from the level run
    n = max(2, math.ceil(max(sum(map(math.dist, e, e[1:])) for e in (under, over)) / MESH_MM[1]))
    low, high = _evenly(under, n), _evenly(over, n)
    r, side = _BASKET_WIRE_MM / 2, c.product.width_mm / 2 + _BASKET_WIRE_MM / 2

    def at(i: int, y: float, f: float) -> Point3:
        (x0, z0), (x1, z1) = low[i], high[i]
        return _r(x0 + (x1 - x0) * f), _r(y), _r(z0 + (z1 - z0) * f)

    first = r / c.depth_mm
    lines = [(y, first) for y in _spread(-side, side, MESH_MM[0])]
    lines += [(y, f) for f in _spread(first, 1.0, MESH_MM[0] / c.depth_mm)[1:]
              for y in (-side, side)]  # fmt: skip
    out = [Geometry("disk", radius=r, path=tuple(at(i, y, f) for i in range(n + 1)))
           for y, f in lines]  # fmt: skip
    out += [Geometry("disk", radius=r, path=(at(i, -side, 1.0), at(i, -side, first),
                                             at(i, side, first), at(i, side, 1.0)))
            for i in range(n + 1)]  # fmt: skip
    return tuple(out)


def _evenly(points, n: int) -> list[tuple[float, float]]:
    """``n + 1`` places spaced evenly along a line of points."""
    legs = [math.dist(a, b) for a, b in pairwise(points)]
    out, i, gone = [], 0, 0.0
    for k in range(n + 1):
        want = sum(legs) * k / n
        while i < len(legs) - 1 and gone + legs[i] < want:
            gone += legs[i]
            i += 1
        f = (want - gone) / legs[i] if legs[i] else 0.0
        (x0, y0), (x1, y1) = points[i], points[i + 1]
        out.append((x0 + (x1 - x0) * f, y0 + (y1 - y0) * f))
    return out


def _fitting_shape(c: Component, detail: str = "usual") -> tuple[Geometry, ...]:
    if detail == "fine" and c.carrier == "basket" and c.kind == "bend" and c.reach_mm:
        wires = _mesh_bend(c)
        if wires:
            return wires
    swept = c.kind in ("bend", "tee", "cross", "reducer") and c.reach_mm
    if detail == "fine" and c.carrier == "basket" and c.kind != "bend" and swept:
        return _mesh_junction(c)
    h = c.width_mm / 2
    d = RAIL_MM[0] if c.carrier == "runway" else c.depth_mm  # walls as high as the rails
    end = c.fitted[0] if c.kind == "waterfall" and c.fitted else c.kind
    if end == "trumpet-flare":
        return _flare_shape(c)
    if end == "end-elbow":
        return _end_elbow_shape(c)
    if c.kind == "waterfall":
        if "bottom-drop-out" in c.fitted:
            return _drop_out_shape(c)
        if c.carrier == "raceway":
            return _exit_shape(c)
        return (_waterfall_shape(c),)
    if c.kind == "blind-end":
        return (Geometry("box", (0.0, _r(-h), 0.0, _SHEET_MM * 2, _r(2 * h), _r(d))),)
    if c.kind == "box-connector":  # a frame against the box, its opening as large as the tray
        from ..pathways.components import BOX_RIM_MM

        t, rim = _SHEET_MM * 2, BOX_RIM_MM
        return (*(Geometry("box", (-t, _r(y), _r(-rim), t, rim, _r(d + rim)))
                  for y in (-h - rim, h)),
                Geometry("box", (-t, _r(-h), _r(-rim), t, _r(2 * h), rim)))  # fmt: skip
    if "hinged-splice" in c.fitted:
        return _hinge_shape(c, d)
    if c.carrier == "conduit":
        r = c.product.outer_mm / 2
        if c.kind == "bend" and c.radius_mm:
            return (_elbow_shape(c, r),)
        if c.vertical and c.radius_mm:
            return (_climb_shape(c, r),)
        return (Geometry("box", (_r(-r), _r(-r), 0.0, _r(2 * r), _r(2 * r), _r(2 * r))),)
    if c.vertical:
        if detail == "fine" and c.carrier == "basket":
            climb = _mesh_climb(c)
            if c.kind != "vertical-tee":
                return climb
            other = (replace(g, path=tuple((-x, y, z) for x, y, z in g.path)) for g in climb)
            level = (replace(g, path=tuple((_r(x - c.reach_mm), y, z) for x, y, z in g.path))
                     for g in _open_shape(c, 2 * c.reach_mm))  # fmt: skip
            return (*climb, *other, *level)
        return _vertical_shape(c, detail)
    if c.kind == "connector":
        return _splice_plates(c, d)
    if c.kind == "reducer" and c.arm_depths_mm:
        if len(c.arms) > 2:  # a dual one, with a notch between its narrower ends
            return _swept_shape(c, d)
        return _adapter_shape(c)
    if swept:
        shape = _swept_shape(c, d)
        if detail == "fine" and c.carrier == "ladder":
            return (*_turn_rungs(c), *shape[1:])  # rungs in place of a floor
        if detail == "fine" and _ventilated(c):
            return (*_turn_strips(c), *shape[1:])
        return shape
    return (Geometry("box", (_r(-h), _r(-h), 0.0, _r(2 * h), _r(2 * h), _r(_SHEET_MM * 3))),
            Geometry("prism", outline=_frame_outline(h), z0=0.0, dz=_r(d)))  # fmt: skip


def _hook_shape(r: float, rise: float) -> tuple[Geometry, ...]:
    """A J-hook in its frame (x along the cables): its back plate, the round seat the cables lie in,
    the lip that keeps them there, and the rod it hangs from, ``rise`` up from the seat."""
    from ..pathways.detail import HOOK_MM

    t, n = _SHEET_MM * 1.5, 16
    round_ = [math.pi * i / n for i in range(n + 1)]  # from the back, under, and up the front
    inner = [(r * math.cos(a), r + t - r * math.sin(a)) for a in round_]
    outer = [((r + t) * math.cos(a), r + t - (r + t) * math.sin(a)) for a in reversed(round_)]
    back, lip = min(rise, 2 * r + t + 50.0), r * 1.35 + t
    ring = [(r + t, back), (r, back), *inner, (-r, lip), (-r - 8.0, lip + 6.0),
            (-r - 8.0 - t, lip + 4.0), (-r - t, lip - 2.0), *outer]  # fmt: skip
    j = _across(ring, -HOOK_MM / 2, HOOK_MM / 2)
    turned = replace(j, points=tuple((_r(-y), _r(x), z) for x, y, z in j.points))
    rod = r + t + 5.0
    return (turned, Geometry("disk", radius=4.8, path=((0.0, _r(rod), _r(back - 40.0)),
                                                       (0.0, _r(rod), _r(rise)))))  # fmt: skip


def _drop_out_shape(c: Component) -> tuple[Geometry, ...]:
    """A drop-out through a tray's bottom: a sheet that curves down each way from its middle."""
    lift = _RUNG_LIFT_MM.get(c.carrier, _SHEET_MM * 2) + _SHEET_MM * 3
    ring = [(x, z + lift) for x, z in _waterfall_ring()]
    w = min(c.width_mm, c.product.width_mm) * 0.4
    return (_across(ring, -w, w), _across([(-x, z) for x, z in reversed(ring)], -w, w))


def _hinge_shape(c: Component, d: float) -> tuple[Geometry, ...]:
    """Two lengths of tray that meet at an angle: the floor between them, and a pair of plates
    that follow the turn outside each side."""
    from ..pathways.components import SPLICE_MM

    floor = _swept_shape(c, d)[0]
    ax = _dir(*c.arms[0])
    ways = [_local(ax, (x, -y)) for x, y in c.arms]
    off, t = c.width_mm / 2 + _SHEET_MM * 1.5, _SHEET_MM * 2
    out = [floor]
    for side in (1.0, -1.0):
        for sign, (ux, uy) in zip((1.0, -1.0), ways, strict=True):
            nx, ny = -uy * side * sign, ux * side * sign
            start = off * math.tan(math.radians(c.angle_deg or 0.0) / 2)
            other = ways[1] if sign > 0 else ways[0]
            inner = other[0] * nx + other[1] * ny > 0  # the side the tray turns toward
            s0 = start if inner else -start
            ring = [(ux * s + nx * n, uy * s + ny * n)
                    for s, n in ((s0, off), (s0 + SPLICE_MM / 2 + start, off),
                                 (s0 + SPLICE_MM / 2 + start, off + t), (s0, off + t))]  # fmt: skip
            out.append(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in ring),
                                z0=_r(d * 0.1), dz=_r(d * 0.8)))  # fmt: skip
    return tuple(out)


def _splice_plates(c: Component, d: float) -> tuple[Geometry, ...]:
    """The plates that join two lengths of tray, one outside each side."""
    from ..pathways.components import SPLICE_MM

    half, t = SPLICE_MM / 2, _SHEET_MM * 2
    side = c.width_mm / 2 + _SHEET_MM * 1.5
    return tuple(Geometry("box", (_r(-half), _r(y), _r(d * 0.1), _r(2 * half), _r(t), _r(d * 0.8)))
                 for y in (-side - t, side))  # fmt: skip


def _across_ring(ring, x: float) -> list[tuple[float, float]]:
    """Where the line at ``x`` lies inside a closed outline: its stretches, from y to y."""
    ys = sorted(y0 + (y1 - y0) * (x - x0) / (x1 - x0)
                for (x0, y0), (x1, y1) in pairwise((*ring, ring[0]))
                if (x0 < x) != (x1 < x))  # fmt: skip
    return list(zip(ys[::2], ys[1::2], strict=False))


def _own_frame(c: Component):
    """A plan fitting's outline and edges in its own frame, and the unit vector along the run that
    goes straight through it (its first arm where none does)."""
    from ..pathways.components import fitting_outline

    ax = _dir(*c.arms[0])
    p = c.points[0][:2]

    def local(q):
        return _local(ax, (q[0] - p[0], -(q[1] - p[1])))

    outline, edges = fitting_outline(c)
    arms = [_local(ax, (x, -y)) for x, y in c.arms]
    way = next((u for u in arms for v in arms if u[0] * v[0] + u[1] * v[1] < -0.999), arms[0])
    return [local(q) for q in outline], [[local(q) for q in e] for e in edges], way


def _turned(q, u) -> tuple[float, float]:
    """A point given along and across ``u``, in the frame ``u`` is in."""
    return _r(q[0] * u[0] - q[1] * u[1]), _r(q[0] * u[1] + q[1] * u[0])


def _turn_rungs(c: Component) -> tuple[Geometry, ...]:
    """The rungs of a ladder's bend, across it, and of its tee or cross, across the run that goes
    straight through."""
    outline, edges, u = _own_frame(c)
    pitch, half = 228.6, RUNG_MM / 2
    rungs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    if c.kind == "bend" and len(edges) == 2:
        one, other = _sides(edges)
        longest = max(sum(map(math.dist, e, e[1:])) for e in (one, other))
        n = 2 * max(1, round(longest / pitch))
        a, b = _evenly(one, n), _evenly(other, n)
        rungs = [(a[i], b[i]) for i in range(1, n, 2)]
    else:
        ring = [_turned(q, (u[0], -u[1])) for q in outline]
        lo, hi = min(x for x, _ in ring), max(x for x, _ in ring)
        n = max(1, round((hi - lo) / pitch))
        for i in range(n):
            x = lo + (hi - lo) * (i + 0.5) / n + _OFF_MM
            rungs += [(_turned((x, y0), u), _turned((x, y1), u))
                      for y0, y1 in _across_ring(ring, x)]  # fmt: skip
        if c.branch_hand:  # a wye's last rungs would end in the open mouth of its branch
            rungs = [r for r in rungs if all(_on_a_side(q, edges) for q in r)]
        else:
            rungs = _tied(c, rungs, edges, u)
    out = []
    for (x0, y0), (x1, y1) in rungs:
        long = math.dist((x0, y0), (x1, y1)) or 1.0
        nx, ny = -(y1 - y0) / long * half, (x1 - x0) / long * half
        quad = ((x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny))
        out.append(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in quad),
                            z0=0.0, dz=25.0))  # fmt: skip
    return tuple(out)


def _tied(c: Component, rungs, edges, u) -> list:
    """A tee's or cross's rungs, with one more across each open mouth that some of them end in: it
    runs from rail to rail, and they end on it instead of in the air."""
    ax = _dir(*c.arms[0])
    widths = c.arm_widths_mm or (c.width_mm,) * len(c.arms)
    out = list(rungs)
    for (x, y), wide in zip(c.arms, widths, strict=True):
        vx, vy = _local(ax, (x, -y))
        if abs(vx * u[0] + vy * u[1]) > 0.5:  # the run's own mouths: its rungs lie along them
            continue
        reach = c.reach_along((x, y)) - RUNG_MM / 2  # where the rung across this mouth lies
        found = False
        for i, ends in enumerate(out):
            new = []
            for q in ends:
                past = q[0] * vx + q[1] * vy - reach
                if past > 0 and not _on_a_side(q, edges):
                    q, found = (q[0] - vx * past, q[1] - vy * past), True
                new.append(q)
            out[i] = (new[0], new[1])
        if found:
            out.append(((vx * reach - vy * wide / 2, vy * reach + vx * wide / 2),
                        (vx * reach + vy * wide / 2, vy * reach - vx * wide / 2)))  # fmt: skip
    return out


def _sides(edges) -> tuple[list, list]:
    """A bend's two sides, both from its first arm to its second."""
    one, other = edges
    if math.dist(one[0], other[0]) > math.dist(one[0], other[-1]):
        other = other[::-1]
    return one, other


def _turn_strips(c: Component) -> tuple[Geometry, ...]:
    """The strips of a ventilated tray's bottom on a fitting: fanned across a bend, and across the
    run that goes straight through a tee, cross or reducer."""
    outline, edges, u = _own_frame(c)
    rings: list[tuple[tuple[float, float], ...]] = []
    if c.kind == "bend" and len(edges) == 2:
        one, other = _sides(edges)
        long = max(sum(map(math.dist, e, e[1:])) for e in (one, other))
        n = 2 * len(_strips(0.0, long)) + 1
        a, b = _evenly(one, n), _evenly(other, n)
        rings = [(a[i], a[i + 1], b[i + 1], b[i]) for i in range(1, n, 2)]
    else:
        ring = [_turned(q, (u[0], -u[1])) for q in outline]
        for x0, x1 in _strips(min(x for x, _ in ring), max(x for x, _ in ring)):
            xs = (x0, (x0 + x1) / 2, x1)
            cuts = [_across_ring(ring, x + _OFF_MM) for x in xs]
            if len({len(cut) for cut in cuts}) > 1:  # it forks within the strip: square it off
                cuts = [cuts[1]] * 3
            for spans in zip(*cuts, strict=True):
                lower = [(x, y) for x, (y, _) in zip(xs, spans, strict=True)]
                upper = [(x, y) for x, (_, y) in zip(xs, spans, strict=True)]
                rings.append(tuple(_turned(q, u) for q in (*lower, *reversed(upper))))
    return tuple(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in ring), z0=0.0,
                          dz=_r(_SHEET_MM * 1.5)) for ring in rings)  # fmt: skip


def _on_a_side(q: tuple[float, float], edges: Sequence[Sequence[tuple[float, float]]]) -> bool:
    """Whether a point is on one of a fitting's side edges."""
    return any(math.dist(a, q) + math.dist(q, b) - math.dist(a, b) <= COINCIDENT_MM
               for e in edges for a, b in pairwise(e))  # fmt: skip


def _mesh_junction(c: Component) -> tuple[Geometry, ...]:
    """A basket's tee or cross, wire by wire: the mesh of its floor cut to its outline, and its
    sides bent round each corner."""
    from ..pathways.detail import MESH_MM

    outline, edges, u = _own_frame(c)
    across, along = MESH_MM
    r = _BASKET_WIRE_MM / 2
    out = []
    for way, pitch in ((u, along), ((-u[1], u[0]), across)):
        ring = [_turned(q, (way[0], -way[1])) for q in outline]
        lo, hi = min(x for x, _ in ring), max(x for x, _ in ring)
        for x in _spread(lo + pitch / 2, hi - pitch / 2, pitch):
            for y0, y1 in _across_ring(ring, x + _OFF_MM):
                ends = (_turned((x, y), way) for y in (y0, y1))
                out.append(Geometry("disk", radius=r, path=tuple((a, b, _r(r)) for a, b in ends)))
    for edge in edges:
        length = sum(map(math.dist, edge, edge[1:]))
        if length < 1:
            continue
        for z in _spread(r, c.depth_mm, across):
            out.append(Geometry("disk", radius=r, path=tuple((_r(x), _r(y), _r(z))
                                                             for x, y in edge)))  # fmt: skip
        for x, y in _evenly(edge, max(1, round(length / along))):
            out.append(
                Geometry(
                    "disk", radius=r, path=((_r(x), _r(y), _r(r)), (_r(x), _r(y), _r(c.depth_mm)))
                )
            )
        # fmt: skip
    return tuple(out)


def _elbow_shape(c: Component, r: float) -> Geometry:
    """A conduit elbow: a hollow circle of outside radius ``r`` swept round its centerline from
    one arm's mouth to the other's, in the fitting's own frame."""
    from ..pathways.components import centerline
    from .write import _circle

    ax = _dir(*c.arms[0])
    x, y = c.points[0][:2]
    path = [_local(ax, (px - x, y - py)) for px, py in centerline(c)]
    ux, uy = _local(ax, (c.arms[1][0], -c.arms[1][1]))
    ways = [(-1.0, 0.0)]  # in along the first arm, round, and out along the second
    ways += [(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[2:], strict=False)]
    ways.append((ux, uy))
    loops = [_circle(r, 0.0, r), _circle(c.product.width_mm / 2, 0.0, r)[::-1]]
    ring = [p for loop in loops for p in loop]
    n, k = len(ring), len(loops[0])
    points = []
    for (px, py), (dx, dy) in zip(path, ways, strict=True):
        d = math.hypot(dx, dy)
        points += [(_r(px - q * dy / d), _r(py + q * dx / d), _r(z)) for q, z in ring]
    last = n * (len(path) - 1)
    faces: list[tuple] = [(tuple(reversed(range(k))), (tuple(reversed(range(k, n))),)),
             (tuple(range(last, last + k)), (tuple(range(last + k, last + n)),))]  # fmt: skip
    for b in range(0, last, n):
        for lo, hi in ((0, k), (k, n)):
            for i in range(lo, hi):
                j = i + 1 if i + 1 < hi else lo
                faces.append(((b + i, b + j, b + n + j, b + n + i), ()))
    return Geometry("mesh", points=tuple(points), faces=tuple(faces))


def _climb_shape(c: Component, r: float) -> Geometry:
    """A conduit elbow that turns up or down, in the fitting's frame: x along its level arm."""
    turn = math.radians(90.0 if c.angle_deg is None else c.angle_deg)
    rc, way = (c.radius_mm or 0.0) + r, 1.0 if c.vertical == "up" else -1.0
    n = max(4, math.ceil(math.degrees(turn) / 7.5))
    path = [(c.reach_mm - rc * math.sin(turn * i / n), r + way * rc * (1 - math.cos(turn * i / n)))
            for i in range(n + 1)]  # fmt: skip
    ways = [(-math.cos(turn * i / n), way * math.sin(turn * i / n)) for i in range(n + 1)]
    return _upright_tube(path, ways, r, c.product.width_mm / 2)


def _upright_tube(path: Sequence[tuple[float, float]], ways: Sequence[tuple[float, float]],
                  r: float, bore: float) -> Geometry:  # fmt: skip
    """A tube of outside radius ``r`` along a path in the xz plane that heads each of ``ways``."""
    from .write import _circle

    loops = [_circle(r, 0.0, 0.0), _circle(bore, 0.0, 0.0)[::-1]]
    ring = [p for loop in loops for p in loop]
    n, k = len(ring), len(loops[0])
    points = [(_r(px - q * dz), _r(y), _r(pz + q * dx))
              for (px, pz), (dx, dz) in zip(path, ways, strict=True) for y, q in ring]  # fmt: skip
    last = n * (len(path) - 1)
    faces: list[tuple] = [(tuple(range(k)), (tuple(range(k, n)),)),
             (tuple(reversed(range(last, last + k))),
              (tuple(reversed(range(last + k, last + n))),))]  # fmt: skip
    for b in range(0, last, n):
        for lo, hi in ((0, k), (k, n)):
            for i in range(lo, hi):
                j = i + 1 if i + 1 < hi else lo
                faces.append(((b + i, b + n + i, b + n + j, b + j), ()))
    return Geometry("mesh", points=tuple(points), faces=tuple(faces))


def _waterfall_shape(c: Component) -> Geometry:
    """A waterfall: a sheet that curves down from the tray's edge (x = 0, z = 0) round a
    quarter circle, out to its lip, swept across the tray's width."""
    return _across(_waterfall_ring(), -c.width_mm / 2, c.width_mm / 2)


def _exit_shape(c: Component) -> tuple[Geometry, ...]:
    """How cords leave a fiber raceway. A side exit is a hood that arches over the side wall
    (x = 0), closed at each end, and a tube down outside the wall. A side downspout has a flat lid
    in the hood's place, and a downspout is a tube down from the middle of the raceway's floor."""
    from ..pathways.components import accessories
    from ..pathways.raceways import opening_mm

    row, t, d = accessories()[c.fitted[0]], _SHEET_MM * 1.5, c.depth_mm
    long, across = opening_mm(c.fitted[0], c.product.width_mm, c.product.depth_mm)
    far, h = across + 2 * t, long / 2 + t
    under = "hood_in" not in row and c.fitted[0] == "downspout"
    mid = 0.0 if under else far / 2
    tube = _hollow([(x + mid, y) for x, y in _loop(far, 2 * h, False)],
                   [(x + mid, y) for x, y in _loop(across, long, False)],
                   -across, 0.0 if under else d, True)  # fmt: skip
    if under:
        return (tube,)
    if "hood_in" not in row:
        return (_across([(0.0, d), (far, d), (far, d + t), (0.0, d + t)], -h, h), tube)
    high = in_to_mm(row["hood_in"])
    turns = [math.pi * i / 16 for i in range(17)]
    outer = [(far * math.cos(a), d + high * math.sin(a)) for a in turns]
    inner = [((far - t) * math.cos(a), d + (high - t) * math.sin(a)) for a in reversed(turns)]
    return (_across([*outer, *inner], -h, h), _across(outer, -h, t - h), _across(outer, h - t, h),
            tube)  # fmt: skip


def _flare_curve(c: Component, n: int = 6) -> list[tuple[float, float]]:
    """How a trumpet flare opens: how far along it, and how far out each side is there."""
    from ..pathways.components import flare_mm

    long, out = flare_mm(c.product.width_mm, c.product.depth_mm)
    turns = [math.pi / 2 * i / n for i in range(n + 1)]
    return [(long * math.sin(a), out * (1 - math.cos(a))) for a in turns]


def _flare_shape(c: Component) -> tuple[Geometry, ...]:
    """A trumpet flare on a raceway's end: its floor curves down and its sides curve out."""
    t, h, d = _SHEET_MM * 2, c.width_mm / 2, c.depth_mm
    line = _flare_curve(c)
    floor = [(x, -y) for x, y in line] + [(x, t - y) for x, y in reversed(line)]
    out = [_across(floor, -h, h)]
    for side in (1.0, -1.0):
        ring = [(x, side * (h + y)) for x, y in line]
        ring += [(x, side * (h + y - t)) for x, y in reversed(line)]
        out.append(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in ring), z0=0.0,
                            dz=_r(d)))  # fmt: skip
    return tuple(out)


def _end_elbow_shape(c: Component) -> tuple[Geometry, ...]:
    """A down elbow past a raceway's end, and the flare under it, open all the way round."""
    from ..pathways.components import end_elbow_leg_mm

    t, h, d = _SHEET_MM * 2, c.width_mm / 2, c.depth_mm
    r = c.radius_mm or 0.0
    leg = end_elbow_leg_mm(c)
    turns = [math.pi / 2 * i / 8 for i in range(9)]

    def edge(turned: float) -> list[tuple[float, float]]:
        curve = [(leg + turned * math.sin(a), turned * math.cos(a) - r) for a in turns]
        return [(0.0, turned - r), *curve, (leg + turned, -r - leg)]

    def sweep(inner: float, outer: float) -> list[tuple[float, float]]:
        return edge(inner) + edge(outer)[::-1]

    out = [_across(sweep(r, r + d), -h, t - h), _across(sweep(r, r + d), h - t, h),
           _across(sweep(r, r + t), -h, h), _across(sweep(r + d - t, r + d), -h, h)]  # fmt: skip
    line = [(-r - leg - s, o) for s, o in _flare_curve(c)]
    r += leg  # how far past the raceway's end the elbow's near side is
    near = [(r - o, z) for z, o in line] + [(r - o + t, z) for z, o in reversed(line)]
    far = [(r + d + o, z) for z, o in line] + [(r + d + o - t, z) for z, o in reversed(line)]
    out += [_across(near, -h, h), _across(far, -h, h)]
    for side in (1.0, -1.0):
        for (z0, o0), (z1, o1) in pairwise(line):
            low, high = sorted((side * (h + o0), side * (h + o1)))
            out.append(Geometry("box", (_r(r), _r(low - t / 2), _r(z1), _r(d),
                                        _r(high - low + t), _r(z0 - z1))))  # fmt: skip
    return tuple(out)


def _adapter_shape(c: Component) -> tuple[Geometry, ...]:
    """An adapter between two sizes of raceway: a floor and two side walls that run straight from
    one size to the other. Its first arm is along x. One that is off the centerline runs to where
    its narrower raceways are."""
    from .write import _extrude

    (w1, *_, w0), (d1, *_, d0) = c.arm_widths_mm, c.arm_depths_mm
    offs = [-off for off in c.arm_offsets_mm[:-1]] or [0.0]  # plan y runs south, a model's north
    lo, hi = min(offs) - w1 / 2, max(offs) + w1 / 2
    r, t = c.reach_mm, _SHEET_MM * 2

    def wall(side: float) -> Geometry:
        def at(p: tuple[float, float], f: float) -> Point3:
            deep = d0 + (d1 - d0) * f
            y = (w0 / 2 + (hi - w0 / 2) * f - t * (1 - p[0]) if side > 0
                 else t * p[0] - w0 / 2 + (lo + w0 / 2) * f)  # fmt: skip
            return _r(r * (2 * f - 1)), _r(y), _r(deep * p[1])

        points, faces = _extrude([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], [], at)
        return Geometry("mesh", points=tuple(points),
                        faces=tuple((tuple(o), tuple(tuple(h) for h in hs))
                                    for o, hs in faces))  # fmt: skip

    floor = [(-r, -w0 / 2), (r, lo), (r, hi), (-r, w0 / 2)]
    return (Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in floor), z0=0.0,
                     dz=_r(_SHEET_MM * 3)), wall(1.0), wall(-1.0))  # fmt: skip


def _waterfall_ring(step_deg: float = 7.5) -> list[tuple[float, float]]:
    """A waterfall's side view."""
    from ..pathways.components import WATERFALL_LIP_MM

    r, t = WATERFALL_LIP_MM, _SHEET_MM * 1.5
    n = max(2, math.ceil(90 / step_deg))
    angles = [math.pi / 2 * i / n for i in range(n + 1)]
    outer = [(r * math.sin(a), r * math.cos(a) - r) for a in angles]
    inner = [((r - t) * math.sin(a), (r - t) * math.cos(a) - r) for a in reversed(angles)]
    return [*outer, *inner]


_JUMPER_MM = 9.0  # a jumper's cable and its insulation, across, for drawing
_JUMPER_REACH_MM = 170.0  # from a joint to each of its jumper's lugs, for drawing


def _jumpers(layout: Layout, schema: str) -> list[Element]:
    """Each joint's bonding jumpers (``pathways.joints``), a cable that hangs slack from lug to lug,
    and an expansion splice's plates."""
    from ..pathways.components import components
    from ..pathways.joints import joints

    pieces = {c.key: c for c in components(layout)}
    ways = {w.name: w for w in layout.pathways}
    out = []
    for joint in joints(layout):
        if not joint.jumpers:
            continue
        x, y, z = joint.at
        c = pieces.get(joint.refs[-1])
        shapes: list[Geometry] = []
        ax = (1.0, 0.0)

        def slack(a: Point3, b: Point3, drop: float) -> Geometry:
            line = [tuple(p + (q - p) * i / 12 for p, q in zip(a, b, strict=True))
                    for i in range(13)]  # fmt: skip
            return Geometry("disk", radius=_JUMPER_MM / 2, path=tuple(
                (_r(px), _r(py), _r(pz - drop * math.sin(math.pi * i / 12)))
                for i, (px, py, pz) in enumerate(line)))  # fmt: skip

        if c is None:  # across a gap, from one tray's end to the other's
            ends = []
            for name in joint.refs:
                w = ways[name]
                px, py = min((w.points[0], w.points[-1]), key=lambda p: math.dist(p, (x, y)))
                away = math.dist((px, py), (x, y)) or 1.0
                more = 1 + _JUMPER_REACH_MM / 2 / away
                ends.append(((px - x) * more, (y - py) * more, w.elevation_mm - z - _JUMPER_MM))
            shapes.append(slack(ends[0], ends[1], 80.0))
        elif c.kind == "segment":
            ax = _dir(*c.arms[0])
            side = c.width_mm / 2 + _JUMPER_MM
            mid = c.depth_mm / 2
            shapes += [slack((-_JUMPER_REACH_MM, s * side, mid), (_JUMPER_REACH_MM, s * side, mid),
                             c.depth_mm) for s in (-1, 1)]  # fmt: skip
            pre, obj = resolve(schema, "IfcDiscreteAccessory", "USERDEFINED",
                               object_type="EXPANSIONSPLICE")  # fmt: skip
            out.append(Element(f"{joint.key}:plates", "IfcDiscreteAccessory", pre, obj,
                               f"Expansion splice, {c.pathway}", _xyz(x, y, z), ax,
                               geometry=_splice_plates(c, c.depth_mm),
                               style="support"))  # fmt: skip
        else:  # under a turn made on site, from one arm to another
            long = c.reach_mm or c.width_mm / 2
            lugs = [(u[0] * long, -u[1] * long, -_JUMPER_MM) for u in c.arms[:2]]
            shapes.append(slack(lugs[0], lugs[1], 60.0))
        pre, obj = resolve(schema, "IfcDiscreteAccessory", "USERDEFINED",
                           object_type="BONDINGJUMPER")  # fmt: skip
        label = "Bonding jumper" + ("s" if joint.jumpers > 1 else "")
        out.append(Element(joint.key, "IfcDiscreteAccessory", pre, obj,
                           f"{label}, {' and '.join(joint.refs)}", _xyz(x, y, z), ax,
                           geometry=tuple(shapes), style="bonding",
                           psets=(_pset("ICT_Joint", ("Kind", _label(joint.kind)),
                                        ("Jumpers", ("IfcInteger", joint.jumpers))),)))  # fmt: skip
    return out


def _swept_shape(c: Component, d: float) -> tuple[Geometry, ...]:
    """A bend, tee or cross as drawn in plan (``components.fitting_outline``): its floor, and
    a thin side wall along each edge between the arms' mouths, in the fitting's own frame."""
    outline, _, _ = _own_frame(c)
    floor = Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in outline), z0=0.0,
                     dz=_r(_SHEET_MM * 3))  # fmt: skip
    return (floor, *_edge_walls(c, 0.0, d))


def _edge_walls(c: Component, z0: float, z1: float, *, off: float = 0.0,
                thick: float = _SHEET_MM * 2) -> tuple[Geometry, ...]:  # fmt: skip
    """A thin upright along each side edge of a plan fitting, in its own frame, between two
    heights: inside the edge, or from ``off`` outside it when that is given."""
    from ..geometry.plan import inside

    outline, edges, _ = _own_frame(c)
    near, far = (-off, -off - thick) if off else (0.0, thick)
    out = []
    for edge in edges:
        sides: tuple[list, list] = ([], [])
        for i, q in enumerate(edge):
            a, b = edge[max(i - 1, 0)], edge[min(i + 1, len(edge) - 1)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = math.hypot(dx, dy) or 1.0
            nx, ny = -dy / n, dx / n
            if not inside((q[0] + nx * thick, q[1] + ny * thick), outline):
                nx, ny = -nx, -ny
            for side, by in zip(sides, (near, far), strict=True):
                side.append((q[0] + nx * by, q[1] + ny * by))
        ring = [*sides[0], *reversed(sides[1])]
        if len(set(ring)) < 3:  # an edge of one point (where two mouths meet) has no wall
            continue
        out.append(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in ring), z0=_r(z0),
                            dz=_r(z1 - z0)))  # fmt: skip
    return tuple(out)


def _across(ring, y0: float, y1: float) -> Geometry:
    """A side-view ring of (along x, up z) points swept across the tray, from y0 to y1."""
    from .write import _extrude

    pts, faces = _extrude([(z, x) for x, z in ring], [],
                          lambda p, t: (p[1], y0 + t * (y1 - y0), p[0]))  # fmt: skip
    return Geometry("mesh", points=tuple((_r(x), _r(y), _r(z)) for x, y, z in pts),
                    faces=tuple((tuple(o), tuple(tuple(h) for h in hs))
                                for o, hs in faces))  # fmt: skip


def _vertical_shape(c: Component, detail: str = "usual") -> tuple[Geometry, ...]:
    """A vertical bend or tee from its side view (``components.vertical_outline``) swept
    across the tray, in its frame (x along its first arm): side walls (rails on ladder and
    runway) and a bottom sheet; a vertical tee also has its level run straight through."""
    from ..pathways.components import BEND_SEGMENTS, vertical_outline

    w, d = c.product.width_mm, c.depth_mm
    t = _SHEET_MM * 2
    ladder = c.carrier in ("ladder", "runway")
    rail = RAIL_MM[0] if c.carrier == "runway" else d
    walls = vertical_outline(c, band=(0.0, min(rail, d)))
    strips = detail == "fine" and _ventilated(c)
    sheets = () if ladder else vertical_outline(c, band=(0.0, _SHEET_MM * 1.5))
    # a ventilated one is every second piece round the sweep, so its first and last are open
    floor = [_every_other(r) if strips else [list(r)] for r in sheets]
    out: list[Geometry] = []
    for i, wall in enumerate(walls):
        flip = -1.0 if i else 1.0  # a tee's second arm runs the other way along x
        ring = [(flip * x, z) for x, z in wall]
        out += [_across(ring, -w / 2 - t, -w / 2), _across(ring, w / 2, w / 2 + t)]
        if floor:
            out += [_across([(flip * x, z) for x, z in piece], -w / 2, w / 2)
                    for piece in floor[i]]  # fmt: skip
        if ladder:
            out += [_across([(flip * x, z) for x, z in rung], -w / 2, w / 2)
                    for rung in _swept_rungs(c)]  # fmt: skip
        if BEND_SEGMENTS in c.fitted:
            for plate in _segment_plates(c):
                out += [_across(plate, y, y + t) for y in (-w / 2 - 2 * t, w / 2 + t)]
    if c.kind == "vertical-tee":
        r = c.reach_mm
        out += [Geometry("box", (_r(-r), _r(-w / 2 - t), 0.0, _r(2 * r), _r(t), _r(d))),
                Geometry("box", (_r(-r), _r(w / 2), 0.0, _r(2 * r), _r(t), _r(d)))]  # fmt: skip
        if c.vertical == "up" and not ladder:  # a branch rising off it: the bottom runs on
            along = _strips(-r, r) if strips else [(-r, r)]
            out += [Geometry("box", (_r(x0), _r(-w / 2), 0.0, _r(x1 - x0), _r(w),
                                     _r(_SHEET_MM * 1.5))) for x0, x1 in along]  # fmt: skip
    return tuple(out)


def _every_other(ring: Sequence[tuple[float, float]]) -> list[list[tuple[float, float]]]:
    """Every second piece along a side-view ring of a swept sheet, its two faces the same number of
    points: the strips of a ventilated bottom."""
    half = len(ring) // 2
    one, other = ring[:half], ring[half:][::-1]
    n = 2 * len(_strips(0.0, sum(map(math.dist, one, one[1:])))) + 1
    a, b = _evenly(one, n), _evenly(other, n)
    return [[a[i], a[i + 1], b[i + 1], b[i]] for i in range(1, n, 2)]


def _segment_plates(c: Component) -> list[list[tuple[float, float]]]:
    """The plates over each joint inside a vertical bend made of segments, in its side view."""
    from ..pathways.components import SPLICE_MM, vertical_outline

    [ring] = vertical_outline(c, band=(c.depth_mm * 0.15, c.depth_mm * 0.85))
    half = len(ring) // 2
    faces = ring[:half], ring[half:][::-1]

    def toward(a, b):
        f = min(0.45, SPLICE_MM / 2 / (math.dist(a, b) or 1.0))
        return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f

    out = []
    for i in range(1, half - 1):
        one, other = ([toward(f[i], f[i - 1]), f[i], toward(f[i], f[i + 1])] for f in faces)
        out.append([*one, *reversed(other)])
    return out


def _swept_rungs(c: Component) -> list[list[tuple[float, float]]]:
    """A vertical ladder bend's rungs in its side view, each a square on the tray's bottom,
    spread evenly round the sweep at about the rung pitch, or one in the middle of each segment."""
    from ..pathways.components import BEND_SEGMENTS, segment_count

    pitch = 228.6 if c.carrier == "runway" else 304.8
    up = 1.0 if c.vertical == "up" else -1.0
    inside, d = c.radius_mm or 0.0, c.depth_mm
    turn = math.radians(c.angle_deg or 90.0)
    cx, cz = c.reach_mm, d / 2 + up * (inside + d / 2)
    bottom = inside + d if up > 0 else inside  # the bottom sweeps round the outside, or inside
    count = max(1, round(bottom * turn / pitch))
    if BEND_SEGMENTS in c.fitted:  # a segment is straight, so its middle lies inside the arc
        count = segment_count(c)
        bottom *= math.cos(turn / count / 2)
    out = []
    for k in range(count):
        a = (k + 0.5) / count * turn
        rx, rz = -math.sin(a), -up * math.cos(a)  # from the sweep's center to the rung
        x, z = cx + rx * (bottom - up * RUNG_MM / 2), cz + rz * (bottom - up * RUNG_MM / 2)
        h = RUNG_MM / 2
        out.append([(x + rx * p - rz * q, z + rz * p + rx * q)
                    for p, q in ((-h, -h), (h, -h), (h, h), (-h, h))])  # fmt: skip
    return out


def _riser_shape(c: Component, detail: str = "usual") -> tuple[Geometry, ...]:
    """A riser in its frame (x along the upper fitting's arm, z up from its foot): its side
    walls (rails) and its bottom on the side toward that arm, or a ladder's rungs. One that
    climbs at a slope leans toward that arm, its bottom underneath."""
    w, d, length = c.product.width_mm, c.depth_mm, c.length_mm
    t = _SHEET_MM * 2
    turn = math.radians(90.0 if c.angle_deg is None else c.angle_deg)
    s, co = _r(math.sin(turn)), _r(math.cos(turn))
    if c.carrier == "conduit":
        (co, s), end = (math.cos(turn), math.sin(turn)), length
        return (_upright_tube([(0.0, 0.0), (co * end, s * end)], [(co, s)] * 2,
                              c.product.outer_mm / 2, w / 2),)  # fmt: skip
    if detail == "fine" and c.carrier == "basket":  # a level length of wires, turned up

        def up(q: Point3) -> Point3:
            return _r(q[0] * co - (q[2] - d / 2) * s), q[1], _r(q[0] * s + (q[2] - d / 2) * co)

        return tuple(replace(g, path=tuple(up(q) for q in g.path)) for g in _open_shape(c, length))
    if c.sloped:
        return _slope_shape(c, detail)
    out = [Geometry("box", (_r(-d / 2), _r(-w / 2 - t), 0.0, _r(d), _r(t), _r(length))),
           Geometry("box", (_r(-d / 2), _r(w / 2), 0.0, _r(d), _r(t), _r(length)))]  # fmt: skip
    if c.carrier in ("ladder", "runway"):
        pitch = 228.6 if c.carrier == "runway" else 304.8
        n = max(1, int(length // pitch))
        for i in range(n):
            z = (length - (n - 1) * pitch) / 2 + i * pitch - RUNG_MM / 2
            out.append(Geometry("box", (_r(d / 2 - RUNG_MM), _r(-w / 2), _r(max(z, 0.0)),
                                        RUNG_MM, _r(w), RUNG_MM)))  # fmt: skip
    else:
        strips = detail == "fine" and _ventilated(c)
        out += [Geometry("box", (_r(d / 2 - _SHEET_MM * 1.5), _r(-w / 2), _r(z0),
                                 _r(_SHEET_MM * 1.5), _r(w), _r(z1 - z0)))
                for z0, z1 in (_strips(0.0, length) if strips else [(0.0, length)])]  # fmt: skip
    return tuple(out)


_COVER_SLOT_MM = 60.0  # a slot across a ventilated cover, and the metal between two, for drawing
_FLANGE_MM = 25.0  # how far a flanged cover turns down over the sides, for drawing


def _fitted_shape(c: Component) -> tuple[Geometry, ...]:
    """The covers, solid bottom, side panels, divider and bridge on a length, turn or climb."""
    if not c.fitted:
        return ()
    from ..pathways.components import ALONG, BRIDGE, COVER_FLANGED, accessories

    where = [(slug, on) for slug in c.fitted if (on := accessories()[slug]["on"]) in ALONG]
    if BRIDGE in c.fitted:  # its plate sits on top of the sides, where a cover would
        where.append((BRIDGE, "top"))
    w, d, t = c.product.width_mm, c.depth_mm, _SHEET_MM * 1.5
    off = _SHEET_MM * 2.5  # clear of the outside of the rails, where a cover's flanges hang
    lips = (-w / 2 - off - t, w / 2 + off)
    lift = _RUNG_LIFT_MM.get(c.carrier, t)  # on top of the rungs or the wires
    heights = {"top": (d, d + t), "bottom": (lift, lift + t), "middle": (lift, d),
               "sides": (lift, d)}  # fmt: skip
    out: list[Geometry] = []
    if c.kind in ("segment", "riser"):
        length = c.length_mm
        turn = math.radians(c.angle_deg or 90.0) if c.kind == "riser" else 0.0
        s, co = math.sin(turn), math.cos(turn)

        def plate(x0: float, x1: float, y0: float, y1: float, z0: float, z1: float) -> Geometry:
            if not turn:
                return Geometry("box", (_r(x0), _r(y0), _r(z0), _r(x1 - x0), _r(y1 - y0),
                                        _r(z1 - z0)))  # fmt: skip
            ring = [(x, z - d / 2) for x, z in ((x0, z0), (x1, z0), (x1, z1), (x0, z1))]
            return _across([(x * co - z * s, x * s + z * co) for x, z in ring], y0, y1)

        for slug, on in where:
            z0, z1 = heights[on]
            if on == "sides":
                out += [plate(0, length, -w / 2, -w / 2 + t, z0, z1),
                        plate(0, length, w / 2 - t, w / 2, z0, z1)]  # fmt: skip
            elif on == "middle":
                out.append(plate(0, length, -t / 2, t / 2, z0, z1))
            elif slug == "cover-ventilated":
                n = max(1, int(length // (2 * _COVER_SLOT_MM)))
                pitch = length / n
                far = pitch - _COVER_SLOT_MM / 2
                out += [plate(i * pitch, i * pitch + far, -w / 2, w / 2, z0, z1) for i in range(n)]
                out += [plate(0, length, y, y + 20.0, z0, z1) for y in (-w / 2, w / 2 - 20.0)]
            else:
                out.append(plate(0, length, -w / 2, w / 2, z0, z1))
                if slug == COVER_FLANGED:
                    out += [plate(0, length, y, y + t, d - _FLANGE_MM, z1) for y in lips]
        return tuple(out)
    if c.vertical:
        from ..pathways.components import vertical_outline

        for slug, on in where:
            sides = {"sides": ((-w / 2, -w / 2 + t), (w / 2 - t, w / 2)),
                     "middle": ((-t / 2, t / 2),)}.get(on, ((-w / 2, w / 2),))  # fmt: skip
            for i, ring in enumerate(vertical_outline(c, band=heights[on])):
                flip = -1.0 if i else 1.0
                out += [_across([(flip * x, z) for x, z in ring], y0, y1) for y0, y1 in sides]
            if slug == COVER_FLANGED:
                for i, ring in enumerate(vertical_outline(c, band=(d - _FLANGE_MM, d + t))):
                    flip = -1.0 if i else 1.0
                    out += [_across([(flip * x, z) for x, z in ring], y, y + t) for y in lips]
        return tuple(out)
    if c.kind not in ("bend", "tee", "cross") or not c.reach_mm:
        return ()
    outline, edges, _ = _own_frame(c)
    for slug, on in where:
        z0, z1 = heights[on]
        if on in ("top", "bottom"):
            out.append(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in outline),
                                z0=_r(z0), dz=_r(z1 - z0)))  # fmt: skip
            if slug == COVER_FLANGED:
                out += _edge_walls(c, d - _FLANGE_MM, z1, off=off, thick=t)
        elif on == "sides":
            out += _swept_shape(c, d)[1:]
        elif c.kind == "bend" and len(edges) == 2:
            one, other = _sides(edges)
            n = 12
            mid = [((x0 + x1) / 2, (y0 + y1) / 2) for (x0, y0), (x1, y1)
                   in zip(_evenly(one, n), _evenly(other, n), strict=True)]  # fmt: skip
            for (x0, y0), (x1, y1) in pairwise(mid):
                long = math.dist((x0, y0), (x1, y1)) or 1.0
                nx, ny = -(y1 - y0) / long * t / 2, (x1 - x0) / long * t / 2
                quad = ((x0 + nx, y0 + ny), (x0 - nx, y0 - ny), (x1 - nx, y1 - ny),
                        (x1 + nx, y1 + ny))  # fmt: skip
                out.append(Geometry("prism", outline=tuple((_r(x), _r(y)) for x, y in quad),
                                    z0=_r(z0), dz=_r(z1 - z0)))  # fmt: skip
    return tuple(out)


def _slope_shape(c: Component, detail: str = "usual") -> tuple[Geometry, ...]:
    """A sloping riser in its frame (x along the upper fitting's arm, which it climbs toward):
    its side walls (rails) and its bottom, or a ladder's rungs, square to the slope."""
    w, d, length = c.product.width_mm, c.depth_mm, c.length_mm
    t = _SHEET_MM * 2
    turn = math.radians(c.angle_deg or 0.0)
    ex, ez = math.cos(turn), math.sin(turn)

    def ring(s0: float, s1: float, n0: float, n1: float):  # along the slope, and square to it
        return [(s * ex - n * ez, s * ez + n * ex)
                for s, n in ((s0, n0), (s1, n0), (s1, n1), (s0, n1))]  # fmt: skip

    rail = RAIL_MM[0] if c.carrier == "runway" else d
    side = ring(0.0, length, -d / 2, -d / 2 + rail)
    out = [_across(side, -w / 2 - t, -w / 2), _across(side, w / 2, w / 2 + t)]
    if c.carrier in ("ladder", "runway"):
        pitch = 228.6 if c.carrier == "runway" else 304.8
        for i in range(n := int(length // pitch)):
            s = (length - (n - 1) * pitch) / 2 + i * pitch
            rung = ring(s - RUNG_MM / 2, s + RUNG_MM / 2, -d / 2, -d / 2 + RUNG_MM)
            out.append(_across(rung, -w / 2, w / 2))
    else:
        strips = detail == "fine" and _ventilated(c)
        out += [_across(ring(s0, s1, -d / 2, -d / 2 + _SHEET_MM * 1.5), -w / 2, w / 2)
                for s0, s1 in (_strips(0.0, length) if strips else [(0.0, length)])]  # fmt: skip
    return tuple(out)


def _kind_label(kind: str) -> str:
    from ..pathways.components import fitting_kinds

    row = fitting_kinds().get(kind)
    return row["label"] if row and row["plane"] == "vertical" else kind.title()


def _pull_psets(p: Pull | None) -> tuple:
    """``ICT_Pull`` for a piece of conduit: the section between pull points it is in."""
    if p is None:
        return ()
    return (_pset("ICT_Pull", ("From", _label(p.start)), ("To", _label(p.end)),
                  ("Length", ("IfcPositiveLengthMeasure", _r(p.length_m * 1000))),
                  ("Bends", ("IfcPlaneAngleMeasure", p.bends_deg)),
                  ("MostBends", ("IfcPlaneAngleMeasure", p.max_bends_deg)),
                  ("Status", _label(p.status))),)  # fmt: skip


def _frame_outline(h: float) -> tuple[tuple[float, float], ...]:
    """A thin square ring at a fitting's edge, so it reads as a fitting and not a plate."""
    t = _SHEET_MM * 2
    return ((-h, -h), (h, -h), (h, -h + t), (-h + t, -h + t), (-h + t, h), (-h, h))


def _pathway_elements(layout: Layout, schema: str, detail: str = "usual",
                      hung: Sequence[Trapeze] | None = None,
                      floor: RaisedFloor | None = None) -> tuple[
                          list[ElementType], list[Element], list[tuple[str, str]]]:  # fmt: skip
    from ..pathways.components import components
    from ..pathways.pull_status import pull_data
    from ..pathways.trapezes import with_services
    from ..pathways.underfloor import on_posts

    parts = components(layout)
    if floor is not None:
        parts = on_posts(floor, layout, parts)
    types: dict[str, ElementType] = {}
    out: list[Element] = []
    ends: dict[tuple, list[str]] = {}  # rounded point -> ports there, to connect pieces

    def ctype(c: Component, ifc_class: str, pre: str, obj: str) -> str:
        key = f"type:{ifc_class}:{c.product.name}:{pre}:{obj}"
        if key not in types:
            p, o = resolve(schema, ifc_class, pre, object_type=obj)
            psets = [_pset("Pset_ManufacturerTypeInformation",
                           ("Manufacturer", _label("Generic" if c.product.catalog in
                                                   ("generic", "conduit", "pathway")
                                                   else c.product.catalog)),
                           ("ModelLabel", _label(c.product.name)))]  # fmt: skip
            psets.append(_pset("ICT_PathwayProduct", ("Carrier", _label(c.carrier)),
                               ("Width", ("IfcPositiveLengthMeasure", c.product.width_mm)),
                               ("Depth", ("IfcPositiveLengthMeasure", c.product.depth_mm)),
                               ("SupportSpan", ("IfcPositiveLengthMeasure",
                                                _r(c.product.span_m * 1000))),
                               ("Source", ("IfcText", c.product.source))))  # fmt: skip
            types[key] = ElementType(key, ifc_class + "Type", p, o,
                                     f"{c.product.name} {(obj or pre).lower()}",
                                     tuple(psets))  # fmt: skip
        return key

    from ..pathways.components import END_PIECES, material_key

    def port(host: str, n: int, at: Point3, world: Point3, c: Component) -> Port:
        k = f"{host}:port:{n}"
        ends.setdefault((round(world[0]), round(world[1]), round(world[2])), []).append(k)
        system = "ELECTRICAL" if c.service == "power" else "COMMUNICATION"
        kind = "CABLE" if c.product.catalog == "busway" else "CABLECARRIER"
        return Port(k, f"End {n}", kind, "SOURCEANDSINK", system, at)

    style = {"telecom": "telecom-carrier", "power": "power-carrier"}
    design = {w.name: _design(w) for w in layout.pathways}
    held = {h.key for t in hung or () for h in t.holds}
    member_of = _named_systems(layout)
    told = pull_data(layout, parts)
    for c in parts:
        pull = _pull_psets(told.get(c.key))
        system = "system:electrical" if c.service == "power" else "system:communication"
        named = sorted({k for w in (c.pathways or (c.pathway,)) for k in member_of.get(w, ())})
        look = "conduit" if c.carrier == "conduit" else style.get(c.service, "telecom-carrier")
        # Close by, a tray shows its finish. Fiber raceway always does.
        if look == "telecom-carrier" and (detail == "fine" or c.carrier == "raceway"):
            look = f"tray-{material_key(c.product)}"
        if c.kind == "segment":
            (x0, y0, z), (x1, y1, _) = c.points
            bus = c.product.catalog == "busway"  # it carries the current itself, not cables
            cls = "IfcCableSegment" if bus else "IfcCableCarrierSegment"
            pre, obj = ("BUSBARSEGMENT", "") if bus else _SEGMENT[c.carrier]
            p, o = resolve(schema, cls, pre, object_type=obj)
            length = c.length_mm
            ax = _dir(x1 - x0, y1 - y0)
            pports = (port(c.key, 1, (0.0, 0.0, 0.0), _xyz(x0, y0, z), c),
                      port(c.key, 2, (_r(length), 0.0, 0.0), _xyz(x1, y1, z), c))  # fmt: skip
            fixed = [("Carrier", _label(c.carrier)), ("Pathway", _label(c.pathway)),
                     ("Service", _label(c.service)),
                     ("Width", ("IfcPositiveLengthMeasure", c.product.width_mm)),
                     ("Depth", ("IfcPositiveLengthMeasure", c.product.depth_mm)),
                     ("Elevation", ("IfcLengthMeasure", _r(z)))]  # fmt: skip
            psets = [_pset("ICT_Pathway", *fixed), design[c.pathway]]
            psets += [*([] if bus else _standard_carrier_psets(c, schema)), *pull]
            run, _, part = c.key.removeprefix(f"pathway:{c.pathway}:").partition(":s")
            run = run.replace(":", ".")
            label = f"{c.pathway}, run {run}" + (f", section {part}" if part.isdigit() else "")
            out.append(Element(c.key, cls, p, o, label,
                               _xyz(x0, y0, z), ax,
                               type_key=ctype(c, cls, pre, obj),
                               geometry=(*_carrier_shape(c, length, detail),
                                         *_spool_shape(c), *_fitted_shape(c)), style=look,
                               psets=tuple(psets),
                               quantities=((f"Qto_{cls.removeprefix('Ifc')}BaseQuantities",
                                            (("Length", "IfcQuantityLength", _r(length)),)),),
                               ports=pports, systems=(system, *named)))  # fmt: skip
        elif c.kind in _FITTING:
            (x, y, z) = c.points[0]
            pre, obj = _FITTING[c.kind]
            p, o = resolve(schema, "IfcCableCarrierFitting", pre, object_type=obj)
            ax = _dir(*c.arms[0]) if c.arms else (1.0, 0.0)
            fports = []
            if c.arm_offsets_mm:
                for n, (wx, wy) in enumerate(c.mouths(), 1):
                    lx, ly = _local(ax, (wx - x, -(wy - y)))
                    fports.append(port(c.key, n, (_r(lx), _r(ly), 0.0), _xyz(wx, wy, z), c))
            elif c.kind not in ("waterfall", *END_PIECES):
                h = c.reach_mm if c.vertical or c.arm_depths_mm else max(c.reach_mm, c.width_mm / 2)
                # h: each arm's mouth, where a segment joins
                for n, (ux, uy) in enumerate(c.arms, 1):
                    h = c.reach_along((ux, uy)) if c.arm_reaches_mm else h
                    wx, wy = x + ux * h, y + uy * h
                    lx, ly = _local(ax, (ux * h, -uy * h))
                    fports.append(port(c.key, n, (_r(lx), _r(ly), 0.0), _xyz(wx, wy, z), c))
                if c.vertical:  # where the riser joins, on its centerline
                    mx, my, mz = c.mouth
                    lx, ly = _local(ax, (mx - x, -(my - y)))
                    fports.append(port(c.key, len(c.arms) + 1, (_r(lx), _r(ly), _r(mz - z)),
                                       _xyz(mx, my, mz), c))  # fmt: skip
            drop = "Exit" if c.carrier == "raceway" else "Waterfall"
            name = {"waterfall": f"{drop} over {c.mount.removeprefix('rack:')}"}.get(
                c.kind, f"{_kind_label(c.kind)}, {' and '.join(c.pathways or (c.pathway,))}"
            )
            props = [("Carrier", _label(c.carrier)), ("Pathway", _label(c.pathway)),
                     ("Service", _label(c.service)),
                     ("Width", ("IfcPositiveLengthMeasure", _r(c.width_mm)))]  # fmt: skip
            if c.angle_deg is not None:
                props.append(("Angle", ("IfcPlaneAngleMeasure", c.angle_deg)))
            out.append(Element(c.key, "IfcCableCarrierFitting", p, o, name, _xyz(x, y, z), ax,
                               type_key=ctype(c, "IfcCableCarrierFitting", pre, obj),
                               geometry=(*_fitting_shape(c, detail), *_tube_shape(c),
                                         *_fitted_shape(c)), style=look,
                               psets=(_pset("ICT_PathwayFitting", *props), *pull),
                               ports=tuple(fports), systems=(system, *named)))  # fmt: skip
        elif c.kind == "riser":
            (x, y, z0), (x1, y1, z1) = c.points
            pre, obj = _SEGMENT[c.carrier]
            p, o = resolve(schema, "IfcCableCarrierSegment", pre, object_type=obj)
            length = c.length_mm
            rports = (port(c.key, 1, (0.0, 0.0, 0.0), _xyz(x, y, z0), c),
                      port(c.key, 2, (_r(math.dist((x, y), (x1, y1))), 0.0, _r(z1 - z0)),
                           _xyz(x1, y1, z1), c))  # fmt: skip
            out.append(Element(c.key, "IfcCableCarrierSegment", p, o,
                               f"Riser, {' and '.join(c.pathways)}", _xyz(x, y, z0),
                               _dir(*c.arms[0]),
                               type_key=ctype(c, "IfcCableCarrierSegment", pre, obj),
                               geometry=(*_riser_shape(c, detail), *_fitted_shape(c)), style=look,
                               psets=(_pset("ICT_Pathway", ("Carrier", _label(c.carrier)),
                                            ("Pathway", _label(c.pathway)),
                                            ("Service", _label(c.service)),
                                            ("Width", ("IfcPositiveLengthMeasure",
                                                       c.product.width_mm)),
                                            ("Depth", ("IfcPositiveLengthMeasure",
                                                       c.product.depth_mm))),
                                      design[c.pathway], *pull),
                               quantities=(("Qto_CableCarrierSegmentBaseQuantities",
                                            (("Length", "IfcQuantityLength", _r(length)),)),),
                               ports=rports, systems=(system, *named)))  # fmt: skip
        elif c.kind == "support":
            if c.key not in held:
                out += _support(c, schema)
        elif c.kind == "riser-support":
            out += _riser_support(c, schema)
        elif c.kind == "jhook":
            (x, y, z), (_, _, top) = c.points
            pre, obj = _SEGMENT["jhook"]
            p, o = resolve(schema, "IfcCableCarrierSegment", pre, object_type=obj)
            r = c.product.width_mm / 2
            shape = _hook_shape(r, top - z) if detail == "fine" else (
                     Geometry("box", (-6.0, _r(-r - 4), 0.0, 12.0, _r(2 * r + 8), 4.0)),
                     Geometry("box", (-6.0, _r(-r - 4), 0.0, 12.0, 4.0, _r(2 * r))),
                     Geometry("box", (-3.0, _r(r), 0.0, 6.0, 6.0, _r(top - z))))  # fmt: skip
            out.append(Element(c.key, "IfcCableCarrierSegment", p, o,
                               f"J-hook {c.key.rsplit(':', 1)[1]}, {c.pathway}", _xyz(x, y, z),
                               _dir(*c.arms[0]),
                               type_key=ctype(c, "IfcCableCarrierSegment", pre, obj),
                               geometry=shape, style="support",
                               psets=(_pset("ICT_Pathway", ("Carrier", _label("jhook")),
                                            ("Pathway", _label(c.pathway)),
                                            ("Service", _label(c.service))),
                                      design[c.pathway]),
                               systems=(system, *named)))  # fmt: skip
    of = {c.key: c for c in parts}
    # what holds the services over rows, once it is known how they share their trapezes: hangers of
    # their own would run through each other
    own = with_services(layout, parts)[1][len(parts) :] if hung is not None else []
    for c in own:
        if c.kind == "support":
            of[c.key] = replace(c, key=f"service:{c.key.removeprefix('pathway:')}")
            if c.key not in held:
                out += _support(of[c.key], schema)
    for t in hung or ():
        out += _trapeze(t, [of[h.key] for h in t.holds if h.key in of], schema)
    connections = []
    for ks in ends.values():
        ks = sorted(ks)
        if len(ks) >= 2:  # pieces that meet: join them in pairs, in a fixed order
            connections += [(ks[0], k) for k in ks[1:2]] + [
                (ks[i], ks[i + 1]) for i in range(2, len(ks) - 1, 2)
            ]
    made = _with_parts(layout, parts, out, schema, hung)
    return list(types.values()), _own_supports(made, hung or ()), connections


def _own_supports(elements: list[Element], hung: Sequence[Trapeze]) -> list[Element]:
    """The elements with each trapeze that holds one pathway, and its parts, under the ids of that
    pathway's support (``Trapeze.key``), which they have when no trapezes are given."""
    alone = {t.frame.name: t for t in hung if t.key != t.frame.name}

    def own(e: Element) -> Element:
        t = alone.get(e.parent or e.key)
        if t is None:
            return e
        end = e.key.removeprefix(t.frame.name)
        end = end.replace(f"/{t.holds[0].pathway}-", "/", 1).replace(":tier-1", ":strut")
        return replace(e, key=t.key + end.replace(":rod-", ":rod:"),
                       parent=t.key if e.parent else "")  # fmt: skip

    return [own(e) for e in elements] if alone else elements


# Accessories the export already writes as parts with their own shape (a trapeze's strut and
# rods, ``_support``): not written again from the assembly.
_DRAWN_PARTS = {"support": ("strut", "rod")}


def _with_parts(layout: Layout, parts: list[Component], out: list[Element], schema: str,
                hung: Sequence[Trapeze] | None = None) -> list[Element]:  # fmt: skip
    """Each pathway piece with what it is made of (``pathways.assemblies``, #519): its
    assembly type in ``ICT_Assembly``, its accessories (splice kits, hold-down clips) as
    ``IfcDiscreteAccessory`` parts aggregated under it at its placement, and its hardware
    (bolts, nuts, anchors) counted in ``ICT_Hardware``, never as elements. A conduit's end
    fittings go under the length they end; its pull boxes are ``IfcJunctionBox``es. What holds a
    pathway to one of the trapezes ``hung`` goes under that trapeze."""
    from ..parts.assembly import Composite, explode
    from ..pathways.assemblies import occurrences

    occ = {o.key: o for o in occurrences(layout, parts, hung=hung)}
    kinds = {c.key: c.kind for c in parts} | {t.frame.name: "support" for t in hung or ()}
    clips = {t.frame.name: [replace(p, key=f"{t.frame.name}/{h.pathway}-{p.key.rpartition('/')[2]}")
                            for h in t.holds if h.key in occ for p in explode(occ[h.key])[1:]]
             for t in hung or ()}  # fmt: skip
    made_as = {t.frame.name: _trapeze_type(t) for t in hung or ()}
    fitted: dict[str, list] = {}  # a conduit length's key -> the ends on it
    for end in occ.values():
        if end.key.startswith("conduit-end:"):
            name = end.key.removeprefix("conduit-end:").rpartition(":")[0]
            at = (end.at.x_mm, end.at.y_mm)
            held = min((c for c in parts if c.kind == "segment" and c.pathway == name),
                       key=lambda c: min(math.dist(p[:2], at) for p in c.points))  # fmt: skip
            fitted.setdefault(held.key, []).append(end)
    result: list[Element] = []
    for e in [*out, *_pull_boxes(layout, occ, schema), *_sleeves(layout, schema)]:
        o = occ.get(e.key) if not e.parent else None
        if o is None:
            result.append(e)
            continue
        skip = _DRAWN_PARTS.get(kinds.get(e.key, ""), ())
        hardware: dict[str, float] = {}
        accessories = []
        for p in [*explode(o)[1:], *_end_parts(e.key, fitted.get(e.key, ())),
                  *clips.get(e.key, ())]:  # fmt: skip
            if isinstance(p.type, Composite):
                continue
            level = p.type.level
            if level == "hardware":
                hardware[p.type.slug] = hardware.get(p.type.slug, 0) + p.quantity
            elif level == "accessory" and p.type.kind not in skip:
                accessories.append(p)
        slug, name = made_as.get(e.key) or (o.type.slug, o.type.name)
        psets = [_pset("ICT_Assembly", ("AssemblyType", ("IfcIdentifier", slug)),
                       ("AssemblyName", _label(name)))]  # fmt: skip
        if hardware:
            psets.append(
                _pset(
                    "ICT_Hardware",
                    *(
                        (
                            slug,
                            ("IfcInteger", int(n))
                            if float(n).is_integer()
                            else ("IfcReal", float(n)),
                        )
                        for slug, n in hardware.items()
                    ),
                )
            )
        result.append(replace(e, psets=e.psets + tuple(psets)))
        for p in accessories:
            obj = p.type.kind.upper().replace("-", "")
            pre, ot = resolve(schema, "IfcDiscreteAccessory", "USERDEFINED", object_type=obj)
            props = [("Part", ("IfcIdentifier", p.type.slug)), ("Level", _label(p.type.level))]
            if p.type.unit != "each" or p.quantity != 1:
                props.append(("Quantity", ("IfcReal", float(_r(p.quantity)))))
                props.append(("Unit", _label(p.type.unit)))
            props.append(("Source", ("IfcText", p.type.source)))
            result.append(Element(p.key, "IfcDiscreteAccessory", pre, ot, p.type.name, e.origin,
                                  e.x_axis, parent=e.key,
                                  psets=(_pset("ICT_Part", *props),)))  # fmt: skip
    return result


def _end_parts(key: str, ends) -> list:
    """The parts of a conduit's ``ends``, keyed under the length ``key`` they are on
    (``pathway:C-1:1/start-bushing:1``)."""
    from ..parts.assembly import explode

    return [replace(p, key=f"{key}/{end.key.rpartition(':')[2]}-{p.key.rpartition('/')[2]}")
            for end in ends for p in explode(end)[1:]]  # fmt: skip


def _pull_boxes(layout: Layout, occ: dict, schema: str) -> list[Element]:
    """The layout's pull boxes on conduit pathways, each an ``IfcJunctionBox`` centered on its
    conduit, as deep as the conduit and ``_BOX_MARGIN_MM`` either side of it."""
    from ..pathways.components import carrier_of
    from ..pathways.drops import PullBox, box_side_mm

    ways = {w.name: w for w in layout.pathways}
    out = []
    for box in layout.pathway_items:
        key = f"pull-box:{box.tag}"
        what = "Conduit body" if getattr(box, "body", "") else "Pull box"
        if not isinstance(box, PullBox) or key not in occ:
            continue
        w = ways[box.pathway]
        power = w.service == "power"
        pre, obj = resolve(schema, "IfcJunctionBox", "POWER" if power else "DATA")
        side, deep = box_side_mm(layout, box), carrier_of(w)[1].outer_mm + 2 * _BOX_MARGIN_MM
        out.append(Element(
            key, "IfcJunctionBox", pre, obj, f"{what} {box.tag}",
            _xyz(box.x_mm, box.y_mm, w.elevation_mm - _BOX_MARGIN_MM), tag=box.tag,
            geometry=(Geometry("box", (_r(-side / 2), _r(-side / 2), 0.0, _r(side), _r(side),
                                       _r(deep))),),
            style="conduit",
            psets=(_pset("ICT_PullBox", ("Pathway", _label(w.name)),
                         ("Size", ("IfcPositiveLengthMeasure", _r(side)))),),
            systems=("system:electrical" if power else "system:communication",)))  # fmt: skip
    return out


def _hollow(outer: Sequence[tuple[float, float]], inner: Sequence[tuple[float, float]],
            start: float, stop: float, up: bool) -> Geometry:  # fmt: skip
    """A solid with a way through it: two loops, both the same way round, swept along x (loops of y
    and z), or up (loops of x and y)."""
    ring = [*outer, *inner]
    n, k = len(ring), len(outer)

    def at(s: float, p: tuple[float, float]) -> Point3:
        return (_r(p[0]), _r(p[1]), _r(s)) if up else (_r(s), _r(p[0]), _r(p[1]))

    points = tuple(at(s, p) for s in (start, stop) for p in ring)
    a, b = tuple(range(k)), tuple(range(k, n))
    faces: list[tuple[tuple[int, ...], tuple[tuple[int, ...], ...]]] = [
        (a[::-1], (b,)), (tuple(i + n for i in a), (tuple(i + n for i in b[::-1]),))]  # fmt: skip
    for loop, out in ((a, True), (b, False)):
        for i, j in zip(loop, (*loop[1:], loop[0]), strict=True):
            side = (i, j, j + n, i + n)
            faces.append((side if out else side[::-1], ()))
    return Geometry("mesh", points=points, faces=tuple(faces))


def _loop(wide: float, high: float, ring: bool, u: float = 0.0) -> list[tuple[float, float]]:
    """A circle or a rectangle about a point, counterclockwise."""
    if ring:
        steps = [2 * math.pi * i / 32 for i in range(32)]
        return [(u + wide / 2 * math.cos(t), wide / 2 * math.sin(t)) for t in steps]
    w, h = wide / 2, high / 2
    return [(u - w, -h), (u + w, -h), (u + w, h), (u - w, h)]


def _sleeves(layout: Layout, schema: str) -> list[Element]:
    """The layout's sleeves and firestop devices that name their product, each a carrier segment
    through the barrier, with its plates against both faces."""
    from ..pathways.components import product
    from ..pathways.drops import Sleeve
    from ..pathways.sleeves import cover_mm, device, length_mm, plate_of

    out = []
    for s in layout.pathway_items:
        if not isinstance(s, Sleeve) or not s.product:
            continue
        long, up, shapes = length_mm(s), s.barrier == "floor", []
        plain = s.product.startswith("conduit:")
        pre, obj = resolve(schema, "IfcCableCarrierSegment",
                           "CONDUITSEGMENT" if plain else "USERDEFINED",
                           object_type="" if plain else "FIRESTOPDEVICE")  # fmt: skip
        mid = -s.barrier_mm / 2 if up else 0.0  # a floor's top is at the sleeve's height
        ends = mid - long / 2, mid + long / 2
        opening = (_r(s.diameter_mm),) * 2
        if plain:
            p = product(s.product)
            opening = (_r(p.outer_mm),) * 2
            bore = _loop(p.width_mm, 0, True)
            shapes.append(_hollow(_loop(p.outer_mm, 0, True), bore, *ends, up))
            rim = _loop(p.outer_mm + _BUSHING_MM, 0, True)
            shapes += [_hollow(rim, bore, at, at + _BUSHING_MM, up)
                       for at in (end - _BUSHING_MM / 2 for end in ends[:2])]  # fmt: skip
        else:
            d, plate = device(s.product), plate_of(s)
            (w, h), (iw, ih) = d.outer_mm, d.inner_mm
            pitch = w + 1.0
            for i in range(s.ways):
                u = (i - (s.ways - 1) / 2) * pitch
                shapes.append(
                    _hollow(_loop(w, h, d.round, u), _loop(iw, ih, d.round, u), *ends, up)
                )
            whole = pitch * s.ways - 1.0
            size = cover_mm(s.product, s.ways, s.barrier)
            opening = plate.opening_mm if plate else (whole, h)
            faces = mid - s.barrier_mm / 2 - _SHEET_MM, mid + s.barrier_mm / 2
            sheet, hole = _loop(*size, d.round), _loop(whole, h, d.round)
            shapes += [_hollow(sheet, hole, at, at + _SHEET_MM, up) for at in faces]
        a = math.radians(s.facing_deg)
        out.append(Element(
            f"sleeve:{s.tag}", "IfcCableCarrierSegment", pre, obj, f"{s.kind.capitalize()} {s.tag}",
            _xyz(s.x_mm, s.y_mm, s.elevation_mm or 0.0), (_r(math.cos(a)), _r(math.sin(a))),
            tag=s.tag, geometry=tuple(shapes), style="conduit" if plain else "firestop",
            psets=(_pset("ICT_Sleeve", ("Product", _label(s.product)),
                         ("Ways", ("IfcInteger", s.ways)), ("Barrier", _label(s.barrier)),
                         ("Rated", ("IfcBoolean", s.rated)),
                         ("Length", ("IfcPositiveLengthMeasure", _r(long))),
                         ("BarrierThickness", ("IfcLengthMeasure", _r(s.barrier_mm))),
                         ("OpeningWidth", ("IfcPositiveLengthMeasure", _r(opening[0]))),
                         ("OpeningHeight", ("IfcPositiveLengthMeasure", _r(opening[1])))),),
            systems=("system:communication",)))  # fmt: skip
    return out


def _num(v: float) -> str:
    return f"{_r(v):.3f}".rstrip("0").rstrip(".")


def route_text(points: Iterable[tuple[float, float]]) -> str:
    """Plan points (y south, as a layout has them) as ``ICT_PathwayDesign.Route`` text: each
    point's x and y in the story's frame (y north), in mm.

    Parameters
    ----------
    points
        The plan points.

    Returns
    -------
    str
        The route's text.

    Examples
    --------
    >>> route_text(((800, 2035), (5200, 2035.5)))
    '800,-2035 5200,-2035.5'
    """
    return " ".join(f"{_num(x)},{_num(-y + 0.0)}" for x, y in points)


def _design(w) -> tuple[str, tuple]:
    """The pathway as the layout defines it, so ``ifc.read`` can rebuild it."""
    return _pset("ICT_PathwayDesign", ("Route", ("IfcText", route_text(w.points))),
                 ("Width", ("IfcPositiveLengthMeasure", float(w.width_mm))),
                 ("Depth", ("IfcPositiveLengthMeasure", float(w.depth_mm))),
                 ("Elevation", ("IfcLengthMeasure", float(w.elevation_mm))),
                 ("Kind", _label(w.kind)), ("Service", _label(w.service)),
                 ("Carrier", _label(w.carrier)), ("Product", _label(w.product)))  # fmt: skip


def _definition(obj, catalog: dict) -> Value | None:
    """A rack or device type's whole record (``ictdesign.serialize``), when the library's
    catalog does not hold it under its slug, so a reader can rebuild it."""
    if obj.slug and catalog.get(obj.slug) == obj:
        return None
    from ..serialize import dumps

    return ("IfcText", dumps(obj, indent=None))


def _local(ax: tuple[float, float], v: tuple[float, float]) -> tuple[float, float]:
    """A model-frame plan vector in an element's local frame whose x axis is ``ax``."""
    return v[0] * ax[0] + v[1] * ax[1], -v[0] * ax[1] + v[1] * ax[0]


def _standard_carrier_psets(c: Component, schema: str) -> list:
    old = schema == "IFC4"
    w, d = c.product.width_mm, c.product.depth_mm
    if c.carrier == "conduit":
        props = [("IsRigid", ("IfcBoolean", c.product.conduit in ("rmc", "emt"))),
                 ("ConduitShapeType", ("PEnum_ConduitShapeType", "CIRCULAR"))]  # fmt: skip
        if old:
            props += [("NominalWidth", ("IfcPositiveLengthMeasure", w)),
                      ("NominalHeight", ("IfcPositiveLengthMeasure", d))]  # fmt: skip
        else:
            props.append(("NominalDiameter", ("IfcPositiveLengthMeasure", w)))
        return [_pset("Pset_CableCarrierSegmentTypeConduitSegment", *props)]
    sizes = [("NominalWidth", ("IfcPositiveLengthMeasure", w)),
             ("NominalHeight", ("IfcPositiveLengthMeasure", d))] if old else []  # fmt: skip
    if c.carrier in ("ladder", "runway"):
        return [_pset("Pset_CableCarrierSegmentTypeCableLadderSegment", *sizes,
                      ("LadderConfiguration", ("IfcText", "straight run, rungs "
                       + ("9 in" if c.carrier == "runway" else "12 in") + " apart")))]  # fmt: skip
    if c.carrier in ("wireway", "raceway"):
        return [_pset("Pset_CableCarrierSegmentTypeCableTrunkingSegment", *sizes,
                      ("NumberOfCompartments", ("IfcInteger", 1)))]  # fmt: skip
    covered = any(a.startswith("cover") for a in c.fitted)
    return [_pset("Pset_CableCarrierSegmentTypeCableTraySegment", *sizes,
                  ("HasCover", ("IfcBoolean", covered)))]  # fmt: skip


def _brace(wall: float, low: float, out_y: float) -> Geometry:
    """A strut from the wall at the height ``low`` up to the underside of an arm at ``out_y``, cut
    to fit both."""
    from .write import _extrude

    run, rise = out_y - wall, -STRUT_MM - low
    slant = math.hypot(run, rise)
    up, along = STRUT_MM / 2 * slant / abs(run), math.copysign(STRUT_MM / 2 * slant / rise, run)
    ends = [(wall, low - up), (out_y + along, -STRUT_MM), (out_y - along, -STRUT_MM),
            (wall, low + up)]  # fmt: skip
    half = STRUT_MM / 2
    points, faces = _extrude(ends, [], lambda p, t: (
        _r(half * (2 * t - 1)), _r(p[0]), _r(p[1])))  # fmt: skip
    return Geometry("mesh", points=tuple(points),
                    faces=tuple((tuple(outer), ()) for outer, _ in faces))  # fmt: skip


_BRACKET_MM = (51.0, 6.0)  # how wide and how thick a raceway's bracket is, for drawing


def _bracket(c: Component, y0: float, y1: float, high: float) -> list[tuple[str, str, Geometry]]:
    """A raceway's bracket in its frame, x along the run: a plate under it, and for a C-bracket the
    strap up one side of it and over its top, away from its exits. On a ladder rack the plate fills
    what is between the two."""
    wide, t = _BRACKET_MM
    kind = tray_supports.support(c.mount).mount
    if kind in ("runway", "cabinet", "roof"):
        wide = 152.0 if kind == "roof" else wide  # a base is 6 in wide
        return [("bracket", "Bracket", Geometry("box", (
            _r(-wide / 2), _r(y0), 0.0, wide, _r(y1 - y0),
            _r(max(t, c.points[0][2] - c.points[1][2])))))]  # fmt: skip
    plate = Geometry("box", (_r(-wide / 2), _r(y0), -t, wide, _r(y1 - y0), t))
    if kind != "c":
        return [("bracket", "Bracket", plate)]
    back = Geometry("box", (_r(-wide / 2), _r(y1), -t, wide, t, _r(high + t)))
    half = (y1 - y0) / 2 + wide / 2
    over = Geometry("box", (_r(-wide / 2), _r(y1 - half), _r(high - t), wide, _r(half), t))
    return [("bracket", "Bracket", plate), ("bracket:2", "Bracket", back),
            ("bracket:3", "Bracket", over)]  # fmt: skip


def _spool_shape(c: Component) -> tuple[Geometry, ...]:
    """The spools of a raceway's slack section, as high as its sides."""
    from ..pathways.raceways import slack_section

    if not c.spools:
        return ()
    r = slack_section().spool_mm / 2
    at = [math.dist(p[:2], c.points[0][:2]) for p in c.spools]
    ring = [(r * math.cos(math.pi * i / 12), r * math.sin(math.pi * i / 12)) for i in range(24)]
    return tuple(Geometry("prism", outline=tuple((_r(x + u), _r(v)) for u, v in ring), z0=_SHEET_MM,
                          dz=_r(c.depth_mm - _SHEET_MM)) for x in at)  # fmt: skip


def _tube_shape(c: Component) -> tuple[Geometry, ...]:
    """The tubes from a raceway's exit to its rack."""
    from ..pathways.raceways import tube_od_mm

    ax, (x, y, z) = _dir(*c.arms[0]), c.points[0]
    r = tube_od_mm() / 2
    out = []
    for tube in c.tubes:
        flat = [(_local(ax, (px - x, y - py)), pz) for px, py, pz in tube]
        path = tuple((_r(lx), _r(ly), _r(pz - z)) for (lx, ly), pz in flat)
        out.append(Geometry("disk", radius=_r(r), path=path))
    return tuple(out)


def _support(c: Component, schema: str) -> list[Element]:
    from ..pathways.trapezes import trapeze_of
    from ..supports.strut import rod

    if c.mount.startswith("racking:"):
        return []  # its beam is an element of the racking, ``_racking_elements``
    (x, y, top), (wx, wy, bottom) = c.points
    seg = c.key.rsplit(":support:", 1)[0]
    ax = _dir(*c.arms[0])
    p, o = resolve(schema, "IfcElementAssembly", "SUPPORTINGASSEMBLY", object_type="")
    if c.mount == "trapeze":
        name = "Trapeze support"
        frame = trapeze_of([c]).frame  # across the run: its x is y here
        [bar] = frame.members
        sec = bar.section
        parts = [("strut", "Strut channel", Geometry("box", (
            _r(-sec.width_mm / 2), _r(bar.start[0]), _r(-sec.height_mm), _r(sec.width_mm),
            _r(bar.length_mm), _r(sec.height_mm))))]  # fmt: skip
        for i, h in enumerate(frame.hangers, 1):
            d = rod(h.size).diameter_mm
            parts.append((f"rod:{i}", "Threaded rod", Geometry("box", (
                _r(-d / 2), _r(h.x_mm - d / 2), _r(h.bottom_mm - bottom), _r(d), _r(d),
                _r(h.length_mm)))))  # fmt: skip
        origin = _xyz(x, y, bottom)
    elif c.mount in {s.slug for s in tray_supports.supports()}:
        size, a, b = tray_supports.reach(c)
        name, half = tray_supports.support(c.mount).name, STRUT_MM / 2
        y0, y1 = sorted(_local(ax, (q[0] - x, y - q[1]))[1] for q in (a, b))
        parts = [("strut", "Strut channel", Geometry("box", (
            _r(-half), _r(y0), _r(-STRUT_MM), STRUT_MM, _r(y1 - y0), STRUT_MM)))]  # fmt: skip
        on = tray_supports.support(c.mount).mount
        if c.carrier == "raceway" or on in ("c", "cabinet", "roof"):
            parts = _bracket(c, y0, y1, size.high_mm)
            if (found := tray_supports.rod_at(c)) is not None:
                (rx, ry), low = found
                d = rod(size.rod).diameter_mm
                lx, ly = _local(ax, (rx - x, y - ry))
                parts.append(("rod:1", "Threaded rod", Geometry("box", (
                    _r(lx - d / 2), _r(ly - d / 2), _r(low - bottom - _BRACKET_MM[1] * 2), _r(d),
                    _r(d), _r(top - low + _BRACKET_MM[1] * 2)))))  # fmt: skip
        elif on == "rope":
            d = in_to_mm(float(Fraction(size.rod)))
            for i, ((rx, ry), _) in enumerate(tray_supports.rods_at(c), 1):
                lx, ly = _local(ax, (rx - x, y - ry))
                parts.append((f"rope:{i}", "Wire rope", Geometry("box", (
                    _r(lx - d / 2), _r(ly - d / 2), _r(-STRUT_MM), _r(d), _r(d),
                    _r(top - bottom + STRUT_MM)))))  # fmt: skip
        elif top - bottom > 1:
            d = rod("1/2").diameter_mm
            parts.append(("rod:1", "Threaded rod", Geometry("box", (
                _r(-d / 2), _r(-d / 2), _r(-STRUT_MM), _r(d), _r(d),
                _r(top - bottom + STRUT_MM)))))  # fmt: skip
        if size.brace_mm:  # from the wall, that far down, to three quarters of the way out
            wall = _local(ax, (wx - x, y - wy))[1]
            tip = y0 if abs(y1 - wall) < abs(y0 - wall) else y1
            out_y, low = wall + (tip - wall) * 0.75, -STRUT_MM - size.brace_mm
            parts.append(("brace", "Brace", _brace(wall, low, out_y)))
        origin = _xyz(x, y, bottom)
    else:
        name, rise = "Pedestal stand", top - bottom
        parts = [("post", "Stand", Geometry("box", (-20.0, -20.0, 0.0, 40.0, 40.0, _r(rise))))]
        origin = _xyz(x, y, bottom)
    out = [Element(c.key, "IfcElementAssembly", p, o, f"{name}, {c.pathway}", origin, ax,
                   psets=(_pset("ICT_Support", ("Mount", _label(c.mount)),
                                ("Pathway", _label(c.pathway)),
                                ("Holds", ("IfcIdentifier", global_id(seg))),
                                ("SupportSpan", ("IfcPositiveLengthMeasure",
                                                 _r(c.product.span_m * 1000)))),),
                   supports=(seg,))]  # fmt: skip
    mp, mo = resolve(schema, "IfcMember", "MEMBER", object_type="")
    for k, label, g in parts:
        out.append(Element(f"{c.key}:{k}", "IfcMember", mp, mo, label, origin, ax,
                           geometry=(g,), style="support", parent=c.key))  # fmt: skip
    return out


# --- racks and devices --------------------------------------------------------------------------

_DEVICE = {"patching": ("IfcCommunicationsAppliance", "USERDEFINED", "PATCHPANEL"),
           "network": ("IfcCommunicationsAppliance", "NETWORKAPPLIANCE", ""),
           "server": ("IfcCommunicationsAppliance", "COMPUTER", ""),
           "power": ("IfcElectricDistributionBoard", "USERDEFINED", "PDU"),
           "cable-management": ("IfcCableCarrierSegment", "USERDEFINED", "CABLEMANAGER"),
           "blank": ("IfcBuildingElementProxy", "USERDEFINED", "BLANKPANEL"),
           "shelf": ("IfcFurniture", "SHELF", "")}  # fmt: skip


def _trapeze_type(t: Trapeze) -> tuple[str, str]:
    """The assembly type of a trapeze and its name: its tiers, its rods' size and its width."""
    tiers, size = len(t.frame.members), t.frame.hangers[0].size
    wide = f"{_r(max(m.length_mm for m in t.frame.members)):g}"
    return (
        f"generic:trapeze-{tiers}-tier-{size.replace('/', '-')}-{wide}mm",
        f"Trapeze, {tiers} {'tier' if tiers == 1 else 'tiers'}, {size} in rods, {wide} mm wide",
    )


def _trapeze(t: Trapeze, held: Sequence[Component], schema: str) -> list[Element]:
    """A trapeze that holds one pathway or several: an assembly of a strut for each tier and its
    rods, each of its own size."""
    from ..supports.strut import rod

    turn = math.radians(t.at.rotation_deg)  # the frame's x runs across the pathways
    ax = _dir(math.cos(turn), -math.sin(turn))
    origin = _xyz(t.at.x_mm, t.at.y_mm, min(m.z_mm for m in t.frame.members))
    parts = []
    for m in t.frame.members:
        sec = m.section
        parts.append((m.name, "Strut channel", Geometry("box", (
            _r(min(m.start[0], m.end[0])), _r(-sec.width_mm / 2), _r(m.underside_mm - origin[2]),
            _r(m.length_mm), _r(sec.width_mm), _r(sec.height_mm)))))  # fmt: skip
    for h in t.frame.hangers:
        r = rod(h.size)
        d = r.diameter_mm
        parts.append((h.name, r.name, Geometry("box", (
            _r(h.x_mm - d / 2), _r(-d / 2), _r(h.bottom_mm - origin[2]), _r(d), _r(d),
            _r(h.length_mm)))))  # fmt: skip
    ways = list(dict.fromkeys(h.pathway for h in t.holds))
    runs = tuple(dict.fromkeys(c.key.rsplit(":support:", 1)[0] for c in held))
    p, o = resolve(schema, "IfcElementAssembly", "SUPPORTINGASSEMBLY", object_type="")
    name = ways[0] if len(ways) == 1 else f"{ways[0]} and {len(ways) - 1} more"
    out = [Element(t.frame.name, "IfcElementAssembly", p, o, f"Trapeze support, {name}", origin, ax,
                   psets=(_pset("ICT_Support", ("Mount", _label("trapeze")),
                                ("Pathway", ("IfcText", ", ".join(ways))),
                                ("Holds", ("IfcText", " ".join(map(global_id, runs)))),
                                ("SupportSpan", ("IfcPositiveLengthMeasure", _r(min(
                                    c.product.span_m for c in held) * 1000)))),),
                   supports=runs)]  # fmt: skip
    mp, mo = resolve(schema, "IfcMember", "MEMBER", object_type="")
    return out + [Element(f"{t.frame.name}:{k}", "IfcMember", mp, mo, label, origin, ax,
                          geometry=(g,), style="support", parent=t.frame.name)
                  for k, label, g in parts]  # fmt: skip


def _riser_support(c: Component, schema: str) -> list[Element]:
    """A riser's fixing to a wall: a strut across the back of the tray, on two stand-offs from a
    wall behind it, or reaching to a wall beside it."""
    from ..supports import frames

    s, out_mm = STRUT_MM, frames.OVERHANG_MM
    (x, y, z), (wx, wy, _) = c.points
    ax = _dir(*c.arms[0])
    tx, ty = _local(ax, (wx - x, y - wy))  # the way to the wall: x along the tray's bottom side
    h, d = c.width_mm / 2, c.depth_mm / 2
    if abs(tx) >= abs(ty):  # a wall behind it, or in front
        way = 1.0 if tx > 0 else -1.0
        face, wall = way * d, tx
        x0 = min(face, face + way * s)
        parts = [("strut", Geometry("box", (_r(x0), _r(-h - out_mm), _r(-s / 2), s,
                                            _r(2 * (h + out_mm)), s)))]  # fmt: skip
        a, b = sorted((face + way * s, wall))
        if b - a > 1 and way * (wall - face) > s:
            parts += [(f"standoff:{i}",
                       Geometry("box", (_r(a), _r(v - s / 2), _r(-s / 2), _r(b - a), s, s)))
                      for i, v in enumerate((-h - out_mm / 2, h + out_mm / 2), 1)]  # fmt: skip
    else:  # a wall beside it: a bracket under the tray's bottom side
        lo, hi = sorted((ty, -math.copysign(h + out_mm / 2, ty)))
        parts = [("strut", Geometry("box", (_r(d), _r(lo), _r(-s / 2), s, _r(hi - lo), s)))]
    p, o = resolve(schema, "IfcElementAssembly", "SUPPORTINGASSEMBLY", object_type="")
    at = _xyz(x, y, z)
    riser = c.key.rsplit(":support:", 1)[0]
    out = [Element(c.key, "IfcElementAssembly", p, o, f"Wall support, {c.pathway}", at, ax,
                   psets=(_pset("ICT_Support", ("Mount", _label(c.mount)),
                                ("Pathway", _label(c.pathway)),
                                ("Holds", ("IfcIdentifier", global_id(riser)))),),
                   supports=(riser,))]  # fmt: skip
    mp, mo = resolve(schema, "IfcMember", "MEMBER", object_type="")
    out += [Element(f"{c.key}:{k}", "IfcMember", mp, mo, "Strut channel", at, ax, geometry=(g,),
                    style="support", parent=c.key) for k, g in parts]  # fmt: skip
    return out


def _device_class(dt) -> tuple[str, str, str]:
    role = dt.role.slug if dt.role else ""
    if role == "power" and "ups" in (dt.slug or dt.model.lower()):
        return "IfcElectricFlowStorageDevice", "UPS", ""
    return _DEVICE.get(role, ("IfcCommunicationsAppliance", "USERDEFINED", "DEVICE"))


def _panel_width(p: PlacedRack) -> float:
    return 584.2 if p.rack.rack_type.width == 23 else 482.6  # 23 and 19 in panels


def _device_box(p: PlacedRack, d, f) -> tuple[float, float, float, float, float, float]:
    """A racked device's box in the rack's local frame: x to the right seen from the front, y
    back from the front, z up from the floor."""
    from ..spaces.rack_views import device_depth

    rt = p.rack.rack_type
    w = _panel_width(p)
    depth = device_depth(d, f)
    z = f.base_mm + ((d.position or rt.starting_unit) - rt.starting_unit) * rt.unit_mm
    h = d.device_type.u_height * rt.unit_mm if d.position is not None else 1800.0
    if d.position is None:  # a 0U device on the rear posts, such as a vertical PDU
        return (
            f.width_mm - 70.0,
            f.rear_rail_mm - 60.0,
            f.base_mm,
            50.0,
            60.0,
            min(h, f.height_mm - f.base_mm),
        )
    y0 = f.front_rail_mm if d.face == "front" else f.rear_rail_mm - depth
    return ((f.width_mm - w) / 2, y0, z, w, depth, h)


def _device_ports(dt, box, key: str, label: str) -> tuple[Port, ...]:
    """A port for each front port, rear port and interface, spread over its face."""
    from ..spaces.keys import port_key

    x0, y0, z0, w, d, h = box
    out = []
    faces = [("front", [n for t in dt.front_ports for n in t.names()]),
             ("rear", [n for t in dt.rear_ports for n in t.names()]),
             ("front", [n for t in dt.interfaces for n in t.names()])]  # fmt: skip
    seen: set[str] = set()
    for side, names in faces:
        rows = max(1, math.ceil(len(names) / 24))
        per = math.ceil(len(names) / rows) if names else 1
        for i, n in enumerate(names):
            k = port_key(label, side, n)
            if k in seen:
                continue
            seen.add(k)
            row, col = divmod(i, per)
            x = x0 + 30 + (w - 60) * (col + 0.5) / per
            z = z0 + h * (row + 0.5) / rows
            y = y0 if side == "front" else y0 + d
            out.append(Port(k, f"{side.title()} {n}", "CABLE", "SOURCEANDSINK", "COMMUNICATION",
                            (_r(x), _r(y), _r(z)), side))  # fmt: skip
    return tuple(out)


PHASES = {
    # NetBox rack status (spaces.floor.STATUSES)
    "planned": "NEW", "reserved": "NEW", "available": "EXISTING", "active": "EXISTING",
    "deprecated": "DEMOLISH",
    # NetBox cable status (cabling.connections.CABLE_STATUSES)
    "connected": "EXISTING", "decommissioning": "DEMOLISH",
}  # fmt: skip
"""The IFC phase (``PEnum_ElementStatus``: NEW, EXISTING, DEMOLISH, TEMPORARY) that a rack's
or a cable's status is written as, in the ``Status`` of its ``Pset_*Common`` set; the
library's own status stays in ``ICT_Rack`` and ``ICT_Cable``."""


def element_record(e: Element | ElementType, types: Mapping[str, ElementType] | None = None,
                   ) -> dict[str, object]:  # fmt: skip
    """An element (or a type) as the fields a style file's expressions read: ``id`` (its key),
    ``kind`` (its style: ``rack``, ``telecom-carrier``...), ``ifc_class``, ``predefined``,
    ``object_type``, ``name``, ``tag`` and, when a ``Pset_*Common`` gives its ``Status``,
    ``phase`` (``new``, ``existing``, ``demolish``), which the built-in phase style reads. Conduit
    has the figures of the section between pull points it is in too (``pathways.pull_status``).

    The values of its property sets, and of its type's, follow under their own names in lower
    case, with the unit at the end: ``SupportSpan`` is ``support_span_mm``, ``MaxWeight`` is
    ``max_weight_kg``. Where a name is one of the fields above, or a field of
    ``spaces.attributes`` that means something else, or another set of the element has it with
    another value, the set's name comes first: ``"ICT_Part.Part"``, in double quotes in an
    expression.

    Parameters
    ----------
    e
        The element or type.
    types
        The model's types by key, for an element's style and status when its type has them.

    Returns
    -------
    dict[str, object]
        The fields.

    Examples
    --------
    >>> t = ElementType("t", "IfcFurniture", "", "", "Rack", style="rack",
    ...                 psets=(_phase("Pset_FurnitureTypeCommon", "active"),
    ...                        ("ICT_RackType", (("MaxWeight", ("IfcMassMeasure", 1000.0)),))))
    >>> element_record(Element("r1", "IfcFurniture", "", "", "R1", (0, 0, 0), type_key="t"),
    ...                {"t": t})  # doctest: +NORMALIZE_WHITESPACE
    {'id': 'r1', 'kind': 'rack', 'state': '', 'ifc_class': 'IfcFurniture', 'predefined': '',
     'object_type': '', 'name': 'R1', 'tag': '', 'phase': 'existing',
     'Pset_FurnitureTypeCommon.Status': 'EXISTING', 'max_weight_kg': 1000.0}
    """
    t = (types or {}).get(getattr(e, "type_key", ""))
    out: dict[str, object] = {
           "id": e.key, "kind": e.style or (t.style if t is not None else ""), "state": "",
           "ifc_class": e.ifc_class, "predefined": e.predefined, "object_type": e.object_type,
           "name": e.name, "tag": getattr(e, "tag", "")}  # fmt: skip
    for psets in (t.psets if t is not None else (), e.psets):
        for pset, props in psets:
            for name, value in props:
                if pset.startswith("Pset_") and name == "Status" and value[1] != "NOTKNOWN":
                    out["phase"] = str(value[1]).lower()
        said = {name: value[1] for pset, props in psets if pset == "ICT_Pull"
                for name, value in props}  # fmt: skip
        if said:
            out |= {"pull_status": str(said["Status"]), "pull_bends_deg": f"{said['Bends']:g}",
                    "pull_length_m": f"{said['Length'] / 1000:g}"}  # fmt: skip
    return {**out, **_said_by_psets(e, t, {*out, "part"})}


# What a property's measure adds to its name, as the library names a quantity.
_UNITS = {
    "IfcLengthMeasure": "_mm", "IfcPositiveLengthMeasure": "_mm",
    "IfcNonNegativeLengthMeasure": "_mm", "IfcMassMeasure": "_kg", "IfcPowerMeasure": "_w",
    "IfcPlaneAngleMeasure": "_deg", "IfcPositivePlaneAngleMeasure": "_deg",
    "IfcAreaMeasure": "_m2", "IfcVolumeMeasure": "_m3", "IfcMassPerLengthMeasure": "_kg_per_m",
}  # fmt: skip


def _said_by_psets(e: Element | ElementType, t: ElementType | None, taken: set[str],
                   ) -> dict[str, object]:  # fmt: skip
    """The values of an element's property sets, which win over its type's, by field."""
    said = {(pset, name): value for psets in (t.psets if t is not None else (), e.psets)
            for pset, props in psets for name, value in props}  # fmt: skip
    out: dict[str, object] = {}
    for (pset, name), (measure, v) in said.items():
        words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|[^A-Za-z0-9]+", "_", name)
        field = words.strip("_").lower() + _UNITS.get(measure, "")
        phase = pset.startswith("Pset_") and name == "Status"  # the field ``phase`` says it
        if phase or field in taken or out.get(field, v) != v:
            field = f"{pset}.{name}"
        out[field] = v
    return out


def kind_of(e: Element | ElementType, types: Mapping[str, ElementType]) -> str:
    """What an element shows, its own style or its type's: the ``kind`` of ``element_record``.

    Parameters
    ----------
    e
        The element or type.
    types
        The model's types by key.

    Returns
    -------
    str
        The style's name; empty for none.
    """
    t = types.get(getattr(e, "type_key", ""))
    return e.style or (t.style if t is not None else "")


def surface(record: Mapping[str, object], sheet: StyleSheet | None = None,
            ) -> tuple[float, float, float, float]:  # fmt: skip
    """The surface color (red, green, blue, transparency) of a part with fields ``record``
    (``element_record``): the ``material`` that ``sheet`` gives it (``draw.styles.material_of``)
    or else its ``kind``'s color in ``STYLES``, gray for a kind it lacks. A ``kind`` that is a
    color itself, such as ``#ff8200``, is that color.

    Parameters
    ----------
    record
        The part's fields.
    sheet
        The style sheet, or None for the library's colors.

    Returns
    -------
    tuple[float, float, float, float]
        The color.

    Examples
    --------
    >>> surface({"kind": "rack"})
    (0.3, 0.31, 0.33, 0.0)
    >>> from ictdesign.draw import Material, Style
    >>> from ictdesign.draw.styles import StyleSheet
    >>> sheet = StyleSheet("Mine", {"rack": Style(material=Material("#ff8000", 0.25))})
    >>> surface({"kind": "rack"}, sheet)
    (1.0, 0.502, 0.0, 0.25)
    """
    if sheet is not None:
        from ..draw.styles import material_of

        m = material_of(sheet, record)
        if m is not None:
            return (*m.rgb(), m.transparency)
    from ..draw import Material

    kind = str(record.get("kind", ""))
    return (*Material(kind).rgb(), 0.0) if kind.startswith("#") else STYLES.get(kind, _GRAY)


_GRAY = (0.6, 0.6, 0.6, 0.0)


def _phase(pset: str, status: str) -> tuple[str, tuple]:
    return _pset(pset, ("Status", ("PEnum_ElementStatus", PHASES.get(status, "NOTKNOWN"))))


def _rack_elements(layout: Layout, schema: str) -> tuple[list[ElementType], list[Element],
                                                         dict[str, tuple]]:  # fmt: skip
    from ..spaces.keys import device_key, rack_key, space_key
    from ..spaces.rack_views import frame
    from ..spaces.racks import device_types, rack_types

    types: dict[str, ElementType] = {}
    out: list[Element] = []
    where: dict[str, tuple] = {}  # device label -> (rack element, rack frame, local xform)
    for p in layout.racks:
        rt = p.rack.rack_type
        f = frame(rt)
        rk = rack_key(layout, p)
        tkey = f"type:rack:{rt.slug or rt.model}"
        if tkey not in types:
            pre = "TECHNICALCABINET"
            tp, to = resolve(schema, "IfcFurniture", pre, object_type="")
            t = 30.0
            top = f.base_mm + rt.u_height * rt.unit_mm  # the top of the highest unit
            cap = max(f.height_mm - top, 20.0)
            shell = (Geometry("box", (0.0, 0.0, 0.0, f.width_mm, f.depth_mm, _r(f.base_mm))),
                     Geometry("box", (0.0, 0.0, _r(top), f.width_mm, f.depth_mm, _r(cap))),
                     Geometry("box", (0.0, 0.0, _r(f.base_mm), t, f.depth_mm, _r(top - f.base_mm))),
                     Geometry("box", (_r(f.width_mm - t), 0.0, _r(f.base_mm), t, f.depth_mm,
                                      _r(top - f.base_mm))))  # fmt: skip
            types[tkey] = ElementType(tkey, "IfcFurnitureType", tp, to, rt.model,
                                      (_pset("Pset_ManufacturerTypeInformation",
                                             ("Manufacturer", _label("Generic")),
                                             ("ModelLabel", _label(rt.model)),
                                             ("ModelReference", _label(rt.slug))),
                                       _pset("ICT_RackType",
                                             ("UHeight", ("IfcInteger", rt.u_height)),
                                             ("FormFactor", _label(rt.form_factor)),
                                             ("RailWidth", ("IfcLabel", f"{rt.width} in")),
                                             ("MaxWeight", ("IfcMassMeasure", rt.max_weight_kg)),
                                             ("Source", ("IfcText", rt.source)),
                                             ("Definition", _definition(rt, rack_types())))),
                                      shell, "cabinet" if f.doors else "rack")  # fmt: skip
        fp, fo = resolve(schema, "IfcFurniture", "TECHNICALCABINET", object_type="")
        # the rack's local frame: origin at its front-left corner, x to its right, y to its rear
        (ox, oy), right, _back = p._axes()  # its rear is to the left of its right, in the model
        ax = (float(right[0]) + 0.0, -float(right[1]) + 0.0)
        origin = _xyz(ox, oy, 0.0)
        name = layout.label(p)
        space = ""
        if p.space is not None:
            space = space_key(p.space)
        out.append(Element(rk, "IfcFurniture", fp, fo, name, origin, ax, tag=p.facility_id
                           or layout.identifier(p), type_key=tkey,
                           psets=(_pset("ICT_Rack", ("Status", _label(p.status)),
                                        ("Role", _label(p.role.name if p.role else "")),
                                        ("RoleSlug", ("IfcIdentifier",
                                                      p.role.slug if p.role else "")),
                                        ("Group", _label(p.group.name if p.group else "")),
                                        ("GroupSlug", ("IfcIdentifier",
                                                       p.group.slug if p.group else "")),
                                        ("Tenant", _label(p.tenant)),
                                        ("Facing", _label(p.facing)),
                                        ("PowerBudget", ("IfcPowerMeasure",
                                                         p.rack.power_budget_w)),
                                        ("Weight", ("IfcMassMeasure", _r(p.weight_kg)))),
                                 _phase("Pset_FurnitureTypeCommon", p.status)),
                           space=space,
                           systems=("system:communication",)))  # fmt: skip
        where[rk] = (p, f, origin, ax)
        for d in p.rack.devices:
            dt = d.device_type
            cls, pre, obj = _device_class(dt)
            dp, do = resolve(schema, cls, pre, object_type=obj)
            dkey = device_key(rk, d)
            box = _device_box(p, d, f)
            dtk = f"type:device:{dt.slug or dt.model}:{cls}"
            if dtk not in types:
                types[dtk] = ElementType(dtk, cls + "Type", dp, do, dt.model,
                                         (_pset("Pset_ManufacturerTypeInformation",
                                                ("Manufacturer", _label(dt.manufacturer)),
                                                ("ModelLabel", _label(dt.model)),
                                                ("ModelReference", _label(dt.part_number))),
                                          _pset("ICT_DeviceType",
                                                ("UHeight", ("IfcReal", float(dt.u_height))),
                                                ("Role", _label(dt.role.name if dt.role else "")),
                                                ("Weight", ("IfcMassMeasure", dt.weight_kg)),
                                                ("MaximumDraw", ("IfcPowerMeasure",
                                                                 dt.maximum_draw)),
                                                ("Source", ("IfcText", dt.source)),
                                                ("Slug", ("IfcIdentifier", dt.slug)),
                                                ("Definition",
                                                 _definition(dt, device_types())))))  # fmt: skip
            x0, y0, z0, w, dd, h = box
            role = dt.role.slug if dt.role else "device"
            look = role if role in STYLES else "device"
            ports = _device_ports(dt, box, d.label, d.label) if d.name else ()
            out.append(Element(dkey, cls, dp, do, d.label, origin, ax,
                               description=(f"U{d.position:g} {d.face}" if d.position is not None
                                            else "0U"),
                               type_key=dtk,
                               geometry=(Geometry("box", (_r(x0), _r(y0), _r(z0), _r(w), _r(dd),
                                                          _r(h))),),
                               style=look, ports=ports, parent=rk,
                               psets=(_pset("ICT_Device", ("Position",
                                                           ("IfcReal", d.position)
                                                           if d.position is not None else None),
                                            ("Face", _label(d.face))),),
                               systems=("system:electrical",) if role == "power"
                               else ("system:communication",)))  # fmt: skip
            where[f"device:{d.label}"] = (p, f, origin, ax)
    return list(types.values()), out, where


def _to_world(origin: Point3, ax: tuple[float, float], v: Point3) -> Point3:
    """A point in an element's local frame (x along ``ax``, y to its left, z up) in the
    story's frame. A rack's local y runs to its rear."""
    x, y, z = v
    return (_r(origin[0] + x * ax[0] - y * ax[1]), _r(origin[1] + x * ax[1] + y * ax[0]),
            _r(origin[2] + z))  # fmt: skip


# --- cables -------------------------------------------------------------------------------------


def _media(cable: Cable) -> tuple[str, str, str, float]:
    """IFC predefined type, object type, style and radius (mm) of a cable by its type."""
    return _cable_look(cable.assembly, cable.cable_type)


def _cable_look(asm: Assembly | None, t: str = "") -> tuple[str, str, str, float]:
    """What ``_media`` gives, of an assembly or, with none, of a NetBox cable type."""
    t = t or (asm.type if asm else "")
    od = None
    if asm and asm.cable:
        from ..cabling.cables import CABLE_TYPES

        ct = CABLE_TYPES.get(asm.cable)
        od = ct.od_mm if ct else None
    if t.startswith(("smf", "mmf", "aoc")) or "fiber" in t:
        lanes = asm.profile.lanes if asm else 2
        od = od or (3.0 if lanes <= 2 else 6.0 if lanes <= 24 else 12.0)
        look = "singlemode" if t.startswith("smf") else "fiber"
        return "OPTICALCABLESEGMENT", "", look, od / 2
    if t == "power":
        return "CABLESEGMENT", "POWERCORD", "power-cable", (od or 9.0) / 2
    if not od and t:
        from ..cabling.cables import CABLE_TYPES

        ct = CABLE_TYPES.get(t)
        od = ct.od_mm if ct else None
    return "CABLESEGMENT", "", "copper", (od or 7.0) / 2


def _cable_elements(layout: Layout, plant: Plant, schema: str, ports: dict, where: dict,
                    segments: list[Element]
                    ) -> tuple[list[Element], list[tuple[str, str]]]:  # fmt: skip
    from ..spaces.keys import cable_key, port_key
    from ..spaces.routes import network

    net = network(layout) if layout.pathways else None

    out: list[Element] = []
    conns: list[tuple[str, str]] = []
    rack_index = {id(p): i for i, p in enumerate(layout.racks)}

    ways_in = _WaysIn(layout)

    def end_point(t) -> tuple[Point3, Any]:
        k = port_key(t.device, t.side, t.port)
        if k not in ports:
            raise IfcModelError(f"Cable end {t} is not a port of a racked, named device.")
        host, port = ports[k]
        return _to_world(host.origin, host.x_axis, port.at), where[f"device:{t.device}"] + (
            port.description,
        )

    for cable in plant.cables:
        ck = cable_key(cable)
        (pa, ra), (pb, rb) = end_point(cable.a_terminations[0]), end_point(cable.b_terminations[0])
        pre, obj, look, radius = _media(cable)
        cp, co = resolve(schema, "IfcCableSegment", pre, object_type=obj)
        path, through = _cable_path(layout, pa, pb, ra, rb, rack_index, net, radius, ways_in)
        used = _segments_used(path, segments)
        cports = []
        for side, terms in (("a", cable.a_terminations), ("b", cable.b_terminations)):
            for i, t in enumerate(terms, 1):
                k = f"{ck}:port:{side}{i}"
                at = path[0] if side == "a" else path[-1]
                cports.append(Port(k, f"End {side.upper()} {i}", "CABLE", "SOURCEANDSINK",
                                   "COMMUNICATION", at))  # fmt: skip
                conns.append((port_key(t.device, t.side, t.port), k))
        length = cable.cable_length
        modeled = sum(math.dist(a, b) for a, b in pairwise(path))
        psets = [_pset("ICT_Cable", ("Type", _label(cable.cable_type)),
                       ("Status", _label(cable.status)), ("Label", _label(cable.label)),
                       ("Color", _label(cable.color or (cable.assembly.color if cable.assembly
                                                        else ""))),
                       ("Assembly", _label(cable.assembly.name if cable.assembly else "")),
                       *((f"Opening{side}", _label(c.opening))
                         for side, c in zip("AB", through, strict=False) if c),
                       ("Carriers", ("IfcText", " ".join(global_id(k) for k in used))),
                       ("OrderedLength", ("IfcPositiveLengthMeasure",
                                          _r(length[0] * 1000) if length and length[1] == "m"
                                          else None))),
                 _phase("Pset_CableSegmentTypeCommon", cable.status)]  # fmt: skip
        name = cable.label or f"{cable.a_terminations[0]} to {cable.b_terminations[0]}"
        out.append(Element(ck, "IfcCableSegment", cp, co, name, (0.0, 0.0, 0.0),
                           geometry=(Geometry("disk", radius=_r(radius), path=path),),
                           style=look, psets=tuple(psets),
                           quantities=(("Qto_CableSegmentBaseQuantities",
                                        (("Length", "IfcQuantityLength", _r(modeled)),)),),
                           ports=tuple(cports), systems=("system:communication",),
                           assigned_to=used))  # fmt: skip
    return out, conns


class _WaysIn:
    """The bundles that the layout's ``connections`` join to each rack from each tray. Cables take
    them by turns: each goes with the one that has the fewest yet, the nearest to its port first."""

    def __init__(self, layout: Layout) -> None:
        from ..spaces.keys import rack_name

        trays = {w.name for w in layout.pathways}
        self.names = [rack_name(layout, p) for p in layout.racks] if layout.connections else []
        self.bundles: dict[tuple[str, str], list[Connection]] = defaultdict(list)
        for c in layout.connections:
            if c.service == "telecom" and c.run in trays:
                self.bundles[c.rack, c.run].append(c)
        self.held: Counter[str] = Counter()

    def take(self, rack: int, tray: str, port: Point3) -> Connection | None:
        """The bundle for a cable between a port and a tray."""
        there = self.bundles.get((self.names[rack], tray)) if self.names else None
        if not there:
            return None
        c = min(there, key=lambda c: (self.held[c.name], math.dist(_xyz(*c.points[-1]), port)))
        self.held[c.name] += 1
        return c


def _cable_path(layout, pa, pb, ra, rb, rack_index, net, radius, ways_in: _WaysIn
                ) -> tuple[tuple[Point3, ...], tuple[Connection | None, ...]]:  # fmt: skip
    """A cable's path from port to port: out of the face its port is on, up the rack to its
    top, along the route's pathways from one rack's drop-out to the other's (round the sweep
    of every fitting it passes, as the routing engine traces it), and down the other rack;
    within one rack, around its side. Where the layout joins the rack to its tray, it goes with one
    of those bundles, through the same opening. The bundle at each end comes second."""
    from ..spaces.routes import drops, traced

    (prack_a, fa, oa, axa, side_a), (prack_b, fb, ob, axb, side_b) = ra, rb
    lift = 60.0

    def out(o, ax, f, p, side) -> tuple[Point3, float]:
        x, _y, z = _from_world(o, ax, p)
        y = f.depth_mm + lift if side == "rear" else -lift
        return _to_world(o, ax, (x, y, z)), y

    out_a, ya = out(oa, axa, fa, pa, side_a)
    out_b, yb = out(ob, axb, fb, pb, side_b)
    if prack_a is prack_b:
        x = fa.width_mm - 40.0
        return _dedupe([pa, out_a, _to_world(oa, axa, (x, ya, pa[2] - oa[2])),
                        _to_world(oa, axa, (x, yb, pb[2] - oa[2])), out_b, pb]), ()  # fmt: skip
    ia, ib = rack_index[id(prack_a)], rack_index[id(prack_b)]
    try:
        r, _, found_r = traced(layout, ia, ib, net=net)
    except ValueError as e:
        raise IfcModelError(str(e)) from None
    found = [d for d in drops(layout) if d.pathway in r.pathways]
    da = next(d for d in found if d.rack == ia and d.pathway == r.pathways[0])
    db = next(d for d in found if d.rack == ib and d.pathway == r.pathways[-1])
    inside: list = []  # the plan points of its runs and fittings: the drops are drawn here
    here = found_r.a
    for edge in found_r.edges:
        pts = edge.points if edge.a == here else edge.points[::-1]
        here = edge.other(here)
        if edge.kind in ("run", "fitting"):
            inside += [(x, y) for x, y, _ in pts]
    into = (ways_in.take(ia, r.pathways[0], pa), ways_in.take(ib, r.pathways[-1], pb))
    first, last = (_on_tray(layout, d, c) for d, c in zip((da, db), into, strict=True))
    between = [q for q in inside if math.dist(q, da.point) > 1 and math.dist(q, db.point) > 1]
    plan = [first, *_onward(first, _onward(last, between[::-1])[::-1]), last]
    mid = [_xyz(x, y, _z_at(layout, r.pathways, (x, y), radius)) for x, y in plan]
    top_a = _to_world(oa, axa, (0.0, ya, fa.height_mm + 40.0))[2]
    top_b = _to_world(ob, axb, (0.0, yb, fb.height_mm + 40.0))[2]

    def up(c: Connection | None, out: Point3, top: float, on: Point3) -> list[Point3]:
        """From in front of the port to the tray."""
        if c is None:
            return [(out[0], out[1], top), (on[0], on[1], top)]
        line = [_xyz(*q) for q in reversed(c.points)]
        return [(out[0], out[1], line[0][2]), *line, (line[-1][0], line[-1][1], on[2])]

    pts = [pa, out_a, *up(into[0], out_a, top_a, mid[0]), *mid,
           *reversed(up(into[1], out_b, top_b, mid[-1])), out_b, pb]  # fmt: skip
    return _dedupe(pts), into


def _on_tray(layout: Layout, d: Drop, c: Connection | None) -> tuple[float, float]:
    """Where a cable comes to the middle of its tray: where its bundle leaves it, if it has one."""
    if c is None:
        return d.point
    x, y, _ = c.points[0]
    w = next(w for w in layout.pathways if w.name == d.pathway)
    near = []
    for (ax, ay), (bx, by) in pairwise(w.points):
        dx, dy = bx - ax, by - ay
        t = min(1.0, max(0.0, ((x - ax) * dx + (y - ay) * dy) / ((dx * dx + dy * dy) or 1.0)))
        near.append((ax + t * dx, ay + t * dy))
    return min(near, key=lambda q: math.dist(q, (x, y)))


def _onward(start: tuple[float, float], pts: list[tuple[float, float]]
            ) -> list[tuple[float, float]]:  # fmt: skip
    """The points of a way without the first ones that lie behind its ``start``."""
    while len(pts) > 1:
        (x, y), (px, py), (qx, qy) = start, pts[0], pts[1]
        if (px - x) * (qx - px) + (py - y) * (qy - py) >= 0:
            break
        pts = pts[1:]
    return pts


def _z_at(layout, names, pt, radius) -> float:
    from ..pathways.components import along

    for w in layout.pathways:
        if w.name in names and any(along(a, b, pt) is not None for a, b in pairwise(w.points)):
            return w.elevation_mm + radius + 25.0
    return max(w.elevation_mm for w in layout.pathways if w.name in names) + radius + 25.0


def _from_world(origin: Point3, ax: tuple[float, float], p: Point3) -> Point3:
    dx, dy = p[0] - origin[0], p[1] - origin[1]
    return _r(dx * ax[0] + dy * ax[1]), _r(-dx * ax[1] + dy * ax[0]), _r(p[2] - origin[2])


def _dedupe(pts) -> tuple[Point3, ...]:
    out: list[Point3] = []
    for p in pts:
        p = (_r(p[0]), _r(p[1]), _r(p[2]))
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    return tuple(out)


def _fill_psets(layout: Layout, cables: list[Element]) -> dict[str, tuple[str, tuple]]:
    """``ICT_PathwayFill`` for each segment cables run in: how many, the fill against its limit
    and basis (``pathways.components.fill``: NEC 392.22 or TIA-569 for open trays, NEC chapter 9
    for conduit) and, for a tray, the cables' load per meter against its working load at its
    support span. A wireway or J-hooks get the count alone."""
    from ..cabling.cables import CABLE_TYPES, CableLine
    from ..pathways.components import components, fill
    from ..pathways.tray import TrayFillResult

    by_segment: dict[str, list[Element]] = {}
    for c in cables:
        for k in c.assigned_to:
            by_segment.setdefault(k, []).append(c)
    out = {}
    for comp in components(layout):
        through = by_segment.get(comp.key)
        if comp.kind != "segment" or not through:
            continue
        kinds: dict[tuple, int] = {}
        for c in through:
            kind = next((v[1] for n, props in c.psets if n == "ICT_Cable"
                         for k, v in props if k == "Type"), "")  # fmt: skip
            od = round(c.geometry[0].radius * 2, 3)
            ct = CABLE_TYPES.get(kind)
            key = (kind or c.style, od, ct.weight_kg_per_m if ct else None)
            kinds[key] = kinds.get(key, 0) + 1
        lines = [CableLine.custom(od, n, weight_kg_per_m=w, label=label)
                 for (label, od, w), n in sorted(kinds.items(), key=str)]  # fmt: skip
        r = fill(comp, lines)
        props: list[tuple[str, Value | None]] = [("CableCount", ("IfcInteger", len(through)))]
        if r is not None:
            basis = getattr(r, "standard_label", "") or r.reference
            props += [("Fill", ("IfcRatioMeasure", round(r.fill_pct / 100, 4))),
                      ("FillLimit", ("IfcRatioMeasure", round(r.limit_pct / 100, 4))),
                      ("Basis", _label(basis)), ("Passes", ("IfcBoolean", r.passes))]  # fmt: skip
            if isinstance(r, TrayFillResult):
                props += [("CableLoad", ("IfcMassPerLengthMeasure",
                                         round(r.cable_weight_kg_per_m, 3))),
                          ("WorkingLoad", ("IfcMassPerLengthMeasure",
                                           round(r.load_rating_kg_per_m, 3))),
                          ("SupportSpan", ("IfcPositiveLengthMeasure",
                                           round(r.span_m * 1000, 1)))]  # fmt: skip
        out[comp.key] = _pset("ICT_PathwayFill", *props)
    return out


def _segments_used(path, segments: list[Element]) -> tuple[str, ...]:
    """Carrier segments that a level stretch of the cable's path runs along."""
    used = []
    for s in segments:
        if s.ifc_class != "IfcCableCarrierSegment" or not s.quantities:
            continue
        length = s.quantities[0][1][0][2]
        (x0, y0, z0), (ux, uy) = s.origin, s.x_axis
        reach = 50.0 + next((v[1] for n, props in s.psets if n == "ICT_Pathway"
                             for k, v in props if k == "Width"), 300.0) / 2  # fmt: skip
        for a, b in pairwise(path):
            if abs(a[2] - b[2]) > 1 or not 0 <= a[2] - z0 <= 300:
                continue
            ta = (a[0] - x0) * ux + (a[1] - y0) * uy
            tb = (b[0] - x0) * ux + (b[1] - y0) * uy
            oa = -(a[0] - x0) * uy + (a[1] - y0) * ux
            ob = -(b[0] - x0) * uy + (b[1] - y0) * ux
            if (
                abs(oa) <= reach
                and abs(ob) <= reach
                and min(ta, tb) < length - 1
                and max(ta, tb) > 1
            ):
                used.append(s.key)
                break
    return tuple(used)


# --- spaces ---------------------------------------------------------------------------------------


_SOLID = (
    "duct",
    "beam",
    "column",
    "slab",
    "wall",
    "plumbing",
    "ceiling",
)  # keepouts seen as things


def _space_elements(layout: Layout, schema: str, detail: str = "usual") -> list[Element]:
    from ..spaces.floor import SPACE_KINDS, polygon_area
    from ..spaces.keys import keepout_key, space_key
    from ..supports.racking import POST_KIND

    fl = layout.floor
    out = []
    spaces = list(layout.spaces)
    p, o = resolve(schema, "IfcSpace", "INTERNAL", object_type="")

    def prism(outline, z0, top) -> Geometry:
        return Geometry("prism", outline=tuple((_r(x), _r(-y)) for x, y in outline), z0=_r(z0),
                        dz=_r(top - z0))  # fmt: skip

    if not spaces:
        out.append(Element(f"space:{fl.name}", "IfcSpace", p, o, fl.name, (0.0, 0.0, 0.0),
                           description="Room", geometry=(prism(fl.outline, 0.0, fl.ceiling_mm),),
                           style="space", psets=_space_psets(fl.name, ""),
                           quantities=_space_qto(polygon_area(fl.outline),
                                                 fl.ceiling_mm)))  # fmt: skip
    for s in spaces:
        top = layout.ceiling(s)
        code, long, _ = SPACE_KINDS.get(s.kind, ("", s.kind, ""))
        out.append(Element(space_key(s), "IfcSpace", p, o, s.name, (0.0, 0.0, 0.0),
                           description=long, tag=code,
                           geometry=(prism(s.outline, s.floor_mm, top),), style="space",
                           psets=_space_psets(s.name, s.kind, code, s.use, s.tenant, s.block),
                           quantities=_space_qto(polygon_area(s.outline), top - s.floor_mm),
                           parent=space_key(s.parent) if s.parent else ""))  # fmt: skip
    kp, ko = resolve(schema, "IfcBuildingElementProxy", "PROVISIONFORSPACE",
                     object_type="KEEPOUT")  # fmt: skip
    solid = detail == "fine"
    for k in fl.keepouts:
        if k.kind == POST_KIND and layout.racking:
            continue  # a post of a racking, written as a column by ``_racking_elements``
        top = k.z_max_mm if k.z_max_mm is not None else fl.ceiling_mm
        out.append(Element(keepout_key(k), "IfcBuildingElementProxy", kp, ko or "KEEPOUT",
                           k.name, (0.0, 0.0, 0.0), description=f"Keepout: {k.kind}",
                           geometry=(_holed(k, top) if k.openings
                                     else prism(k.outline, k.z_min_mm, top),),
                           style="structure" if solid and k.kind in _SOLID else "keepout",
                           psets=(_pset("ICT_Keepout", ("Kind", _label(k.kind))),)))  # fmt: skip
    return out


def _holed(k: Keepout, top: float) -> Geometry:
    """A keepout with its openings through it."""
    from .write import _extrude

    pts, faces = _extrude([(x, -y) for x, y in k.outline],
                          [[(x, -y) for x, y in o] for o in k.openings],
                          lambda p, t: (p[0], p[1], k.z_min_mm + t * (top - k.z_min_mm)),
                          )  # fmt: skip
    return Geometry("mesh", points=tuple((_r(x), _r(y), _r(z)) for x, y, z in pts),
                    faces=tuple((tuple(o), tuple(tuple(h) for h in hs))
                                for o, hs in faces))  # fmt: skip


def _racking_elements(layout: Layout, schema: str, down: float) -> list[Element]:
    """Each racking (``supports.racking``) as an assembly of its posts, as columns, and beams, with
    what rebuilds it in ``ICT_Racking``. Its posts start ``down`` mm under the finished
    floor, on the slab, or on the panels where their ``footing`` is."""
    from ..supports.racking import tube

    out = []
    ap, ao = resolve(schema, "IfcElementAssembly", "RIGID_FRAME", object_type="")
    cp, co = resolve(schema, "IfcColumn", "COLUMN", object_type="")
    bp, bo = resolve(schema, "IfcBeam", "BEAM", object_type="")

    def told(values) -> tuple:
        return _label(" ".join(f"{v:.10g}" for v in values))

    for r in layout.racking:
        key = f"racking:{r.name}"
        post, beam = tube(r.post), tube(r.beam)
        x0, y0 = r.xs_mm[0], r.ys_mm[0]
        out.append(Element(key, "IfcElementAssembly", ap, ao, r.name, _xyz(x0, y0, 0.0),
                           description="Floor-supported racking", style="support",
                           psets=(_pset("ICT_Racking", ("Xs", told(r.xs_mm)), ("Ys", told(r.ys_mm)),
                                        ("Levels", told(r.levels_mm)), ("Post", _label(r.post)),
                                        ("Beam", _label(r.beam)),
                                        ("Without", told(v for p in r.without for v in p)),
                                        ("Joists", told(v for j in r.joists
                                                        for v in (*j.start, *j.end))),
                                        ("Broken", told(v for a, b in r.broken
                                                        for v in (*a, *b))),
                                        ("Footing", _label(r.footing) if r.footing != "slab"
                                                    else None),
                                        ("Plate", told(r.plate_mm) if r.plate_mm else None)),
                                  )))  # fmt: skip
        half = post.side_mm / 2
        low = down if r.footing == "slab" else 0.0
        for x, y in r.posts:
            name = r.label((x, y))
            out.append(Element(f"{key}/post:{name.rsplit(' ', 1)[1]}", "IfcColumn", cp, co, name,
                               _xyz(x, y, 0.0), description=post.name, style="support", parent=key,
                               geometry=(Geometry("box", (
                                   _r(-half), _r(-half), 0.0 - low, post.side_mm, post.side_mm,
                                   _r(r.levels_mm[-1] + low))),)))  # fmt: skip
        beams = len(r.beams)
        for n, ((ax, ay), (bx, by), z) in enumerate(r.pieces, 1):
            what, no = ("beam", n) if n <= beams else ("joist", n - beams)
            wide = beam.side_mm
            along = ay == by
            long = (bx - ax if along else by - ay) - (post if what == "beam" else beam).side_mm
            size = (_r(long), wide) if along else (wide, _r(long))
            out.append(Element(f"{key}/{what}:{no}", "IfcBeam", bp, bo, f"{r.name} {what} {no}",
                               _xyz((ax + bx) / 2, (ay + by) / 2, z - wide), description=beam.name,
                               style="support", parent=key,
                               geometry=(Geometry("box", (_r(-size[0] / 2), _r(-size[1] / 2), 0.0,
                                                          *size, wide)),)))  # fmt: skip
    return out


_WITHIN_MM = 100.0  # how far a vertical manager inside a rack stops from its floor and its top


def _backboard_elements(layout: Layout, schema: str) -> list[Element]:
    """Each sheet of the plywood on the walls (``spaces.backboards``)."""
    out = []
    for b in layout.backboards:
        pre, obj = resolve(schema, "IfcCovering", "CLADDING", object_type="")
        for i, p in enumerate(b.pieces, 1):
            (ux, uy), (x, y) = b.way, b.start
            shape = Geometry("box", (0.0, _r(-b.thick_mm), 0.0, _r(p.wide_mm), _r(b.thick_mm),
                                     _r(p.high_mm)))  # fmt: skip
            props = _pset("ICT_Backboard", ("Board", _label(b.name)), ("Sheet", _label(b.sheet)),
                          ("FireRetardant", ("IfcBoolean", b.fire_retardant)),
                          ("Painted", ("IfcBoolean", b.painted)))  # fmt: skip
            out.append(Element(f"backboard:{b.name}:{i}", "IfcCovering", pre, obj,
                               f"{b.name}, sheet {i}",
                               _xyz(x + ux * p.along_mm, y + uy * p.along_mm, p.base_mm),
                               _dir(ux, uy), geometry=(shape,), style="backboard",
                               psets=(props,)))  # fmt: skip
    return out


def _service_elements(layout: Layout, schema: str) -> list[Element]:
    """Busways, busbars and pipes over the rows (``pathways.services``), their risers and valves
    (``pathways.pipe_fittings``), the tap boxes under the busways (``pathways.tap_boxes``),
    what joins them to the cabinets (``pathways.connections``)
    and the openings those go in by."""
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name

    out = []
    trays = {w.name: w.service for w in layout.pathways}
    kinds = {r.name: r.kind for r in layout.service_runs}
    systems = {"power": ("system:electrical",), "telecom": ("system:communication",)}
    for r in layout.service_runs:
        a, b = r.points
        pipe = r.service == "coolant"
        length = _r(math.dist(a, b))
        what = ("IfcPipeSegment", "RIGIDSEGMENT") if pipe else ("IfcCableSegment", "BUSBARSEGMENT")
        pre, obj = resolve(schema, *what, object_type="")
        shape = (Geometry("tube_x", radius=_r(r.width_mm / 2), wall=_r(r.wall_mm),
                          z0=_r(r.height_mm / 2), dx=length) if pipe else
                 Geometry("box", (0.0, _r(-r.width_mm / 2), 0.0, length, r.width_mm,
                                  r.height_mm)))  # fmt: skip
        props = _pset("ICT_ServiceRun", ("Kind", _label(r.kind)), ("Size", _label(r.size)),
                      ("Elevation", ("IfcLengthMeasure", _r(r.elevation_mm))),
                      ("Weight", ("IfcMassPerLengthMeasure", r.kg_per_m)))  # fmt: skip
        out.append(Element(f"service:{r.name}", what[0], pre, obj, r.name,
                           _xyz(*a, r.elevation_mm), _dir(b[0] - a[0], b[1] - a[1]),
                           geometry=(shape,), style=r.kind, psets=(props,),
                           systems=systems.get(r.service, ())))  # fmt: skip
    for f in layout.service_fittings:
        valve = f.kind == "valve"
        what = ("IfcValve", "ISOLATING") if valve else ("IfcPipeSegment", "RIGIDSEGMENT")
        pre, obj = resolve(schema, *what, object_type="")
        x0, y0, x1, y1 = f.box_mm
        props = _pset("ICT_ServiceFitting", ("Pipe", _label(f.run)), ("Main", _label(f.main)),
                      ("Size", _label(f.size)),
                      ("Weight", ("IfcMassMeasure", f.weight_kg)))  # fmt: skip
        round_ = ((0.0, 0.0, 0.0), (0.0, 0.0, _r(f.height_mm)))
        shape = (
            Geometry("box", (0.0, 0.0, 0.0, _r(x1 - x0), _r(y1 - y0), _r(f.height_mm)))
            if valve
            else Geometry("disk", radius=_r((x1 - x0) / 2), path=round_)
        )
        place = (x0, y1) if valve else ((x0 + x1) / 2, (y0 + y1) / 2)
        out.append(Element(f"service-fitting:{f.name}", what[0], pre, obj, f.name,
                           _xyz(*place, f.elevation_mm), geometry=(shape,), style=f.service,
                           psets=(props,)))  # fmt: skip
    for tap in layout.tap_boxes:
        pre, obj = resolve(schema, "IfcJunctionBox", "POWER")
        x0, y0, x1, y1 = tap.box_mm
        props = _pset("ICT_TapBox", ("Busway", _label(tap.run)), ("Rack", _label(tap.rack)),
                      ("Circuit", ("IfcInteger", tap.circuit)), ("Size", _label(tap.size)),
                      ("Weight", ("IfcMassMeasure", tap.weight_kg)))  # fmt: skip
        out.append(Element(f"tap-box:{tap.name}", "IfcJunctionBox", pre, obj, tap.name,
                           _xyz(x0, y1, tap.elevation_mm),
                           geometry=(Geometry("box", (0.0, 0.0, 0.0, _r(x1 - x0), _r(y1 - y0),
                                                      _r(tap.height_mm))),),
                           style="ac-busway", psets=(props,),
                           systems=("system:electrical",)))  # fmt: skip
    used = {(c.rack, c.opening) for c in layout.connections}
    for p in layout.racks if used else ():
        name = rack_name(layout, p)
        for o in p.rack.rack_type.openings:
            if (name, o.name) not in used:
                continue
            pre, obj = resolve(schema, "IfcBuildingElementProxy", "PROVISIONFORVOID",
                               object_type="")  # fmt: skip
            high = top_mm(p) if o.face == "roof" else 0.0
            w, d = (o.width_mm, o.depth_mm)
            corners = [p.local(o.left_mm + u * w / 2, o.back_mm + v * d / 2)
                       for u, v in ((-1, -1), (1, 1))]  # fmt: skip
            x0, x1 = sorted(c[0] for c in corners)
            y0, y1 = sorted(c[1] for c in corners)
            out.append(Element(f"opening:{name}:{o.name}", "IfcBuildingElementProxy", pre, obj,
                               f"{name}, {o.name} opening", _xyz(x0, y1, high),
                               geometry=(Geometry("box", (0.0, 0.0, 0.0, _r(x1 - x0), _r(y1 - y0),
                                                          2.0)),),
                               style="opening"))  # fmt: skip
    for p in layout.racks:
        kind, name = p.rack.rack_type, rack_name(layout, p)
        for m in kind.managers:
            within = 0 < m.left_mm < (kind.outer_width_mm or math.inf)
            low, high = (_WITHIN_MM, top_mm(p) - _WITHIN_MM) if within else (0.0, top_mm(p))
            w, d, t = m.width_mm / 2, m.depth_mm / 2, _SHEET_MM
            channel = ((-w, -d), (-w, d), (w, d), (w, -d), (w - t, -d), (w - t, d - t),
                       (t - w, d - t), (t - w, -d))  # fmt: skip
            x, y = p.local(m.left_mm, m.back_mm)
            at = [p.local(m.left_mm + u, m.back_mm + v) for u, v in channel]  # open to the front
            pre, obj = resolve(schema, "IfcCableCarrierSegment", "USERDEFINED",
                               object_type="CABLEMANAGER")  # fmt: skip
            out.append(Element(f"manager:{name}:{m.name}", "IfcCableCarrierSegment", pre, obj,
                               f"{name}, {m.name}", _xyz(x, y, low),
                               geometry=(Geometry("prism", outline=tuple(
                                   (_r(q[0] - x), _r(y - q[1])) for q in at), z0=0.0,
                                   dz=_r(high - low)),),
                               style="manager",
                               systems=("system:communication",)))  # fmt: skip
    for c in layout.connections:
        coolant = c.service == "coolant"
        what = ("IfcPipeSegment", "FLEXIBLESEGMENT") if coolant else ("IfcCableSegment",
                                                                      "CABLESEGMENT")  # fmt: skip
        pre, obj = resolve(schema, *what, object_type="")
        look = {"power": "power-cable", "telecom": "fiber"}.get(
            c.service, kinds.get(c.run, "coolant-supply"))  # fmt: skip
        path = tuple(_xyz(*q) for q in c.points)
        props = _pset("ICT_Connection", ("From", _label(c.run)), ("Rack", _label(c.rack)),
                      ("Opening", _label(c.opening)),
                      ("BendRadius", ("IfcPositiveLengthMeasure", c.bend_radius_mm)),
                      ("Length", ("IfcPositiveLengthMeasure", c.length_mm)))  # fmt: skip
        out.append(Element(f"connection:{c.name}", what[0], pre, obj, c.name, (0.0, 0.0, 0.0),
                           geometry=(Geometry("disk", radius=_r(c.od_mm / 2), path=path),),
                           style=look, psets=(props,),
                           systems=systems.get(trays.get(c.run, c.service), ())))  # fmt: skip
    return out


def _zone_elements(layout: Layout, schema: str) -> tuple[list[Element], list[Element]]:
    """Aisle containment (a proxy over the aisle it closes) and coordination zones
    (``IfcSpatialZone`` RESERVATION, USERDEFINED in IFC4), from ``spaces.solids`` and
    ``spaces.hall``."""
    from ..spaces.keys import containment_key, zone_key
    from ..spaces.solids import solids

    out = []
    by_key = {s.key: s for s in solids(layout) if s.kind == "containment"}
    cp, co = resolve(
        schema, "IfcBuildingElementProxy", "USERDEFINED", object_type="AISLECONTAINMENT"
    )
    for c in layout.containment:
        s = by_key.get(containment_key(c))
        if s is None:
            continue
        out.append(Element(s.key, "IfcBuildingElementProxy", cp, co, c.label, (0.0, 0.0, 0.0),
                           description=f"{c.kind.title()} aisle containment",
                           geometry=(Geometry("prism", outline=s.outline, z0=0.0,
                                              dz=_r(s.z1 - s.z0)),),
                           style="containment",
                           psets=(_pset("ICT_Containment", ("Kind", _label(c.kind)),
                                        ("RowA", _label(c.a)), ("RowB", _label(c.b)),
                                        ("Name", _label(c.name)),
                                        ("Height", ("IfcPositiveLengthMeasure", c.height_mm)
                                         if c.height_mm is not None else None),
                                        ("Roof", ("IfcBoolean", c.roof)),
                                        ("Doors", ("IfcBoolean", c.doors))),)))  # fmt: skip
    zp, zo = resolve(schema, "IfcSpatialZone", "RESERVATION", object_type="")
    for z in layout.zones:
        shape = tuple((_r(x), _r(-y)) for x, y in z.shape)
        props = [("Kind", _label(z.kind)),
                 ("Parent", _label(z.parent.name if z.parent else "")),
                 ("Offset", ("IfcLengthMeasure", float(z.offset_mm)) if z.offset_mm else None),
                 ("Bottom", ("IfcLengthMeasure", float(z.z_min_mm))),
                 ("Top", ("IfcLengthMeasure", float(z.z_max_mm)))]  # fmt: skip
        out.append(Element(zone_key(z), "IfcSpatialZone", zp, zo,
                           z.name, (0.0, 0.0, 0.0), description=z.kind,
                           geometry=(Geometry("prism", outline=shape, z0=_r(z.z_min_mm),
                                              dz=_r(z.z_max_mm - z.z_min_mm)),),
                           style="zone",
                           psets=(_pset("ICT_CoordinationZone", *props),)))  # fmt: skip
    return [e for e in out if e.ifc_class != "IfcSpatialZone"], [
        e for e in out if e.ifc_class == "IfcSpatialZone"
    ]


def _space_psets(name: str, kind: str, code: str = "", use: str = "", tenant: str = "",
                 block: str = ""):  # fmt: skip
    return (_pset("ICT_Space", ("Kind", _label(kind or "room")), ("Code", _label(code)),
                  ("Use", _label(use) if use else None),
                  ("Tenant", _label(tenant) if tenant else None),
                  ("Block", _label(block) if block else None)),)  # fmt: skip


def _space_qto(area_mm2: float, height: float):
    return (("Qto_SpaceBaseQuantities", (("Height", "IfcQuantityLength", _r(height)),
                                         ("NetFloorArea", "IfcQuantityArea",
                                          round(area_mm2 / 1e6, 4)))),)  # fmt: skip


# --- the model ------------------------------------------------------------------------------------


def ifc_model(
    layout: Layout,
    plant: Plant | None = None,
    *,
    schema: str = "IFC4X3_ADD2",
    project: str = "",
    site: str = "",
    building: str = "",
    detail: str = "usual",
    bonding: bool = False,
    raised_floor: RaisedFloor | None = None,
    bonding_grid: BondingGrid | None = None,
    hung: Iterable[Trapeze] | None = None,
    share: bool = False,
) -> IfcModel:
    """The IFC model of a layout and, when given, the plant of its devices and cables.

    Parameters
    ----------
    layout
        The floor layout.
    plant
        The plant of its devices and cables.
    schema
        The IFC schema.
    project
        The project's name.
    site
        The site's name.
    building
        The building's name.
    detail
        ``fine`` draws every wire of a basket tray and its bends, every rung of a ladder's, a
        ventilated tray's openings, each telecom tray in its own finish, and ducts, beams, columns
        and slabs solid, for a view close by; ``usual`` draws trays as solid troughs in the color
        of their service, which keeps a hall's file small.
    bonding
        Whether to draw the trays' bonding jumpers (``pathways.joints``).
    raised_floor
        The raised floor under it (``spaces.raised_floor``), as its panels, pedestals and stringers
        (``ifc.raised``); that of ``bonding_grid`` when left out.
    bonding_grid
        The bonding grid under that floor (``spaces.raised_floor_bonding``).
    hung
        The trapezes to draw in place of one for each pathway's support, such as those
        ``pathways.trapezes.fit_trapezes`` or ``PowerCooling.supports`` picks.
    share
        Whether pathways that line up hang from one trapeze (``pathways.trapezes``), as
        ``pathways.assemblies.bom`` counts them with ``share``; ``hung`` goes first.

    Returns
    -------
    IfcModel
        The model.
    """
    from .mapping import SCHEMAS

    if schema not in SCHEMAS:
        raise IfcModelError(f"Schema is one of {', '.join(SCHEMAS)}, not “{schema}”.")
    if detail not in ("usual", "fine"):
        raise IfcModelError(f"Detail is usual or fine, not “{detail}”.")
    from ..spaces.keys import duplicates

    clash = duplicates(layout)
    if clash:
        raise IfcModelError(clash[0].message)
    fl = layout.floor
    down = fl.structure.raised_floor_mm
    if raised_floor is None and bonding_grid is not None:
        raised_floor = bonding_grid.floor
    if raised_floor is not None:
        if down is not None and abs(down - raised_floor.height_mm) > COINCIDENT_MM:
            raise IfcModelError(f"The raised floor is {raised_floor.height_mm:g} mm high, and the "
                                f"layout's structure says {down:g} mm.")  # fmt: skip
        down = raised_floor.height_mm
    m = IfcModel(schema, project or layout.name or fl.name, site or "Site",
                 building or "Building", fl.name, f"story:{fl.name}", fl.elevation_mm,
                 turned_deg=layout.turned_deg)  # fmt: skip
    m.story_psets = (_pset("ICT_Floor", ("Code", _label(fl.code)),
                           ("Ceiling", ("IfcPositiveLengthMeasure", fl.ceiling_mm)),
                           ("Level", ("IfcInteger", fl.level)
                                     if fl.level is not None else None)),)  # fmt: skip
    m.spaces = _space_elements(layout, schema, detail)
    if share and hung is None:
        from ..pathways.trapezes import trapezes

        hung = trapezes(layout, share=True)
    _warn_left_out(layout)
    ptypes, pelems, pconns = _pathway_elements(
        layout, schema, detail, None if hung is None else list(hung), raised_floor
    )
    m.connections += pconns
    rtypes, relems, where = _rack_elements(layout, schema)
    m.types = ptypes + rtypes
    m.elements = pelems + [e for e in m.spaces if e.ifc_class != "IfcSpace"] + relems
    m.spaces = [e for e in m.spaces if e.ifc_class == "IfcSpace"]
    contained, m.zones = _zone_elements(layout, schema)
    m.elements += contained + _racking_elements(layout, schema, _r(down or 0.0))
    m.elements += _service_elements(layout, schema)
    m.elements += _backboard_elements(layout, schema)
    if layout.outlets or layout.consolidation_points or layout.devices:
        from .outlets import outlet_elements

        m.elements += outlet_elements(layout, schema)
    if bonding:
        m.elements += _jumpers(layout, schema)
    if raised_floor is not None:
        from .raised import bonding_elements, raised_elements

        ftypes, felems = raised_elements(raised_floor, schema)
        m.types += ftypes
        m.elements += felems
        if bonding_grid is not None:
            m.elements += bonding_elements(bonding_grid, schema)
    if plant is not None:
        ports = {p.key: (e, p) for e in relems for p in e.ports}
        celems, conns = _cable_elements(layout, plant, schema, ports, where, pelems)
        fills = _fill_psets(layout, celems)
        m.elements = [replace(e, psets=(*e.psets, fills[e.key])) if e.key in fills else e
                      for e in m.elements]  # fmt: skip
        m.elements += celems
        m.connections += conns
    m.groups = _collections(layout, m.elements)
    used = {s for e in m.elements for s in e.systems}
    m.systems = [System(k, n, p) for k, n, p in (
        ("system:communication", "Telecommunications", "COMMUNICATION"),
        ("system:electrical", "Electrical", "ELECTRICAL")) if k in used]  # fmt: skip
    m.systems += [
        System(_system_key(rec.name), rec.name, _predefined(layout, rec))
        for rec in getattr(layout, "systems", ())
        if _system_key(rec.name) in used
    ]
    return m


class LeftOutWarning(UserWarning):
    """An IFC model was made without some of what is in the layout."""


def left_out(layout: Layout) -> dict[str, int]:
    """What ``ifc_model`` doesn't write yet, so that an incomplete model never passes for a whole
    one: ``ifc_model`` warns with the same counts (``LeftOutWarning``).

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    dict[str, int]
        How many there are of each, by what they are; empty when nothing is left out.

    Examples
    --------
    >>> from ictdesign.spaces.bonding import Busbar
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> layout = Layout(Floor("Level 1", rect(0, 0, 9000, 6000)))
    >>> layout.bonding.append(Busbar("SBB-1", 3000, 3000))
    >>> left_out(layout)
    {'busbars and bonds': 1}
    """
    from ..pathways.drops import Drop, Sleeve, SurfaceRaceway

    items = layout.pathway_items
    counts = {
        "drops": sum(isinstance(i, Drop) for i in items),
        "surface raceways": sum(isinstance(i, SurfaceRaceway) for i in items),
        "sleeves without a product": sum(isinstance(i, Sleeve) and not i.product for i in items),
        "busbars and bonds": len(layout.bonding),
        "entrance items": len(layout.entrance),
        "enclosures": len(layout.enclosures),
        "risers": len(layout.risers),
    }
    return {what: n for what, n in counts.items() if n}


def _warn_left_out(layout: Layout) -> None:
    import warnings

    if left := left_out(layout):
        said = ", ".join(f"{what}: {n}" for what, n in left.items())
        warnings.warn(f"The IFC model leaves out what the library doesn't write to IFC yet "
                      f"({said}).", LeftOutWarning, stacklevel=3)  # fmt: skip


def added_parts(model: IfcModel) -> IfcModel:
    """The model without what was read from another IFC model: only the parts you added.

    A room, wall or rack that ``ifc.site`` or ``ifc.read`` gave keeps its GlobalId as its key
    (``ifc:…``), so it is already in the building's own model. Write the rest beside that model,
    and nothing is there twice. A part that you added to something read, such as a server in the
    architect's rack, stays.

    Parameters
    ----------
    model
        The model of the whole design, building included.

    Returns
    -------
    IfcModel
        A new model, at the same place.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, rect
    >>> room = Space("telecommunications-room", "TR 1", rect(0, 0, 3000, 3000),
    ...              source_id="ifc:1UDCtQ03jLNfxWLWWK5dJF")
    >>> layout = Layout(Floor("Level 1", rect(0, 0, 3000, 3000)), spaces=[room])
    >>> layout.pathways.append(Pathway("Tray", ((500, 500), (2500, 500))))
    >>> whole = ifc_model(layout)
    >>> added = added_parts(whole)
    >>> len(whole.spaces), len(added.spaces), len(whole.elements) == len(added.elements)
    (1, 0, True)
    """

    def added(those: list[Element]) -> list[Element]:
        return [e for e in those if not e.key.startswith("ifc:")]

    elements, spaces, zones = added(model.elements), added(model.spaces), added(model.zones)
    used = {e.type_key for e in elements}
    systems = {s for e in elements for s in e.systems}
    ports = {p.key for e in elements for p in e.ports}
    keep = {e.key for e in (*elements, *spaces, *zones)}
    groups = list(model.groups)
    while True:  # a group of groups goes when the last one in it does
        held = keep | {g.key for g in groups}
        left = [replace(g, members=m) for g in groups
                if (m := tuple(k for k in g.members if k in held))]  # fmt: skip
        if left == groups:
            break
        groups = left
    return replace(
        model, spaces=spaces, elements=elements, zones=zones, groups=groups, project_key="",
        levels=[],
        types=[t for t in model.types if t.key in used],
        systems=[s for s in model.systems if s.key in systems],
        connections=[c for c in model.connections if ports.issuperset(c)],
    )  # fmt: skip


def at_elevation(model: IfcModel) -> list[Element]:
    """A model's elements, without the holes in walls and slabs (``IfcOpeningElement``), at their
    height in the building: a model's own heights are from its story's floor. For the formats that
    have no stories.

    Parameters
    ----------
    model
        The model.

    Returns
    -------
    list[Element]
        The elements.
    """
    up = model.elevation_mm
    solid = [e for e in model.elements if e.ifc_class != "IfcOpeningElement"]
    if not up:
        return solid
    return [replace(e, origin=(*e.origin[:2], _r(e.origin[2] + up))) for e in solid]


def _collections(layout: Layout, elements: list[Element]) -> list[Group]:
    """The rows of racks (``PlacedRack.group``) and the pathways, each with what it is made of: its
    runs, fittings, supports and waterfalls. A fitting between two pathways is the first one's."""
    from ..pathways.components import components
    from ..spaces.keys import pathway_key, rack_key, row_key

    there = {e.key for e in elements}
    rows: dict[str, list[str]] = {}
    for p in layout.racks:
        if p.group and rack_key(layout, p) in there:
            rows.setdefault(p.group.name, []).append(rack_key(layout, p))
    ways: dict[str, list[str]] = {}
    # a trapeze that holds several pathways is the first one's too
    for c in components(layout):
        for key in (c.key, f"trapeze:{c.key}"):
            if key in there:
                ways.setdefault(c.pathway, []).append(key)
    return [Group(row_key(n), n, tuple(keys), "RACKGROUP") for n, keys in rows.items()] + [
        Group(pathway_key(w), w.name, tuple(ways[w.name]), "PATHWAY")
        for w in layout.pathways if w.name in ways]  # fmt: skip


# A pathway system's service (``pathways.systems``) as an ``IfcDistributionSystemEnum``.
_SYSTEM_PREDEFINED = {"telecom": "COMMUNICATION", "data": "DATA", "power": "ELECTRICAL",
                     "security": "SECURITY", "av": "AUDIOVISUAL", "fire-alarm": "FIREALARM",
                     "lightning": "LIGHTNINGPROTECTION"}  # fmt: skip


def _system_key(name: str) -> str:
    return f"system:pathways:{name}"


def _named_systems(layout: Layout) -> dict[str, tuple[str, ...]]:
    """Pathway name -> the keys of the named pathway systems (``layout.systems``) it is in."""
    out: dict[str, tuple[str, ...]] = {}
    for rec in getattr(layout, "systems", ()):
        for w in rec.pathways:
            out[w] = (*out.get(w, ()), _system_key(rec.name))
    return out


def _predefined(layout: Layout, rec) -> str:
    """The ``PredefinedType`` of a named pathway system: from its service, else its members'
    (COMMUNICATION when they carry none the enumeration knows)."""
    service = rec.service or next((w.service for w in layout.pathways
                                   if w.name in rec.pathways), "telecom")  # fmt: skip
    return _SYSTEM_PREDEFINED.get(service, "COMMUNICATION")
