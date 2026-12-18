"""Streets and parcels on a site: the street centerlines outside plant follows before its
pathways are drawn, and the lots it serves.

A ``Street`` is a named centerline on the site grid (mm, x east and y south, as every plan in
the library). A ``Parcel`` is a lot: its outline, the street it fronts and its house number.
Outside plant design starts here: before there are duct routes or pole lines
(``pathways.underground``, ``pathways.aerial``), cables are laid out along the streets that
will carry them (``routing.streets``), and every parcel is served at its centroid.

``neighborhood`` makes a fictional neighborhood to test with: a pseudo-grid of gently curving
streets, each block split into two rows of lots of random frontage and depth, with commercial
and industrial lots mixed in, a share of them left vacant, and a central office on a lot of
its own along the collector street. The same ``seed`` always gives the same neighborhood.

>>> site = neighborhood(parcels=120, seed=7)
>>> len(site.parcels), len(site.streets), site.buildings[0].name
(121, 8, 'CO')
>>> p = site.parcels[0]
>>> p.address, p.street, p.use
('100 Ash St', 'Ash St', 'residential')
>>> [round(v / 1000, 1) for v in p.centroid], [round(v / 1000, 1) for v in frontage(site, p)]
([17.4, 27.3], [17.4, 0.0])
>>> co = site.parcels[-1]
>>> co.id, co.address, co.use
('P-CO', '201 Cedar St', 'central office')
"""

from __future__ import annotations

import itertools
import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..precision import EPS

if TYPE_CHECKING:
    from .site import Site

__all__ = ["StreetError", "Street", "Parcel", "USES", "ROUTED", "COMMERCIAL_M", "INDUSTRIAL_M",
           "frontage", "neighborhood"]  # fmt: skip

Point = tuple[float, float]

USES = ("residential", "commercial", "industrial", "central office")
"""What a lot is used for."""
ROUTED = ("arterial", "collector", "local", "alley")
"""The street kinds cables are routed along; a ``rail`` line or a ``creek`` is drawn and
crossed, never followed."""
COMMERCIAL_M = (30.0, 60.0)
"""The range of commercial lot widths along the street, m."""
INDUSTRIAL_M = (60.0, 120.0)
"""The range of industrial lot widths along the street, m."""

_EAST_WEST = ("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Ginkgo", "Hazel", "Ivy",
              "Juniper", "Linden", "Maple", "Oak", "Pine", "Spruce", "Walnut")  # fmt: skip
_ORDINALS = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "10th", "11th",
             "12th")  # fmt: skip


class StreetError(ICTDesignError):
    """A street or parcel the library can't take, or a neighborhood it can't make."""


@dataclass(frozen=True)
class Street:
    """A street's ``name`` and its centerline (``points``, on the site grid, mm), and its
    ``kind``: ``local``, ``collector``, ``arterial`` or ``alley`` (``ROUTED``), or a linear
    feature that is not a street at all, ``rail`` or ``creek``."""

    name: str
    points: tuple[Point, ...]
    kind: str = "local"

    def __post_init__(self):
        if len(self.points) < 2:
            raise StreetError(f"{self.name}: a centerline has two points or more.")

    @property
    def length_mm(self) -> float:
        """Its length along the centerline."""
        return sum(math.dist(a, b) for a, b in zip(self.points, self.points[1:], strict=False))


@dataclass(frozen=True)
class Parcel:
    """A lot: its ``id``, its ``outline`` on the site grid (mm), the ``street`` it fronts, its
    house ``number`` there and its ``use`` (one of ``USES``)."""

    id: str
    outline: tuple[Point, ...]
    street: str
    number: int = 0
    use: str = "residential"

    def __post_init__(self):
        if self.use not in USES:
            raise StreetError(f"{self.id}: a lot's use is one of {', '.join(USES)}.")

    @property
    def centroid(self) -> Point:
        """The centroid of its outline (the area centroid), where service is planned to."""
        a = cx = cy = 0.0
        pts = self.outline
        for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True):
            c = x0 * y1 - x1 * y0
            a += c
            cx += (x0 + x1) * c
            cy += (y0 + y1) * c
        if abs(a) < EPS:  # a degenerate outline: fall back on its mean
            xs, ys = zip(*pts, strict=True)
            return (sum(xs) / len(xs), sum(ys) / len(ys))
        return (cx / (3 * a), cy / (3 * a))

    @property
    def area_m2(self) -> float:
        """Its area, m²."""
        pts = self.outline
        twice = sum(x0 * y1 - x1 * y0
                    for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1], strict=True))  # fmt: skip
        return abs(twice) / 2 / 1e6

    @property
    def address(self) -> str:
        """Its street address, such as ``112 Oak St``."""
        return f"{self.number} {self.street}" if self.number else self.street


def _project(p: Point, a: Point, b: Point) -> tuple[float, Point]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return t, (a[0] + t * dx, a[1] + t * dy)


def frontage(site: Site, parcel: Parcel) -> Point:
    """The point on the centerline of the street a parcel fronts nearest its centroid, where
    its service leaves the street.

    Parameters
    ----------
    site
        The site, with its ``streets``.
    parcel
        One of its parcels.

    Returns
    -------
    Point
        The point, mm.

    Raises
    ------
    StreetError
        The site has no street of that name.
    """
    for s in site.streets:
        if s.name == parcel.street:
            c = parcel.centroid
            best = min((_project(c, a, b)[1] for a, b in zip(s.points, s.points[1:], strict=False)),
                       key=lambda q: math.dist(q, c))  # fmt: skip
            return (round(best[0], 3), round(best[1], 3))
    raise StreetError(f"{parcel.id} fronts {parcel.street}, which is not a street of the site.")


def _densify(points: list[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    """A closed or open run of points with extra points so no piece is longer than ``step``."""
    out = [points[0]]
    for a, b in itertools.pairwise(points):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n)
                for k in range(1, n + 1)]  # fmt: skip
    return out


def neighborhood(parcels: int = 1000, *, seed: int = 0, vacant_pct: float = 8.0,
                 frontage_m: tuple[float, float] = (15.0, 26.0),
                 depth_m: tuple[float, float] = (32.0, 42.0),
                 block_m: tuple[float, float] = (220.0, 300.0),
                 right_of_way_m: float = 18.0, commercial_pct: float = 10.0,
                 industrial_pct: float = 5.0, curve_m: float = 0.0) -> Site:  # fmt: skip
    """A fictional neighborhood of ``parcels`` lots on a street grid, served from a central
    office on a lot of its own among them. For a whole town laid out the way mid-Atlantic
    towns grew, see ``spaces.towns.town``.

    Blocks run east and west, ``block_m`` long (random in the range) between north-south
    avenues and two lots deep (``depth_m`` each, random per row of blocks) between east-west
    streets, each street in a right of way ``right_of_way_m`` wide. Each row of lots fronts
    the street beside it, with lots ``frontage_m`` wide (random, the last one of a row taking
    what is left).

    About ``commercial_pct`` of the block faces (one side of a block) are zoned commercial,
    three times as many along the collector, with lots ``COMMERCIAL_M`` wide; about
    ``industrial_pct`` of the blocks are zoned industrial, with lots ``INDUSTRIAL_M`` wide that
    run through the block from street to street, fronting the street north of it. Each lot's
    ``use`` says which.

    The grid can be bent: the east-west streets bow north and south by up to ``curve_m``
    (more on some streets than others) and the avenues lean east and west by about half that,
    so the streets curve and no block is square; ``curve_m=0``, the default, keeps a straight
    grid. The bend
    is smooth and one-to-one, so lots that didn't overlap on the grid still don't, and every
    edge is cut into pieces of 10 m or less so it follows the curve.

    The middle east-west street is the collector. The central office stands on the lot along
    it nearest the middle of the neighborhood: a ``SiteBuilding`` named ``CO`` on parcel
    ``P-CO`` (``use`` ``central office``), the last of the site's parcels. The grid is made
    large enough that about ``vacant_pct`` of its other lots are left vacant (chosen at
    random), and the rest are kept: exactly ``parcels`` of them, numbered ``P-0001`` on, by
    street from north to south and then west to east. House numbers run 100 a block from the
    west, even on the south side of a street and odd on the north. The same ``seed`` always
    gives the same neighborhood.

    Parameters
    ----------
    parcels
        How many lots to serve (the central office's lot comes on top).
    seed
        The seed of its own ``random.Random``.
    vacant_pct
        About how many of the grid's lots are left vacant, in percent.
    frontage_m
        The range of residential lot widths along the street.
    depth_m
        The range of lot depths.
    block_m
        The range of block lengths, between avenues.
    right_of_way_m
        The width of every street's right of way.
    commercial_pct
        About how many block faces are zoned commercial, in percent.
    industrial_pct
        About how many blocks are zoned industrial, in percent.
    curve_m
        How far, at most, the east-west streets bow from straight, 0 to 60 m.

    Returns
    -------
    Site
        The site: its ``streets``, ``parcels`` and the ``CO`` building.

    Raises
    ------
    StreetError
        A range is empty or upside down, a share or the curve is out of range, or more streets
        would be needed than have names.
    """
    from .site import Site, SiteBuilding

    for name, (lo, hi) in (("frontage_m", frontage_m), ("depth_m", depth_m),
                           ("block_m", block_m)):  # fmt: skip
        if not 0 < lo <= hi:
            raise StreetError(f"{name} must be a range low to high, above 0 m.")
    if parcels < 1 or not 0 <= vacant_pct < 90:
        raise StreetError("Give one parcel or more, and a vacant share of 0 to 90 %.")
    if not (0 <= commercial_pct <= 100 and 0 <= industrial_pct <= 100 and 0 <= curve_m <= 60):
        raise StreetError("Zoned shares run 0 to 100 % and the curve 0 to 60 m.")
    rng = random.Random(seed)
    lots_needed = math.ceil((parcels + 1) / (1 - vacant_pct / 100))
    half_row = right_of_way_m / 2
    per_block = 2 * max(1, int((sum(block_m) / 2 - right_of_way_m) / (sum(frontage_m) / 2)))
    blocks = math.ceil(lots_needed / per_block)
    columns = max(1, round(math.sqrt(blocks / 2)))
    rows = math.ceil(blocks / columns)
    widths = {"residential": frontage_m, "commercial": COMMERCIAL_M, "industrial": INDUSTRIAL_M}
    while True:
        if rows + 1 > len(_EAST_WEST) or columns + 1 > len(_ORDINALS):
            raise StreetError(f"{parcels} parcels need more streets than the names on hand; "
                              "make fewer parcels or larger blocks.")  # fmt: skip
        xs = [0.0]
        for _ in range(columns):
            xs.append(xs[-1] + rng.uniform(*block_m))
        depths = [rng.uniform(*depth_m) for _ in range(rows)]
        ys = [0.0]
        for d in depths:
            ys.append(ys[-1] + 2 * d + right_of_way_m)
        mid = rows // 2
        # street, x, outline, number, use, the block's lot lines: on the straight grid, m
        lots: list[tuple[int, float, list[tuple[float, float]], int, str, tuple]] = []
        for r in range(rows):
            for c in range(columns):
                x0, x1 = xs[c] + half_row, xs[c + 1] - half_row
                if rng.random() * 100 < industrial_pct:
                    faces = [(0, r, ys[r] + half_row, ys[r + 1] - half_row, "industrial")]
                else:
                    faces = []
                    for side, street in ((0, r), (1, r + 1)):
                        share = commercial_pct * (3 if street == mid else 1)
                        use = "commercial" if rng.random() * 100 < share else "residential"
                        y_near = ys[r] + half_row if side == 0 else ys[r + 1] - half_row
                        y_far = y_near + depths[r] if side == 0 else y_near - depths[r]
                        faces.append((side, street, y_near, y_far, use))
                start = len(lots)
                for side, street, y_near, y_far, use in faces:
                    lo, hi = widths[use]
                    x, k = x0, 0
                    while x1 - x >= lo:
                        w = rng.uniform(lo, hi)
                        if x1 - (x + w) < lo:
                            w = x1 - x
                        number = 100 * (c + 1) + 2 * k + side
                        box = [(x, y_near), (x + w, y_near), (x + w, y_far), (x, y_far)]
                        lots.append((street, x, box, number, use, ()))
                        x, k = x + w, k + 1
                # the block's lot lines, so lots back to back share every point of their line
                breaks = tuple(sorted({q[0] for lot in lots[start:] for q in lot[2]}))
                lots[start:] = [(*lot[:5], breaks) for lot in lots[start:]]
        if len(lots) >= parcels + 1:
            break
        rows += 1  # the zoned lots are larger than the estimate allowed for

    center = xs[-1] / 2

    def width(lot) -> float:
        return lot[2][1][0] - lot[2][0][0]

    co_at = min(range(len(lots)), key=lambda i: (lots[i][0] != mid, width(lots[i]) < 30,
                                                 abs(lots[i][1] + width(lots[i]) / 2 - center),
                                                 i))  # fmt: skip
    keep = sorted(rng.sample([i for i in range(len(lots)) if i != co_at], parcels))
    kept = sorted((lots[i] for i in keep), key=lambda t: (t[0], t[1], t[3]))

    long_m, lean_m, swell_m = (rng.uniform(600, 900) for _ in range(3))
    phase = [rng.uniform(0, 2 * math.pi) for _ in range(3)]

    def bend(p: tuple[float, float]) -> Point:
        u, v = p
        bow = curve_m * (0.6 + 0.4 * math.sin(2 * math.pi * v / (swell_m * 1.5) + phase[2]))
        x = u + 0.5 * curve_m * math.sin(2 * math.pi * v / lean_m + phase[1])
        y = v + bow * math.sin(2 * math.pi * u / long_m + phase[0])
        return (round(x * 1000), round(y * 1000))

    def cut(a: float, b: float, extra=()) -> list[float]:
        """From a toward b (b left out): a, the lines in ``extra`` and every 10 m between."""
        lo, hi = min(a, b), max(a, b)
        grid = (10.0 * g for g in range(math.ceil(lo / 10), math.floor(hi / 10) + 1))
        inner = {v for v in (*extra, *grid) if lo + EPS < v < hi - EPS}
        return [a, *sorted(inner, reverse=a > b)]

    def outline(box, breaks) -> tuple[Point, ...]:
        (x0, y0), (x1, _), _, (_, y1) = box
        ring = [(x, y0) for x in cut(x0, x1, breaks)] + [(x1, y) for y in cut(y0, y1)]
        ring += [(x, y1) for x in cut(x1, x0, breaks)] + [(x0, y) for y in cut(y1, y0)]
        out: list[Point] = []
        for q in map(bend, ring):
            if not out or q != out[-1]:
                out.append(q)
        return tuple(out[:-1] if out[-1] == out[0] else out)

    names = [f"{_EAST_WEST[r]} St" for r in range(rows + 1)]
    out = [Parcel(f"P-{i:04d}", outline(box, breaks), names[s], n, use)
           for i, (s, _, box, n, use, breaks) in enumerate(kept, start=1)]  # fmt: skip
    s_co, _, box, n_co, _, breaks = lots[co_at]
    out.append(Parcel("P-CO", outline(box, breaks), names[s_co], n_co, "central office"))
    (bx0, by0), (bx1, _), _, (_, by1) = box
    deep = by1 - by0  # signed: the lot runs south of its street when positive
    inset = min(4.0, (bx1 - bx0) / 6)
    front = by0 + math.copysign(6.0, deep)
    back = front + math.copysign(min(20.0, abs(deep) - 12.0), deep)
    footprint = tuple(bend(q) for q in ((bx0 + inset, front), (bx1 - inset, front),
                                        (bx1 - inset, back), (bx0 + inset, back)))  # fmt: skip

    def run(points) -> tuple[Point, ...]:
        return tuple(bend(q) for q in _densify(points, 40.0))

    streets = [Street(names[r], run([(x, ys[r]) for x in xs]),
                      "collector" if r == mid else "local") for r in range(rows + 1)]  # fmt: skip
    streets += [Street(f"{_ORDINALS[c]} Ave", run([(xs[c], y) for y in ys]))
                for c in range(columns + 1)]  # fmt: skip
    return Site(
        "Neighborhood",
        buildings=[SiteBuilding("CO", footprint, origin_mm=footprint[0])],
        streets=streets,
        parcels=out,
    )
