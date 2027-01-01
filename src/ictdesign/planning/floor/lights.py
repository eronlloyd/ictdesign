"""Lights over a hall: how many each aisle and corridor needs, where they hang and how bright it
gets (#1155).

``LightNeeds`` says how bright it has to be and what one light gives, and is the ``[lights]``
table of a hall's file. ``place_lights`` gives every aisle and corridor a line of lights, evenly
spaced and as few as reach the level, then works out what each place gets from all of them:

>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> room = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=4000))
>>> for y, way, row in ((1200, "south", "A"), (3500, "north", "B")):
...     group = RackGroup(row, row)
...     room.racks += [PlacedRack(cabinet, 1800 + 600 * i, y, way, group) for i in range(8)]
>>> lit = place_lights(room, LightNeeds(lux=300, face_lux=100))
>>> aisle = lit.lanes[0]
>>> aisle.name, aisle.count, aisle.lux >= 300, aisle.face_lux >= 100
('aisle A to B', 1, True, True)

The level is worked out point by point, 1 m above the floor unless ``at_mm`` says otherwise: a light
is a row of small sources, each brightest straight down and dimmer by the cosine of the angle away
from it (a plain diffuser), and cabinets, trays, columns and shut doors cast shadows. Nothing is
added for light thrown back by the ceiling, the floor and the cabinets, so a real room is a little
brighter. A maker's photometric file and the lighting designer's own calculation decide.

What a light gives, draws, measures and weighs comes from a row of ``data/light_fixtures.toml``,
facts from makers' public documents that need validation (pending):

>>> [(k.slug, k.light_lm, k.draw_w) for k in light_types()]
[('strip-4ft-4300', 4292, 29.8), ('strip-4ft-5900', 5944, 44.4), ('slot-4ft-3400', 3400, 34)]
>>> LightNeeds(type="slot-4ft-3400", weight_kg=3).light.weight_kg
3

No level here is a standard's: put in the one your project works to.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from functools import cache

from ... import data
from ...draw import Drawing, Meta, Rect, Style, Text, text_width
from ...draw.drawing import text_box
from ...geometry.plan import Box, Point, bounding_box, boxes_overlap, rect
from ...precision import EPS, fmt
from ...problems import Problem
from ...spaces.containment import closures
from ...spaces.floor import Keepout, Layout
from .hang import Body, Overhead, Spot, blocked_place, check_drops, hung_key, open_points
from .open_floor import _corridors
from .outline import along_inner_walls, inside_parts, outside, slanted
from .rules import RuleError
from .walks import _merged, _whole

__all__ = [
    "HungLight",
    "LightNeeds",
    "LightPlan",
    "LightType",
    "LitLane",
    "add_lights",
    "check_lights",
    "light_type",
    "light_types",
    "place_lights",
]

GRID_MM = 1000.0  # how fine the floor is looked at
STEP_MM = 600.0  # how far apart the places looked at along a lane are
PART_MM = 300.0  # a light is worked out in parts no longer than this
FAR_MM = 12000.0  # a light farther away than this adds too little to count
FACE_MM = 10.0  # how far in front of a cabinet its face is looked at
_OPEN = "the open floor"  # what a light that is in no line is up for
_COARSE_MM = 1200.0  # the steps a slanted wall is followed in: about a light's own length
_NARROW_MM = 600.0  # no lane is narrower
LAYER = "lighting"


@dataclass(frozen=True, slots=True)
class LightType:
    """A light: the ``light_lm`` lumens that leave it for ``draw_w`` watts, its size with the lens
    on, and its ``weight_kg``."""

    slug: str
    name: str
    light_lm: float
    draw_w: float
    length_mm: float
    width_mm: float
    deep_mm: float
    weight_kg: float
    source: str = ""


@cache
def light_types() -> tuple[LightType, ...]:
    """Every light in ``data/light_fixtures.toml``."""
    return tuple(LightType(**r) for r in data.rows("light_fixtures", "light"))


def light_type(slug: str) -> LightType:
    """The light with a slug.

    Parameters
    ----------
    slug
        Such as ``strip-4ft-5900``.

    Raises
    ------
    RuleError
        There is none.
    """
    for k in light_types():
        if k.slug == slug:
            return k
    raise RuleError(f"lights: no light is called {slug!r}; "
                    f"there are {', '.join(k.slug for k in light_types())}.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class LightNeeds:
    """How bright the hall must be and what lights it.

    ``lux`` is the average level on a flat surface ``at_mm`` above the floor, down the middle of
    each aisle and corridor, and ``face_lux`` the average on the cabinets' fronts and rears at
    that height, 0 for not asked. Nowhere on the open floor may be under ``least_pct`` of ``lux``.
    The light is a ``type`` of ``data/light_fixtures.toml``, and ``light_lm``, ``draw_w``,
    ``length_mm``, ``width_mm``, ``deep_mm`` and ``weight_kg`` are your own figures in place of the
    row's (``light`` has them all). ``kept_pct`` of its light is left between cleanings, and its
    underside is at ``height_mm``. Lines side by side are no farther apart than ``apart_mm``.
    """

    lux: float = 500.0
    face_lux: float = 200.0
    at_mm: float = 1000.0
    least_pct: float = 40.0
    type: str = "strip-4ft-5900"
    light_lm: float | None = None
    draw_w: float | None = None
    kept_pct: float = 80.0
    height_mm: float = 2600.0
    length_mm: float | None = None
    width_mm: float | None = None
    deep_mm: float | None = None
    weight_kg: float | None = None
    apart_mm: float = 3000.0
    anchor: str = ""

    def __post_init__(self) -> None:
        k = self.light
        sizes = (k.light_lm, k.length_mm, k.width_mm, k.deep_mm)
        least = min(self.face_lux, k.draw_w, k.weight_kg)
        if min(self.lux, self.apart_mm, *sizes) <= 0 or least < 0:
            raise RuleError("lights: lux, light_lm, apart_mm and a light's length, width and depth "
                            "are over 0, and nothing is under.")  # fmt: skip
        if not 0 < self.kept_pct <= 100 or not 0 <= self.least_pct <= 100:
            raise RuleError("lights: kept_pct is over 0 and up to 100, and least_pct is 0 to 100.")
        if self.height_mm <= self.at_mm:
            raise RuleError("lights: height_mm is over at_mm, where the level is taken.")

    @property
    def light(self) -> LightType:
        """The light: its type's row, with the figures given here in place of the row's."""
        own = {k: v for k in ("light_lm", "draw_w", "length_mm", "width_mm", "deep_mm", "weight_kg")
               if (v := getattr(self, k)) is not None}  # fmt: skip
        return replace(light_type(self.type), **own)

    def body(self, along_x: bool = True) -> Body:
        """What hangs.

        Parameters
        ----------
        along_x
            Whether its length runs west to east on the plan.
        """
        k = self.light
        w, d = (k.length_mm, k.width_mm) if along_x else (k.width_mm, k.length_mm)
        return Body("light", w, d, k.deep_mm, k.weight_kg)


@dataclass(frozen=True, slots=True)
class HungLight:
    """A light in its place, and whether its length runs ``along_x``."""

    name: str
    spot: Spot
    along_x: bool
    lane: str


@dataclass(frozen=True, slots=True)
class LitLane:
    """An aisle or a corridor: its ``name``, its extent, how many lights hang along it, the average
    ``lux`` down its middle, the ``least_lux`` there, and the average on the cabinets' faces along
    it (``face_lux``, None when it has none)."""

    name: str
    box_mm: Box
    count: int
    lux: float
    least_lux: float
    face_lux: float | None


@dataclass(frozen=True, slots=True)
class LightPlan:
    """The ``lights`` over a hall, how bright each of its ``lanes`` is, the level at each place on
    the open floor (``levels``: x, y and lux) and the ``problems``. ``layout`` is the hall with the
    lights among its keepouts, so that nothing hung later takes their place."""

    layout: Layout
    needs: LightNeeds
    lights: tuple[HungLight, ...]
    lanes: tuple[LitLane, ...]
    levels: tuple[tuple[float, float, float], ...]
    problems: tuple[Problem, ...]

    @property
    def draw_w(self) -> float:
        """What all the lights draw."""
        return round(len(self.lights) * self.needs.light.draw_w, 1)

    def on_faces(self, faces: Iterable[tuple[Point, float, float | None]]
                 ) -> list[float]:  # fmt: skip
        """The light on people's faces, or on anything else upright.

        Parameters
        ----------
        faces
            Where each one is in plan, its height in mm, and the way it looks in degrees, 0 east
            and 90 north, or None for one that looks straight up.

        Returns
        -------
        list[float]
            The level on each in lux, straight from the lights.
        """
        ours = {e.name for e in self.lights}
        floor = self.layout.floor
        bare = replace(self.layout, floor=replace(
            floor, keepouts=[k for k in floor.keepouts if k.name not in ours]))  # fmt: skip
        faces = list(faces)
        low = min((z for _, z, _ in faces), default=self.needs.at_mm)
        shade = _Shade(Overhead(bare), self.needs, low)
        lamps = [_Lamp(self.needs, e.spot, e.along_x, shade) for e in self.lights]
        out = []
        for (x, y), z, look in faces:
            a = math.radians(look or 0)
            way = None if look is None else (math.cos(a), -math.sin(a))
            out.append(round(sum(m.lux(x, y, z, way) for m in lamps), 1))
        return out


class _Shade:
    """What casts shadows, as boxes with a bottom and a top."""

    def __init__(self, over: Overhead, needs: LightNeeds, at_mm: float | None = None):
        at = needs.at_mm if at_mm is None else at_mm
        by_height: dict[tuple[float, float], list[Box]] = {}
        shut = [bounding_box((a, b)) for c in closures(over.layout) if c.containment.doors
                for a, b, _ in c.ends()]  # fmt: skip
        solids = [(s.low_mm, s.high_mm, s.box_mm) for s in over.solids]
        solids += [(0.0, over.ceiling_mm, b) for b in shut]
        for low, high, box in solids:
            if low < needs.height_mm - EPS and high > at + EPS:
                by_height.setdefault((low, high), []).append(box)
        self.boxes = [(*b, low, high) for (low, high), of in by_height.items()
                      for b in _merged(iter({_whole(b) for b in of}))]  # fmt: skip

    def near(self, at: Point) -> list[tuple[float, ...]]:
        """The boxes a light at a place may reach."""
        x, y = at
        return [b for b in self.boxes if b[0] < x + FAR_MM and b[2] > x - FAR_MM
                and b[1] < y + FAR_MM and b[3] > y - FAR_MM]  # fmt: skip


def _dark(boxes: Iterable[tuple[float, ...]], a: tuple[float, float, float],
          b: tuple[float, float, float]) -> bool:  # fmt: skip
    """Whether a box stands between two places."""
    ax, ay, az = a
    dx, dy, dz = b[0] - ax, b[1] - ay, b[2] - az
    for x0, y0, x1, y1, z0, z1 in boxes:
        s, t = 0.0, 1.0
        for p, v, lo, hi in ((ax, dx, x0, x1), (ay, dy, y0, y1), (az, dz, z0, z1)):
            if abs(v) < EPS:
                if not lo < p < hi:
                    s = 2.0
                    break
                continue
            i, j = (lo - p) / v, (hi - p) / v
            s, t = max(s, min(i, j)), min(t, max(i, j))
            if s >= t:
                break
        if s < t - EPS:
            return True
    return False


class _Lamp:
    """A light as small sources, with what may shade it."""

    def __init__(self, needs: LightNeeds, spot: Spot, along_x: bool, shade: _Shade):
        light = needs.light
        n = max(1, math.ceil(light.length_mm / PART_MM))
        off = [light.length_mm * ((i + 0.5) / n - 0.5) for i in range(n)]
        x, y = spot.at
        self.at, self.near = spot.at, shade.near(spot.at)
        self.parts = [(x + v, y, spot.z_mm) if along_x else (x, y + v, spot.z_mm) for v in off]
        # A diffuser sends lumens / pi candela straight down; lux counts meters.
        self.candela = light.light_lm * needs.kept_pct / 100 / math.pi / n * 1e6

    def lux(self, x: float, y: float, z: float, facing: Point | None = None) -> float:
        """What a flat surface gets, or an upright one that looks along ``facing``."""
        if abs(x - self.at[0]) > FAR_MM or abs(y - self.at[1]) > FAR_MM:
            return 0.0
        out = 0.0
        for px, py, pz in self.parts:
            dx, dy, dz = px - x, py - y, pz - z
            meets = dz if facing is None else dx * facing[0] + dy * facing[1]
            if meets <= 0 or dz <= 0 or _dark(self.near, (px, py, pz), (x, y, z)):
                continue
            out += self.candela * dz * meets / (dx * dx + dy * dy + dz * dz) ** 2
        return out


@dataclass(frozen=True, slots=True)
class _Lane:
    name: str
    box: Box
    faces: bool

    @property
    def k(self) -> int:
        """The axis it runs along: 0 for x and 1 for y."""
        x0, y0, x1, y1 = self.box
        return 0 if x1 - x0 >= y1 - y0 else 1

    def at(self, along: float, across: float) -> Point:
        """A place in it, as shares of its length and its width."""
        x0, y0, x1, y1 = self.box
        s, t = (along, across) if self.k == 0 else (across, along)
        return x0 + (x1 - x0) * s, y0 + (y1 - y0) * t

    @property
    def long_mm(self) -> float:
        return self.box[self.k + 2] - self.box[self.k]

    @property
    def wide_mm(self) -> float:
        return self.box[3 - self.k] - self.box[1 - self.k]

    def middle(self) -> list[Point]:
        """Places down its middle."""
        n = max(1, math.ceil(self.long_mm / STEP_MM))
        return [self.at((i + 0.5) / n, 0.5) for i in range(n)]

    def sides(self) -> list[tuple[Point, Point]]:
        """Places in front of the cabinets along it, and the way each face looks."""
        if not self.faces:
            return []
        n, off = max(1, math.ceil(self.long_mm / STEP_MM)), FACE_MM / self.wide_mm
        return [(self.at((i + 0.5) / n, off if way > 0 else 1 - off),
                 (0.0, way) if self.k == 0 else (way, 0.0))
                for i in range(n) for way in (1.0, -1.0)]  # fmt: skip


def _lanes(layout: Layout) -> list[_Lane]:
    """Every aisle, the corridors between groups of cabinets and the floor around them."""
    room = _whole(layout.floor.bounds, out=False)
    x0, y0, x1, y1 = room
    boxes = [r.box_mm for r in layout.racks]
    if not boxes:
        return [_Lane("the floor", room, False)]
    out = [_Lane(f"aisle {a} to {b}", box, True) for a, b, _, _, box in layout.aisles()]
    a, b = min(r[0] for r in boxes), min(r[1] for r in boxes)
    c, d = max(r[2] for r in boxes), max(r[3] for r in boxes)
    around = [("the north side", (x0, y0, x1, b)), ("the south side", (x0, d, x1, y1)),
              ("the west side", (x0, b, a, d)), ("the east side", (c, b, x1, d))]  # fmt: skip
    between = [(max(p, a), max(q, b), min(r, c), min(s, d))
               for p, q, r, s in _corridors(layout, room, math.inf)]  # fmt: skip
    around += [(f"corridor {n}", box) for n, box in enumerate(dict.fromkeys(between), 1)]
    if gone := outside(layout.floor.outline, step_mm=_COARSE_MM):
        around += [(f"the inner {side} side", box)
                   for side, _, box in along_inner_walls(
                       gone, room, boxes, slanted(layout.floor.outline))]  # fmt: skip
        around = [(name, part) for name, box in around for part in inside_parts(
            box, gone, 0 if box[2] - box[0] > box[3] - box[1] else 1)]  # fmt: skip
    for name, box in around:
        if min(box[2] - box[0], box[3] - box[1]) < _NARROW_MM or any(
                e.faces and _shares(e.box, box) > 0.5 for e in out):  # fmt: skip
            continue
        out.append(_Lane(name, box, False))
    return out


def _shares(a: Box, b: Box) -> float:
    """How much of box ``b`` box ``a`` covers."""
    if not boxes_overlap(a, b):
        return 0.0
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h / ((b[2] - b[0]) * (b[3] - b[1]))


def _mean(of: Sequence[float]) -> float:
    return sum(of) / len(of) if of else 0.0


def place_lights(layout: Layout, needs: LightNeeds | None = None) -> LightPlan:
    """The lights over a hall: a line of them along every aisle and corridor, evenly spaced and as
    few as reach the level, then one at a time where the open floor is still too dark.

    Parameters
    ----------
    layout
        The hall as it is to be built: its aisles closed and its racking up.
    needs
        How bright it must be; the usual when left out.

    Returns
    -------
    LightPlan
        The lights, with a problem for each lane and each part of the floor under the level, and for
        a support over its rating.
    """
    needs = needs or LightNeeds()
    over = Overhead(layout)
    over.keep_clear_of_devices()
    shade = _Shade(over, needs)
    lanes = _lanes(layout)
    lamps: list[_Lamp] = []
    hung: list[tuple[Spot, bool, str]] = []

    def hang(spot: Spot, along_x: bool, lane: str) -> None:
        over.hang(needs.body(along_x), spot)
        hung.append((spot, along_x, lane))
        lamps.append(_Lamp(needs, spot, along_x, shade))

    # The corridors first, since what they spill into the aisles saves lights there.
    for lane in sorted(lanes, key=lambda e: e.faces):
        for spot in _line(lane, needs, over, shade, lamps):
            hang(spot, lane.k == 0, lane.name)

    least = needs.lux * needs.least_pct / 100
    floor = {q: sum(m.lux(*q, needs.at_mm) for m in lamps) for q in open_points(layout, GRID_MM)}
    stuck: set[Point] = set()
    while True:
        dark = [q for q, e in floor.items() if e < least - EPS and q not in stuck]
        if not dark:
            break
        q = min(dark, key=lambda q: floor[q])
        body = needs.body()
        free = over.near(body, q, over.under_roof(body, q, needs.height_mm))
        if free is None:
            stuck.add(q)
            continue
        hang(free, True, _OPEN)
        before = floor[q]
        for p in floor:
            floor[p] += lamps[-1].lux(*p, needs.at_mm)
        if floor[q] <= before + EPS:
            stuck.add(q)  # a light can't reach it from the nearest place one can hang

    hung.sort(key=lambda h: (h[0].at[1], h[0].at[0]))
    lights = [HungLight(f"L-{n:03d}", *h) for n, h in enumerate(hung, 1)]
    return _judged(layout, needs, lights, lanes, lamps, floor, [])


def check_lights(layout: Layout, needs: LightNeeds, lights: Sequence[HungLight]) -> LightPlan:
    """What lights give from where they hang already, such as after the layout under them changed.

    Parameters
    ----------
    layout
        The hall, without the lights.
    needs
        How bright it must be.
    lights
        The lights. None is moved, added or taken away. Each counts for the aisle or corridor it
        hangs over now.

    Returns
    -------
    LightPlan
        The lights, with the problems ``place_lights`` gives, and one for each light with something
        in its place.
    """
    over = Overhead(layout)
    over.keep_clear_of_devices()
    shade, lanes = _Shade(over, needs), _lanes(layout)
    problems, now = list[Problem](), list[HungLight]()
    for e in lights:
        body = needs.body(e.along_x)
        if why := over.why_not(body, e.spot.at, e.spot.z_mm):
            problems.append(blocked_place(e.name, why))
        over.hang(body, e.spot)
        x, y = e.spot.at
        mine = [n.name for n in lanes if n.box[0] <= x <= n.box[2] and n.box[1] <= y <= n.box[3]]
        # Where an aisle and a corridor cross, a light stays with the one it was put up for.
        stays = e.lane == _OPEN or e.lane in mine
        now.append(e if stays else replace(e, lane=mine[0] if mine else _OPEN))
    lamps = [_Lamp(needs, e.spot, e.along_x, shade) for e in now]
    floor = {q: sum(m.lux(*q, needs.at_mm) for m in lamps) for q in open_points(layout, GRID_MM)}
    return _judged(layout, needs, now, lanes, lamps, floor, problems)


def _judged(layout: Layout, needs: LightNeeds, lights: Sequence[HungLight],
            lanes: Sequence[_Lane], lamps: Sequence[_Lamp], floor: dict[Point, float],
            problems: list[Problem]) -> LightPlan:  # fmt: skip
    """The plan for named lights in their places."""
    least = needs.lux * needs.least_pct / 100
    lit = []
    for lane in lanes:
        flat = [sum(m.lux(*q, needs.at_mm) for m in lamps) for q in lane.middle()]
        faces = [sum(m.lux(*q, needs.at_mm, way) for m in lamps) for q, way in lane.sides()]
        got = LitLane(lane.name, lane.box, sum(e.lane == lane.name for e in lights),
                      round(_mean(flat), 1), round(min(flat), 1),
                      round(_mean(faces), 1) if faces else None)  # fmt: skip
        lit.append(got)
        for asked, lux, where in ((needs.lux, got.lux, "down its middle"),
                                  (needs.face_lux, got.face_lux, "on its cabinets")):  # fmt: skip
            if lux is not None and lux < asked - EPS:
                problems.append(Problem(
                    "dim", f"{lane.name} gets {lux:.0f} lux {where} from {got.count} "
                    f"{'light' if got.count == 1 else 'lights'}; "
                    f"{asked:g} lux is asked for.", (lane.name,)))  # fmt: skip
    too_dark = [q for q, e in floor.items() if e < least - EPS]
    if too_dark:
        x, y = min(too_dark, key=lambda q: floor[q])
        share = 100 * len(too_dark) / len(floor)
        problems.append(Problem(
            "dark-floor", f"{fmt(share, 'share_pct')} of the open floor gets less than "
            f"{least:g} lux; the darkest place, {x / 1000:g} m east and {y / 1000:g} m south "
            f"of the plan's corner, gets {floor[x, y]:.0f}."))  # fmt: skip
    problems += check_drops([(e.name, needs.body(), e.spot) for e in lights], anchor=needs.anchor,
                            above=layout.floor.structure.above)  # fmt: skip
    keep = [Keepout(e.name, rect(*_corner(needs, e)), kind="lighting", z_min_mm=e.spot.z_mm,
                    z_max_mm=e.spot.z_mm + needs.light.deep_mm) for e in lights]  # fmt: skip
    out = replace(layout, floor=replace(layout.floor,
                                        keepouts=[*layout.floor.keepouts, *keep]))  # fmt: skip
    levels = tuple((*q, round(e, 1)) for q, e in floor.items())
    return LightPlan(out, needs, tuple(lights), tuple(lit), levels, tuple(problems))


def _corner(needs: LightNeeds, light: HungLight) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = needs.body(light.along_x).box(light.spot.at)
    return x0, y0, x1 - x0, y1 - y0


def _line(lane: _Lane, needs: LightNeeds, over: Overhead, shade: _Shade,
          lamps: Sequence[_Lamp]) -> list[Spot]:  # fmt: skip
    """The fewest lights, evenly spaced, that bring a lane to its level with those up already."""
    body = needs.body(lane.k == 0)
    lines = max(1, math.ceil(lane.wide_mm / needs.apart_mm))
    most = max(1, math.floor(lane.long_mm / (needs.light.length_mm + 2 * over.clear_mm)))
    middle, sides = lane.middle(), lane.sides()
    flat = [sum(m.lux(*q, needs.at_mm) for m in lamps) for q in middle]
    faces = [sum(m.lux(*q, needs.at_mm, way) for m in lamps) for q, way in sides]
    best: list[Spot] = []
    # One more line, side by side, where a full one is not enough.
    for beside, n in [(j, i) for j in (lines, lines + 1) for i in range(1, most + 1)]:
        spots, held = [], len(over.taken)
        for i in range(n):
            for j in range(beside):
                at = lane.at((i + 0.5) / n, (j + 0.5) / beside)
                spot = over.near(body, at, over.under_roof(body, at, needs.height_mm))
                if spot:
                    spots.append(spot)
                    over.hang(body, spot)  # so that the next one clears it
        del over.taken[held:]
        best = spots
        new = [_Lamp(needs, s, lane.k == 0, shade) for s in spots]
        level = _mean([e + sum(m.lux(*q, needs.at_mm) for m in new)
                       for q, e in zip(middle, flat, strict=True)])  # fmt: skip
        if level < needs.lux:
            continue
        if not sides or _mean([e + sum(m.lux(*q, needs.at_mm, way) for m in new)
                               for (q, way), e in zip(sides, faces, strict=True)]
                              ) >= needs.face_lux:  # fmt: skip
            break
    return best


def add_lights(d: Drawing, plan: LightPlan, *, levels: bool = True) -> Drawing:
    """Draw the lights on a hall's plan, with how bright the floor is.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it.
    plan
        The lights.
    levels
        Whether to shade the floor by its level.

    Returns
    -------
    Drawing
        The same drawing.
    """
    needs, half = plan.needs, GRID_MM / 2
    d.styles["light-level"] = Style(opacity=0.45)
    doors = [bounding_box(text_box(i)) for i, _, _ in d.walk()
             if isinstance(i, Text) and i.style == "door-label"]  # fmt: skip
    for x, y, lux in plan.levels if levels else ():
        dark = lux < needs.lux * needs.least_pct / 100 - EPS
        color = "#b91c1c" if dark else "#fde68a" if lux < needs.lux else "#facc15"
        d.add(Rect(x - half, y - half, GRID_MM, GRID_MM, fill=color, stroke=None,
                   style="light-level", layer="coverage", title=f"{lux:.0f} lux"))  # fmt: skip
    for e in plan.lights:
        x, y, w, h = _corner(needs, e)
        d.add(Rect(x, y, w, h, fill="#ffffff", stroke="#a16207", width=30, layer=LAYER,
                   title=f"{e.name}, {e.lane}",
                   meta=Meta.of(hung_key("light", e.name), "light")))  # fmt: skip
    for lane in plan.lanes:
        x, y = lane.box_mm[0] + 300, (lane.box_mm[1] + lane.box_mm[3]) / 2
        says = f"{lane.lux:.0f} lx"
        wide = text_width(says, 240)
        x += next((s for s in range(0, max(int(lane.box_mm[2] - x - wide), 1), 100)
                   if not any(boxes_overlap((x + s, y + 300, x + s + wide, y + 700), b)
                              for b in doors)), 0)  # fmt: skip
        d.add(Text(x, y + 500, says, 240, anchor="start", color="#854d0e",
                   halo="#ffffff", layer=LAYER))  # fmt: skip
    return d
