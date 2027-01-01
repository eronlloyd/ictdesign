"""An architect's or MEP engineer's IFC model as the site a layout is planned on.

``to_layout`` reads back the files the library writes. A model from another tool says less:
it has rooms, columns, walls, ducts and, in an MEP model, the cable trays already there, but
none of the library's own property sets. ``site_layout(model)`` makes a ``Layout`` of what it
does say, so ``spaces.floor.pack`` and ``capacity`` place rows in the real rooms, clear of the
real columns, ``Layout.check`` tests a design against them, and ``planning.fit.drift`` compares
the rooms with a capacity plan:

* the floor: the outline of the story's largest floor slab, else the box around its spaces
  and keepouts; its elevation from the story, its ceiling the highest space's top;
* each ``IfcSpace`` as a ``Space``, its footprint from its shape, its kind from ``kinds`` and
  its use from ``uses`` (by name or long name), or both guessed from its names by the words of
  ``spaces.uses`` (*Telecom*, *Electrical*, *Office*, *Retail*, ...), else a kind of ``other`` and
  no use. Its tenant is the ``IfcZone`` it is in, when it is in just one;
* columns, walls, doors, beams, ducts, pipes, lights, sprinklers, electrical and cooling
  equipment as ``Keepout``\\s of their kind, with their height range above the floor (so a
  duct is overhead), and spaces or openings named as shafts as ``shaft`` keepouts;
* the building's expansion joints (``Floor.joints``): an element named as one is a joint, and a gap
  in the slab or two lines of columns close together is a likely one (``ifc.building_joints``);
* each existing ``IfcCableCarrierSegment`` as a ``Pathway`` along its long side, with its
  width, depth, underside elevation, carrier (from its predefined and object type) and service
  (power when it is in an electrical system). Trays stacked over each other stay apart, each at
  its elevation. Sections run on to the center of the ``IfcCableCarrierFitting`` between them, so
  the trays join as they do in the model, and sections in one line become one pathway;
* sleeves and firestop devices that this library wrote (``pathways.sleeves``) as the same sleeves;
* with ``racks``, each cabinet or rack as a ``PlacedRack`` with its own size.

A tray, cabinet or door with a ``Mark`` property (Revit's label for an instance, such as a door's
number) takes it as its name.

Every space, keepout and pathway keeps its GlobalId as ``source_id`` (``spaces.keys``), so
its floor-plan ``Meta`` id and its GlobalId in an export are the architect's, and a room
renamed in the next issue of the model is still the same room.

Footprints come from the shapes ``ifc.read`` reads: an extrusion keeps its profile's outline
(an L-shaped room stays L-shaped); any other shape, or an extrusion that is not vertical,
gives the hull of its points. An element whose shape is its type's (a mapped item, as most
tools write a cabinet or a column family) takes its type's shape. ``site_from_ifc(path)``
reads the file with the geometry kernel on, so shapes of other kinds are read too, and
``building_from_ifc(path)`` reads every story that has rooms, from the lowest up.

A whole building may hold several data halls. ``site_from_ifc(path, space="Data hall 1")`` finds
one room on any story and crops out the rest; ``Layout.crop`` does the same to a layout already
read. Each hall, and each option for a hall, is then a layout of its own in the building's
coordinates. ``rooms_in(path)`` lists the rooms there are to choose from.

What is not read: furniture, existing racks unless ``racks`` asks for them (a test fit plans its
own), openings in walls, and carrier fittings that change
level.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, replace
from itertools import combinations
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..precision import PARALLEL
from .building_joints import Footprint, find_joints, named, named_gap
from .model import Element, Geometry, IfcModel
from .read import IfcReadError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..pathways.drops import Sleeve
    from ..spaces.floor import BuildingRoom, Layout, Pathway, PlacedRack

__all__ = ["KEEPOUT_CLASSES", "CARRIER_TYPES", "RACK_CLASSES", "RACK_WORDS", "site_layout",
           "site_from_ifc", "building_from_ifc", "floors_from_ifc",
           "read_again", "ModelRoom", "rooms_in"]  # fmt: skip

KEEPOUT_CLASSES = {
    "IfcColumn": "column", "IfcWall": "wall", "IfcWallStandardCase": "wall",
    "IfcCurtainWall": "wall", "IfcDoor": "door", "IfcBeam": "beam",
    "IfcDuctSegment": "duct", "IfcDuctFitting": "duct", "IfcPipeSegment": "plumbing",
    "IfcPipeFitting": "plumbing", "IfcLightFixture": "lighting",
    "IfcFireSuppressionTerminal": "sprinkler", "IfcElectricDistributionBoard": "electrical",
    "IfcTransformer": "electrical", "IfcSwitchingDevice": "electrical",
    "IfcElectricFlowStorageDevice": "electrical", "IfcUnitaryEquipment": "equipment",
    "IfcChiller": "equipment", "IfcCoil": "equipment", "IfcFan": "equipment",
}  # fmt: skip
"""The IFC classes read as keepouts, and the keepout kind each becomes."""

CARRIER_TYPES = {
    "CABLELADDERSEGMENT": "ladder", "CABLETRAYSEGMENT": "ventilated",
    "CABLETRUNKINGSEGMENT": "wireway", "CONDUITSEGMENT": "conduit",
    "CABLEBRACKET": "jhook",
}  # fmt: skip
"""A carrier segment's predefined type and the carrier it becomes; an object type naming a
carrier (*basket*, *wire mesh*, *solid bottom*, *channel*, *runway*) wins."""

RACK_CLASSES = ("IfcFurniture", "IfcFurnishingElement", "IfcSystemFurnitureElement",
                "IfcBuildingElementProxy", "IfcCommunicationsAppliance")  # fmt: skip
"""The IFC classes tools write a cabinet or a rack as."""
RACK_WORDS = r"\b(racks?|cabinets?|enclosures?)\b|\b\d\dR?U\b"
"""What says that one of ``RACK_CLASSES`` is a rack, in its name, type or description."""
_NOT_RACKS = re.compile(r"\b(filing|(lateral|vertical) files?|files? (cabinets?|racks?)|kitchen|"
                        r"base cabinets?|medicine|coats?|bikes?|bicycles?|wine|shoes?|pallets?|"
                        r"extinguishers?|fire hoses?)\b", re.IGNORECASE)  # fmt: skip
"""Furniture and fittings also called cabinets or racks, left out unless a pattern asks for them."""
_RACK_MM = ((400.0, 1300.0), (300.0, 1500.0), (1000.0, 3000.0))  # width, depth, height of one
_LONG_MM = 1200.0  # longer than any tray is wide, so this side of a section is its length
_LISTED = 20  # as many spaces as an error names
_JOIN_MM = 25.0  # a tray's end this close to a fitting is in it

_WORDS = (("fiberraceway", "raceway"), ("fiber raceway", "raceway"),
          ("basket", "basket"), ("wire mesh", "basket"), ("solid", "solid"),
          ("channel", "channel"), ("runway", "runway"), ("ladder", "ladder"),
          ("conduit", "conduit"), ("trunking", "wireway"), ("wireway", "wireway"))  # fmt: skip

_NOT_TENANTS = re.compile(r"hvac|thermal|fire|smoke|sprinkler|light|default|zone \d*$", re.I)
"""Zones that group rooms for another reason than whose they are."""

_GROUND = (r"\bground\b", r"\b(level|floor|l) ?0?0\b", r"\b(level|floor|l) ?0?1\b",
           r"\b(first|1st)\b")  # fmt: skip
"""What a ground floor is called, the surest name first."""


def _hull(pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The convex hull, counterclockwise (Andrew's monotone chain)."""
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    upper: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _placed(e: Element, g: Geometry) -> list[tuple[float, float, float]]:
    """A shape's points in the story's frame (mm, y north)."""
    (ox, oy, oz), (cx, sx) = e.origin, e.x_axis
    pts = list(g.path) if g.kind == "disk" else list(g.points)
    return [(ox + cx * x - sx * y, oy + sx * x + cx * y, oz + z) for x, y, z in pts]


def _r(v: float) -> float:
    return round(v, 1) + 0.0


class _Shape:
    """An element's footprint (layout frame, y south), bottom and top above the floor."""

    def __init__(self, e: Element, geometry: tuple[Geometry, ...]):
        self.points: list[tuple[float, float, float]] = []
        outline = None
        for g in geometry:
            pts = _placed(e, g)
            self.points += pts
            n = len(g.faces[0][0]) if g.kind == "mesh" and len(g.faces) >= 2 else 0
            flat = n and len(g.points) == 2 * n and all(
                abs(p[2] - pts[0][2]) < 0.5 for p in pts[:n]) and all(
                abs(p[0] - q[0]) < 0.5 and abs(p[1] - q[1]) < 0.5
                for p, q in zip(pts[:n], pts[n:], strict=True))  # fmt: skip
            if flat and len(geometry) == 1:  # a vertical extrusion: its profile is the outline
                outline = [(p[0], p[1]) for p in pts[:n]]
        if outline is None:
            outline = _hull([(p[0], p[1]) for p in self.points])
        self.outline = tuple((_r(x), _r(-y)) for x, y in outline)
        zs = [p[2] for p in self.points]
        self.bottom, self.top = (_r(min(zs)), _r(max(zs))) if zs else (0.0, 0.0)

    def __bool__(self) -> bool:
        return len(self.outline) >= 3


def _given(e: Element, by_name: dict[str, str]) -> str:
    """What a table of names says of a space, by its name or long name; empty when nothing."""
    return next((by_name[n] for n in (e.name, e.description) if n and n in by_name), "")


def _kind_and_use(e: Element, kinds: dict[str, str], uses: dict[str, str]) -> tuple[str, str]:
    """A space's kind and use, as given or as its names say. A use its kind already means, such
    as a telecommunications room's, is left out."""
    from ..spaces.uses import guess, use

    kind, given = _given(e, kinds), _given(e, uses)
    u = use(given) if given else guess(e.name, e.description)
    if u is None or (kind and not given and u.kind != kind):
        return kind or "other", ""
    kind = kind or u.kind
    return kind, "" if kind in u.kinds else u.slug


def _tenants(model: IfcModel) -> dict[str, str]:
    """Each space's tenant: the one zone that holds it, by the space's key."""
    held: dict[str, list[str]] = {}
    for g in model.groups:
        name = g.description or g.name
        if g.ifc_class == "IfcZone" and name and not _NOT_TENANTS.search(name):
            for key in g.members:
                held.setdefault(key, []).append(name)
    return {k: v[0] for k, v in held.items() if len(set(v)) == 1}


def _carrier(e: Element) -> str:
    text = f"{e.object_type} {e.name}".lower()
    return next((c for w, c in _WORDS if w in text), CARRIER_TYPES.get(e.predefined, "ladder"))


def site_layout(model: IfcModel, *, kinds: dict[str, str] | None = None,
                name: str = "", racks: bool | str = False,
                uses: dict[str, str] | None = None) -> Layout:  # fmt: skip
    """The site an architect's or MEP model describes, as a ``Layout``: see the module's
    description.

    Parameters
    ----------
    model
        The model, from ``ifc.read``.
    kinds
        A space's name or long name to its kind (``spaces.floor.SPACE_KINDS``).
    name
        The layout's name; the project's when empty.
    racks
        Whether to read the cabinets and racks too: those ``RACK_WORDS`` finds, but not
        filing cabinets, coat racks and the like, or a pattern (a regular expression) of your own
        for their names or types. A rack's front is taken as its shape's own -y side, the front of
        a Revit family.
    uses
        A space's name or long name to its use (a slug of ``data/room_uses.toml``), where its
        name says something else or nothing.

    Returns
    -------
    Layout
        The site, with no racks unless ``racks`` asks for them.
    """
    from ..spaces.floor import Floor, Keepout, Layout, Space

    kinds, uses, tenants = kinds or {}, uses or {}, _tenants(model)
    types = {t.key: t for t in model.types}

    def shape(e: Element) -> _Shape:
        t = types.get(e.type_key)
        return _Shape(e, e.geometry or (t.geometry if t is not None else ()))

    spaces: list[Space] = []
    keepouts: list[Keepout] = []
    tops: list[float] = []
    shafts = []
    room_shapes = []
    for e in model.spaces:
        s = shape(e)
        if not s:
            continue
        if "shaft" in f"{e.name} {e.description} {e.object_type}".lower():
            shafts.append((e, s))
            continue
        room_shapes.append((e, s))
        tops.append(s.top)
    ceiling = max(tops) if tops else 3000.0
    for e, s in room_shapes:
        room_kind, room_use = _kind_and_use(e, kinds, uses)
        spaces.append(Space(room_kind, e.name or e.description, s.outline,
                            floor_mm=s.bottom if s.bottom > 0 else 0.0,
                            ceiling_mm=None if s.top == ceiling else s.top,
                            source_id=e.key, use=room_use,
                            tenant=tenants.get(e.key, "")))  # fmt: skip
    for e, s in shafts:
        keepouts.append(Keepout(e.name or e.description or "Shaft", s.outline, "shaft",
                                source_id=e.key))  # fmt: skip
    slabs = []
    floors: list[Footprint] = []
    columns: list[Footprint] = []
    jointed: list[Footprint] = []
    pathways: list[tuple[str, Pathway]] = []  # each with its mark
    sleeves: list[Sleeve] = []
    segments = [e for e in model.elements if e.ifc_class == "IfcCableCarrierSegment"
                and _sleeve_of(e) is None]  # fmt: skip
    sizes = [_extents(e, shape(e)) for e in segments]
    widths = {min(a, c) for a, c in sizes if max(a, c) >= _LONG_MM}
    fittings: list[_Shape] = []
    placed: list[PlacedRack] = []
    pattern = re.compile(racks if isinstance(racks, str) else RACK_WORDS, re.IGNORECASE)
    for e in model.elements:
        cls = e.ifc_class
        if named(e):
            if s := shape(e):
                jointed.append(Footprint(e, s.outline, s.top))
            continue
        if named_gap(e) and (s := shape(e)):  # only likely, so it stays what it is as well
            jointed.append(Footprint(e, s.outline, s.top))
        if cls == "IfcSlab" and e.predefined in ("FLOOR", "BASESLAB", ""):
            s = shape(e)
            if s:
                slabs.append(s)
                floors.append(Footprint(e, s.outline, s.top))
            continue
        if cls == "IfcOpeningElement" and "shaft" in f"{e.name} {e.object_type}".lower():
            s = shape(e)
            if s:
                keepouts.append(Keepout(e.name or "Shaft", s.outline, "shaft", source_id=e.key))
            continue
        if cls == "IfcCableCarrierSegment" and (said_of := _sleeve_of(e)) is not None:
            sleeves.append(_sleeve(e, shape(e), said_of))
            continue
        if cls == "IfcCableCarrierSegment":
            w = _pathway(e, shape(e), model, widths)
            if w is not None:
                pathways.append((_mark(e), w))
            continue
        if cls == "IfcCableCarrierFitting":
            fittings.append(shape(e))
            continue
        if racks and cls in RACK_CLASSES:
            t = types.get(e.type_key)
            said = f"{e.name} {e.object_type} {e.description} {t.name if t else ''}"
            words = said.replace("_", " ")
            if pattern.search(words) and (isinstance(racks, str) or not _NOT_RACKS.search(words)):
                r = _rack(e, shape(e), t.name if t else e.object_type or e.name, said)
                if r is not None:
                    placed.append(r)
            continue
        kind = KEEPOUT_CLASSES.get(cls)
        if kind is None:
            continue
        s = shape(e)
        if not s:
            continue
        if kind == "column":
            columns.append(Footprint(e, s.outline, s.top))
        bottom = s.bottom if s.bottom > 1.0 else 0.0
        top = None if s.top >= ceiling - 1.0 else s.top
        tag = _mark(e) if kind == "door" else ""
        keepouts.append(Keepout(tag or e.name or kind.capitalize(), s.outline, kind, bottom, top,
                                source_id=e.key))  # fmt: skip
    if slabs:
        outline = max(slabs, key=lambda s: abs(_area(s.outline))).outline
    else:
        pts = [p for sp in spaces for p in sp.outline] + [p for k in keepouts if k.on_floor
                                                          for p in k.outline]  # fmt: skip
        pts = pts or [(0.0, 0.0), (1.0, 1.0)]
        x0, y0 = min(p[0] for p in pts), min(p[1] for p in pts)
        x1, y1 = max(p[0] for p in pts), max(p[1] for p in pts)
        outline = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    floor = Floor(model.story or "Floor", outline, keepouts=keepouts, ceiling_mm=ceiling,
                  elevation_mm=model.elevation_mm,
                  joints=find_joints(jointed, floors, columns))  # fmt: skip
    lay = Layout(floor, spaces, pathways=_joined(pathways, fittings), name=name or model.project)
    lay.pathway_items += sleeves
    names = _unlike([r.rack.name for r in placed])
    for n, r in zip(names, placed, strict=True):
        lay.racks.append(replace(r, rack=replace(r.rack, name=n), facility_id=n))
    return lay


def _sleeve_of(e: Element) -> dict[str, Any] | None:
    """What a sleeve or firestop device that this library wrote says of itself."""
    return next(({k: v[1] for k, v in props} for name, props in e.psets if name == "ICT_Sleeve"),
                None)  # fmt: skip


def _sleeve(e: Element, s: _Shape, said: dict[str, Any]) -> Sleeve:
    from ..pathways.drops import Sleeve

    xs, ys = [p[0] for p in s.outline], [p[1] for p in s.outline]
    floor, thick = said["Barrier"] == "floor", float(said.get("BarrierThickness") or 0.0)
    middle = (s.bottom + s.top) / 2 + (thick / 2 if floor else 0.0)
    return Sleeve(
        e.tag or e.name, round((min(xs) + max(xs)) / 2, 1), round((min(ys) + max(ys)) / 2, 1),
        "sleeve" if str(said["Product"]).startswith("conduit:") else "device",
        "floor" if floor else "wall", rated=bool(said["Rated"]), product=str(said["Product"]),
        ways=int(said["Ways"]), barrier_mm=thick, elevation_mm=round(middle, 1),
        facing_deg=round(math.degrees(math.atan2(e.x_axis[1], e.x_axis[0])), 3))  # fmt: skip


def _area(ring) -> float:
    return (
        sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1], strict=True)) / 2
    )


def _extents(e: Element, s: _Shape) -> tuple[float, float]:
    """A footprint's size along the element's x axis and across it."""
    if not s:
        return 0.0, 0.0
    ux, uy = e.x_axis[0], -e.x_axis[1]
    along = [x * ux + y * uy for x, y in s.outline]
    across = [-x * uy + y * ux for x, y in s.outline]
    return _r(max(along) - min(along)), _r(max(across) - min(across))


def _pathway(e: Element, s: _Shape, model: IfcModel, widths: set[float]) -> Pathway | None:
    """A carrier segment as a straight pathway along the long side of its footprint, or the
    short one of a stub whose long side is one of the ``widths`` the model's longer trays
    have."""
    from ..spaces.floor import Pathway

    if not s:
        return None
    cx, sx = e.x_axis
    ux, uy = cx, -sx  # the element's x axis in the layout frame (y south)
    along = [x * ux + y * uy for x, y in s.outline]
    across = [-x * uy + y * ux for x, y in s.outline]
    a0, a1, c0, c1 = min(along), max(along), min(across), max(across)
    size = _r(a1 - a0), _r(c1 - c0)
    stub = max(size) < _LONG_MM and max(size) in widths and min(size) not in widths
    if (size[1] > size[0]) != stub:  # its length is across its own x axis
        ux, uy = -uy, ux
        a0, a1, c0, c1 = c0, c1, -a1, -a0
    mid = (c0 + c1) / 2
    start = (_r(a0 * ux - mid * uy), _r(a0 * uy + mid * ux))
    end = (_r(a1 * ux - mid * uy), _r(a1 * uy + mid * ux))
    power = {sy.key for sy in model.systems if sy.predefined in ("ELECTRICAL", "POWERGENERATION")}
    service = "power" if power & set(e.systems) else "telecom"
    name = _mark(e) or e.name or "Existing tray"
    return Pathway(name, (start, end), width_mm=_r(c1 - c0), elevation_mm=s.bottom,
                   kind="overhead" if s.bottom > 0 else "underfloor", service=service,
                   depth_mm=_r(s.top - s.bottom), carrier=_carrier(e),
                   source_id=e.key)  # fmt: skip


def _mark(e: Element) -> str:
    """What the model labels this one element, where a tool writes it: its ``Mark``."""
    return next((str(v[1]) for _, props in e.psets for k, v in props if k == "Mark" and v[1]), "")


def _unlike(names: list[str]) -> list[str]:
    """The names, with a number after each that is already taken."""
    out: list[str] = []
    for base in names:
        name, n = base, 1
        while name in out:
            n += 1
            name = f"{base} ({n})"
        out.append(name)
    return out


def _rack(e: Element, s: _Shape, model: str, said: str) -> PlacedRack | None:
    """An element as a rack where it stands, with its own size; None when it has no shape or is
    not the size of one."""
    from ..draw import RACK_UNIT_MM
    from ..spaces.floor import PlacedRack
    from ..spaces.racks import Rack, RackType

    if not s:
        return None
    xs, ys = [p[0] for p in s.outline], [p[1] for p in s.outline]
    cx, sx = e.x_axis
    turned = abs(sx) > abs(cx)
    wide, deep = max(xs) - min(xs), max(ys) - min(ys)
    size = (deep, wide) if turned else (wide, deep)
    high = s.top - s.bottom
    if not all(lo <= v <= hi for v, (lo, hi) in zip((*size, high), _RACK_MM, strict=True)):
        return None
    ways = ("east", "west") if turned else ("south", "north")
    facing = ways[0] if (sx if turned else cx) > 0 else ways[1]
    units = re.search(r"\b(\d\d)\s?R?U\b", said.replace("_", " "), re.IGNORECASE)
    most = int(high // RACK_UNIT_MM)
    u = (
        int(units[1])
        if units and int(units[1]) <= most
        else max(1, int((high - 100) // RACK_UNIT_MM))
    )
    kind = RackType(model or "Cabinet", u, outer_width_mm=_r(size[0]), outer_depth_mm=_r(size[1]),
                    outer_height_mm=_r(high))  # fmt: skip
    return PlacedRack(Rack(kind, name=_mark(e) or e.name or "Rack"), min(xs), min(ys), facing,
                      status="active", source_id=e.key)  # fmt: skip


def _joined(found: list[tuple[str, Pathway]], fittings: list[_Shape]) -> list[Pathway]:
    """The sections run on to the middle of the fittings between them, those in one line and
    alike made one."""
    ways: dict[int, tuple[str, Pathway]] = dict(enumerate(found))

    def ends_at(x0, y0, x1, y1, z) -> list[tuple[int, int]]:
        out = []
        for i, (_, w) in ways.items():
            for k in (0, 1):
                (x, y), (fx, fy) = w.points[k], w.points[1 - k]
                inward = (x - fx) * ((x0 + x1) / 2 - x) + (y - fy) * ((y0 + y1) / 2 - y)
                if (abs(w.elevation_mm - z) <= _JOIN_MM and x0 - _JOIN_MM <= x <= x1 + _JOIN_MM
                        and y0 - _JOIN_MM <= y <= y1 + _JOIN_MM and inward > 0):  # fmt: skip
                    out.append((i, k))
        return out

    for f in fittings:
        if not f:
            continue
        xs, ys = [p[0] for p in f.outline], [p[1] for p in f.outline]
        ends = ends_at(min(xs), min(ys), max(xs), max(ys), f.bottom)
        lines = [ways[i][1].points for i, _ in ends]
        at = next((x for a, b in combinations(lines, 2) if (x := _meet(a, b)) is not None),
                  ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2))  # fmt: skip
        for i, k in ends:
            mark, w = ways[i]
            p = _on_line(at, w.points)
            if math.dist(p, at) <= _JOIN_MM:
                p = (_r(at[0]), _r(at[1]))
            pts = (p, w.points[1]) if k == 0 else (w.points[0], p)
            ways[i] = (mark, replace(w, points=pts))
    again = True
    while again:
        again = False
        for i, j in combinations(ways, 2):
            one = _in_line(ways[i], ways[j])
            if one is not None:
                ways[i] = one
                del ways[j]
                again = True
                break
    kept = [w for _, w in ways.values()]
    return [replace(w, name=n) for n, w in zip(_unlike([w.name for w in kept]), kept, strict=True)]


def _meet(a, b) -> tuple[float, float] | None:
    """Where two lines, each through two points, cross; None when they are parallel."""
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    d = (x2 - x1) * (y4 - y3) - (y2 - y1) * (x4 - x3)
    if abs(d) <= PARALLEL * math.dist(*a) * math.dist(*b):
        return None
    t = ((x3 - x1) * (y4 - y3) - (y3 - y1) * (x4 - x3)) / d
    return x1 + t * (x2 - x1), y1 + t * (y2 - y1)


def _on_line(p, line) -> tuple[float, float]:
    """The foot of ``p`` on the line through two points."""
    (x1, y1), (x2, y2) = line
    n = math.dist(*line)
    ux, uy = (x2 - x1) / n, (y2 - y1) / n
    t = (p[0] - x1) * ux + (p[1] - y1) * uy
    return _r(x1 + t * ux), _r(y1 + t * uy)


def _in_line(a: tuple[str, Pathway], b: tuple[str, Pathway]) -> tuple[str, Pathway] | None:
    """Two sections of one straight tray that touch end to end as one, else None."""
    (ma, v), (mb, w) = a, b
    if ma and mb and ma != mb:
        return None
    if any(getattr(v, k) != getattr(w, k) for k in ("width_mm", "depth_mm", "elevation_mm",
                                                    "kind", "service", "carrier")):  # fmt: skip
        return None
    for i in (0, 1):
        for j in (0, 1):
            p, q, far, end = v.points[i], w.points[j], v.points[1 - i], w.points[1 - j]
            if math.dist(p, q) > _JOIN_MM or math.dist(_on_line(end, v.points), end) > 1.0:
                continue
            if (p[0] - far[0]) * (end[0] - q[0]) + (p[1] - far[1]) * (end[1] - q[1]) <= 0:
                continue
            pts = (far, end) if i else (end, far)
            return ma or mb, replace(v if ma or not mb else replace(v, name=w.name), points=pts)
    return None


def _story_of(space):
    """The story a space is on, through whatever holds it; None when it is on none."""
    import ifcopenshell.util.element as ue

    seen = 0
    while space is not None and seen < 64 and not space.is_a("IfcBuildingStorey"):
        space, seen = ue.get_container(space) or ue.get_aggregate(space), seen + 1
    return space if space is not None and space.is_a("IfcBuildingStorey") else None


def _find_space(f, space: str, story: str | None) -> tuple[str, str]:
    """The GlobalIds of the one space with this name, long name or GlobalId, and of its story."""
    found = [(s, _story_of(s)) for s in sorted(f.by_type("IfcSpace"), key=lambda s: s.id())]
    if story is not None:
        found = [(s, at) for s, at in found if at and story in (at.Name, at.GlobalId)]

    def said(s, at) -> str:
        text = " ".join(dict.fromkeys(v for v in (s.Name, s.LongName) if v)) or "no name"
        return f"{text} (on {at.Name or 'a story with no name'})" if at else f"{text} (on no story)"

    hits = [(s, at) for s, at in found if space in (s.Name, s.LongName, s.GlobalId)]
    if len(hits) > 1:
        each = "; ".join(f"{said(s, at)}: {s.GlobalId}" for s, at in hits[:_LISTED])
        raise IfcReadError(f"{len(hits)} spaces are named “{space}”. Pass a story, or one "
                           f"space's GlobalId. {each}.")  # fmt: skip
    where = f" on story “{story}”" if story is not None else ""
    if not hits:
        names = "; ".join(sorted(said(s, at) for s, at in found)[:_LISTED])
        more = f"; and {len(found) - _LISTED} more" if len(found) > _LISTED else ""
        raise IfcReadError(f"No space is named “{space}”{where}. " + (
            f"The model has {names}{more}." if names else
            "The model has no spaces there: read the story, then crop it to an outline "
            "(Layout.crop)."))  # fmt: skip
    s, at = hits[0]
    if at is None:
        raise IfcReadError(f"Space “{space}” is on no story, so its floor can't be read.")
    return s.GlobalId, at.GlobalId


def site_from_ifc(path: str | Path, *, story: str | None = None, space: str | None = None,
                  kinds: dict[str, str] | None = None, racks: bool | str = False,
                  uses: dict[str, str] | None = None) -> Layout:  # fmt: skip
    """An architect's or MEP model on disk as a site ``Layout`` (``site_layout``), with
    shapes of every kind read (``read_ifc(kernel=True)``) and, with ``racks``, its cabinets.

    Parameters
    ----------
    path
        The IFC file. It is only read, never written.
    story
        The story's name or GlobalId; the first by default, or the one ``space`` is on.
    space
        One room to read out of the building, by its name, long name or GlobalId, wherever it
        is: the rest is cropped away (``Layout.crop``), and the room keeps its place in the
        building.
    kinds
        A space's name or long name to its kind (``spaces.floor.SPACE_KINDS``).
    racks
        Whether to read the cabinets and racks too, or a pattern for their names or types.
    uses
        A space's name or long name to its use (a slug of ``data/room_uses.toml``), where its
        name says something else or nothing.

    Returns
    -------
    Layout
        The story, or the one room.

    Raises
    ------
    IfcReadError
        The file cannot be read, or has no such story or space, or several spaces of that name.
    """
    from .read import _open, from_ifc

    f = _open(path)
    key, level = (None, story) if space is None else _find_space(f, space, story)
    model = from_ifc(f, story=level, kernel=True)
    site = site_layout(model, kinds=kinds, racks=racks, uses=uses)
    site.building = _named(path, model, _sha256(path))
    if space is None or key is None:
        return site
    room = next((s for s in site.spaces if s.source_id == f"ifc:{key}"), None)
    if room is None:
        raise IfcReadError(f"Space “{space}” has no shape to crop to, or is a shaft.")
    hall = site.crop(room, name="" if space == key else space)
    called = f.by_guid(key).LongName or room.name if space == key else space
    hall.building = replace(site.building, room=called, room_id=key)
    return hall


@dataclass(frozen=True, slots=True)
class ModelRoom:
    """A room that a building model has: its ``name`` and ``long_name`` there, its GlobalId, and its
    story's name and GlobalId. Revit writes a room's number as its name and its name as the long
    name; other tools write a kind of room there."""

    name: str
    long_name: str
    room_id: str
    story: str
    story_id: str

    @property
    def label(self) -> str:
        """Its name and its long name, for a list to choose from."""
        said = " ".join(dict.fromkeys(v for v in (self.name, self.long_name) if v))
        return said or self.room_id


def rooms_in(path: str | Path) -> list[ModelRoom]:
    """The rooms a building model has, to choose one for ``site_from_ifc`` to read.

    Only names are read, and no shapes, so a large model takes little longer than opening it.

    Parameters
    ----------
    path
        The IFC file. It is only read, never written.

    Returns
    -------
    list[ModelRoom]
        Each room that is on a story, lowest story first and then by name. Pass its ``room_id``
        as ``space``: two rooms can have the same name.

    Raises
    ------
    IfcReadError
        The file cannot be read.
    """
    from .read import _open

    f = _open(path)
    spaces = sorted(f.by_type("IfcSpace"), key=lambda s: s.id())
    found = [(at.Elevation or 0.0, ModelRoom(s.Name or "", s.LongName or "", s.GlobalId,
                                             at.Name or "", at.GlobalId))
             for s in spaces if (at := _story_of(s)) is not None]  # fmt: skip
    return [r for _, r in sorted(found, key=lambda x: (x[0], x[1].story, _spoken(x[1].label)))]


def _spoken(name: str) -> list[tuple[str, int]]:
    """A name to sort by: its numbers count as numbers, so that Hall 2 comes before Hall 10."""
    return [(word.casefold(), int(n or 0)) for word, n in re.findall(r"(\D*)(\d*)", name)]


def _sha256(path: str | Path) -> str:
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _named(path: str | Path, model: IfcModel, sha256: str) -> BuildingRoom:
    """The story of a file a model was read from, as a layout names it."""
    from ..spaces.floor import BuildingRoom

    return BuildingRoom(Path(path).name, sha256, model.story,
                        model.story_key.removeprefix("ifc:"))  # fmt: skip


def read_again(path: str | Path, layout: Layout) -> Layout:
    """The room a layout was planned in, read from a newer model of its building.

    Parameters
    ----------
    path
        The newer IFC file. It is only read, never written.
    layout
        The layout, planned in a room or on a whole story that ``site_from_ifc`` read.

    Returns
    -------
    Layout
        The empty room as the newer model has it. It is found by its id in the model, or by its
        name when the file was exported with new ids.

    Raises
    ------
    IfcReadError
        The layout wasn't planned in a building model, the file can't be read, or it has no such
        room. The message lists the rooms there are.
    """
    from .beside import _room
    from .read import _open

    at, room = layout.building, _room(layout)
    room_id = at.room_id if at else room.source_id[4:] if room else ""
    name = at.room if at else room.name if room else ""
    f = _open(path)
    if room_id or name:
        if any(s.GlobalId == room_id for s in f.by_type("IfcSpace")):
            return site_from_ifc(path, space=room_id)
        try:
            return site_from_ifc(path, space=name)
        except IfcReadError as e:
            raise IfcReadError(f"{Path(path).name} doesn't have {name}, where this layout was "
                               f"planned. {e}") from None  # fmt: skip
    if at is None:
        raise IfcReadError("This layout wasn't planned in a building model.")
    ids = {s.GlobalId for s in f.by_type("IfcBuildingStorey")}
    return site_from_ifc(path, story=at.story_id if at.story_id in ids else at.story)


def _numbered(floors: list[Layout]) -> None:
    """Gives a building's floors, lowest first, their levels: 1 for the ground floor, as its name
    says. When no name does, as in a file with only upper floors, a floor's own number counts, and
    without one the floor nearest the project's zero is the ground floor."""
    names = [lay.floor.name for lay in floors]
    at_zero = min(range(len(floors)), key=lambda i: abs(floors[i].floor.elevation_mm))
    named = (i for p in _GROUND for i, n in enumerate(names) if re.search(p, n, re.I))
    numbered = (i + 1 - int(m[2]) for i, n in enumerate(names)
                if (m := re.search(r"\b(level|floor|l) ?0*([1-9]\d?)\b", n, re.I)))  # fmt: skip
    ground = next(named, next(numbered, at_zero))
    for i, lay in enumerate(floors):
        lay.floor.level = i - ground + 1


def building_from_ifc(path: str | Path, *, kinds: dict[str, str] | None = None,
                      uses: dict[str, str] | None = None,
                      racks: bool | str = False) -> list[Layout]:  # fmt: skip
    """Every floor of an architect's model, each a site ``Layout`` as ``site_from_ifc`` reads
    it, with its ``level`` numbered from 1 at the ground floor. A story with no rooms, such as a
    roof or a steel elevation, is left out.

    Parameters
    ----------
    path
        The IFC file. It is only read, never written.
    kinds
        A space's name or long name to its kind (``spaces.floor.SPACE_KINDS``).
    uses
        A space's name or long name to its use (a slug of ``data/room_uses.toml``), where its
        name says something else or nothing.
    racks
        Whether to read the cabinets and racks too, or a pattern for their names or types.

    Returns
    -------
    list[Layout]
        The floors, the lowest first, one building after another. A floor whose name another
        building's also has takes its building's name before it.

    Raises
    ------
    IfcReadError
        The file cannot be read, or no story in it has rooms.
    """
    return [lay for lay, _ in floors_from_ifc(path, kinds=kinds, uses=uses, racks=racks)]


def floors_from_ifc(path: str | Path, *, kinds: dict[str, str] | None = None,
                    uses: dict[str, str] | None = None,
                    racks: bool | str = False) -> list[tuple[Layout, IfcModel]]:  # fmt: skip
    """The floors ``building_from_ifc`` gives, each with the model of its story, to read more of
    it from: its furniture (``ifc.furniture``) or its walls' fire ratings (``ifc.fire``).

    Parameters
    ----------
    path
        The IFC file. It is only read, never written.
    kinds
        A space's name or long name to its kind (``spaces.floor.SPACE_KINDS``).
    uses
        A space's name or long name to its use (a slug of ``data/room_uses.toml``).
    racks
        Whether to read the cabinets and racks too, or a pattern for their names or types.

    Returns
    -------
    list[tuple[Layout, IfcModel]]
        Each floor and its model, in the order of ``building_from_ifc``.

    Raises
    ------
    IfcReadError
        The file cannot be read, or no story in it has rooms.
    """
    import ifcopenshell.util.element as ue

    from .read import _open, _Reader

    f, sha256 = _open(path), _sha256(path)
    held = {at.id() for s in f.by_type("IfcSpace") if (at := _story_of(s)) is not None}
    buildings: dict[int, tuple[str, list[tuple[Layout, IfcModel]]]] = {}
    above: dict[int, Any] = {}
    for story in sorted(f.by_type("IfcBuildingStorey"), key=lambda s: s.id()):
        if story.id() not in held:
            continue
        model = _Reader(f, story.GlobalId, True, above).model()
        lay = site_layout(model, kinds=kinds, racks=racks, uses=uses, name=story.Name or "")
        if not lay.spaces:
            continue
        lay.building = _named(path, model, sha256)
        whole = ue.get_aggregate(story)
        key, name = (whole.id(), whole.Name or "") if whole is not None else (0, "")
        buildings.setdefault(key, (name, []))[1].append((lay, model))
    if not buildings:
        raise IfcReadError("No story in the file has rooms (IfcSpace). Ask for an export with "
                           "rooms, or read one story with site_from_ifc.")  # fmt: skip
    out: list[tuple[Layout, IfcModel]] = []
    names = [lay.floor.name for _, floors in buildings.values() for lay, _ in floors]
    for name, floors in buildings.values():
        floors.sort(key=lambda f: f[0].floor.elevation_mm)
        _numbered([lay for lay, _ in floors])
        for lay, _ in floors:
            if name and names.count(lay.floor.name) > 1:
                lay.floor.name = lay.name = f"{name}, {lay.floor.name}"
        out += floors
    return out
