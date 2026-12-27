"""Where a camera, an access point or a light can hang over a hall, and what holds it (#1155).

``Overhead`` knows everything a layout has at a height: cabinets, trays, busways and pipes, racking,
the roofs of closed aisles, columns, beams, ducts and sprinklers. ``place`` hangs a ``Body``, a
device's size and weight, with its underside at a height, or says what is in the way:

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pods import pod_plans
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> room = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=4000))
>>> room.pathways.append(Pathway("Tray 1", ((0, 3000), (9000, 3000)), 600, 2700))
>>> over = Overhead(room)
>>> camera = Body("camera", 150, 150, 150, 2.0)
>>> spot = over.place(camera, (2000, 1000), 2600)
>>> spot.on, spot.rod_mm
('structure', 1250.0)
>>> over.why_not(camera, (2000, 3000), 2600)
'Tray 1'

From the building it hangs on two rods with a strut between them, which ``drop`` gives as a
``supports.frames.Frame`` to check and count, so the way up has to be clear as well as the place.
Inside a closed aisle it is fixed to the aisle's roof, and no rod goes through the roof.

``check_drops`` works out what every rod and anchor holds:

>>> frame = drop("C1", camera, spot)
>>> [m.name for m in frame.members], len(frame.hangers)
(['tier-1'], 2)
>>> check_drops([("C1", camera, spot)])
[]

A sprinkler keeps the clear distance of ``spaces.hall.Heights`` below it and all around it: the
fire protection engineer decides what may stand nearer.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from ...geometry.plan import Box, Point, bounding_box, boxes_overlap, grow_box, inside
from ...precision import EPS
from ...problems import Problem
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout
from ...spaces.hall import Heights, top_mm
from ...spaces.keys import rack_name
from ...supports.checks import Load, analyze
from ...supports.frames import Frame, Tier, trapeze
from ...supports.racking import tube
from .rules import RuleError

__all__ = ["Body", "Overhead", "Solid", "Spot", "check_drops", "drop"]

CLEAR_MM = 100.0  # the least room beside a device and its rods, to reach the nuts
STRUT_MM = 41.3  # the strut a device is fixed under
ROOF_MM = 50.0  # how thick a closed aisle's roof is taken to be
ON_THE_FLOOR = ("door", "working-space", "reserved")  # kept clear for people, up to a height


@dataclass(frozen=True, slots=True)
class Body:
    """What hangs: its ``name``, its size in plan and up, and its weight with its bracket."""

    name: str
    width_mm: float
    depth_mm: float
    height_mm: float
    weight_kg: float

    def __post_init__(self) -> None:
        if min(self.width_mm, self.depth_mm, self.height_mm) <= 0 or self.weight_kg < 0:
            raise RuleError(f"{self.name}: give its size, and a weight of 0 or more.")

    def box(self, at: Point) -> Box:
        """The box it covers in plan when its middle is ``at``."""
        x, y = at
        w, d = self.width_mm / 2, self.depth_mm / 2
        return x - w, y - d, x + w, y + d


@dataclass(frozen=True, slots=True)
class Solid:
    """Something over the floor: what it is, its ``box_mm`` in plan and the heights it fills."""

    name: str
    box_mm: Box
    low_mm: float
    high_mm: float


@dataclass(frozen=True, slots=True)
class Spot:
    """A place a device hangs: its middle in plan ``at`` and the height of its underside,
    ``z_mm``. It hangs ``on`` the building's ``structure``, by rods ``rod_mm`` long, or on the
    ``roof`` of the closed aisle named ``under``, with no rods."""

    at: Point
    z_mm: float
    on: str = "structure"
    rod_mm: float = 0.0
    under: str = ""


@dataclass
class Overhead:
    """What a ``layout`` has over its floor. ``clear_mm`` is the room kept beside a device and its
    rods. Devices already placed are ``taken``, and ``hang`` adds to them."""

    layout: Layout
    clear_mm: float = CLEAR_MM
    solids: list[Solid] = field(init=False)
    roofs: list[Solid] = field(init=False)
    beams: list[Solid] = field(init=False)
    taken: list[Solid] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.clear_mm < 0:
            raise RuleError("The room beside a device can't be negative.")
        self.roofs = _roofs(self.layout)
        self.solids = [*_solids(self.layout), *self.roofs]
        self.ceiling_mm = float(self.layout.floor.ceiling_mm)
        self.beams = [_keepout(k, self.ceiling_mm, 0.0) for k in self.layout.floor.keepouts
                      if k.kind == "beam"]  # fmt: skip

    def why_not(self, body: Body, at: Point, z_mm: float) -> str:
        """What keeps a device from hanging at a place.

        Parameters
        ----------
        body
            The device.
        at
            Its middle in plan.
        z_mm
            The height of its underside.

        Returns
        -------
        str
            The name of the first thing in the way; empty when nothing is.
        """
        box = grow_box(body.box(at), self.clear_mm)
        corners = [(box[i], box[j]) for i in (0, 2) for j in (1, 3)]
        if not all(inside(c, self.layout.floor.outline) for c in corners):
            return "the wall"
        roof = self._roof(at, z_mm)
        # Under a roof only the device takes room; if not, its rods take the way up as well.
        high = roof.low_mm if roof else self._top(at, z_mm)
        if z_mm + body.height_mm + STRUT_MM > high + EPS:
            return roof.name if roof else "the ceiling"
        return next((s.name for s in (*self.solids, *self.taken)
                     if s.low_mm < high - EPS and s.high_mm > z_mm + EPS
                     and boxes_overlap(s.box_mm, box)), "")  # fmt: skip

    def place(self, body: Body, at: Point, z_mm: float) -> Spot | None:
        """A device's place, with what holds it there.

        Parameters
        ----------
        body
            The device.
        at
            Its middle in plan.
        z_mm
            The height of its underside.

        Returns
        -------
        Spot | None
            The place, or None when something is in the way (``why_not`` says what).
        """
        if self.why_not(body, at, z_mm):
            return None
        roof = self._roof(at, z_mm)
        if roof:
            return Spot(at, z_mm, "roof", under=roof.name)
        return Spot(at, z_mm, rod_mm=round(self._top(at, z_mm) - z_mm - body.height_mm, 1))

    def hang(self, body: Body, spot: Spot) -> None:
        """Take a place, so that nothing else hangs there.

        Parameters
        ----------
        body
            The device.
        spot
            Its place, from ``place``.
        """
        high = self.ceiling_mm if spot.on == "structure" else spot.z_mm + body.height_mm
        self.taken.append(Solid(body.name, body.box(spot.at), spot.z_mm, high))

    def _top(self, at: Point, z_mm: float) -> float:
        """What the rods hang from: the underside of the beam over a place, or the ceiling."""
        return min((b.low_mm for b in self.beams if b.low_mm > z_mm and _over(b, at)),
                   default=self.ceiling_mm)  # fmt: skip

    def _roof(self, at: Point, z_mm: float) -> Solid | None:
        """The lowest roof of a closed aisle over a place."""
        over = [r for r in self.roofs if r.low_mm > z_mm and _over(r, at)]
        return min(over, key=lambda r: r.low_mm, default=None)


def _over(s: Solid, at: Point) -> bool:
    x0, y0, x1, y1 = s.box_mm
    return x0 <= at[0] <= x1 and y0 <= at[1] <= y1


def _roofs(layout: Layout) -> list[Solid]:
    out = []
    for c in closures(layout):
        if c.containment.roof:
            z = c.containment.top_mm(layout)
            out.append(Solid(f"the roof of {c.label}", c.box_mm, z, z + ROOF_MM))
    return out


def _solids(layout: Layout) -> list[Solid]:
    out = [Solid(rack_name(layout, r), r.box_mm, 0.0, top_mm(r)) for r in layout.racks]
    out += [Solid(w.name, b, w.elevation_mm, w.elevation_mm + w.depth_mm)
            for w in layout.pathways for b in w.boxes()]  # fmt: skip
    out += [Solid(s.name, s.box_mm, s.elevation_mm, s.elevation_mm + s.height_mm)
            for s in layout.service_runs]  # fmt: skip
    for c in closures(layout):
        high = c.containment.top_mm(layout)
        out += [Solid(name, box, 0.0, high) for box, name in c.barriers()]
    for r in layout.racking:
        half, beam = tube(r.post).side_mm / 2, tube(r.beam).side_mm
        out += [Solid(r.label((x, y)), (x - half, y - half, x + half, y + half), 0.0,
                      r.levels_mm[-1]) for x, y in r.posts]  # fmt: skip
        lines = [(f"a beam of {r.name}", a, b, z) for a, b, z in r.beams]
        lines += [(f"a joist of {r.name}", j.start, j.end, z) for j in r.joists
                  for z in r.levels_mm]  # fmt: skip
        out += [Solid(name, grow_box(bounding_box((a, b)), beam / 2), z - beam, z)
                for name, a, b, z in lines]  # fmt: skip
    keep = (layout.heights or Heights()).below_sprinkler_mm
    return out + [_keepout(k, float(layout.floor.ceiling_mm), keep) for k in layout.floor.keepouts
                  if k.kind not in ON_THE_FLOOR or k.z_max_mm is not None]  # fmt: skip


def _keepout(k: Keepout, ceiling_mm: float, sprinkler_mm: float) -> Solid:
    box, high = bounding_box(k.outline), ceiling_mm if k.z_max_mm is None else k.z_max_mm
    if k.kind == "sprinkler":
        return Solid(k.name, grow_box(box, sprinkler_mm), k.z_min_mm - sprinkler_mm, high)
    return Solid(k.name, box, k.z_min_mm, high)


def drop(name: str, body: Body, spot: Spot, *, anchor: str = "beam-clamp",
         size: str = "3/8") -> Frame | None:  # fmt: skip
    """The strut and two rods that hold a device from the building.

    Parameters
    ----------
    name
        The frame's name.
    body
        The device.
    spot
        Its place.
    anchor
        What holds the rods to the structure (``supports.strut.anchors``).
    size
        The rods' size, in inches.

    Returns
    -------
    Frame | None
        The frame, centered on the device; None for one on a closed aisle's roof.
    """
    if spot.on != "structure":
        return None
    top = spot.z_mm + body.height_mm
    return trapeze(name, [Tier(top + STRUT_MM, body.width_mm)], top + spot.rod_mm, size=size,
                   anchor=anchor)  # fmt: skip


def check_drops(hung: Iterable[tuple[str, Body, Spot]], *,
                anchor: str = "beam-clamp") -> list[Problem]:  # fmt: skip
    """What is wrong with the supports of the devices hung.

    Parameters
    ----------
    hung
        Each device's name, the device and its place.
    anchor
        What holds the rods to the structure.

    Returns
    -------
    list[Problem]
        Each strut, rod, nut or anchor over its rating (``supports.checks``).
    """
    out: list[Problem] = []
    seen: dict[tuple[Body, float], Sequence[Problem]] = {}
    for name, body, spot in hung:
        frame = drop(name, body, spot, anchor=anchor)
        if frame is None:
            continue
        key = body, spot.rod_mm
        if key not in seen:
            m = frame.members[0]
            a = (m.length_mm - body.width_mm) / 2
            load = Load(m.name, body.weight_kg, a, a + body.width_mm)
            seen[key] = analyze(frame, [load]).problems
        out += [Problem(p.kind, f"{name}: {p.message}", (name,), p.severity) for p in seen[key]]
    return out
