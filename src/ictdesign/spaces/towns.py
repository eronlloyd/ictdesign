"""A fictional mid-Atlantic town to design outside plant in: a base map of street centerlines
and parcels laid out the way towns in the region grew.

``town`` lays it out in layers, oldest first:

* **The core**: a tight grid of streets turned off north, numbered streets one way and named
  streets the other, with ``Main St`` down the middle. Each block holds two rows of narrow
  rowhouse lots back to back, with an alley between them; some lots on ``Main St`` are shops.
* **The pike**: an old turnpike running diagonally through the grid and out of town on both
  sides, with storefronts along it in the core and larger commercial lots beyond it.
* **The rail line and the creek**: the railroad runs past the south of the core, with
  ``Railroad Ave`` and its industrial lots between the two; the creek meanders down the west
  side. Neither is routed along (``streets.ROUTED``); streets cross them on bridges and grade
  crossings.
* **The suburbs**: post-war pods off the core, each on a curving collector with loops and
  cul-de-sacs branching off it and wider single lots, pie-shaped around each cul-de-sac's
  bulb.

Lots are laid along each street in strips, at the street's right of way and as deep as their
use calls for, and a lot that would overlap another, a right of way, the rail line or the
creek is left out. The town is built out in that order, the core first and each suburban
street after the one before it, until it holds exactly ``parcels`` occupied lots; a share of
lots stays vacant, and suburban streets with no lots yet are left off. The central office
stands on a lot of its own on ``Main St``, near the middle of the core: parcel ``P-CO``, the
last of the site's parcels. The same ``seed`` always gives the same town.

>>> site = town(300, seed=1)
>>> len(site.parcels), site.parcels[-1].id, site.parcels[-1].street
(301, 'P-CO', 'Main St')
>>> sorted({s.kind for s in site.streets})
['alley', 'arterial', 'collector', 'creek', 'local', 'rail']

``check`` warns of a base map that lacks a layer of that pattern, as a bent grid does:

>>> check(town(1000))
[]
>>> from ictdesign.spaces.streets import neighborhood
>>> [p.refs[0] for p in check(neighborhood(100))]
['alleys', 'arterial', 'barrier', 'dead-ends', 'loops']
"""

from __future__ import annotations

import bisect
import itertools
import math
import random
from collections import defaultdict
from typing import TYPE_CHECKING

from ..data import rows
from ..precision import EPS
from ..problems import Problem
from .streets import ROUTED, Parcel, Street, StreetError

if TYPE_CHECKING:
    from .site import Site

__all__ = ["town", "check", "MAX_PARCELS", "ROWHOUSE_M", "SINGLE_M", "STOREFRONT_M",
           "PIKE_COMMERCIAL_M", "INDUSTRIAL_LOT_M"]  # fmt: skip

P = tuple[float, float]

# lot (width range, depth), m
MAX_PARCELS = 5000
"""The most parcels a town is laid out for."""


def _lot(slug: str) -> tuple[tuple[float, float], float]:
    row = next(r for r in rows("towns", "lot") if r["slug"] == slug)
    return (row["width_min_m"], row["width_max_m"]), row["depth_m"]


ROWHOUSE_M = _lot("rowhouse")
"""A core rowhouse lot: the range of its width along the street, and its depth, m
(``data/towns.toml``)."""
SINGLE_M = _lot("single")
"""A suburban single lot: the range of its width along the street, and its depth, m."""
STOREFRONT_M = _lot("storefront")
"""A storefront lot on the pike in the core: width range and depth, m."""
PIKE_COMMERCIAL_M = _lot("pike-commercial")
"""A commercial lot on the pike out of the core: width range and depth, m."""
INDUSTRIAL_LOT_M = _lot("industrial")
"""An industrial lot between Railroad Ave and the rail line: width range and depth, m."""

_HALF = {r["slug"]: r["half_m"] for r in rows("towns", "right_of_way")}  # half a right of way
_EAST_WEST = ("North St", "Church St", "High St", "Market St", "Union St", "Water St",
              "Mill St", "Queen St", "King St", "Bridge St", "Spring St")  # fmt: skip
_ORDINALS = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "10th", "11th",
             "12th", "13th")  # fmt: skip
_TREES = ("Alder", "Aspen", "Beech", "Birch", "Cedar", "Cherry", "Chestnut", "Dogwood", "Elm",
          "Hawthorn", "Hazel", "Hemlock", "Hickory", "Holly", "Juniper", "Larch", "Laurel",
          "Linden", "Magnolia", "Maple", "Myrtle", "Oak", "Pine", "Poplar", "Rowan",
          "Sassafras", "Spruce", "Sycamore", "Tulip", "Walnut", "Willow", "Yew")  # fmt: skip
_SPINES = ("Meadowbrook Rd", "Ridge Rd", "Valley Rd", "Orchard Rd", "Fairview Rd", "Hillside Rd",
           "Mill Rd", "Brookside Dr", "Forest Rd", "Greenbriar Rd", "Kingsley Rd", "Woodland Rd",
           "Springhouse Rd", "Lakeview Dr", "Glen Rd", "Crestview Rd")  # fmt: skip
_TOL = 0.002  # m: lots and rights of way that only touch don't overlap


# --- polylines -------------------------------------------------------------------------------


def _dense(pts: list[P], step: float = 10.0) -> list[P]:
    out = [pts[0]]
    for a, b in itertools.pairwise(pts):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n)
                for k in range(1, n + 1)]  # fmt: skip
    return out


def _chaikin(pts: list[P], rounds: int = 3) -> list[P]:
    """A polyline rounded into a smooth curve through its corners, ends kept."""
    for _ in range(rounds):
        out = [pts[0]]
        for a, b in itertools.pairwise(pts):
            out += [(0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]),
                    (0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1])]  # fmt: skip
        pts = [*out[:1], *out[2:-1], pts[-1]] if len(out) > 3 else [*out, pts[-1]]
    return pts


def _runs(pts: list[P]) -> list[float]:
    out = [0.0]
    for a, b in itertools.pairwise(pts):
        out.append(out[-1] + math.dist(a, b))
    return out


def _tangent(pts: list[P], i: int) -> P:
    a, b = pts[max(i - 1, 0)], pts[min(i + 1, len(pts) - 1)]
    n = math.dist(a, b) or 1.0
    return ((b[0] - a[0]) / n, (b[1] - a[1]) / n)


def _at(pts: list[P], runs: list[float], s: float) -> tuple[P, P]:
    """The point at run ``s`` along a polyline, and the unit direction there."""
    s = max(0.0, min(s, runs[-1]))
    i = max(0, min(len(runs) - 2, bisect.bisect_left(runs, s) - 1))
    a, b = pts[i], pts[i + 1]
    seg = runs[i + 1] - runs[i] or 1.0
    t = (s - runs[i]) / seg
    d = ((b[0] - a[0]) / seg, (b[1] - a[1]) / seg)
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), d


def _offset(p: P, d: P, side: int, by: float) -> P:
    # side +1 is to the right of the direction of travel (x east, y south: (-dy, dx))
    return (p[0] - side * d[1] * by, p[1] + side * d[0] * by)


def _walk(start: P, heading: float, length: float, rng: random.Random, *,
          turn_deg: float = 2.0, step: float = 10.0) -> list[P]:  # fmt: skip
    """A curving road: ``length`` m from ``start``, its heading wandering by up to
    ``turn_deg`` a step, smoothly."""
    pts, rate = [start], 0.0
    for _ in range(max(1, round(length / step))):
        rate = max(-turn_deg, min(turn_deg, rate + rng.uniform(-0.3, 0.3)))
        heading += math.radians(rate)
        x, y = pts[-1]
        pts.append((x + step * math.cos(heading), y + step * math.sin(heading)))
    return pts


# --- convex overlap --------------------------------------------------------------------------


def _hull(pts) -> list[P]:
    pts = sorted(set(pts))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[P] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[P] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _overlap(a: list[P], b: list[P]) -> bool:
    """Whether two convex polygons overlap by more than a touch (separating axes)."""
    for poly in (a, b):
        for p, q in zip(poly, poly[1:] + poly[:1], strict=True):
            nx, ny = q[1] - p[1], p[0] - q[0]
            n = math.hypot(nx, ny)
            if n == 0:
                continue
            nx, ny = nx / n, ny / n
            pa = [x * nx + y * ny for x, y in a]
            pb = [x * nx + y * ny for x, y in b]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= _TOL:
                return False
    return True


class _Index:
    """Convex shapes on a grid of cells, to find the ones near another quickly."""

    CELL = 60.0

    def __init__(self):
        self.shapes: list[tuple[list[P], str]] = []
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)

    def _cells(self, poly):
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        for i in range(math.floor(min(xs) / self.CELL), math.floor(max(xs) / self.CELL) + 1):
            for j in range(math.floor(min(ys) / self.CELL), math.floor(max(ys) / self.CELL) + 1):
                yield (i, j)

    def add(self, poly: list[P], owner: str = "") -> None:
        self.shapes.append((poly, owner))
        for c in self._cells(poly):
            self.cells[c].append(len(self.shapes) - 1)

    def hits(self, poly: list[P], skip: str = "") -> bool:
        seen = set()
        for c in self._cells(poly):
            for k in self.cells.get(c, ()):
                if k in seen:
                    continue
                seen.add(k)
                other, owner = self.shapes[k]
                if (not skip or owner != skip) and _overlap(poly, other):
                    return True
        return False


# --- the town --------------------------------------------------------------------------------


class _Segments:
    """Every road's pieces on a grid of cells, to tell how near a point comes to them."""

    CELL = 50.0

    def __init__(self):
        self.cells: dict[tuple[int, int], list[tuple[P, P, str]]] = defaultdict(list)

    def add(self, road: _Road) -> None:
        for a, b in zip(road.pts, road.pts[1:], strict=False):
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            for i in range(math.floor(x0 / self.CELL), math.floor(x1 / self.CELL) + 1):
                for j in range(math.floor(y0 / self.CELL), math.floor(y1 / self.CELL) + 1):
                    self.cells[i, j].append((a, b, road.name))

    def clear(self, pts: list[P], keep: set[str], within: float, *, after_m: float = 0.0,
              before_m: float = 0.0) -> bool:  # fmt: skip
        """Whether every point of ``pts`` but its first ``after_m`` and last ``before_m``
        keeps ``within`` m of every road but those in ``keep``."""
        run, reach = 0.0, math.ceil(within / self.CELL)
        total = sum(math.dist(a, b) for a, b in itertools.pairwise(pts))
        for k, p in enumerate(pts):
            if k:
                run += math.dist(pts[k - 1], p)
            if (after_m and run <= after_m) or (before_m and run >= total - before_m):
                continue
            ci, cj = math.floor(p[0] / self.CELL), math.floor(p[1] / self.CELL)
            for i in range(ci - reach, ci + reach + 1):
                for j in range(cj - reach, cj + reach + 1):
                    for a, b, name in self.cells.get((i, j), ()):
                        if name not in keep and _seg_dist(p, a, b) < within:
                            return False
        return True


class _Road:
    def __init__(self, name: str, pts: list[P], kind: str, parent: str = ""):
        self.name, self.pts, self.kind, self.parent = name, _dense(pts), kind, parent
        self.runs = _runs(self.pts)
        self.half = _HALF[kind]
        self.loop = False

    @property
    def length(self) -> float:
        return self.runs[-1]

    def rows(self) -> list[list[P]]:
        """Its right of way, a convex quad a piece."""
        out = []
        for a, b in zip(self.pts, self.pts[1:], strict=False):
            n = math.dist(a, b) or 1.0
            d = ((b[0] - a[0]) / n, (b[1] - a[1]) / n)
            out.append([_offset(a, d, 1, self.half), _offset(b, d, 1, self.half),
                        _offset(b, d, -1, self.half), _offset(a, d, -1, self.half)])  # fmt: skip
        return out

    def near(self, p: P, within: float) -> bool:
        return any(_seg_dist(p, a, b) < within
                   for a, b in zip(self.pts, self.pts[1:], strict=False))  # fmt: skip


def _seg_dist(p: P, a: P, b: P) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


class _Lot:
    def __init__(self, road: str, side: int, s: float, outline: list[P], use: str, stage: int):
        self.road, self.side, self.s, self.outline, self.use = road, side, s, outline, use
        self.stage = stage  # the order the town was built in
        self.hull = _hull(outline)


def _strip(road: _Road, side: int, s0: float, s1: float, widths: tuple[float, float],
           depth: float, rng: random.Random, use: str, stage: int) -> list[_Lot]:  # fmt: skip
    """Lots along one side of a road from run ``s0`` to ``s1``, fronting its right of way."""
    lo, hi = widths
    out: list[_Lot] = []
    s = s0
    while s1 - s >= lo:
        w = rng.uniform(lo, hi)
        if s1 - (s + w) < lo:
            w = s1 - s
        a, b = s, s + w
        inner = [k for k, r in enumerate(road.runs) if a < r < b]
        front, back = [], []
        for t in [a, *[road.runs[k] for k in inner], b]:
            p, d = _at(road.pts, road.runs, t)
            front.append(_offset(p, d, side, road.half))
            back.append(_offset(p, d, side, road.half + depth))
        s = b
        ok = all((q[0] - p[0]) * (f[0] - e[0]) + (q[1] - p[1]) * (f[1] - e[1]) > 0
                 for p, q, e, f in zip(back, back[1:], front, front[1:], strict=False))  # fmt: skip
        if not ok or math.dist(back[0], back[-1]) < 0.3 * w:
            continue  # the inside of a bend too tight for a lot this deep
        out.append(_Lot(road.name, side, (a + b) / 2, front + back[::-1], use, stage))
    return out


def _bulb(road: _Road, depth: float, rng: random.Random, stage: int) -> list[_Lot]:
    """Pie-shaped lots around a cul-de-sac's bulb, at the end of ``road``."""
    end, d = _at(road.pts, road.runs, road.length)
    radius = 15.0
    ahead = math.atan2(d[1], d[0])
    out = []
    span = math.radians(250)
    n = max(3, round(span * radius / 14))
    step = span / n
    for k in range(n):
        a0 = ahead - span / 2 + k * step
        a1 = a0 + step
        arc = [a0 + (a1 - a0) * j / 3 for j in range(4)]
        front = [(end[0] + radius * math.cos(t), end[1] + radius * math.sin(t)) for t in arc]
        back = [(end[0] + (radius + depth) * math.cos(t), end[1] + (radius + depth) * math.sin(t))
                for t in arc]  # fmt: skip
        side = 1 if (a0 + a1) / 2 > ahead else -1
        out.append(_Lot(road.name, side, road.length + radius * (k + 0.5) * step,
                        front + back[::-1], "residential", stage))  # fmt: skip
    rng.random()  # one draw a bulb, so later streets don't hang on its lot count
    return out


def _distinct(points) -> tuple[tuple[int, int], ...]:
    """The points, each one that repeats the one before it left out."""
    out: list[tuple[int, int]] = []
    for p in points:
        if not out or p != out[-1]:
            out.append(p)
    if len(out) > 2 and out[0] == out[-1]:
        out.pop()
    return tuple(out)


def town(parcels: int = 1000, *, seed: int = 0, vacant_pct: float = 6.0) -> Site:
    """A fictional mid-Atlantic town with exactly ``parcels`` occupied lots (see the module).

    Parameters
    ----------
    parcels
        How many lots to serve (the central office's lot comes on top).
    seed
        The seed of its own ``random.Random``.
    vacant_pct
        About how many of the lots built are left vacant, in percent.

    Returns
    -------
    Site
        The site: its ``streets`` (the rail line and creek among them, kinds ``rail`` and
        ``creek``), ``parcels`` and the ``CO`` building.

    Raises
    ------
    StreetError
        Fewer than one parcel or more than ``MAX_PARCELS``, a vacant share out of 0 to 50 %, or
        fewer parcels than the town's core has (about 250).
    """
    if not 1 <= parcels <= MAX_PARCELS or not 0 <= vacant_pct <= 50:
        raise StreetError(f"Give one parcel or more, at most {MAX_PARCELS}, and a vacant share "
                          "of 0 to 50 %.")  # fmt: skip
    for grow in range(12):
        got = _build(parcels, seed, vacant_pct, grow)
        if got is not None:
            return got
    raise StreetError(f"This layout can't make a town of {parcels} parcels: its core alone "
                      "has about 250. Ask for more, or try another seed.")  # fmt: skip


def _build(parcels: int, seed: int, vacant_pct: float, grow: int) -> Site | None:
    from .site import Site, SiteBuilding

    rng = random.Random(seed)
    core_lots = 0.45 * parcels
    blocks = max(2, round(core_lots / 36))
    cols = max(2, min(len(_ORDINALS) - 1, round(math.sqrt(blocks * 1.6))))
    rows = max(1, min(len(_EAST_WEST) - 1, math.ceil(blocks / cols)))
    turn = math.radians(rng.uniform(8, 22))  # the core grid, turned off north
    (lo, hi), depth = ROWHOUSE_M
    half = _HALF["local"]
    row_depth = 2 * (half + depth) + 2 * _HALF["alley"]
    xs = [0.0]
    for _ in range(cols):
        xs.append(xs[-1] + rng.uniform(100, 130))
    ys = [r * row_depth for r in range(rows + 1)]
    cx, cy = xs[-1] / 2, ys[-1] / 2
    xs, ys = [x - cx for x in xs], [y - cy for y in ys]
    west, east, north, south = xs[0], xs[-1], ys[0], ys[-1]

    roads: list[_Road] = []
    names = list(_EAST_WEST[: rows + 1])
    mid = rows // 2
    names[mid] = "Main St"
    for r in range(rows + 1):
        roads.append(_Road(names[r], [(west, ys[r]), (east, ys[r])],
                           "collector" if r == mid else "local"))  # fmt: skip
    for c in range(cols + 1):
        roads.append(_Road(f"{_ORDINALS[c]} St", [(xs[c], north), (xs[c], south)], "local"))
    for r in range(rows):
        roads.append(_Road(f"{names[r].removesuffix(' St')} Alley",
                           [(west, (ys[r] + ys[r + 1]) / 2), (east, (ys[r] + ys[r + 1]) / 2)],
                           "alley"))  # fmt: skip
    by = {r.name: r for r in roads}

    # the pike: in from the west-southwest, across the core, out to the northeast
    span = (east - west) / 2
    ctrl = [(west - span - 500, south * 0.4 + 120), (west - 80, south * 0.45),
            (rng.uniform(-0.15, 0.15) * span, rng.uniform(-0.1, 0.1) * (south - north)),
            (east * 0.55, north - 10), (east + 500, north - span - 300)]  # fmt: skip
    pike = _Road("Old Pike", _chaikin(ctrl), "arterial")
    rail_y = south + 60 + 2 * _HALF["local"] + INDUSTRIAL_LOT_M[1] + _HALF["rail"] + 6
    rail = _Road("Rail line", [(west - span - 900, rail_y + 12), (east + span + 900, rail_y - 12)],
                 "rail")  # fmt: skip
    yard = _Road("Railroad Ave", [(west - 40, south + 60), (east + 160, south + 60)], "local")
    creek_x = west - 140
    meander = [(creek_x + rng.uniform(-25, 25), north - 900 + k * 140) for k in range(9)]
    creek = _Road("Mill Creek", _chaikin([*meander, (creek_x - 30, rail_y + 60)]), "creek")
    roads += [pike, yard, rail, creek]
    by.update({r.name: r for r in (pike, yard, rail, creek)})
    # the numbered streets run south to Railroad Ave
    for c in range(cols + 1):
        roads.append(_Road(f"{_ORDINALS[c]} St#s", [(xs[c], south), (xs[c], south + 60)],
                           "local"))  # fmt: skip

    segs = _Segments()
    for road in roads:
        segs.add(road)

    # suburban pods on curving collectors, with loops and cul-de-sacs off them
    up = -math.pi / 2  # north: y runs south
    pods: list[tuple[tuple[float, float], float]] = []
    for c in range(1, cols, 2):  # north off every other numbered street, fanned
        pods.append((by[f"{_ORDINALS[c]} St"].pts[0], up + 0.5 * (c / cols - 0.5)))
    for r in range(0, rows + 1, 2):  # east and west off every other cross street
        pods.append((by[names[r]].pts[-1], 0.1 * (r - mid)))
        pods.append((by[names[r]].pts[0], math.pi - 0.1 * (r - mid)))
    for frac, aim in ((0.12, up + 0.6), (0.22, up - 0.7), (0.85, up - 0.5), (0.93, 0.3)):
        pods.append((pike.pts[round(frac * (len(pike.pts) - 1))], aim))  # off the pike
    pods.append((yard.pts[-1], 0.5))  # past Railroad Ave, over the tracks
    rng.shuffle(pods)
    loops = [f"{t} {k}" for k in ("Ln", "Dr", "Cir") for t in _TREES]
    courts = [f"{t} {k}" for k in ("Ct", "Pl", "Way") for t in _TREES]
    rng.shuffle(loops)
    rng.shuffle(courts)
    pod_roads: list[list[_Road]] = []
    for p, (start, heading) in enumerate(pods[: len(_SPINES)]):
        length = 420 * (1 + 0.3 * grow) * max(0.5, math.sqrt(parcels / 1000))
        pts = _walk(start, heading, length, rng, turn_deg=0.7)
        keep = {r.name for r in roads if r.near(start, 1)} | {"Mill Creek", "Rail line"}
        cut = next((k for k in range(1, len(pts))
                    if not segs.clear(pts[k - 1 : k + 1], keep, 40, after_m=60 if k < 7 else 0)),
                   None)  # fmt: skip
        pts = pts[:cut] if cut else pts
        if len(pts) < 8:
            pod_roads.append([])
            continue
        spine = _Road(_SPINES[p], pts, "collector")
        roads.append(spine)
        segs.add(spine)
        mine = [spine]
        s = 90.0
        while s < spine.length - 60:
            wide = False
            for side, at_s in ((1, s), (-1, s + 60)):  # the sides staggered
                if at_s > spine.length - 60:
                    break
                q, d = _at(spine.pts, spine.runs, at_s)
                aim = math.atan2(side * d[0], -side * d[1]) + math.radians(rng.uniform(-10, 10))
                loop = rng.random() < 0.4
                pool = loops if loop else courts
                if not pool:
                    break
                for reach in (rng.uniform(100, 170), 80.0):
                    if loop:
                        gap = 2 * (half + SINGLE_M[1]) + 6
                        q2, _ = _at(spine.pts, spine.runs, at_s + gap)
                        a = [q, (q[0] + reach * math.cos(aim), q[1] + reach * math.sin(aim))]
                        b = [(q2[0] + reach * math.cos(aim), q2[1] + reach * math.sin(aim)), q2]
                        mid_pt = ((a[1][0] + b[0][0]) / 2, (a[1][1] + b[0][1]) / 2)
                        top = (mid_pt[0] + gap / 2 * math.cos(aim),
                               mid_pt[1] + gap / 2 * math.sin(aim))  # fmt: skip
                        pts = _chaikin([*a, top, *b], 4)
                        pts = [q, *pts[1:-1], q2]
                    else:
                        bend = math.radians(rng.uniform(-20, 20))
                        mid_pt = (
                            q[0] + reach / 2 * math.cos(aim),
                            q[1] + reach / 2 * math.sin(aim),
                        )
                        end = (mid_pt[0] + reach / 2 * math.cos(aim + bend),
                               mid_pt[1] + reach / 2 * math.sin(aim + bend))  # fmt: skip
                        pts = [q, *_chaikin([q, mid_pt, end], 3)[1:]]
                    if segs.clear(
                        _dense(pts),
                        {spine.name},
                        2 * SINGLE_M[1] + 4,
                        after_m=half + SINGLE_M[1] + 2,
                        before_m=half + SINGLE_M[1] + 2 if loop else 0.0,
                    ):
                        road = _Road(pool.pop(), pts, "local", spine.name)
                        road.loop = loop
                        roads.append(road)
                        segs.add(road)
                        mine.append(road)
                        wide = wide or loop
                        break
            s += 2 * (half + SINGLE_M[1]) * (2 if wide else 1) + 30
        pod_roads.append(mine)
    by = {r.name: r for r in roads}

    # lots, in the order the town was built
    cands: list[_Lot] = []
    main = by["Main St"]
    for r in range(rows + 1):
        road = by[names[r]]
        for side in (1, -1):
            for c in range(cols):
                a, b = xs[c] - west + _HALF["local"], xs[c + 1] - west - _HALF["local"]
                deep = depth - (road.half - half)  # Main St's wider right of way
                for lot in _strip(road, side, a, b, (lo, hi), deep, rng, "residential", 2):
                    if r == mid and rng.random() < 0.5:
                        lot.use = "commercial"  # shops on Main St
                    cands.append(lot)
    in_core = (west - 20, north - 20, east + 20, south + 20)
    for side in (1, -1):
        for lot in _strip(pike, side, 0, pike.length, STOREFRONT_M[0], STOREFRONT_M[1], rng,
                          "commercial", 1):  # fmt: skip
            x, y = lot.outline[0]
            if in_core[0] < x < in_core[2] and in_core[1] < y < in_core[3]:
                cands.append(lot)
        for lot in _strip(pike, side, 0, pike.length, PIKE_COMMERCIAL_M[0],
                          PIKE_COMMERCIAL_M[1], rng, "commercial", 3):  # fmt: skip
            x, y = lot.outline[0]
            out_x = max(in_core[0] - x, x - in_core[2], 0)
            out_y = max(in_core[1] - y, y - in_core[3], 0)
            if 150 < math.hypot(out_x, out_y) < 500:  # strip commercial just out of town
                cands.append(lot)
    cands += _strip(yard, 1, 0, yard.length, INDUSTRIAL_LOT_M[0], INDUSTRIAL_LOT_M[1] - 2, rng,
                    "industrial", 3)  # fmt: skip
    (slo, shi), sdepth = SINGLE_M
    for p, mine in enumerate(pod_roads):
        for k, road in enumerate(mine):
            stage = 10 + 100 * p + k
            court = road.parent and not road.loop
            last = road.length - (16 if court else 0)
            for side in (1, -1):
                cands += _strip(road, side, 12, last, (slo, shi), sdepth, rng, "residential",
                                stage)  # fmt: skip
            if court:
                cands += _bulb(road, sdepth, rng, stage)
    cands.sort(key=lambda lot: lot.stage)  # stable: within a stage, as laid

    index = _Index()
    for road in roads:
        for quad in road.rows():
            index.add(quad, road.name)
    # the central office's lot: on Main St, south side, in the block nearest the middle that
    # the pike leaves room in
    co = None
    for c in sorted(range(cols), key=lambda c: (abs(xs[c] + xs[c + 1]), c)):
        co_a = xs[c] - west + half
        q, d = _at(main.pts, main.runs, co_a)
        q2, _ = _at(main.pts, main.runs, co_a + 36)
        back = half + depth  # to the alley
        outline = [
            _offset(q, d, 1, main.half),
            _offset(q2, d, 1, main.half),
            _offset(q2, d, 1, back),
            _offset(q, d, 1, back),
        ]
        lot = _Lot("Main St", 1, co_a + 18, outline, "central office", 0)
        if not index.hits(lot.hull, skip="Main St"):
            co = lot
            break
    if co is None:  # pragma: no cover (the pike can't cross every block of Main St)
        return None
    cands.insert(0, co)
    placed: list[_Lot] = []
    for lot in cands:
        if index.hits(lot.hull, skip=lot.road) or _crosses_other(lot, by):
            continue
        index.add(lot.hull, "lot")
        placed.append(lot)

    kept: list[_Lot] = []
    served = 0
    for lot in placed:
        if lot.use == "central office":
            kept.append(lot)
        elif served < parcels:
            if lot.stage >= 2 and rng.random() * 100 < vacant_pct:
                continue
            kept.append(lot)
            served += 1
    if served < parcels:
        return None

    # suburban streets with no lots yet are left off
    used = {lot.road for lot in kept}
    keep_roads = []
    for road in roads:
        if road.kind == "local" and road.parent and road.name not in used:
            continue
        if road.name in _SPINES and road.name not in used and not any(
                r.parent == road.name and r.name in used for r in roads):  # fmt: skip
            continue
        keep_roads.append(road)

    # a branch meets its collector at a vertex of both, so they still meet once rounded to mm
    named = {r.name: r for r in keep_roads}
    for road in keep_roads:
        parent = named.get(road.parent)
        if parent is None:
            continue
        for at in (0, -1):
            end = road.pts[at]
            near = min(parent.pts, key=lambda q: math.dist(q, end))
            if math.dist(near, end) < 0.01:  # within 10 mm of a vertex: meet at that vertex
                road.pts[at] = near
                continue
            k = min(range(len(parent.pts) - 1),
                    key=lambda i: _seg_dist(end, parent.pts[i], parent.pts[i + 1]))  # fmt: skip
            if _seg_dist(end, parent.pts[k], parent.pts[k + 1]) < 0.01:
                parent.pts.insert(k + 1, end)

    # one name a street: the numbered streets' stubs south join them
    merged: dict[str, list[P]] = {}
    kinds: dict[str, str] = {}
    for road in keep_roads:
        base = road.name.split("#")[0]
        if base in merged:
            merged[base] = merged[base] + road.pts[1:]
        else:
            merged[base], kinds[base] = list(road.pts), road.kind

    cos_t, sin_t = math.cos(turn), math.sin(turn)

    def world(p: P) -> tuple[int, int]:
        x, y = p
        return (round((x * cos_t - y * sin_t) * 1000), round((x * sin_t + y * cos_t) * 1000))

    order = {name: i for i, name in enumerate(merged)}
    numbered = _numbers(kept, by)
    kept_sorted = sorted((lot for lot in kept if lot.use != "central office"),
                         key=lambda t: (order[t.road.split("#")[0]], t.side, t.s))  # fmt: skip
    out = []
    for i, lot in enumerate(kept_sorted, start=1):
        out.append(Parcel(f"P-{i:04d}", _distinct(world(p) for p in lot.outline),
                          lot.road.split("#")[0], numbered[id(lot)], lot.use))  # fmt: skip
    out.append(Parcel("P-CO", _distinct(world(p) for p in co.outline), "Main St", numbered[id(co)],
                      "central office"))  # fmt: skip
    fp = [_lerp4(co.outline, u, v) for u, v in ((0.12, 0.2), (0.88, 0.2), (0.88, 0.85),
                                                (0.12, 0.85))]  # fmt: skip
    footprint = tuple(world(p) for p in fp)
    streets = [Street(name, _distinct(world(p) for p in pts), kinds[name])
               for name, pts in merged.items()]  # fmt: skip
    return Site(
        "Town",
        buildings=[SiteBuilding("CO", footprint, origin_mm=footprint[0])],
        streets=streets,
        parcels=out,
    )


def _lerp4(quad: list[P], u: float, v: float) -> P:
    """A point inside a quad (front a-b, back d-c): u along the front, v toward the back."""
    a, b, c, d = quad
    f = (a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u)
    k = (d[0] + (c[0] - d[0]) * u, d[1] + (c[1] - d[1]) * u)
    return (f[0] + (k[0] - f[0]) * v, f[1] + (k[1] - f[1]) * v)


def _crosses_other(lot: _Lot, by: dict[str, _Road]) -> bool:
    """Whether the lot's own street runs through it (a bend folding back on its lots)."""
    own = by[lot.road]
    return any(_inside(p, lot.hull) for p in own.pts)


def _inside(p: P, hull: list[P]) -> bool:
    if len(hull) < 3:
        return False
    sign = 0
    for a, b in zip(hull, hull[1:] + hull[:1], strict=True):
        cr = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        if abs(cr) < EPS:  # on the edge
            continue
        if sign == 0:
            sign = 1 if cr > 0 else -1
        elif (cr > 0) != (sign > 0):
            return False
    return sign != 0


def _numbers(lots: list[_Lot], by: dict[str, _Road]) -> dict[int, int]:
    """House numbers: 100 a 100 m from the street's start, odd on its left side and even on
    its right, in order along it."""
    out: dict[int, int] = {}
    seen: dict[tuple[str, int, int], int] = defaultdict(int)
    for lot in sorted(lots, key=lambda t: (t.road, t.side, t.s)):
        street = lot.road.split("#")[0]
        hundred = 100 * (1 + int(lot.s // 100))
        k = seen[street, lot.side, hundred]
        seen[street, lot.side, hundred] += 1
        out[id(lot)] = hundred + 2 * min(k, 48) + (1 if lot.side < 0 else 0)
    return out


def check(site: Site) -> list[Problem]:
    """What a base map lacks of the pattern a town grows in (``[[pattern]]`` in
    ``data/towns.toml``), and lots that front no street a cable can follow: each a warning,
    since the pattern is a design convention, not a standard.

    The pattern asks for alleys, an arterial, a barrier for routes to cross (a ``rail`` line or
    ``creek``), streets that dead-end (cul-de-sacs) and loop streets that leave and rejoin the
    same street. A bent grid has none of the last four; ``town`` lays out all five.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with ``streets`` and ``parcels``.

    Returns
    -------
    list[Problem]
        Kind ``pattern`` for each missing layer (refs: its slug), ``frontage`` for each lot on a
        street that isn't routed or isn't there (refs: the parcel).
    """
    source = {r["slug"]: r["source"] for r in rows("towns", "pattern")}
    routed = [s for s in site.streets if s.kind in ROUTED]
    kinds = {s.kind for s in site.streets}

    def meets(p, street) -> bool:  # an end of one street on another, to the meter
        return any(_seg_dist(p, a, b) < 1000 for a, b in itertools.pairwise(street.points))

    ends = {s.name: [[o.name for o in routed if o is not s and meets(p, o)]
                     for p in (s.points[0], s.points[-1])] for s in routed}  # fmt: skip
    found = {
        "alleys": "alley" in kinds,
        "arterial": "arterial" in kinds,
        "barrier": bool(kinds & {"rail", "creek"}),
        "dead-ends": any(not e for pair in ends.values() for e in pair),
        "loops": any(set(a) & set(b) for a, b in ends.values()),
    }
    words = {"alleys": "no alleys behind the core's lots", "arterial": "no arterial through town",
             "barrier": "no rail line or creek for routes to cross",
             "dead-ends": "no cul-de-sacs", "loops": "no loop streets"}  # fmt: skip
    out = [Problem("pattern", f"{site.name} has {words[k]}; lay out a town (spaces.towns.town) "
                   "or use the real base map.", (k,), "warning", source[k])
           for k, ok in found.items() if not ok]  # fmt: skip
    names = {s.name for s in routed}
    out += [Problem("frontage", f"{p.id} fronts {p.street}, which is no street a cable can "
                    "follow.", (p.id,), "warning")
            for p in site.parcels if p.street not in names]  # fmt: skip
    return out
