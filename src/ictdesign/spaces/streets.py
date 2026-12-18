"""Streets and parcels on a site: the street centerlines outside plant follows before its
pathways are drawn, and the lots it serves.

A ``Street`` is a named centerline on the site grid (mm, x east and y south, as every plan in
the library). A ``Parcel`` is a lot: its outline, the street it fronts and its house number.
Outside plant design starts here: before there are duct routes or pole lines
(``pathways.underground``, ``pathways.aerial``), cables are laid out along the streets that
will carry them (``routing.streets``), and every parcel is served at its centroid.

``neighborhood`` makes a fictional neighborhood to test with: a grid of blocks with streets
of random spacing, each block split into two rows of lots of random frontage and depth, a
share of them left vacant, and a central office at the end of one street, west of the grid.
The same ``seed`` always gives the same neighborhood.

>>> site = neighborhood(parcels=120, seed=7)
>>> len(site.parcels), len(site.streets), site.buildings[0].name
(120, 7, 'CO')
>>> p = site.parcels[0]
>>> p.address, p.street
('100 Ash St', 'Ash St')
>>> [round(v / 1000, 1) for v in p.centroid], [round(v / 1000, 1) for v in frontage(site, p)]
([18.5, 28.3], [18.5, 0.0])
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..precision import EPS

if TYPE_CHECKING:
    from .site import Site

__all__ = ["StreetError", "Street", "Parcel", "frontage", "neighborhood"]

Point = tuple[float, float]

_EAST_WEST = ("Ash", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Ginkgo", "Hazel", "Ivy",
              "Juniper", "Linden", "Maple", "Oak", "Pine", "Spruce", "Walnut")  # fmt: skip
_ORDINALS = ("1st", "2nd", "3rd", "4th", "5th", "6th", "7th", "8th", "9th", "10th", "11th",
             "12th")  # fmt: skip


class StreetError(ICTDesignError):
    """A street or parcel the library can't take, or a neighborhood it can't make."""


@dataclass(frozen=True)
class Street:
    """A street's ``name`` and its centerline (``points``, on the site grid, mm), and its
    ``kind``: ``local``, ``collector`` or ``arterial``."""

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
    """A lot: its ``id``, its ``outline`` on the site grid (mm), the ``street`` it fronts and
    its house ``number`` there."""

    id: str
    outline: tuple[Point, ...]
    street: str
    number: int = 0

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


def neighborhood(parcels: int = 1000, *, seed: int = 0, vacant_pct: float = 8.0,
                 frontage_m: tuple[float, float] = (15.0, 26.0),
                 depth_m: tuple[float, float] = (32.0, 42.0),
                 block_m: tuple[float, float] = (220.0, 300.0),
                 right_of_way_m: float = 18.0, co_setback_m: float = 400.0) -> Site:  # fmt: skip
    """A fictional neighborhood of ``parcels`` lots on a grid of streets, served from a central
    office west of it.

    Blocks run east and west, ``block_m`` long (random in the range) between north-south
    avenues and two lots deep (``depth_m`` each, random per block) between east-west streets,
    each street in a right of way ``right_of_way_m`` wide. Each row of lots fronts the street
    beside it, with lots ``frontage_m`` wide (random, the last one of a row taking what is
    left). The grid is made large enough that about ``vacant_pct`` of its lots are left vacant
    (chosen at random), and the rest are kept: exactly ``parcels`` of them, numbered ``P-0001``
    on, by street from north to south and then west to east. House numbers run 100 a block
    from the west, even on the south side of a street and odd on the north.

    The central office (``CO``, a ``SiteBuilding``) stands ``co_setback_m`` west of the grid,
    at the end of the middle east-west street, which runs out to it as a collector.

    Parameters
    ----------
    parcels
        How many lots.
    seed
        The seed of its own ``random.Random``.
    vacant_pct
        About how many of the grid's lots are left vacant, in percent.
    frontage_m
        The range of lot widths along the street.
    depth_m
        The range of lot depths.
    block_m
        The range of block lengths, between avenues.
    right_of_way_m
        The width of every street's right of way.
    co_setback_m
        How far west of the grid the central office stands.

    Returns
    -------
    Site
        The site: its ``streets``, ``parcels`` and the ``CO`` building.

    Raises
    ------
    StreetError
        A range is empty or upside down, or more streets would be needed than have names.
    """
    from .site import Site, SiteBuilding

    for name, (lo, hi) in (("frontage_m", frontage_m), ("depth_m", depth_m),
                           ("block_m", block_m)):  # fmt: skip
        if not 0 < lo <= hi:
            raise StreetError(f"{name} must be a range low to high, above 0 m.")
    if parcels < 1 or not 0 <= vacant_pct < 90:
        raise StreetError("Give one parcel or more, and a vacant share of 0 to 90 %.")
    rng = random.Random(seed)
    lots_needed = math.ceil(parcels / (1 - vacant_pct / 100))
    half_row = right_of_way_m / 2
    per_block = 2 * max(1, int((sum(block_m) / 2 - right_of_way_m) / (sum(frontage_m) / 2)))
    blocks = math.ceil(lots_needed / per_block)
    columns = max(1, round(math.sqrt(blocks / 2)))
    rows = math.ceil(blocks / columns)
    if rows + 1 > len(_EAST_WEST) or columns + 1 > len(_ORDINALS):
        raise StreetError(f"{parcels} parcels need more streets than the names on hand; "
                          "make fewer parcels or larger blocks.")  # fmt: skip
    while True:
        xs = [0.0]
        for _ in range(columns):
            xs.append(xs[-1] + rng.uniform(*block_m))
        depths = [rng.uniform(*depth_m) for _ in range(rows)]
        ys = [0.0]
        for d in depths:
            ys.append(ys[-1] + 2 * d + right_of_way_m)
        lots: list[tuple[int, float, tuple[Point, ...], int]] = []  # street, x, outline, number
        for r in range(rows):
            for c in range(columns):
                x0, x1 = xs[c] + half_row, xs[c + 1] - half_row
                for side, street in ((0, r), (1, r + 1)):
                    y_near = ys[r] + half_row if side == 0 else ys[r + 1] - half_row
                    y_far = y_near + depths[r] if side == 0 else y_near - depths[r]
                    x, k = x0, 0
                    while x1 - x >= frontage_m[0]:
                        w = rng.uniform(*frontage_m)
                        if x1 - (x + w) < frontage_m[0]:
                            w = x1 - x
                        number = 100 * (c + 1) + 2 * k + (0 if side == 0 else 1)
                        box = ((x, y_near), (x + w, y_near), (x + w, y_far), (x, y_far))
                        lots.append((street, x, box, number))
                        x, k = x + w, k + 1
        if len(lots) >= parcels:
            break
        rows += 1  # pragma: no cover (the estimate above leaves room)
    keep = sorted(rng.sample(range(len(lots)), parcels))
    kept = sorted((lots[i] for i in keep), key=lambda t: (t[0], t[1], t[3]))
    names = [f"{_EAST_WEST[r]} St" for r in range(rows + 1)]
    mm = 1000.0
    out = [Parcel(f"P-{i:04d}", tuple((round(x * mm), round(y * mm)) for x, y in box), names[s], n)
           for i, (s, _, box, n) in enumerate(kept, start=1)]  # fmt: skip
    mid = rows // 2
    west, east = -co_setback_m, xs[-1]
    streets = [Street(names[r], ((round((west if r == mid else 0) * mm), round(ys[r] * mm)),
                                 (round(east * mm), round(ys[r] * mm))),
                      "collector" if r == mid else "local") for r in range(rows + 1)]  # fmt: skip
    streets += [Street(f"{_ORDINALS[c]} Ave", ((round(xs[c] * mm), 0),
                                               (round(xs[c] * mm), round(ys[-1] * mm))))
                for c in range(columns + 1)]  # fmt: skip
    co_x, co_y = west * mm, ys[mid] * mm
    co = ((co_x - 40000, co_y - 15000), (co_x, co_y - 15000), (co_x, co_y + 15000),
          (co_x - 40000, co_y + 15000))  # fmt: skip
    return Site(
        "Neighborhood",
        buildings=[SiteBuilding("CO", co, origin_mm=co[0])],
        streets=streets,
        parcels=out,
    )
