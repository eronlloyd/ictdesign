"""An architect's or MEP engineer's IFC model as the site a layout is planned on.

``to_layout`` reads back the files the library writes. A model from another tool says less:
it has rooms, columns, walls, ducts and, in an MEP model, the cable trays already there, but
none of the library's own property sets. ``site_layout(model)`` makes a ``Layout`` of what it
does say, so ``spaces.floor.pack`` and ``capacity`` place rows in the real rooms, clear of the
real columns, ``Layout.check`` tests a design against them, and ``planning.fit.drift`` compares
the rooms with a capacity plan:

* the floor: the outline of the story's largest floor slab, else the box around its spaces
  and keepouts; its elevation from the story, its ceiling the highest space's top;
* each ``IfcSpace`` as a ``Space``, its footprint from its shape, its kind from ``kinds`` (by
  name or long name) or guessed from its names (*Telecom*, *Electrical*, *Data hall*, ...),
  else ``other``;
* columns, walls, doors, beams, ducts, pipes, lights, sprinklers, electrical and cooling
  equipment as ``Keepout``\\s of their kind, with their height range above the floor (so a
  duct is overhead), and spaces or openings named as shafts as ``shaft`` keepouts;
* each existing ``IfcCableCarrierSegment`` as a ``Pathway`` along its long side, with its
  width, depth, underside elevation, carrier (from its predefined and object type) and service
  (power when it is in an electrical system).

Every space, keepout and pathway keeps its GlobalId as ``source_id`` (``spaces.keys``), so
its floor-plan ``Meta`` id and its GlobalId in an export are the architect's, and a room
renamed in the next issue of the model is still the same room.

Footprints come from the shapes ``ifc.read`` reads: an extrusion keeps its profile's outline
(an L-shaped room stays L-shaped); any other shape, or an extrusion that is not vertical,
gives the hull of its points. An element whose shape is its type's (a mapped item, as most
tools write a cabinet or a column family) takes its type's shape. ``site_from_ifc(path)``
reads the file with the geometry kernel on, so shapes of other kinds are read too.

What is not read: furniture and existing racks (a test fit plans its own), stories other than
the one asked for, and openings in walls.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from .model import Element, Geometry, IfcModel

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.floor import Layout

__all__ = ["KEEPOUT_CLASSES", "CARRIER_TYPES", "site_layout", "site_from_ifc"]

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

_WORDS = (("basket", "basket"), ("wire mesh", "basket"), ("solid", "solid"),
          ("channel", "channel"), ("runway", "runway"), ("ladder", "ladder"),
          ("conduit", "conduit"), ("trunking", "wireway"), ("wireway", "wireway"))  # fmt: skip

_KINDS = (("meet-me", "meet-me-room"), ("meet me", "meet-me-room"),
          ("entrance", "entrance-room"), ("telecom", "telecommunications-room"),
          ("equipment room", "equipment-room"), ("data hall", "computer-room"),
          ("computer", "computer-room"), ("server", "computer-room"), ("mda", "mda"),
          ("electrical", "electrical-room"), ("elec", "electrical-room"),
          ("mechanical", "mechanical-room"), ("mech", "mechanical-room"))  # fmt: skip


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


def _kind(e: Element, kinds: dict[str, str]) -> str:
    for name in (e.name, e.description):
        if name and name in kinds:
            return kinds[name]
    text = f" {e.name} {e.description} ".lower()
    if " tr " in text or text.strip().startswith("tr"):
        return "telecommunications-room"
    return next((kind for word, kind in _KINDS if word in text), "other")


def _carrier(e: Element) -> str:
    text = f"{e.object_type} {e.name}".lower()
    return next((c for w, c in _WORDS if w in text), CARRIER_TYPES.get(e.predefined, "ladder"))


def site_layout(model: IfcModel, *, kinds: dict[str, str] | None = None,
                name: str = "") -> Layout:  # fmt: skip
    """The site an architect's or MEP model describes, as a ``Layout`` with no racks: see the
    module's description. ``kinds`` maps a space's name or long name to its kind
    (``spaces.floor.SPACE_KINDS``)."""
    from ..spaces.floor import Floor, Keepout, Layout, Pathway, Space

    kinds = kinds or {}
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
        spaces.append(Space(_kind(e, kinds), e.name or e.description, s.outline,
                            floor_mm=s.bottom if s.bottom > 0 else 0.0,
                            ceiling_mm=None if s.top == ceiling else s.top,
                            source_id=e.key))  # fmt: skip
    for e, s in shafts:
        keepouts.append(Keepout(e.name or e.description or "Shaft", s.outline, "shaft",
                                source_id=e.key))  # fmt: skip
    slabs = []
    pathways: list[Pathway] = []
    used: set[str] = set()
    for e in model.elements:
        cls = e.ifc_class
        if cls == "IfcSlab" and e.predefined in ("FLOOR", "BASESLAB", ""):
            s = shape(e)
            if s:
                slabs.append(s)
            continue
        if cls == "IfcOpeningElement" and "shaft" in f"{e.name} {e.object_type}".lower():
            s = shape(e)
            if s:
                keepouts.append(Keepout(e.name or "Shaft", s.outline, "shaft", source_id=e.key))
            continue
        if cls == "IfcCableCarrierSegment":
            w = _pathway(e, shape(e), model, used)
            if w is not None:
                pathways.append(w)
            continue
        kind = KEEPOUT_CLASSES.get(cls)
        if kind is None:
            continue
        s = shape(e)
        if not s:
            continue
        bottom = s.bottom if s.bottom > 1.0 else 0.0
        top = None if s.top >= ceiling - 1.0 else s.top
        keepouts.append(Keepout(e.name or kind.capitalize(), s.outline, kind, bottom, top,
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
                  elevation_mm=model.elevation_mm)  # fmt: skip
    return Layout(floor, spaces, pathways=pathways, name=name or model.project)


def _area(ring) -> float:
    return (
        sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1], strict=True)) / 2
    )


def _pathway(e: Element, s: _Shape, model: IfcModel, used: set[str]):
    """A carrier segment as a straight pathway along the long side of its footprint."""
    from ..spaces.floor import Pathway

    if not s:
        return None
    cx, sx = e.x_axis
    ux, uy = cx, -sx  # the element's x axis in the layout frame (y south)
    along = [x * ux + y * uy for x, y in s.outline]
    across = [-x * uy + y * ux for x, y in s.outline]
    a0, a1, c0, c1 = min(along), max(along), min(across), max(across)
    if c1 - c0 > a1 - a0:  # modeled across its own x axis
        ux, uy = -uy, ux
        a0, a1, c0, c1 = -c1, -c0, a0, a1
    mid = (c0 + c1) / 2
    start = (_r(a0 * ux - mid * uy), _r(a0 * uy + mid * ux))
    end = (_r(a1 * ux - mid * uy), _r(a1 * uy + mid * ux))
    power = {sy.key for sy in model.systems if sy.predefined in ("ELECTRICAL", "POWERGENERATION")}
    service = "power" if power & set(e.systems) else "telecom"
    base = e.name or "Existing tray"
    name, n = base, 1
    while name in used:
        n += 1
        name = f"{base} ({n})"
    used.add(name)
    return Pathway(name, (start, end), width_mm=_r(c1 - c0), elevation_mm=s.bottom,
                   kind="overhead" if s.bottom > 0 else "underfloor", service=service,
                   depth_mm=_r(s.top - s.bottom), carrier=_carrier(e),
                   source_id=e.key)  # fmt: skip


def site_from_ifc(path: str | Path, *, story: str | None = None,
                  kinds: dict[str, str] | None = None) -> Layout:  # fmt: skip
    """An architect's or MEP model on disk as a site ``Layout`` (``site_layout``), with
    shapes of every kind read (``read_ifc(kernel=True)``)."""
    from .read import read_ifc

    return site_layout(read_ifc(path, story=story, kernel=True), kinds=kinds)
