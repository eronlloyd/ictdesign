"""Trays, conduits and cables under a raised floor (#1140).

A pathway under a floor shares its space with the pedestals and the stringers of
``spaces.raised_floor``. This module checks that it fits there, and moves it where it doesn't:

* ``check_underfloor`` compares ``spaces.floor.Pathway`` runs with the floor: their height between
  the slab and the stringers, the pedestals and columns in their way, other runs they cross at the
  same height, and the airflow panels they lie under.
* ``between_posts`` moves runs sideways into the nearest lanes between the pedestals, and down
  where they are too close to the stringers.
* ``check_stands`` finds floor stands that land on a pedestal's base.
* ``bracket_loads`` shares the weight of a run out over brackets on the pedestals beside it.
* ``cutout`` puts an opening for a cable grommet in a panel, and ``check_cutouts`` says which ones
  are too near its edge, or cross two panels.
* ``underfloor_plan`` and ``underfloor_section`` draw it.

Power and telecom are kept apart by ``Layout.check``, with the layout's ``power_separation_mm``.
Heights are over the finished floor, so they are negative here, as a ``Pathway`` has them.

>>> from ictdesign.spaces.floor import Grid, Pathway, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> floor = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600), height_mm=600)
>>> space(floor)
Space(top_mm=-75.0, slab_mm=-600.0, between_mm=577.8)
>>> tray = Pathway("Row A", ((0, 1300), (6000, 1300)), 300, -200, "underfloor", depth_mm=100)
>>> for p in check_underfloor(floor, [tray]):
...     print(p.message)
Row A runs into 11 pedestals (P23, P24, P25, P26 and 7 more). Move it: see between_posts.
Row A is 25 mm under the stringers; leave 50 mm.
>>> (moved,) = between_posts(floor, [tray])
>>> moved.points, moved.elevation_mm
(((0.0, 1411), (6000.0, 1411)), -225.0)
>>> check_underfloor(floor, [moved])
[]
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import combinations, pairwise
from math import ceil, dist
from math import floor as floor_
from typing import TYPE_CHECKING

from ..data import by_slug
from ..geometry.plan import Box, Point, bounding_box, boxes_overlap
from ..precision import COINCIDENT_MM, fmt, snap, within
from ..problems import Problem
from ..spaces.floor import Pathway
from ..spaces.raised_floor import (
    _FILE,
    FloorLoad,
    RaisedFloor,
    RaisedFloorError,
    _both,
    _rule,
    framing_plan,
)
from ..units import STANDARD_GRAVITY, in_to_mm, lbf_to_n

if TYPE_CHECKING:
    from ..draw import Drawing
    from .components import Component

__all__ = ["Space", "space", "check_underfloor", "between_posts", "check_stands",
           "BracketLoad", "bracket_loads", "check_brackets", "cutout", "with_cutouts",
           "check_cutouts", "underfloor_plan", "underfloor_section"]  # fmt: skip

_SOURCE = "data/raised_floors.toml: framing-depth-mm, tray-clear-mm and post-clear-mm (ours)"


# --- the space under the floor -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Space:
    """The room for pathways under a floor: from ``slab_mm`` up to ``top_mm``, the underside of the
    stringers, both over the finished floor, and ``between_mm``, the clear width from one post to
    the next."""

    top_mm: float
    slab_mm: float
    between_mm: float

    @property
    def clear_mm(self) -> float:
        """The height from the slab to the stringers."""
        return snap(self.top_mm - self.slab_mm)


def _post_mm() -> float:
    return in_to_mm(by_slug(_FILE, "understructure")["bolted-stringer"]["post_in"])


def space(floor: RaisedFloor) -> Space:
    """The room there is under a floor.

    Parameters
    ----------
    floor
        The floor.

    Returns
    -------
    Space
        The room, with the depth of panel and stringer from the ``framing-depth-mm`` rule.
    """
    pitch = min(floor.grid.pitch_mm, floor.grid.py)
    return Space(-_rule("framing-depth-mm"), -float(floor.height_mm), round(pitch - _post_mm(), 1))


def _some(names: Sequence[str]) -> str:
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def _mm(v: float) -> str:
    return fmt(v, "length_mm", places=0)


def _ours(pathways: Iterable[Pathway]) -> list[Pathway]:
    return [w for w in pathways if w.kind == "underfloor"]


def _joined(a: Pathway, b: Pathway) -> bool:
    """Whether a fitting would join two runs where they meet."""
    return a.elevation_mm == b.elevation_mm and (a.service == "power") == (b.service == "power")


def check_underfloor(floor: RaisedFloor, pathways: Iterable[Pathway]) -> list[Problem]:
    """What is in the way of the pathways under a floor. Those of another kind are left out.

    The kinds of problem are ``underfloor-depth`` (a run reaches up into the stringers or down into
    the slab, and as a warning, it is nearer the stringers than the ``tray-clear-mm`` rule),
    ``underfloor-post`` (it runs into pedestals), ``underfloor-column`` (it runs into a column, a
    shaft or a ramp), ``underfloor-crossing`` (two runs are in one place at one height, where no
    fitting joins them: they carry power and telecom, or are at different heights that overlap)
    and as a warning ``underfloor-airflow`` (it lies under an airflow panel).

    Parameters
    ----------
    floor
        The floor.
    pathways
        The pathways, such as a layout's.

    Returns
    -------
    list[Problem]
        The problems, by pathway. Two pathways with one service at one elevation are joined by a
        fitting, so they are no problem.
    """
    room, ways = space(floor), _ours(pathways)
    clear, beside = _rule("tray-clear-mm"), _post_mm() / 2 + _rule("post-clear-mm")
    e = COINCIDENT_MM
    out: list[Problem] = []
    for w in ways:
        top, boxes = w.elevation_mm + w.depth_mm, w.boxes()
        hit = [p.name for p in floor.pedestals if any(
            b[0] - beside + e < p.x_mm < b[2] + beside - e
            and b[1] - beside + e < p.y_mm < b[3] + beside - e for b in boxes)]  # fmt: skip
        if hit:
            wide = w.width_mm + 2 * _rule("post-clear-mm") > room.between_mm + e
            tip = (f"It is too wide for the {_mm(room.between_mm)} between two posts." if wide
                   else "Move it: see between_posts.")  # fmt: skip
            out.append(Problem("underfloor-post", f"{w.name} runs into {len(hit)} "
                               f"{'pedestal' if len(hit) == 1 else 'pedestals'} ({_some(hit)}). "
                               f"{tip}", (w.name, *hit), source=_SOURCE))  # fmt: skip
        if w.elevation_mm < room.slab_mm - e:
            out.append(Problem("underfloor-depth", f"{w.name} is "
                               f"{_mm(room.slab_mm - w.elevation_mm)} down in the slab.",
                               (w.name,)))  # fmt: skip
        if top > room.top_mm + e:
            out.append(Problem("underfloor-depth", f"{w.name} reaches {_mm(top - room.top_mm)} up "
                               "into the stringers.", (w.name,), source=_SOURCE))  # fmt: skip
        elif top > room.top_mm - clear + e:
            out.append(Problem("underfloor-depth", f"{w.name} is {_mm(room.top_mm - top)} under "
                               f"the stringers; leave {_mm(clear)}.", (w.name,), "warning",
                               _SOURCE))  # fmt: skip
        if any(boxes_overlap(b, c) for b in boxes for c in floor.columns):
            out.append(Problem("underfloor-column", f"{w.name} runs into a column, a shaft or a "
                               "ramp.", (w.name,)))  # fmt: skip
        air = [t.name for t in floor.tiles if t.panel.kind == "airflow"
               and any(boxes_overlap(t.box, b) for b in boxes)]  # fmt: skip
        if air:
            out.append(Problem("underfloor-airflow", f"{w.name} lies under {len(air)} airflow "
                               f"{'panel' if len(air) == 1 else 'panels'} ({_some(air)}) and "
                               "blocks some of the air.", (w.name, *air), "warning"))  # fmt: skip
    for a, b in combinations(ways, 2):
        apart = max(a.elevation_mm - b.elevation_mm - b.depth_mm,
                    b.elevation_mm - a.elevation_mm - a.depth_mm)  # fmt: skip
        if _joined(a, b) or apart >= -e:
            continue
        if any(boxes_overlap(p, q) for p in a.boxes() for q in b.boxes()):
            out.append(Problem("underfloor-crossing", f"{a.name} and {b.name} cross at one "
                               f"height. Put one of them {_mm(-apart)} higher or lower.",
                               (a.name, b.name)))  # fmt: skip
    return out


def _level(a: Point, b: Point) -> bool:
    """Whether a leg runs along x."""
    return abs(a[0] - b[0]) >= abs(a[1] - b[1])


def _shift(at: Point, along_x: bool, others: Iterable[tuple[Pathway, Pathway]]) -> float:
    """How far the run has moved that a leg ends on at ``at``: 0 where there is none."""
    k = 0 if along_x else 1
    for old, new in others:
        for (a, b), (c, _) in zip(pairwise(old.points), pairwise(new.points), strict=True):
            lo, hi = sorted((a[1 - k], b[1 - k]))
            if (_level(a, b) != along_x and abs(at[k] - a[k]) <= old.width_mm / 2
                    and lo - old.width_mm / 2 <= at[1 - k] <= hi + old.width_mm / 2):  # fmt: skip
                return c[k] - a[k]
    return 0.0


def between_posts(floor: RaisedFloor, pathways: Iterable[Pathway]) -> list[Pathway]:
    """Pathways moved into the nearest lanes between the pedestals, each leg sideways, and down to
    keep the ``tray-clear-mm`` rule under the stringers. Where a lane is wide enough, a run also
    clears the pedestals' base plates, so that its stands do. An end that joins another of them
    follows it, and those with one service at one elevation stay level. Columns and crossings are
    not looked at: ``check_underfloor`` does.

    Parameters
    ----------
    floor
        The floor.
    pathways
        The pathways, square to the grid. Those of another kind come back as they are.

    Returns
    -------
    list[Pathway]
        The pathways in their new places, in the order given.

    Raises
    ------
    RaisedFloorError
        One is wider than a lane, deeper than the space, or not square to the grid.
    """
    given = list(pathways)
    room, g = space(floor), floor.grid
    beside = _post_mm() / 2 + _rule("post-clear-mm")

    def lane(w: Pathway, v: float, start: float, pitch: float) -> float:
        slack = beside + w.width_mm / 2
        if 2 * slack > pitch + COINCIDENT_MM:
            raise RaisedFloorError(f"{w.name} is {_mm(w.width_mm)} wide: too wide for the "
                                   f"{_mm(room.between_mm)} between two posts.")  # fmt: skip
        off = _rule("base-mm") / 2 + _rule("post-clear-mm") + w.width_mm / 2
        if 2 * off <= pitch:  # clear of the base plates too, for its stands
            slack = off
        line = start + (v - start) // pitch * pitch
        lo, hi = line + slack, line + pitch - slack
        if ceil(lo) <= floor_(hi):  # whole millimeters where there are any
            lo, hi = ceil(lo), floor_(hi)
        return min(max(v, lo), hi)

    moved: list[Pathway] = []
    for w in _ours(given):
        flat: list[bool] = []
        for a, b in pairwise(w.points):
            if min(abs(a[0] - b[0]), abs(a[1] - b[1])) > COINCIDENT_MM:
                raise RaisedFloorError(f"{w.name} isn't square to the floor's grid.")
            flat.append(_level(a, b))
        top = room.top_mm - _rule("tray-clear-mm") - w.depth_mm
        if top < room.slab_mm - COINCIDENT_MM:
            raise RaisedFloorError(f"{w.name} is {_mm(w.depth_mm)} deep: too deep for the "
                                   f"{_mm(room.clear_mm)} under the stringers.")  # fmt: skip
        points: list[Point] = []
        for n, (x, y) in enumerate(w.points):
            legs = flat[max(n - 1, 0) : n + 1]
            points.append((lane(w, x, g.origin_mm[0], g.pitch_mm) if False in legs else x,
                           lane(w, y, g.origin_mm[1], g.py) if True in legs else y))  # fmt: skip
        moved.append(replace(w, points=tuple(points), elevation_mm=min(w.elevation_mm, top)))
    pairs = list(zip(_ours(given), moved, strict=True))
    out = []
    for w, new in pairs:
        level = [(o, n) for o, n in pairs if _joined(o, w)]
        others = [(o, n) for o, n in level if o is not w]
        ends = list(new.points)
        for end, leg in ((0, 0), (-1, -2)):
            along_x = _level(w.points[leg], w.points[leg + 1])
            by = _shift(w.points[end], along_x, others)
            x, y = ends[end]
            ends[end] = (snap(x + by), y) if along_x else (x, snap(y + by))
        out.append(replace(new, points=tuple(ends),
                           elevation_mm=min(n.elevation_mm for _, n in level)))  # fmt: skip
    done = iter(out)
    return [next(done) if w.kind == "underfloor" else w for w in given]


# --- what holds it -------------------------------------------------------------------------


def check_stands(floor: RaisedFloor, parts: Iterable[Component]) -> list[Problem]:
    """Floor stands whose feet land on a pedestal's base plate. A stand is taken to be as wide as
    its tray, with the ``post-clear-mm`` rule around it.

    Parameters
    ----------
    floor
        The floor.
    parts
        A layout's installed pieces, from ``pathways.components.components``.

    Returns
    -------
    list[Problem]
        A ``stand-pedestal`` problem for each stand in the way.
    """
    around = _rule("base-mm") / 2 + _rule("post-clear-mm")
    out = []
    for c in parts:
        if c.kind != "support" or c.mount != "stand":
            continue
        x, y, _ = c.points[0]
        ux, uy = c.arms[0]
        across, along = abs(uy) * c.width_mm / 2 + around, abs(ux) * c.width_mm / 2 + around
        hit = [p.name for p in floor.pedestals
               if abs(p.x_mm - x) < across - COINCIDENT_MM
               and abs(p.y_mm - y) < along - COINCIDENT_MM]  # fmt: skip
        if hit:
            out.append(Problem("stand-pedestal", f"The floor stand {c.key} lands on the base of "
                               f"{_some(hit)}: move it along {c.pathway}, or move the run between "
                               "the pedestals.", (c.key, *hit), source=_SOURCE))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class BracketLoad:
    """What a run puts on the bracket at one ``pedestal``."""

    pathway: str
    pedestal: str
    load_kn: float


def bracket_loads(floor: RaisedFloor, pathway: Pathway, kg_per_m: float) -> list[BracketLoad]:
    """A run held by brackets on the posts at both its sides: what each carries. A bracket holds
    the run halfway to the next one along it, and the two sides share that by how near each is to
    the run's middle.

    Parameters
    ----------
    floor
        The floor.
    pathway
        The run, in a lane between the posts (``between_posts``).
    kg_per_m
        The weight of a meter of it, with all the cables it will carry.

    Returns
    -------
    list[BracketLoad]
        The loads, for each leg along the run.

    Raises
    ------
    RaisedFloorError
        A leg has no posts at one of its sides, or the weight is under 0.
    """
    if not 0 <= kg_per_m < float("inf"):
        raise RaisedFloorError(f"{pathway.name}: {kg_per_m} kg/m is not a weight.")
    out = []
    for (ax, ay), (bx, by) in pairwise(pathway.points):
        flat = abs(ax - bx) >= abs(ay - by)
        lo, hi, at = (*sorted((ax, bx)), ay) if flat else (*sorted((ay, by)), ax)
        posts = [((p.x_mm, p.y_mm) if flat else (p.y_mm, p.x_mm), p.name) for p in floor.pedestals]
        posts = [(q, n) for q, n in posts if lo - COINCIDENT_MM <= q[0] <= hi + COINCIDENT_MM]
        below = max((q[1] for q, _ in posts if q[1] <= at), default=None)
        above = min((q[1] for q, _ in posts if q[1] > at), default=None)
        if below is None or above is None:
            raise RaisedFloorError(f"{pathway.name} has no posts at one of its sides.")
        for line, share in ((below, (above - at) / (above - below)),
                            (above, (at - below) / (above - below))):  # fmt: skip
            row = sorted((q[0], n) for q, n in posts if q[1] == line)
            spots = [lo, *(v for v, _ in row), hi]
            for k, (v, name) in enumerate(row, 1):
                start = lo if k == 1 else (spots[k - 1] + v) / 2
                end = hi if k == len(row) else (v + spots[k + 1]) / 2
                kg = kg_per_m * (end - start) / 1000 * share
                out.append(BracketLoad(pathway.name, name, round(kg * STANDARD_GRAVITY / 1000, 3)))
    return out


def check_brackets(loads: Iterable[BracketLoad], *,
                   bracket_slug: str = "basket-bracket") -> list[Problem]:  # fmt: skip
    """Bracket loads against what one bracket carries.

    Parameters
    ----------
    loads
        The loads, from ``bracket_loads``.
    bracket_slug
        The bracket, in ``data/raised_floors.toml``.

    Returns
    -------
    list[Problem]
        A ``bracket`` problem for each run with too heavy a load, with its heaviest.

    Raises
    ------
    RaisedFloorError
        There is no such bracket.
    """
    rows = by_slug(_FILE, "bracket")
    if bracket_slug not in rows:
        raise RaisedFloorError(f"No bracket “{bracket_slug}”; one of {', '.join(rows)}.")
    most = lbf_to_n(rows[bracket_slug]["load_lb"]) / 1000
    over: dict[str, list[BracketLoad]] = {}
    for b in loads:
        if not within(b.load_kn, most):
            over.setdefault(b.pathway, []).append(b)
    return [Problem("bracket", f"{name}: {len(found)} of its brackets carry more than "
                    f"{_both(most)}, up to {_both(max(b.load_kn for b in found))}. Hold it with "
                    "stands on the slab between them.", tuple(b.pedestal for b in found),
                    source=rows[bracket_slug]["source"])
            for name, found in over.items()]  # fmt: skip


# --- cable cutouts -------------------------------------------------------------------------


def cutout(floor: RaisedFloor, tile: str, side: str = "") -> Box:
    """The opening for a brush grommet in a panel, as its maker has it cut.

    Parameters
    ----------
    floor
        The floor.
    tile
        The tile's name.
    side
        ``north``, ``south``, ``east`` or ``west`` for one at that edge, its long side along it;
        empty for one in the middle, its long side along x.

    Returns
    -------
    Box
        The opening, for ``with_cutouts``.

    Raises
    ------
    RaisedFloorError
        There is no such tile or side.
    """
    t = next((t for t in floor.tiles if t.name == tile), None)
    if t is None:
        raise RaisedFloorError(f"No tile {tile} on this floor.")
    if side not in ("", "north", "south", "east", "west"):
        raise RaisedFloorError(f"A cutout is at the north, south, east or west, not “{side}”.")
    r = by_slug(_FILE, "cutout")["grommet-edge" if side else "grommet-middle"]
    a, b, c, d = t.box
    w, h = r["long_mm"], r["short_mm"]
    if side in ("east", "west"):
        w, h = h, w
    x = {"west": a, "east": c - w}.get(side, (a + c - w) / 2)
    y = {"north": b, "south": d - h}.get(side, (b + d - h) / 2)
    return snap(x), snap(y), snap(x + w), snap(y + h)


def with_cutouts(floor: RaisedFloor, cutouts: Iterable[Box]) -> RaisedFloor:
    """The floor with more cutouts. Its checks count a panel with one as cut, since makers' ratings
    are for whole ones.

    Parameters
    ----------
    floor
        The floor.
    cutouts
        The openings.

    Returns
    -------
    RaisedFloor
        The floor.
    """
    return replace(floor, cutouts=(*floor.cutouts, *cutouts))


def check_cutouts(floor: RaisedFloor) -> list[Problem]:
    """What is wrong with a floor's cutouts.

    The kinds of problem are ``cutout-tile`` (it is on no tile, or lies over two) and as warnings
    ``cutout-edge`` (the strip of panel left at an edge is under the ``cutout-edge-mm`` rule; one
    right at an edge is measured from the others) and ``cutout-second`` (a panel has two).

    Parameters
    ----------
    floor
        The floor.

    Returns
    -------
    list[Problem]
        The problems, by cutout.
    """
    least = _rule("cutout-edge-mm")
    out, seen = [], set()
    for c in floor.cutouts:
        t = floor.tile_at(((c[0] + c[2]) / 2, (c[1] + c[3]) / 2))
        if t is None:
            out.append(Problem("cutout-tile", f"The cutout at ({c[0]:g}, {c[1]:g}) is on no tile."))
            continue
        left = c[0] - t.box[0], c[1] - t.box[1], t.box[2] - c[2], t.box[3] - c[3]
        if min(left) < -COINCIDENT_MM:
            out.append(Problem("cutout-tile", f"The cutout in {t.name} runs on into the next tile. "
                               "Give each panel its own.", (t.name,)))  # fmt: skip
            continue
        near = [v for v in left if v > COINCIDENT_MM and not within(least, v)]
        if near:
            out.append(Problem("cutout-edge", f"The cutout in {t.name} leaves {_mm(min(near))} of "
                               f"panel at an edge; leave {_mm(least)}, or cut it at the edge.",
                               (t.name,), "warning",
                               "data/raised_floors.toml: cutout-edge-mm"))  # fmt: skip
        if t.name in seen:
            out.append(Problem("cutout-second", f"{t.name} has more than one cutout. Ask the "
                               "floor's maker what it still carries.", (t.name,),
                               "warning"))  # fmt: skip
        seen.add(t.name)
    return out


# --- drawing -------------------------------------------------------------------------------

_FILL = {"power": "#feb2b2", "telecom": "#90cdf4", "shared": "#d6bcfa"}
_LINE = {"power": "#c53030", "telecom": "#2b6cb0", "shared": "#6b46c1"}


def underfloor_plan(floor: RaisedFloor, pathways: Iterable[Pathway],
                    loads: Iterable[FloorLoad] = (), *, title: str = "") -> Drawing:  # fmt: skip
    """The floor's framing with the pathways under it: telecom blue, power red, shared violet, and
    the posts a run goes into ringed in red.

    Parameters
    ----------
    floor
        The floor.
    pathways
        The pathways; those of another kind are left out.
    loads
        What stands on the floor.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Circle, Rect, Text

    ways = _ours(pathways)
    placed = list(loads)
    d = framing_plan(floor, placed, title=title)
    x0, y0, x1, y1 = bounding_box(floor.outline)
    em = min(floor.grid.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    line = em / 14
    for w in sorted(ways, key=lambda w: w.elevation_mm):
        color = _LINE.get(w.service, _LINE["telecom"])
        note = f"{w.name}, {w.width_mm:g} mm wide at {w.elevation_mm:g} mm"
        for a, b, c, e in w.boxes():
            d.add(Rect(a, b, c - a, e - b, fill=_FILL.get(w.service, _FILL["telecom"]),
                       stroke=color, width=line, layer="grid/trays", title=note))  # fmt: skip
    taken = [*(ld.box for ld in placed), *floor.cutouts]
    for w in ways:
        (ax, ay), (bx, by) = max(pairwise(w.points), key=lambda p: dist(*p))
        half = (len(w.name) * 0.25 * em, em * 0.45)
        others = [*taken, *(b for o in ways if o is not w for b in o.boxes())]
        x, y = next((q for q in ((ax + (bx - ax) * t, ay + (by - ay) * t)
                                 for t in (0.5, 0.35, 0.65, 0.2, 0.8, 0.02, 0.98))
                     if not any(boxes_overlap((q[0] - half[0], q[1] - half[1],
                                               q[0] + half[0], q[1] + half[1]), b)
                                for b in others)),
                    ((ax + bx) / 2, (ay + by) / 2))  # fmt: skip
        d.add(Text(x, y, w.name, em * 0.8, color="#1a202c",
                   halo="#ffffff", layer="notes"))  # fmt: skip
    for a, b, c, e in floor.cutouts:  # the panels are over the trays
        d.add(Rect(a, b, c - a, e - b, stroke="#1a202c", width=1.5 * line, layer="notes"))
    hit = {r for p in check_underfloor(floor, ways) if p.kind == "underfloor-post" for r in p.refs}
    for p in floor.pedestals:
        if p.name in hit:
            d.add(Circle(p.x_mm, p.y_mm, em / 2, stroke="#c53030", width=2.5 * line,
                         layer="notes", title=f"{p.name}: in the way"))  # fmt: skip
    x, y = x0, y1 + 2.8 * em
    for service in dict.fromkeys(w.service for w in ways):
        d.add(Rect(x, y, em, em, fill=_FILL.get(service, _FILL["telecom"]),
                   stroke=_LINE.get(service, _LINE["telecom"]), width=line, layer="notes"),
              Text(x + 1.4 * em, y + em / 2, f"{service.capitalize()} pathway", em * 0.8,
                   color="#1a202c", anchor="start", layer="notes"))  # fmt: skip
        x += (len(service) * 0.5 + 8) * em
    return d.fit(em)


def underfloor_section(floor: RaisedFloor, pathways: Iterable[Pathway], x_mm: float, *,
                       y_from_mm: float | None = None, y_to_mm: float | None = None,
                       title: str = "") -> Drawing:  # fmt: skip
    """A cut through the floor along a line of constant x, looking east: the slab, the pedestals
    behind the cut, the stringers and panels, and the pathways that cross it.

    Parameters
    ----------
    floor
        The floor.
    pathways
        The pathways; those of another kind are left out.
    x_mm
        Where to cut.
    y_from_mm, y_to_mm
        The stretch to draw; None for the room's edges.
    title
        A line over the section.

    Returns
    -------
    Drawing
        The section, in mm, with heights up the page.

    Raises
    ------
    RaisedFloorError
        The cut misses the floor.
    """
    from ..draw import Drawing, Line, Rect, Text

    _, y0, _, y1 = bounding_box(floor.outline)
    lo, hi = y0 if y_from_mm is None else y_from_mm, y1 if y_to_mm is None else y_to_mm
    tiles = [t for t in floor.tiles if t.box[0] <= x_mm < t.box[2] and t.box[1] < hi
             and t.box[3] > lo]  # fmt: skip
    if not tiles:
        raise RaisedFloorError(f"The cut at x = {x_mm:g} mm misses the floor.")
    room, h = space(floor), floor.height_mm
    em = min((hi - lo) / 45, h / 9)
    line, ink, steel = em / 14, "#1a202c", "#4a5568"
    d = Drawing(title=title or "Section through the raised floor", stroke=line, font=em)
    d.add(Rect(lo, h, hi - lo, 1.5 * em, fill="#cbd5e0", stroke=ink, width=line, layer="spaces"))
    d.add(Text((lo + hi) / 2, h + 0.75 * em, "Slab", em * 0.8, color=ink, layer="notes"))
    deep, panel_mm = -room.top_mm, -room.top_mm * 0.55
    behind = max(t.box[2] for t in tiles)
    base, post = _rule("base-mm"), _post_mm()
    for p in floor.pedestals:
        if abs(p.x_mm - behind) > COINCIDENT_MM or not lo <= p.y_mm <= hi:
            continue
        d.add(Rect(p.y_mm - post / 2, deep, post, h - deep, fill="#a0aec0", stroke=steel,
                   width=line, layer="underfloor/pedestals", title=p.name),
              Rect(p.y_mm - base / 2, h - em / 5, base, em / 5, fill=steel, stroke="none",
                   layer="underfloor/pedestals"))  # fmt: skip
    for t in tiles:
        a, b = max(t.box[1], lo), min(t.box[3], hi)
        d.add(Rect(a, 0, b - a, panel_mm, fill="#edf2f7" if t.cut else "#ffffff", stroke=ink,
                   width=line, layer="underfloor/panels", title=f"{t.name}: {t.panel.label}"),
              Rect(a, panel_mm, b - a, deep - panel_mm, fill="#e2e8f0", stroke=steel, width=line,
                   layer="underfloor/panels"),
              Text((a + b) / 2, -0.7 * em, t.name, em * 0.7, color=steel,
                   layer="dimensions"))  # fmt: skip
    for a, b, c, e in floor.cutouts:
        if a <= x_mm <= c and e > lo and b < hi:
            s, t_ = max(b, lo), min(e, hi)
            d.add(Rect(s, 0, t_ - s, panel_mm, fill="#2d3748", stroke=ink, width=line,
                       layer="underfloor/panels", title="Cable cutout"))  # fmt: skip
    for w in _ours(pathways):
        for a, b, c, e in w.boxes():
            if not a <= x_mm <= c or e <= lo or b >= hi:
                continue
            top, low = -w.elevation_mm - w.depth_mm, -w.elevation_mm
            label = low + 0.7 * em if low + 1.2 * em < h else top - 0.7 * em
            s, t_ = max(b, lo), min(e, hi)
            d.add(Rect(s, top, t_ - s, w.depth_mm, fill=_FILL.get(w.service, _FILL["telecom"]),
                       stroke=_LINE.get(w.service, _LINE["telecom"]), width=2 * line,
                       layer="pathways", title=w.name),
                  Text((s + t_) / 2, label, w.name, em * 0.7, color=ink, halo="#ffffff",
                       layer="notes"))  # fmt: skip
    x = lo - 1.2 * em
    d.add(Line(x, deep, x, h, stroke=steel, width=line, layer="dimensions"))
    for y in (deep, h):
        d.add(Line(x - em / 3, y, x + em / 3, y, stroke=steel, width=line, layer="dimensions"))
    d.add(Text(x - 0.7 * em, (deep + h) / 2, _mm(room.clear_mm), em * 0.7, color=steel,
               rotate=-90, layer="dimensions"))  # fmt: skip
    if title:
        d.add(Text(lo, -2.4 * em, title, em * 1.2, color=ink, anchor="start", layer="notes"))
    return d.fit(em)
