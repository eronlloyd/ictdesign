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
Inside a closed aisle it is fixed to the aisle's roof, and no rod goes through the roof. A camera is
held by one rigid pole instead (``Body.hold``, ``supports.poles``), since a trapeze lets it sway.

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

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from ...geometry.plan import Box, Point, bounding_box, boxes_overlap, grow_box, inside
from ...precision import EPS
from ...problems import Problem
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout, PlacedRack
from ...spaces.hall import Heights, top_mm
from ...spaces.keys import rack_name
from ...supports.checks import Load, analyze, check_anchors
from ...supports.frames import OVERHANG_MM, Frame, Tier, trapeze
from ...supports.makers_grids import Hung as HungLoad
from ...supports.poles import choose, why_none
from ...supports.racking import tube
from ...supports.strut import anchor_for
from .open_floor import _corridors
from .rules import RuleError
from .walks import _merged, _stands, _whole

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ...av.display import Image

__all__ = ["Body", "Overhead", "Solid", "Spot", "blocked_place", "cable_problems", "check_drops",
           "display_body", "drop", "drop_loads", "hung_key", "nearest_rack", "open_points",
           "stations"]  # fmt: skip

CLEAR_MM = 100.0  # the least room beside a device and its rods, to reach the nuts
DEVICE_MM = 250.0  # a device whose size its type does not give
STRUT_MM = 41.3  # the strut a device is fixed under
ROOF_MM = 50.0  # how thick a closed aisle's roof is taken to be
BESIDE_MM = 200.0  # a person's middle comes no nearer than this to a cabinet
_ALONG_MM = 9000.0  # how far apart the places tried along a corridor are
_NUDGES = [(0.0, 0.0), *((x * m, y * m) for m in (300.0, 600.0, 900.0)
                        for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1)))]  # fmt: skip
_ON_THE_FLOOR = ("door", "working-space", "reserved")  # kept clear for people, up to a height


@dataclass(frozen=True, slots=True)
class Body:
    """What hangs: its ``name``, its size in plan and up, and its weight with its bracket. ``hold``
    is what holds it from the building: ``strut`` on two rods, or one ``pole``."""

    name: str
    width_mm: float
    depth_mm: float
    height_mm: float
    weight_kg: float
    hold: str = "strut"

    def __post_init__(self) -> None:
        if self.hold not in ("strut", "pole"):
            raise RuleError(f"{self.name}: it is held by a strut or a pole, not by {self.hold}.")
        if min(self.width_mm, self.depth_mm, self.height_mm) <= 0 or self.weight_kg < 0:
            raise RuleError(f"{self.name}: give its size, and a weight of 0 or more.")

    @property
    def long_mm(self) -> float:
        """Its longer side, which its strut runs along."""
        return max(self.width_mm, self.depth_mm)

    def box(self, at: Point) -> Box:
        """The box it covers in plan when its middle is ``at``."""
        x, y = at
        w, d = self.width_mm / 2, self.depth_mm / 2
        return x - w, y - d, x + w, y + d

    def held_box(self, at: Point) -> Box:
        """The box it covers with its strut, which reaches past both ends of its longer side. A
        pole takes no more room than its device."""
        x0, y0, x1, y1 = self.box(at)
        if self.hold == "pole":
            return x0, y0, x1, y1
        if self.width_mm >= self.depth_mm:
            return x0 - OVERHANG_MM, y0, x1 + OVERHANG_MM, y1
        return x0, y0 - OVERHANG_MM, x1, y1 + OVERHANG_MM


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
    ``z_mm``. It hangs ``on`` the building's ``structure``, by rods or a pole ``rod_mm`` long, or
    on the ``roof`` of the closed aisle named ``under``, with no rods."""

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
        self.solids = [*solids_over(self.layout), *self.roofs]
        self.ceiling_mm = float(self.layout.floor.ceiling_mm)
        self.beams = [_keepout(k, box, self.ceiling_mm, 0.0)
                      for k in self.layout.floor.keepouts if k.kind == "beam"
                      for box in _stands(k)]  # fmt: skip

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
        roof = self._roof(at, z_mm)
        box = grow_box(body.box(at) if roof else body.held_box(at), self.clear_mm)
        corners = [(box[i], box[j]) for i in (0, 2) for j in (1, 3)]
        if not all(inside(c, self.layout.floor.outline) for c in corners):
            return "the wall"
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

    def near(self, body: Body, at: Point, z_mm: float) -> Spot | None:
        """The nearest clear place to one asked for, up to 900 mm away along either axis.

        Parameters
        ----------
        body
            The device.
        at
            Where its middle would be best.
        z_mm
            The height of its underside.

        Returns
        -------
        Spot | None
            The place, or None when there is none.
        """
        tries = (self.place(body, (round(at[0] + i, 1), round(at[1] + j, 1)), z_mm)
                 for i, j in _NUDGES)  # fmt: skip
        return next((s for s in tries if s), None)

    def under_roof(self, body: Body, at: Point, z_mm: float) -> float:
        """The height asked for, or as high as a closed aisle's roof over the place lets it be.

        Parameters
        ----------
        body
            The device.
        at
            Its middle in plan.
        z_mm
            The height asked for its underside.

        Returns
        -------
        float
            The height of its underside.
        """
        return min([z_mm, *(r.low_mm - STRUT_MM - body.height_mm for r in self.roofs
                            if _over(r, at))])  # fmt: skip

    def hang(self, body: Body, spot: Spot) -> None:
        """Take a place, so that nothing else hangs there.

        Parameters
        ----------
        body
            The device.
        spot
            Its place, from ``place``.
        """
        if spot.on == "structure":
            taken = Solid(body.name, body.held_box(spot.at), spot.z_mm, self.ceiling_mm)
        else:
            taken = Solid(body.name, body.box(spot.at), spot.z_mm, spot.z_mm + body.height_mm)
        self.taken.append(taken)

    def keep_clear_of_devices(self) -> None:
        """Take the places of the devices the layout has at a height already."""
        for d in self.layout.devices:
            if d.height_mm:
                box = Body(d.tag, DEVICE_MM, DEVICE_MM, 1.0, 0.0).box((d.x_mm, d.y_mm))
                self.taken.append(Solid(d.tag, box, d.height_mm, self.ceiling_mm))

    def _top(self, at: Point, z_mm: float) -> float:
        """What the rods hang from: the underside of the beam over a place, or the ceiling."""
        return min((b.low_mm for b in self.beams if b.low_mm > z_mm and _over(b, at)),
                   default=self.ceiling_mm)  # fmt: skip

    def _roof(self, at: Point, z_mm: float) -> Solid | None:
        """The lowest roof of a closed aisle over a place."""
        over = [r for r in self.roofs if r.low_mm > z_mm and _over(r, at)]
        return min(over, key=lambda r: r.low_mm, default=None)


def hung_key(kind: str, name: str) -> str:
    """The id of a device over a hall, the same in its drawings, models and bills: the one that
    ``spaces.keys`` gives it in the layout, where a light is a keepout.

    Parameters
    ----------
    kind
        ``camera``, ``access-point`` or ``light``.
    name
        The device's name.

    Returns
    -------
    str
        The id.

    Examples
    --------
    >>> hung_key("camera", "CAM-01"), hung_key("light", "L-01")
    ('served-device:CAM-01', 'keepout:L-01')
    """
    return f"{'keepout' if kind == 'light' else 'served-device'}:{name}"


def blocked_place(name: str, why: str) -> Problem:
    """The problem of a device that hangs where something else is.

    Parameters
    ----------
    name
        The device's name.
    why
        What is in the way, as ``Overhead.why_not`` says.
    """
    return Problem("device-blocked", f"{name}: {why} is in the way where it hangs.", (name,))


def open_points(layout: Layout, grid_mm: float) -> Iterator[Point]:
    """The middle of each square of floor a person can stand on.

    Parameters
    ----------
    layout
        The hall.
    grid_mm
        The side of a square.

    Yields
    ------
    tuple[float, float]
        The places, west to east and north to south.
    """
    x0, y0, x1, y1 = layout.floor.bounds
    solid = _merged(_whole(r.box_mm) for r in layout.racks)
    solid += [b for k in layout.floor.keepouts
              if k.on_floor and k.kind not in ("door", "working-space", "reserved")
              for b in _stands(k)]  # fmt: skip
    solid = [grow_box(b, BESIDE_MM) for b in solid]
    for j in range(math.ceil((y1 - y0) / grid_mm)):
        for i in range(math.ceil((x1 - x0) / grid_mm)):
            q = x0 + (i + 0.5) * grid_mm, y0 + (j + 0.5) * grid_mm
            if inside(q, layout.floor.outline) and not any(
                    a <= q[0] <= c and b <= q[1] <= d for a, b, c, d in solid):  # fmt: skip
                yield q


def stations(layout: Layout) -> list[Point]:
    """Where a device over the floor may do well: the ends of every aisle, inside and just outside,
    and along the corridors and the walls.

    Parameters
    ----------
    layout
        The hall.

    Returns
    -------
    list[tuple[float, float]]
        The places, some of which may have something in the way.
    """
    out: list[Point] = []

    def along(box: Box, ends: Sequence[float]) -> None:
        x0, y0, x1, y1 = box
        k = 0 if x1 - x0 >= y1 - y0 else 1
        lo, hi = box[k], box[k + 2]
        mid = (box[1 - k] + box[3 - k]) / 2
        n = max(1, math.ceil((hi - lo) / _ALONG_MM))
        for v in [lo + e for e in ends] + [hi - e for e in ends] + [
                lo + (hi - lo) * i / n for i in range(1, n)]:  # fmt: skip
            out.append((v, mid) if k == 0 else (mid, v))

    for *_, box in layout.aisles():
        along(box, (-600.0, 400.0))
    room = _whole(layout.floor.bounds, out=False)
    x0, y0, x1, y1 = room
    boxes = [r.box_mm for r in layout.racks]
    if not boxes:
        return [(x, y) for x in (x0 + 400, (x0 + x1) / 2, x1 - 400)
                for y in (y0 + 400, (y0 + y1) / 2, y1 - 400)]  # fmt: skip
    a, b = min(r[0] for r in boxes), min(r[1] for r in boxes)
    c, d = max(r[2] for r in boxes), max(r[3] for r in boxes)
    strips = [(x0, y0, a, y1), (c, y0, x1, y1), (x0, y0, x1, b), (x0, d, x1, y1)]
    for box in [*strips, *_corridors(layout, room, 6000)]:
        if min(box[2] - box[0], box[3] - box[1]) >= 600:
            along(box, (400.0,))
    return list(dict.fromkeys(out))


def central_rack(layout: Layout, names: Iterable[str], spots: Sequence[Spot]
                 ) -> tuple[str, tuple[float, ...]]:  # fmt: skip
    """The one rack so named with the least cable to every spot, each on its own way as
    ``nearest_rack`` has it, and how long each cable is.

    Parameters
    ----------
    layout
        The hall.
    names
        The racks it may be, ``*`` standing for any letters.
    spots
        The devices' places.

    Returns
    -------
    tuple[str, tuple[float, ...]]
        The rack's name and each cable's length in meters; an empty name when none is so named.
    """
    tray, names = _top_tray(layout), tuple(names)
    best: tuple[str, tuple[float, ...]] = "", ()
    for r in layout.racks:
        name = rack_name(layout, r)
        if any(fnmatchcase(name, n) for n in names):
            long = tuple(_cable_m(r, s, tray) for s in spots)
            if not best[0] or sum(long) < sum(best[1]):
                best = name, long
    return best


def _top_tray(layout: Layout) -> float:
    return max((w.elevation_mm for w in layout.pathways if w.kind == "overhead"),
               default=layout.floor.ceiling_mm)  # fmt: skip


def _cable_m(r: PlacedRack, spot: Spot, tray_mm: float) -> float:
    a, b, c, d = r.box_mm
    flat = abs((a + c) / 2 - spot.at[0]) + abs((b + d) / 2 - spot.at[1])
    return round((flat + abs(tray_mm - spot.z_mm) + max(tray_mm, top_mm(r))) / 1000, 1)


def nearest_rack(layout: Layout, names: Iterable[str], spot: Spot) -> tuple[str, float]:
    """The nearest rack so named, and how long a cable to the foot of it is: up to the highest tray,
    along the trays square to the walls, and down.

    Parameters
    ----------
    layout
        The hall.
    names
        The racks it may go to, ``*`` standing for any letters.
    spot
        The device's place.

    Returns
    -------
    tuple[str, float]
        The rack's name and the cable's length in meters; an empty name when none is so named.
    """
    tray = _top_tray(layout)
    best = "", 0.0
    for r in layout.racks:
        name = rack_name(layout, r)
        if not any(fnmatchcase(name, n) for n in names):
            continue
        long = _cable_m(r, spot, tray)
        if not best[0] or long < best[1]:
            best = name, long
    return best


def cable_problems(kind: str, name: str, names: Sequence[str], rack: str, cable_m: float,
                   most_m: float) -> list[Problem]:  # fmt: skip
    """What is wrong with a device's cable: no rack to go to, or one too far away.

    Parameters
    ----------
    kind
        The problem's kind.
    name
        The device.
    names
        The racks it may go to; nothing is asked when there are none.
    rack, cable_m
        What ``nearest_rack`` found.
    most_m
        The longest the cable may be.

    Returns
    -------
    list[Problem]
        One problem, or none.
    """
    if not names:
        return []
    if not rack:
        return [Problem(kind, f"{name}: no rack is named {' or '.join(names)}.", (name,))]
    if cable_m <= most_m:
        return []
    return [Problem(kind, f"{name}: its cable to {rack} is {cable_m:g} m long; the most is "
                    f"{most_m:g} m.", (name,))]  # fmt: skip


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


def solids_over(layout: Layout) -> list[Solid]:
    """Everything that fills some of a layout's room: its cabinets, trays, services, closed aisles
    and racking, and what the floor's keepouts say hangs there."""
    out = [Solid(rack_name(layout, r), r.box_mm, 0.0, top_mm(r)) for r in layout.racks]
    out += [Solid(w.name, b, w.elevation_mm, w.elevation_mm + w.depth_mm)
            for w in layout.unstacked().pathways for b in w.boxes()]  # fmt: skip
    out += [Solid(s.name, s.box_mm, s.elevation_mm, s.elevation_mm + s.height_mm)
            for s in layout.service_runs]  # fmt: skip
    out += [Solid(b.name, b.box_mm, b.elevation_mm, b.elevation_mm + b.height_mm)
            for b in layout.tap_boxes]  # fmt: skip
    out += [Solid(f.name, f.box_mm, f.elevation_mm, f.elevation_mm + f.height_mm)
            for f in layout.service_fittings]  # fmt: skip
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
    return out + [_keepout(k, box, float(layout.floor.ceiling_mm), keep)
                  for k in layout.floor.keepouts
                  if k.kind not in _ON_THE_FLOOR or k.z_max_mm is not None
                  for box in _stands(k)]  # fmt: skip


def _keepout(k: Keepout, box: Box, ceiling_mm: float, sprinkler_mm: float) -> Solid:
    high = ceiling_mm if k.z_max_mm is None else k.z_max_mm
    if k.kind == "sprinkler":
        return Solid(k.name, grow_box(box, sprinkler_mm), k.z_min_mm - sprinkler_mm, high)
    return Solid(k.name, box, k.z_min_mm, high)


def drop(name: str, body: Body, spot: Spot, *, anchor: str = "",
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
        What holds the rods to the structure (``supports.strut.anchors``); a beam clamp when left
        out.
    size
        The rods' size, in inches.

    Returns
    -------
    Frame | None
        The frame, centered on the device and along its longer side; None for one on a closed
        aisle's roof or on a pole.
    """
    if spot.on != "structure" or body.hold == "pole":
        return None
    top = spot.z_mm + body.height_mm
    return trapeze(name, [Tier(top + STRUT_MM, body.long_mm)], top + spot.rod_mm, size=size,
                   anchor=anchor or anchor_for())  # fmt: skip


def display_body(name: str, image: Image, weight_kg: float, *, depth_mm: float = 100.0,
                 bezel_mm: float = 15.0, along: str = "x",
                 hold: str = "strut") -> Body:  # fmt: skip
    """A display that hangs from the building, to ``place`` and ``drop`` like any device: a screen
    over a control room's desks, or at the end of a row.

    >>> from ictdesign.av.display import Image
    >>> screen = display_body("Status 1", Image.from_diagonal(diagonal_in=55), 25)
    >>> round(screen.width_mm), round(screen.height_mm)
    (1248, 715)

    Parameters
    ----------
    name
        The display's name.
    image
        Its picture's size (``av.display.Image``).
    weight_kg
        Its weight with its mount, from the maker's sheets. Nothing is assumed.
    depth_mm
        How deep it is with its mount.
    bezel_mm
        Its frame past each side of the picture.
    along
        The way its picture runs in plan, ``x`` or ``y``.
    hold
        ``strut`` on two rods, or one ``pole`` (``supports.poles``).

    Returns
    -------
    Body
        The display.
    """
    if along not in ("x", "y"):
        raise RuleError(f"{name}: a display runs along x or y, not {along}.")
    wide, high = (v + 2 * bezel_mm for v in (image.width_mm, image.height_mm))
    plan = (wide, depth_mm) if along == "x" else (depth_mm, wide)
    return Body(name, *plan, high, weight_kg, hold)


def drop_loads(hung: Iterable[tuple[str, Body, Spot]]) -> list[HungLoad]:
    """What the devices hung put on the structure above, or on a ceiling grid under it.

    Parameters
    ----------
    hung
        Each device's name, the device and its place.

    Returns
    -------
    list[supports.makers_grids.Hung]
        A point for each rod, with its share of the device and of its strut, and one for each pole,
        with the pole's own weight at its shortest when its maker gives it. A device on a closed
        aisle's roof isn't among them: the roof stands on the cabinets.
    """
    out: list[HungLoad] = []
    for name, body, spot in hung:
        if spot.on != "structure":
            continue
        frame = drop(name, body, spot)
        if frame is None:
            pole = choose(spot.rod_mm, body.weight_kg)
            own = (pole.weight_kg or 0.0) if pole else 0.0
            out.append(HungLoad(name, spot.at, round(body.weight_kg + own, 1)))
            continue
        x, y = spot.at
        for a in analyze(frame, [_on_strut(frame, body)]).anchors:
            at = (x + a.x_mm, y) if body.width_mm >= body.depth_mm else (x, y + a.x_mm)
            out.append(HungLoad(f"{name} {a.name}", at, a.load_kg))
    return out


def _on_strut(frame: Frame, body: Body) -> Load:
    """A device's weight on the middle of its strut."""
    m = frame.members[0]
    a = (m.length_mm - body.long_mm) / 2
    return Load(m.name, body.weight_kg, a, a + body.long_mm)


def check_drops(hung: Iterable[tuple[str, Body, Spot]], *,
                anchor: str = "", above: str = "") -> list[Problem]:  # fmt: skip
    """What is wrong with the supports of the devices hung.

    Parameters
    ----------
    hung
        Each device's name, the device and its place.
    anchor
        What holds the rods to the structure; the usual one for ``above`` when left out.
    above
        What the rods hang from, ``Structure.above``.

    Returns
    -------
    list[Problem]
        Each strut, rod, nut or anchor over its rating (``supports.checks``), and each pole that
        is not made so long (``pole-length``) or does not hold its device (``pole-load``). An anchor
        that doesn't hold to what is above is one ``anchor-structure`` for them all.
    """
    out: list[Problem] = []
    seen: dict[tuple[Body, float], Sequence[Problem]] = {}
    held = anchor or anchor_for(above)
    wrong = ""  # the first rods whose anchor can't hold there
    for name, body, spot in hung:
        if body.hold == "pole" and spot.on == "structure":
            if why := why_none(spot.rod_mm, body.weight_kg):
                out.append(Problem(why[0], f"{name}: {why[1]}.", (name,)))
            continue
        frame = drop(name, body, spot, anchor=held)
        if frame is None:
            continue
        if above and not wrong and (bad := check_anchors(frame, above)):
            wrong = name
            out += [replace(p, message=p.message.replace(name, f"{name} and all like it", 1))
                    for p in bad]  # fmt: skip
        key = body, spot.rod_mm
        if key not in seen:
            seen[key] = analyze(frame, [_on_strut(frame, body)]).problems
        out += [Problem(p.kind, f"{name}: {p.message}", (name,), p.severity) for p in seen[key]]
    return out
