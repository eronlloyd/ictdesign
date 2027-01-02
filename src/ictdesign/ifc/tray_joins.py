"""The cable trays of another tool's model, joined as its fittings and risers join them.

A model has a tray as sections with fittings between them, each an element of its own, and says of
none which others it meets. ``join_trays`` works that out from where they are, so that the trays of
a ``Layout`` meet where the modeled ones do and ``routing`` can take cables from one to the next:

* the sections on each side of a **fitting** run on to where their centerlines cross, or to its
  middle, and sections in one line become one pathway;
* a **riser**, a section that stands upright (``stands``) or climbs (``slope_deg``), is no pathway
  of its own. The trays at its two ends run on to one point of the plan, over one another, which is
  how a ``Layout`` has a change of level (``pathways.components`` puts the riser and its bends
  back). Trays in line that a sloping section joins climb at its angle (``Pathway.climb_deg``);
* two bends with no section between them, or one fitting with a tray at its top and another at its
  underside, change level in the same way;
* a riser that comes up to a tray's end from below, and meets nothing there, is where that tray
  starts (``Pathway.foot_mm``), as one that rises from sleeves in the floor.

A riser with no tray at either end, or only past its top, is left out: a story's layout has nothing
to say of it.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from itertools import combinations
from typing import TYPE_CHECKING

from ..geometry.plan import convex_hull
from ..precision import PARALLEL

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..spaces.floor import Pathway

__all__ = ["Solid", "stands", "slope_deg", "join_trays"]

_JOIN_MM = 25.0  # a tray's end this close to a fitting is in it
_RISER_MM = 1200.0  # a plan longer than this is no upright tray's
_SIZE_MM = 10.0  # a riser's plan is a tray's cross section to within its rails
_LEAST_DEG = 5.0  # a section that climbs less than this is level, as modeled


@dataclass(frozen=True)
class Solid:
    """An element's points, in the layout's frame (mm, y south), and the box around them."""

    points: tuple[tuple[float, float, float], ...]
    x0_mm: float = 0.0
    y0_mm: float = 0.0
    z0_mm: float = 0.0
    x1_mm: float = 0.0
    y1_mm: float = 0.0
    z1_mm: float = 0.0

    @classmethod
    def of(cls, points: Sequence[tuple[float, float, float]]) -> Solid:
        """The solid with these points, and its box."""
        if not points:
            return cls(())
        ranges = [[p[k] for p in points] for k in range(3)]
        return cls(tuple(points), *(_r(min(vs)) for vs in ranges), *(_r(max(vs)) for vs in ranges))

    def __bool__(self) -> bool:
        return bool(self.points)

    @property
    def middle(self) -> tuple[float, float]:
        """The middle of its box in plan."""
        return (self.x0_mm + self.x1_mm) / 2, (self.y0_mm + self.y1_mm) / 2

    @property
    def height_mm(self) -> float:
        """How high its box is."""
        return self.z1_mm - self.z0_mm

    def near(self, x_mm: float, y_mm: float) -> bool:
        """Whether a point of the plan is in its box, or as good as in it."""
        return (self.x0_mm - _JOIN_MM <= x_mm <= self.x1_mm + _JOIN_MM
                and self.y0_mm - _JOIN_MM <= y_mm <= self.y1_mm + _JOIN_MM)  # fmt: skip

    def touches(self, other: Solid) -> bool:
        """Whether the two boxes meet."""
        return (
            max(self.x0_mm, other.x0_mm) <= min(self.x1_mm, other.x1_mm) + _JOIN_MM
            and max(self.y0_mm, other.y0_mm) <= min(self.y1_mm, other.y1_mm) + _JOIN_MM
            and max(self.z0_mm, other.z0_mm) <= min(self.z1_mm, other.z1_mm) + _JOIN_MM
        )


def _r(v: float) -> float:
    return round(v, 1) + 0.0


def stands(solid: Solid, level: Collection[tuple[float, float]]) -> bool:
    """Whether a tray section stands upright: it is higher than it is wide, or its plan is the
    cross section of a tray of the model.

    Parameters
    ----------
    solid
        The section.
    level
        The width and depth of each tray of the model that is surely level, in mm.

    Returns
    -------
    bool
        False for a level section, however short.

    Examples
    --------
    >>> box = [(x, y, z) for x in (0, 300) for y in (0, 100) for z in (2500, 2700)]
    >>> stands(Solid.of(box), {(300, 100)}), stands(Solid.of(box), {(300, 200)})
    (True, False)
    """
    short, long = sorted((solid.x1_mm - solid.x0_mm, solid.y1_mm - solid.y0_mm))
    if long > _RISER_MM or any(abs(solid.height_mm - deep) <= 1.0 for _, deep in level):
        return False
    return solid.height_mm > long or any(
        abs(long - max(size)) <= _SIZE_MM and abs(short - min(size)) <= _SIZE_MM for size in level
    )


def slope_deg(solid: Solid) -> float:
    """How steeply a tray section climbs.

    Parameters
    ----------
    solid
        The section.

    Returns
    -------
    float
        Its angle from level, in degrees; 0 for a level section and for an upright one.

    Examples
    --------
    >>> ramp = [(x, y, z + x) for x in (0, 1000) for y in (0, 300) for z in (2500, 2600)]
    >>> slope_deg(Solid.of(ramp))
    45.0
    """
    return _slope(solid)[0]


def _slope(solid: Solid) -> tuple[float, tuple[float, float]]:
    """A section's angle and the way it climbs in plan, (0, 0) for one that is level or upright.
    Its lowest points are at one end of it and its highest at the other."""
    if solid.height_mm <= 1.0:
        return 0.0, (0.0, 0.0)
    low = [p for p in solid.points if p[2] <= solid.z0_mm + 1.0]
    high = [p for p in solid.points if p[2] >= solid.z1_mm - 1.0]
    dx, dy = (sum(p[k] for p in high) / len(high) - sum(p[k] for p in low) / len(low)
              for k in (0, 1))  # fmt: skip
    far = math.hypot(dx, dy)
    if far <= 1.0:
        return 0.0, (0.0, 0.0)
    ux, uy = dx / far, dy / far
    side = convex_hull([(x * ux + y * uy, z) for x, y, z in solid.points])
    a, b = max(zip(side, side[1:] + side[:1], strict=True), key=lambda e: math.dist(*e))
    angle = math.degrees(math.atan2(abs(b[1] - a[1]), abs(b[0] - a[0])))
    if not _LEAST_DEG <= angle <= 90 - _LEAST_DEG:
        return 0.0, (0.0, 0.0)
    return round(angle, 1), (ux, uy)


@dataclass(frozen=True)
class _Change:
    """A change of level at ``at``: the heights of the trays that it joins there, and the angle of
    the section between them, None where it stands upright or no one can tell."""

    at: tuple[float, float]
    levels: tuple[float, ...]
    climb_deg: float | None = None
    foot_mm: float | None = None  # where a riser that meets nothing below starts


class _Trays:
    """A model's level sections while they are joined: each with its mark, by a number."""

    def __init__(self, found: Sequence[tuple[str, Pathway]]):
        self.ways = dict(enumerate(found))

    def ends(self, box: Solid, fits: Callable[[Pathway], bool]) -> list[tuple[int, int]]:
        """The ends, as a number and 0 or 1, that come to a box from outside and that ``fits``."""
        mx, my = box.middle
        out = []
        for i, (_, w) in self.ways.items():
            for k in (0, 1):
                (x, y), (fx, fy) = w.points[k], w.points[1 - k]
                inward = (x - fx) * (mx - x) + (y - fy) * (my - y)
                if box.near(x, y) and inward > 0 and fits(w):
                    out.append((i, k))
        return out

    def crossing(self, ends: Sequence[tuple[int, int]]) -> tuple[float, float] | None:
        """Where the centerlines of two of the ends cross, if any do."""
        lines = [self.ways[i][1].points for i, _ in ends]
        return next((x for a, b in combinations(lines, 2) if (x := _meet(a, b)) is not None), None)

    def run_on(self, ends: Sequence[tuple[int, int]], at: tuple[float, float]) -> None:
        """Take each end along its centerline to ``at``, or to beside it."""
        for i, k in ends:
            mark, w = self.ways[i]
            p = _on_line(at, w.points)
            if math.dist(p, at) <= _JOIN_MM:
                p = (_r(at[0]), _r(at[1]))
            pts = (p, w.points[1]) if k == 0 else (w.points[0], p)
            self.ways[i] = (mark, replace(w, points=pts))

    def heights(self, ends: Sequence[tuple[int, int]]) -> tuple[float, ...]:
        return tuple(sorted({self.ways[i][1].elevation_mm for i, _ in ends}))

    def under(self, riser: Solid) -> bool:
        """Whether a tray runs past the foot of a riser."""
        x, y = riser.middle
        return any(abs(w.elevation_mm + w.depth_mm / 2 - riser.z0_mm) <= w.depth_mm + _JOIN_MM
                   and _off_mm((x, y), w.points) <= w.width_mm / 2
                   for _, w in self.ways.values())  # fmt: skip

    def joined(self) -> list[Pathway]:
        """The sections, those in one line and alike made one."""
        again = True
        while again:
            again = False
            for i, j in combinations(self.ways, 2):
                one = _in_line(self.ways[i], self.ways[j])
                if one is not None:
                    self.ways[i] = one
                    del self.ways[j]
                    again = True
                    break
        return [w for _, w in self.ways.values()]


def join_trays(found: Sequence[tuple[str, Pathway]], fittings: Sequence[Solid],
               risers: Sequence[Solid]) -> list[Pathway]:  # fmt: skip
    """The trays of a model as pathways that meet where its trays do.

    Parameters
    ----------
    found
        Each level section as a straight pathway, with the mark the model gives it or "".
    fittings
        The bends, tees and other fittings.
    risers
        The sections that stand upright or climb.

    Returns
    -------
    list[Pathway]
        The pathways, each run of sections as one. Two may have the same name.
    """
    trays = _Trays(found)
    changes, used = [], set()
    for r in risers:
        change, taken = _by_riser(trays, r, fittings)
        changes.append(change)
        used |= taken
    for i in range(len(fittings)):
        if i not in used:
            change, taken = _by_fittings(trays, i, fittings, used)
            changes.append(change)
            used |= taken
    for i, f in enumerate(fittings):
        if i in used:
            continue
        ends = trays.ends(f, _level_with(f, None))
        trays.run_on(ends, trays.crossing(ends) or f.middle)
    return _with_changes(trays.joined(), [c for c in changes if c is not None])


def _level_with(f: Solid, top: bool | None) -> Callable[[Pathway], bool]:
    """What says of a tray whether it is level with the top of a fitting, or with its underside;
    with either when ``top`` is None."""

    def fits(w: Pathway) -> bool:
        over = abs(w.elevation_mm + w.depth_mm - f.z1_mm) <= _JOIN_MM
        under = abs(w.elevation_mm - f.z0_mm) <= _JOIN_MM
        return over or under if top is None else over if top else under

    return fits


def _comes_to(r: Solid, top: bool) -> Callable[[Pathway], bool]:
    """What says of a tray whether it is at the height of the top of a riser, or of its foot."""

    def fits(w: Pathway) -> bool:
        upper = w.elevation_mm > (r.z0_mm + r.z1_mm) / 2
        return (upper == top and w.elevation_mm <= r.z1_mm + _JOIN_MM
                and w.elevation_mm + w.depth_mm >= r.z0_mm - _JOIN_MM)  # fmt: skip

    return fits


def _by_riser(trays: _Trays, r: Solid, fittings: Sequence[Solid]
              ) -> tuple[_Change | None, set[int]]:  # fmt: skip
    """Join the trays at the two ends of a riser, by the fittings there if it has them."""
    angle, (ux, uy) = _slope(r)
    used: set[int] = set()
    sides = []
    for top in (False, True):
        i = _fitting_at(r, top, bool(angle), fittings)
        if i is None:  # the tray itself comes up to the riser
            ends = trays.ends(r, _comes_to(r, top))
        else:
            used.add(i)
            ends = trays.ends(fittings[i], _level_with(fittings[i], top))
        sides.append((i, ends))
    (foot, low), (_, high) = sides
    if not (low or high) or (angle and not (low and high)):
        return None, set()
    climb = None
    if angle:
        (hx, hy), _ = _end(trays, high[0])
        (lx, ly), _ = _end(trays, low[0])
        up = (hx - lx) * ux + (hy - ly) * uy > 0
        climb = angle if up else 90 - angle  # a section shorter than it is deep looks the other way
    starts = not low and foot is None and not trays.under(r)
    both = [*low, *high]
    trays.run_on(both, r.middle)
    return _Change((_r(r.middle[0]), _r(r.middle[1])), trays.heights(both), climb,
                   r.z0_mm if starts else None), used  # fmt: skip


def _end(trays: _Trays, end: tuple[int, int]) -> tuple[tuple[float, float], Pathway]:
    i, k = end
    w = trays.ways[i][1]
    return w.points[k], w


def _fitting_at(r: Solid, top: bool, sloping: bool, fittings: Sequence[Solid]) -> int | None:
    """The fitting at the top or at the foot of a riser: of those it runs into, the one that fits
    it best, since the bends of stacked trays lie inside one another."""
    z = r.z1_mm if top else r.z0_mm
    best: tuple[float, int] | None = None
    for i, f in enumerate(fittings):
        if not r.touches(f) or (f.z1_mm <= r.z1_mm if top else f.z0_mm >= r.z0_mm):
            continue
        if sloping:
            off = math.dist(r.middle, f.middle) + abs(z - (f.z0_mm + f.z1_mm) / 2)
        elif not f.near(*r.middle):
            continue
        else:
            sides = (r.x0_mm, r.x1_mm, f.x0_mm, f.x1_mm), (r.y0_mm, r.y1_mm, f.y0_mm, f.y1_mm)
            off = abs(z - (f.z0_mm if top else f.z1_mm)) + sum(
                min(abs(a0 - b0), abs(a1 - b1), abs(a0 + a1 - b0 - b1) / 2)
                for a0, a1, b0, b1 in sides)  # fmt: skip
        if best is None or off < best[0]:
            best = (off, i)
    return None if best is None else best[1]


def _by_fittings(trays: _Trays, i: int, fittings: Sequence[Solid], used: set[int]
                 ) -> tuple[_Change | None, set[int]]:  # fmt: skip
    """Join the trays that one fitting takes from one level to another, or that it does with the
    one under it."""
    f = fittings[i]
    high = trays.ends(f, _level_with(f, True))
    if not high or max(_end(trays, e)[1].depth_mm for e in high) + _JOIN_MM >= f.height_mm:
        return None, set()
    taken, foot = {i}, f
    low = trays.ends(f, _level_with(f, False))
    for j, g in enumerate(fittings):
        if low:
            break
        if j != i and j not in used and g.z1_mm < f.z1_mm and g.z0_mm < f.z0_mm and f.touches(g):
            low = trays.ends(g, _level_with(g, False))
            taken, foot = {i, j}, g
    if not low:
        return None, set()
    (a, upper), (b, lower) = _end(trays, high[0]), _end(trays, low[0])
    between = ((max(f.x0_mm, foot.x0_mm) + min(f.x1_mm, foot.x1_mm)) / 2,
               (max(f.y0_mm, foot.y0_mm) + min(f.y1_mm, foot.y1_mm)) / 2)  # fmt: skip
    across = trays.crossing([high[0], low[0]])
    climb = None
    if across is None:  # in line: two arcs one after the other, with nothing between them
        turn = 2 * math.degrees(
            math.atan2(upper.elevation_mm - lower.elevation_mm, math.dist(a, b))
        )
        climb = None if turn > 90 - _LEAST_DEG else round(turn, 1)
    at = across or between
    trays.run_on([*low, *high], at)
    return _Change((_r(at[0]), _r(at[1])), trays.heights([*low, *high]), climb), taken


def _with_changes(ways: list[Pathway], changes: Sequence[_Change]) -> list[Pathway]:
    """The pathways with the angle that they climb at and the height that they start from."""
    for c in changes:
        ends = [i for i, w in enumerate(ways) if w.elevation_mm in c.levels
                and c.at in (w.points[0], w.points[-1])]  # fmt: skip
        if c.climb_deg is not None:  # on the one that says nothing of another climb yet
            free = [i for i in ends if ways[i].climb_deg is None]
            if len(ends) > 1 and free:
                least = min(free, key=lambda i: sum(
                    d.at in (ways[i].points[0], ways[i].points[-1]) for d in changes))  # fmt: skip
                ways[least] = replace(ways[least], climb_deg=c.climb_deg)
        if c.foot_mm is not None and len(ends) == 1 and ways[ends[0]].foot_mm is None:
            w = ways[ends[0]]
            pts = w.points if w.points[0] == c.at else w.points[::-1]
            ways[ends[0]] = replace(w, points=pts, foot_mm=c.foot_mm)
    return ways


def _off_mm(p: tuple[float, float], line: Sequence[tuple[float, float]]) -> float:
    """How far a point is from a straight run."""
    (x1, y1), (x2, y2) = line[0], line[-1]
    n2 = (x2 - x1) ** 2 + (y2 - y1) ** 2
    t = min(1.0, max(0.0, ((p[0] - x1) * (x2 - x1) + (p[1] - y1) * (y2 - y1)) / n2))
    return math.dist(p, (x1 + t * (x2 - x1), y1 + t * (y2 - y1)))


def _meet(
    a: tuple[tuple[float, float], ...], b: tuple[tuple[float, float], ...]
) -> tuple[float, float] | None:
    """Where two lines, each through two points, cross; None when they are parallel."""
    (x1, y1), (x2, y2) = a
    (x3, y3), (x4, y4) = b
    d = (x2 - x1) * (y4 - y3) - (y2 - y1) * (x4 - x3)
    if abs(d) <= PARALLEL * math.dist(*a) * math.dist(*b):
        return None
    t = ((x3 - x1) * (y4 - y3) - (y3 - y1) * (x4 - x3)) / d
    return x1 + t * (x2 - x1), y1 + t * (y2 - y1)


def _on_line(p: tuple[float, float], line: tuple[tuple[float, float], ...]) -> tuple[float, float]:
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
