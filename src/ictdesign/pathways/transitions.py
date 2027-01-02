"""Where cables leave one kind of pathway for another: tray, conduit and J-hooks.

What a tray holds has to fit in whatever takes over from it. ``tray_holds`` counts the cables a
tray takes at its fill limit, and ``conduits_for`` the conduits that carry the same cables,
each within its own limit:

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.transitions import conduits_for, hook_lines, hooks_along, tray_holds
>>> tray_holds("generic:ladder-12x4", "cat6a")
339
>>> full = [CableLine.of("cat6a", 339)]
>>> [(size, len(conduits_for(full, f"emt-{size}"))) for size in (53, 78, 103)]
[(53, 19), (78, 7), (103, 5)]

``hook_lines`` does the same for J-hooks: the parallel lines of hooks the cables need.

>>> hook_lines(full, 4)
4

``hooks_along`` lays those lines out along a route, with the cables shared among them:

>>> from ictdesign.spaces.floor import Pathway, rect
>>> for way, held in hooks_along(Pathway("H", ((0, 0), (6000, 0))), full, 4):
...     print(way.name, way.points[0], held[0].count)
H1 (0.0, -377.4) 85
H2 (0.0, -125.8) 85
H3 (0.0, 125.8) 85
H4 (0.0, 377.4) 84

``through_conduits`` cuts a tray where it meets a closed ceiling and carries it across in an
array of conduits (``pathways.arrays``), then starts the tray again on the other side:

>>> tray = Pathway("T-1", ((500, 1500), (11500, 1500)), 304.8, 2700,
...                product="generic:ladder-12x4")
>>> x = through_conduits(tray, rect(4000, 0, 4000, 3000), full, "emt-103", rows=2)
>>> len(x.conduits), len(x.spare)
(6, 1)
>>> {name: sum(ln.count for ln in lines) for name, lines in x.cables.items()}  # doctest: +ELLIPSIS
{'T-1 conduit-A1': 68, 'T-1 conduit-A2': 68, 'T-1 conduit-A3': 68, 'T-1 conduit-B1': 68, ...}

``through_sleeves`` stops it at a wall instead, with a row of sleeves or firestop devices
(``pathways.sleeves``) for the cables, and starts it again on the far side:

>>> y = through_sleeves(tray, rect(6000, 0, 150, 3000), full, "sti-ez-path-44", spare_ways=1)
>>> y.before.points[-1], y.after.points[0], [(s.tag, s.ways) for s in y.sleeves]
((5797.0, 1500.0), (6353.0, 1500.0), [('T-1 sleeve', 5)])
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING

from ..cabling.cables import CableLine
from ..errors import ICTDesignError
from ..geometry.plan import Point, inside, offset_curve
from ..precision import EPS, PARALLEL, fmt
from ..spaces.floor import Pathway
from .arrays import conduit_array, spacing
from .components import carrier_of, product
from .conduit import calculate as fill_conduit
from .sleeves import Choice, choose, cover_mm, length_mm, place

if TYPE_CHECKING:
    from .drops import Sleeve

__all__ = [
    "GAP_MM", "HOOK_GAP_MM", "PAST_MM", "REACH_MM", "Crossing", "SleeveCrossing",
    "TransitionError",
    "conduits_for", "hook_lines", "hooks_along", "through_conduits", "through_sleeves",
    "tray_holds",
]  # fmt: skip

GAP_MM = 100.0  # from the end of a tray to the conduits, a design default
HOOK_GAP_MM = 150.0  # between lines of hooks side by side, room for a hand: a design default
PAST_MM = 300.0  # how far conduits run past a closed ceiling, to reach their ends: a design default
REACH_MM = 152.4  # the most an owner's standard lets a conduit end short of its tray: 6 in,
# University of Colorado Boulder, D7010 IT pathways, D7010.312(i)


class TransitionError(ICTDesignError, ValueError):
    """A change from one kind of pathway to another that can't be made."""


@dataclass(frozen=True, slots=True)
class Crossing:
    """A tray or hooks carried through a closed place in conduits: the run ``before`` and
    ``after`` it, the ``conduits`` between them, and the ``cables`` in each conduit by its name.
    The conduits left out of ``cables`` are ``spare``."""

    before: Pathway
    conduits: tuple[Pathway, ...]
    after: Pathway
    cables: Mapping[str, tuple[CableLine, ...]]

    @property
    def pathways(self) -> list[Pathway]:
        """All of it, in order along the route."""
        return [self.before, *self.conduits, self.after]

    @property
    def spare(self) -> list[str]:
        """The conduits with no cables."""
        return [w.name for w in self.conduits if w.name not in self.cables]


@dataclass(frozen=True, slots=True)
class SleeveCrossing:
    """A tray or hooks stopped at a wall: the run ``before`` it, the ``sleeves`` its cables go
    through, for ``Layout.pathway_items``, the run ``after`` it, and the ``choice`` they were
    sized by."""

    before: Pathway
    sleeves: tuple[Sleeve, ...]
    after: Pathway
    choice: Choice

    @property
    def pathways(self) -> list[Pathway]:
        """The two runs, in order along the route."""
        return [self.before, self.after]


def tray_holds(tray: Pathway | str, cable: CableLine | str, *, standard: str = "nec") -> int:
    """How many cables of one kind a tray takes at its fill limit.

    Parameters
    ----------
    tray
        The tray, or the product it is made of, such as ``generic:ladder-12x4``.
    cable
        The cable, or its type, such as ``cat6a``.
    standard
        The fill standard, one of ``pathways.tray.STANDARDS``.

    Returns
    -------
    int
        The count.
    """
    from .components import _TRAY_FILL
    from .tray import calculate

    prod = product(tray) if isinstance(tray, str) else carrier_of(tray)[1]
    kind = _TRAY_FILL.get(prod.carrier)
    if kind is None:
        raise TransitionError(f"{prod.name} is not a tray.")
    one = CableLine.of(cable, 1) if isinstance(cable, str) else replace(cable, count=1)
    r = calculate(standard, kind, prod.width_mm, prod.depth_mm, [one])
    return math.floor(r.max_area_mm2 / one.area_each_mm2 + EPS)


def conduits_for(lines: Sequence[CableLine], conduit: str) -> list[tuple[CableLine, ...]]:
    """The conduits that carry some cables, as what goes in each: as few as the fill limit
    allows, with each kind of cable shared evenly among them.

    Parameters
    ----------
    lines
        The cables.
    conduit
        The conduit's type and size, such as ``emt-103``.

    Returns
    -------
    list[tuple[CableLine, ...]]
        The cables in each conduit.

    Raises
    ------
    TransitionError
        If there are no cables, or one alone doesn't fit.
    """
    lines = [ln for ln in lines if ln.count]
    if not lines:
        raise TransitionError("Give at least one cable.")
    slug, _, size = conduit.rpartition("-")
    most = max(ln.od_mm for ln in lines)
    alone = [replace(next(ln for ln in lines if ln.od_mm == most), count=1)]
    if not fill_conduit(slug, int(size), alone).passes:
        raise TransitionError(f"A cable {fmt(most, 'mm', places=1)} across doesn't fit {conduit}.")
    total = sum(ln.count for ln in lines)
    bore = fill_conduit(slug, int(size), alone).conduit_area_mm2
    n = max(1, math.ceil(sum(ln.area_total_mm2 for ln in lines) / bore / 0.53 - EPS))
    while n < total:
        shares = _share(lines, n)
        if all(fill_conduit(slug, int(size), s).passes for s in shares):
            return shares
        n += 1
    return [(replace(ln, count=1),) for ln in lines for _ in range(ln.count)]


def _share(lines: Sequence[CableLine], n: int) -> list[tuple[CableLine, ...]]:
    """The cables dealt out to ``n`` conduits, each line going on where the last one stopped."""
    counts = [[0] * len(lines) for _ in range(n)]
    at = 0
    for k, ln in enumerate(lines):
        every, over = divmod(ln.count, n)
        for i in range(n):
            counts[(at + i) % n][k] = every + (i < over)
        at = (at + over) % n
    return [tuple(replace(ln, count=c) for ln, c in zip(lines, row, strict=True) if c)
            for row in counts]  # fmt: skip


def hook_lines(lines: Sequence[CableLine], size_in: float, spacing_m: float | None = None) -> int:
    """How many parallel lines of J-hooks carry some cables, by the count each hook holds and
    the load on it and its beam clamp (``pathways.jhooks``).

    Parameters
    ----------
    lines
        The cables.
    size_in
        The hooks' size in inches.
    spacing_m
        The distance between hooks; the library's usual one by default.

    Returns
    -------
    int
        The number of lines.
    """
    from .jhooks import SPACING_M, check_hook

    lines = [ln for ln in lines if ln.count]
    for n in range(1, sum(ln.count for ln in lines) + 1):
        shares = _share(lines, n)
        if not any(p.severity == "error" for s in shares
                   for p in check_hook(size_in, s, spacing_m or SPACING_M).problems):  # fmt: skip
            return n
    raise TransitionError(f"A {size_in:g} in J-hook doesn't hold even one of these cables.")


def hooks_along(way: Pathway, lines: Sequence[CableLine], size_in: float, *,
                spacing_m: float | None = None, gap_mm: float = HOOK_GAP_MM,
                ) -> list[tuple[Pathway, tuple[CableLine, ...]]]:  # fmt: skip
    """The parallel lines of J-hooks that carry some cables along a route, side by side and
    centered on it.

    Parameters
    ----------
    way
        The route, its height and its name, which the lines take with a number after it.
    lines
        The cables to carry.
    size_in
        The hooks' size in inches.
    spacing_m
        The hooks' distance to check the load at; the library's usual one by default.
    gap_mm
        Between one line's hooks and the next one's.

    Returns
    -------
    list[tuple[Pathway, tuple[CableLine, ...]]]
        Each line of hooks, with its cables.
    """
    from .jhooks import size_text

    n = hook_lines(lines, size_in, spacing_m)
    prod = product("generic:jhook-" + re.sub(r"[ /]+", "-", size_text(size_in)[:-3]))
    step = prod.width_mm + gap_mm
    out = []
    for i, share in enumerate(_share([ln for ln in lines if ln.count], n)):
        aside = ((n - 1) / 2 - i) * step
        points = tuple(offset_curve(way.points, aside)) if aside else way.points
        out.append((replace(way, name=f"{way.name}{i + 1}", points=points, width_mm=prod.width_mm,
                    product=prod.name, carrier=""), share))  # fmt: skip
    return out


def _crossed(way: Pathway, outline: Sequence[Point]) -> tuple[float, float]:
    """How far along the route it enters the outline and leaves it for the last time."""
    at, met = 0.0, []
    n = len(outline)
    for a, b in pairwise(way.points):
        dx, dy = b[0] - a[0], b[1] - a[1]
        for i in range(n):
            c, d = outline[i], outline[(i + 1) % n]
            ex, ey = d[0] - c[0], d[1] - c[1]
            den = dx * ey - dy * ex
            if abs(den) <= EPS:
                continue
            t = ((c[0] - a[0]) * ey - (c[1] - a[1]) * ex) / den
            s = ((c[0] - a[0]) * dy - (c[1] - a[1]) * dx) / den
            if -EPS <= t <= 1 + EPS and -EPS <= s <= 1 + EPS:
                met.append(at + t * math.hypot(dx, dy))
        at += math.hypot(dx, dy)
    if inside(way.points[0], outline) or inside(way.points[-1], outline):
        raise TransitionError(f"{way.name} has an end inside the closed ceiling: it must start and "
                              "end where someone can reach it.")  # fmt: skip
    if not met or max(met) - min(met) <= EPS:
        raise TransitionError(f"{way.name} doesn't cross the closed ceiling.")
    return min(met), max(met)


def _cut(way: Pathway, s0: float, s1: float) -> tuple[Point, ...]:
    """The part of a route from ``s0`` to ``s1`` along it."""
    out: list[Point] = []
    at = 0.0
    for a, b in pairwise(way.points):
        length = math.dist(a, b)
        for s in (s0, s1):
            if at - EPS <= s <= at + length + EPS:
                p = tuple(round(a[k] + (b[k] - a[k]) * (s - at) / length, 3) for k in (0, 1))
                if not out or math.dist(out[-1], p) > EPS:
                    out.append((p[0], p[1]))
        at += length
        if s0 + EPS < at < s1 - EPS and math.dist(out[-1], b) > EPS:
            out.append(b)
    return tuple(out)


def through_conduits(way: Pathway, closed: Sequence[Point], lines: Sequence[CableLine],
                     conduit: str = "emt-103", *, rows: int = 1, spare: int = 0,
                     spacing_mm: float | None = None, row_spacing_mm: float | None = None,
                     past_mm: float = PAST_MM, gap_mm: float = GAP_MM) -> Crossing:  # fmt: skip
    """A tray or a line of J-hooks cut where a closed ceiling starts, carried across it in
    conduits, and started again.

    The conduits stand in full columns, so a count that doesn't fill them leaves more spares than
    asked for. They are centered on the tray, the lowest row level with its bottom, and
    follow its turns with concentric bends.

    Parameters
    ----------
    way
        The tray, or the hooks.
    closed
        The outline of the place no one can reach, in plan.
    lines
        The cables to carry: today's, or the most the tray holds (``tray_holds``).
    conduit
        The conduits' type and size, such as ``emt-103``.
    rows
        How many rows they stand in.
    spare
        The least number of empty conduits to add.
    spacing_mm, row_spacing_mm
        As for ``arrays.conduit_array``.
    past_mm
        How far the conduits run past the closed ceiling at each end.
    gap_mm
        From the tray's end to the conduits, at most ``REACH_MM``.

    Returns
    -------
    Crossing
        The tray, the conduits with what is in each, and the tray again.

    Raises
    ------
    TransitionError
        If the tray doesn't cross the place, or has no room for the conduits' ends beside it.
    """
    if carrier_of(way)[0] == "conduit":
        raise TransitionError(f"{way.name} is a conduit already.")
    if rows < 1 or spare < 0:
        raise TransitionError("Give at least one row, and no fewer than 0 spares.")
    if not 0 <= gap_mm <= REACH_MM:
        raise TransitionError(
            f"The conduits must end within {fmt(REACH_MM, 'mm', places=0)} of "
            "the tray, so the cables aren't left hanging between them."
        )
    s0, s1 = _crossed(way, closed)
    s0, s1 = s0 - past_mm, s1 + past_mm
    total = sum(math.dist(a, b) for a, b in pairwise(way.points))
    if s0 - gap_mm <= EPS or s1 + gap_mm >= total - EPS:
        room = fmt(past_mm + gap_mm, "mm", places=0)
        raise TransitionError(f"{way.name} is too short beside the closed ceiling: the conduits "
                              f"and their gap take {room} of it at each end.")  # fmt: skip
    shares = conduits_for(lines, conduit)
    columns = math.ceil((len(shares) + spare) / rows)
    prod = product(f"conduit:{conduit}")
    middle = replace(way, name=f"{way.name} conduit", points=_cut(way, s0, s1),
                     width_mm=prod.outer_mm, product=prod.name, carrier="", fitted=(),
                     section_mm=None, bend_radius_mm=None, climb_deg=None, finish="",
                     source_id="", foot_mm=None, corner_radii_mm=(), slack_at=(),
                     held_by="", upper=())  # fmt: skip
    aside = (columns - 1) * spacing(prod, spacing_mm) / 2
    first = replace(middle, points=tuple(offset_curve(middle.points, aside))) if aside else middle
    pipes = conduit_array(first, columns=columns, rows=rows, spacing_mm=spacing_mm,
                          row_spacing_mm=row_spacing_mm)  # fmt: skip
    # Fill the lowest row first: pipes come row by row.
    held = {w.name: s for w, s in zip(pipes, shares, strict=False)}
    before, after = _ends(way, s0 - gap_mm, s1 + gap_mm)
    return Crossing(before, tuple(pipes), after, held)


def through_sleeves(way: Pathway, wall: Sequence[Point], lines: Sequence[CableLine],
                    product: str = "conduit:emt-103", *, spare_ways: int = 0,
                    rated: bool = False, gap_mm: float = GAP_MM,
                    tag: str = "") -> SleeveCrossing:  # fmt: skip
    """A tray or a line of J-hooks stopped at a wall, with a row of sleeves or firestop devices for
    its cables, and started again on the other side.

    As many as the cables need (``sleeves.choose``) stand side by side in the wall, centered on the
    tray, their bottoms level with its bottom so the cables lie straight through. A tray that
    stops leaves a gap to bond across, which ``pathways.joints`` finds and counts a jumper for.

    Parameters
    ----------
    way
        The tray, or the hooks. It meets the wall square on.
    wall
        The wall's outline in plan, such as a ``Keepout``'s.
    lines
        The cables to carry: today's, or the most the tray holds (``tray_holds``).
    product
        ``conduit:emt-103``, or the slug of a device of ``data/sleeves.toml``.
    spare_ways
        How many more to leave empty at least.
    rated
        Whether the wall is fire-rated.
    gap_mm
        From the tray's end to the sleeves', at most ``REACH_MM``.
    tag
        The row's tag; the pathway's name and ``sleeve`` by default.

    Returns
    -------
    SleeveCrossing
        The two runs, the sleeves with the cables in each, and how they were sized.

    Raises
    ------
    TransitionError
        If the tray doesn't cross the wall, turns in it or meets it at an angle, has no room for
        the sleeves' ends beside it, or needs a wider row than the wall.
    """
    if carrier_of(way)[0] == "conduit":
        raise TransitionError(f"{way.name} is a conduit: it goes through a wall itself.")
    if way.upper:
        raise TransitionError(f"{way.name} is stacked: take each of its tray tiers through by "
                              "itself (Pathway.tray_tiers).")  # fmt: skip
    if not 0 <= gap_mm <= REACH_MM:
        raise TransitionError(f"The sleeves must end within {fmt(REACH_MM, 'mm', places=0)} of "
                              "the tray, so the cables aren't left hanging.")  # fmt: skip
    s0, s1 = _crossed(way, wall)
    through = _cut(way, s0, s1)
    a, b = through[0], through[-1]
    thick = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / thick, (b[1] - a[1]) / thick
    faces = [(c, d) for c, d in pairwise((*wall, wall[0]))
             if any(_on_edge(p, c, d) for p in (a, b))]  # fmt: skip
    if len(through) > 2 or any(
            abs(ux * (d[0] - c[0]) + uy * (d[1] - c[1])) > PARALLEL * math.dist(c, d)
            for c, d in faces):  # fmt: skip
        raise TransitionError(f"{way.name} doesn't meet the wall square on: turn it before the "
                              "wall, so the sleeves go straight through.")  # fmt: skip
    lines = [ln for ln in lines if ln.count]
    choice = choose(product, lines, spare_ways=spare_ways)
    middle = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    high = max(h for _, h in choice.openings_mm)
    row = place(choice, tag or f"{way.name} sleeve", middle, lines=lines,
                facing_deg=round(math.degrees(math.atan2(-uy, ux)) % 360, 3),
                elevation_mm=round(way.elevation_mm + high / 2, 1), barrier_mm=round(thick, 1),
                rated=rated)  # fmt: skip
    # The row's ends against the wall's own, either way from the tray.
    wide = max(math.dist((s.x_mm, s.y_mm), middle) + cover_mm(s.product, s.ways)[0] / 2
               for s in row)  # fmt: skip
    aside = [(x - middle[0]) * -uy + (y - middle[1]) * ux for x, y in wall]
    if wide > min(max(aside), -min(aside)) + EPS:
        raise TransitionError(
            f"The sleeves of {way.name} take {fmt(2 * wide, 'mm', places=0)} of wall, and the "
            "wall ends before that: move the tray, or use a device that holds more cables."
        )
    out = max(0.0, (length_mm(row[0]) - thick) / 2) + gap_mm
    total = sum(math.dist(p, q) for p, q in pairwise(way.points))
    if s0 - out <= EPS or s1 + out >= total - EPS:
        raise TransitionError(f"{way.name} is too short beside the wall: the sleeves and their gap "
                              f"take {fmt(out, 'mm', places=0)} of it on each side.")  # fmt: skip
    before, after = _ends(way, s0 - out, s1 + out)
    return SleeveCrossing(before, tuple(row), after, choice)


def _on_edge(p: Point, a: Point, b: Point) -> bool:
    """Whether a point is on a line from ``a`` to ``b``, to a hundredth of a millimeter."""
    return math.dist(a, p) + math.dist(p, b) - math.dist(a, b) <= 0.01


def _ends(way: Pathway, s0: float, s1: float) -> tuple[Pathway, Pathway]:
    """A pathway up to ``s0`` along it and from ``s1`` on, each with the turns and the slack that
    are on it. Only the first rises from the floor or keeps the id of its source."""
    at, turns = 0.0, []
    for a, b in pairwise(way.points[:-1]):
        at += math.dist(a, b)
        turns.append(at)
    total = at + math.dist(*way.points[-2:])
    both = [_cut(way, 0.0, s0), _cut(way, s1, total)]
    radii = zip(turns, way.corner_radii_mm, strict=False)
    split: tuple[list[float], list[float]] = ([], [])
    for s, r in radii:
        split[s > s0].append(r)
    slack = [tuple(p for p in way.slack_at if any(_on_edge(p, a, b) for a, b in pairwise(ps)))
             for ps in both]  # fmt: skip
    return (replace(way, points=both[0], corner_radii_mm=tuple(split[0]), slack_at=slack[0]),
            replace(way, name=f"{way.name} after", points=both[1], foot_mm=None, source_id="",
                    corner_radii_mm=tuple(split[1]), slack_at=slack[1]))  # fmt: skip
