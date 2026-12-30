"""Structural ceiling grids sold as a system, by their makers' ratings (#1138).

``supports.grids`` works a grid out from channel, rods and nuts. A maker of a structural ceiling
rates the whole instead: a spread load, a load at one point and a load on one hanger, for each
spacing of the hangers. The makers don't rate alike, so ``ratings`` brings them to one
safety factor:

>>> for r in ratings():
...     if r.along_ft == r.across_ft == 4:
...         print(f"{r.system.name:<23}{r.uniform_lb_per_ft2:>6g} lb/ft2 {r.point_lb:>6g} lb")
Tate Strut                219 lb/ft2   1750 lb
Tate Grid                  50 lb/ft2    380 lb
Tate Grid+ LEC             75 lb/ft2    475 lb
Gordon Grid Pro          34.5 lb/ft2    357 lb
Armstrong DynaMax        62.6 lb/ft2    380 lb
Armstrong DynaMax Plus   81.2 lb/ft2   1090 lb

``choose`` puts loads on each of them, and lists those that hold them, the fewest hangers first:

>>> room = (0, 0, 7315, 4877)
>>> loads = [Hung(f"Rod {i + 1}", (x, 1200), 160) for i, x in enumerate((900, 2400, 3900, 5400))]
>>> for r in choose(loads, room)[:3]:
...     print(r.rating.name, r.hangers, "hangers,", r.used_pct, "%")
Tate Strut at 8 x 8 ft 12 hangers, 56.4 %
Tate Strut at 8 x 6 ft 16 hangers, 56.4 %
Tate Strut at 6 x 6 ft 20 hangers, 42.3 %

``pathways.grids.hung_from`` gives the loads that a layout's own trapezes put on a grid.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import product
from typing import Any

from .. import data
from ..precision import EPS, fmt
from ..problems import Problem
from ..units import ft_to_m, lb_to_kg
from .strut import SupportError

__all__ = ["GridSystem", "Rating", "Hung", "GridCheck", "systems", "ratings", "check_grid",
           "choose"]  # fmt: skip

_SAFETY_FACTOR = 2.0  # what ratings are brought to unless asked otherwise: two of the makers' own
Box = tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class GridSystem:
    """A structural ceiling a maker sells: its ``maker`` and ``material``, the ``modules_in``
    between its members, its own weight ``own_lb_per_ft2`` (0 where the maker prints none), and the
    ``safety_factor`` its ratings already have, taken off what ``safety_on`` says: ``load`` (the
    maker doesn't say which), ``yield``, or ``none`` for ultimate loads."""

    slug: str
    name: str
    maker: str
    material: str
    modules_in: tuple[tuple[float, float], ...]
    own_lb_per_ft2: float
    safety_factor: float
    safety_on: str
    source: str


@dataclass(frozen=True, slots=True)
class Rating:
    """What a ``system`` holds with its hangers ``along_ft`` apart on a main runner and
    ``across_ft`` from one runner to the next, at ``safety_factor``: a load spread over it, one at
    a point, and one on a hanger. ``hanger_lb`` is None where the maker prints none."""

    system: GridSystem
    along_ft: float
    across_ft: float
    uniform_lb_per_ft2: float
    point_lb: float
    hanger_lb: float | None
    safety_factor: float

    @property
    def name(self) -> str:
        """The system and its spacing."""
        return f"{self.system.name} at {self.along_ft:g} x {self.across_ft:g} ft"


@dataclass(frozen=True, slots=True)
class Hung:
    """``kg`` hung from a grid ``at`` a point (x, y) in mm, or spread over a rectangle
    (x0, y0, x1, y1). A tray on trapezes is a point for each rod, not a rectangle: its weight
    reaches the grid there."""

    name: str
    at: tuple[float, float] | Box
    kg: float

    def __post_init__(self) -> None:
        if self.kg < 0:
            raise SupportError(f"{self.name}: a load must not be negative.")
        if self.box[2] < self.box[0] or self.box[3] < self.box[1]:
            raise SupportError(f"{self.name}: its rectangle ends before it starts.")

    @property
    def box(self) -> Box:
        """Where it is, a point as a rectangle of no size."""
        return self.at if len(self.at) == 4 else (*self.at, *self.at)

    @property
    def is_point(self) -> bool:
        """Whether it has no area."""
        x0, y0, x1, y1 = self.box
        return x1 - x0 < EPS or y1 - y0 < EPS


@dataclass(frozen=True, slots=True)
class GridCheck:
    """Loads on one system at one spacing: how much of its spread, point and hanger ratings the
    worst place uses (``hanger_pct`` is None where the maker prints none), how many ``hangers``
    it takes over the room, and the ``problems``."""

    rating: Rating
    uniform_pct: float
    point_pct: float
    hanger_pct: float | None
    hangers: int
    problems: tuple[Problem, ...]

    @property
    def used_pct(self) -> float:
        """The most of any of the three."""
        return max(self.uniform_pct, self.point_pct, self.hanger_pct or 0.0)


@cache
def _rows() -> dict[str, dict[str, Any]]:
    return {row["slug"]: row for row in data.load("ceiling_grids")["grid"]}


def systems() -> tuple[GridSystem, ...]:
    """Every structural ceiling in ``data/ceiling_grids.toml``."""
    return tuple(_system(row) for row in _rows().values())


def _system(row: dict[str, Any]) -> GridSystem:
    return GridSystem(row["slug"], row["name"], row["maker"], row["material"],
                      tuple((a, b) for a, b in row["modules_in"]), row.get("own_lb_per_ft2", 0.0),
                      row["safety_factor"], row["safety_on"], row["source"])  # fmt: skip


def ratings(slug: str | None = None, safety_factor: float | None = _SAFETY_FACTOR
            ) -> tuple[Rating, ...]:  # fmt: skip
    """What the systems hold at each spacing of their hangers, at one safety factor.

    Parameters
    ----------
    slug
        One system; None for all of them.
    safety_factor
        The factor to bring every maker's figures to; None leaves them as printed. A figure is
        never raised above what its maker prints. A maker that divides the load at yield by it
        and one that divides the load at failure still don't compare to the last pound.

    Returns
    -------
    tuple[Rating, ...]
        One for each system and spacing.

    Raises
    ------
    SupportError
        No such system, or a factor under 1.
    """
    if slug is not None and slug not in _rows():
        raise SupportError(f"No ceiling grid {slug!r}: use one of {', '.join(_rows())}.")
    if safety_factor is not None and safety_factor < 1:
        raise SupportError("A safety factor is 1 or more.")
    out = []
    for row in _rows().values() if slug is None else (_rows()[slug],):
        system = _system(row)
        want = system.safety_factor if safety_factor is None else safety_factor
        share = min(1.0, system.safety_factor / want)
        most = row.get("hanger_lb")
        for r in row["span"]:
            point = min(r.get("point_lb", math.inf) * share, r.get("point_sag_lb", math.inf))
            out.append(Rating(system, r["along_ft"], r["across_ft"],
                              round(r["uniform_lb_per_ft2"] * share, 1), round(point, 1),
                              None if most is None else round(most * share, 1),
                              max(want, system.safety_factor)))  # fmt: skip
    return tuple(out)


def check_grid(rating: Rating, loads: Iterable[Hung], room: Box) -> GridCheck:
    """Loads on a system over a room, against its ratings.

    The room is cut into bays between hangers, no larger than the rating's spacing, with the main
    runners along x. In each bay the spread loads use a share of its spread rating, and the points
    closer to each other than a bay a share of its point rating, as one load: the two shares
    together must not pass 100 %. That sum is a cautious rule of ours, since no maker says how the
    two combine. Each hanger takes its share of the bays around it and of the grid's own weight.

    Parameters
    ----------
    rating
        One of ``ratings``.
    loads
        What hangs from it.
    room
        The rectangle it covers in plan, in mm: x0, y0, x1, y1.

    Returns
    -------
    GridCheck
        The shares used, and an error (``grid-load`` or ``grid-hanger``) at the worst place of each
        kind that is over.

    Raises
    ------
    SupportError
        The room has no area, or a load is not all under the grid.
    """
    loads = list(loads)
    x0, y0, x1, y1 = room
    if x1 - x0 < EPS or y1 - y0 < EPS:
        raise SupportError("The room a grid covers needs an area.")
    for h in loads:
        a, b, c, d = h.box
        if a < x0 - EPS or b < y0 - EPS or c > x1 + EPS or d > y1 + EPS:
            raise SupportError(f"{h.name} is not all under the grid.")
    along_mm, across_mm = ft_to_m(rating.along_ft) * 1000, ft_to_m(rating.across_ft) * 1000
    nx = max(1, math.ceil((x1 - x0) / along_mm - 0.001))
    ny = max(1, math.ceil((y1 - y0) / across_mm - 0.001))
    dx, dy = (x1 - x0) / nx, (y1 - y0) / ny
    spread_kg = dict.fromkeys(product(range(nx), range(ny)), 0.0)
    post_kg = dict.fromkeys(product(range(nx + 1), range(ny + 1)), 0.0)
    own_kg = _kg_per_m2(rating.system.own_lb_per_ft2) * dx * dy / 1e6
    for i, j in spread_kg:
        _to_hangers(post_kg, i, j, 0.5, 0.5, own_kg)
    points = [h for h in loads if h.is_point]
    for h in loads:
        for (i, j), kg, u, v in _bays(h, room, dx, dy, nx, ny):
            if not h.is_point:
                spread_kg[i, j] += kg
            _to_hangers(post_kg, i, j, u, v, kg)
    allowed_kg = _kg_per_m2(rating.uniform_lb_per_ft2) * dx * dy / 1e6
    uniform = {bay: kg / allowed_kg for bay, kg in spread_kg.items()}
    point_kg = lb_to_kg(rating.point_lb)
    worst: tuple[float, str, float] | None = None
    for name, kg, here in _clusters(points, along_mm - 1, across_mm - 1):
        spread = max(uniform[_bay(x, x0, dx, nx), _bay(y, y0, dy, ny)] for x, y in here)
        both = kg / point_kg + spread
        if worst is None or both > worst[0]:
            worst = both, name, kg
    over = max(uniform.values())
    refs, source = (rating.system.slug,), rating.system.source
    out = []
    if worst is not None and worst[0] > 1 + EPS and worst[0] >= over:
        used, name, kg = worst
        out.append(Problem("grid-load", f"{fmt(kg, 'kg', places=0)} hangs at {name} and within a "
                           f"bay of it: with what is spread there, {_pct(used)} of what "
                           f"{rating.name} takes. Hang it from more places, or use a stronger "
                           "grid.", (*refs, name), "error", source))  # fmt: skip
    elif over > 1 + EPS:
        (i, j), _ = max(uniform.items(), key=lambda got: got[1])
        where = _at(x0 + (i + 0.5) * dx, y0 + (j + 0.5) * dy)
        out.append(Problem("grid-load", f"The loads spread over the bay at {where} are "
                           f"{_pct(over)} of what {rating.name} takes: spread them wider, or use "
                           "a stronger grid.", refs, "error", source))  # fmt: skip
    hanger = None
    if rating.hanger_lb is not None:
        most_kg = lb_to_kg(rating.hanger_lb)
        (i, j), kg = max(post_kg.items(), key=lambda got: got[1])
        hanger = round(kg / most_kg * 100, 1)
        if kg > most_kg + EPS:
            out.append(Problem("grid-hanger", f"The hanger at {_at(x0 + i * dx, y0 + j * dy)} "
                               f"holds {fmt(kg, 'kg', places=0)}, over the "
                               f"{fmt(most_kg, 'kg', places=0)} a turnbuckle of {rating.name} "
                               "takes: put hangers closer.", refs, "error", source))  # fmt: skip
    return GridCheck(rating, round(over * 100, 1),
                     round((worst[0] if worst else 0.0) * 100, 1),
                     hanger, (nx + 1) * (ny + 1), tuple(out))  # fmt: skip


def choose(loads: Iterable[Hung], room: Box, *, only: Sequence[str] = (),
           safety_factor: float | None = _SAFETY_FACTOR) -> list[GridCheck]:  # fmt: skip
    """The systems and spacings that hold these loads, the fewest hangers first and then the least
    used. An empty list means that none does: hang the loads from more places, or stand
    them on racking (``supports.racking``).

    Parameters
    ----------
    loads
        What hangs from the grid.
    room
        The rectangle it covers in plan, in mm.
    only
        The systems to try, by their slugs; all of them when empty.
    safety_factor
        As for ``ratings``.

    Returns
    -------
    list[GridCheck]
        The ones with no problem.

    Raises
    ------
    SupportError
        As for ``ratings`` and ``check_grid``.
    """
    loads = list(loads)
    found = [
        check_grid(r, loads, room) for slug in only or (None,) for r in ratings(slug, safety_factor)
    ]
    return sorted((c for c in found if not c.problems), key=lambda c: (c.hangers, c.used_pct))


def _kg_per_m2(psf: float) -> float:
    return lb_to_kg(psf) / ft_to_m(1) ** 2


def _pct(share: float) -> str:
    return fmt(share * 100, "pct", places=0)


def _at(x_mm: float, y_mm: float) -> str:
    return f"({fmt(x_mm, 'mm', places=0, unit=False)}, {fmt(y_mm, 'mm', places=0)})"


def _middle(h: Hung) -> tuple[float, float]:
    x0, y0, x1, y1 = h.box
    return (x0 + x1) / 2, (y0 + y1) / 2


def _clusters(points: Sequence[Hung], wide: float, deep: float
              ) -> Iterator[tuple[str, float, list[tuple[float, float]]]]:  # fmt: skip
    """The points that a rectangle this wide and deep can cover at once: the heaviest one's name,
    their weight, and where they are. The rectangle's left side is at one point and its bottom at
    another, which is enough to find the heaviest."""
    cells: dict[tuple[int, int], list[tuple[float, float, Hung]]] = {}
    for h in points:
        x, y = _middle(h)
        cells.setdefault((math.floor(x / wide), math.floor(y / deep)), []).append((x, y, h))
    for (i, j), here in cells.items():
        around = [q for a in (i, i + 1) for b in (j - 1, j, j + 1) for q in cells.get((a, b), ())]
        for x, y, _ in here:
            right = [q for q in around if x <= q[0] < x + wide]
            for low in {q[1] for q in right if y - deep < q[1] <= y}:
                got = [q for q in right if low <= q[1] < low + deep]
                yield (max(got, key=lambda q: q[2].kg)[2].name, sum(q[2].kg for q in got),
                       [(q[0], q[1]) for q in got])  # fmt: skip


def _bay(v: float, start: float, step: float, count: int) -> int:
    return min(count - 1, max(0, int((v - start) / step)))


def _bays(h: Hung, room: Box, dx: float, dy: float, nx: int, ny: int
          ) -> list[tuple[tuple[int, int], float, float, float]]:  # fmt: skip
    """The bays a load is in: how much is in each, and where its middle is across the bay."""
    x0, y0, x1, y1 = h.box
    if h.is_point:
        x, y = _middle(h)
        i, j = _bay(x, room[0], dx, nx), _bay(y, room[1], dy, ny)
        return [((i, j), h.kg, (x - room[0]) / dx - i, (y - room[1]) / dy - j)]
    out = []
    for i in range(_bay(x0, room[0], dx, nx), _bay(x1, room[0], dx, nx) + 1):
        for j in range(_bay(y0, room[1], dy, ny), _bay(y1, room[1], dy, ny) + 1):
            a, b = max(x0, room[0] + i * dx), min(x1, room[0] + (i + 1) * dx)
            c, d = max(y0, room[1] + j * dy), min(y1, room[1] + (j + 1) * dy)
            if b - a > EPS and d - c > EPS:
                kg = h.kg * (b - a) * (d - c) / ((x1 - x0) * (y1 - y0))
                out.append(((i, j), kg, ((a + b) / 2 - room[0]) / dx - i,
                            ((c + d) / 2 - room[1]) / dy - j))  # fmt: skip
    return out


def _to_hangers(post_kg: dict[tuple[int, int], float], i: int, j: int, u: float, v: float,
                kg: float) -> None:  # fmt: skip
    """A bay's load shared among its four hangers by how near each is."""
    for a, across in ((0, 1 - u), (1, u)):
        for b, up in ((0, 1 - v), (1, v)):
            post_kg[i + a, j + b] += kg * across * up
