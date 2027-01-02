"""Trays, conduits and cables under a raised floor (#1140).

A pathway under a floor shares its space with the pedestals and the stringers of
``spaces.raised_floor``. This module checks that it fits there, and moves it where it doesn't:

* ``check_underfloor`` compares ``spaces.floor.Pathway`` runs with the floor: their height between
  the slab and the stringers, the pedestals and columns in their way, other runs they cross at the
  same height, and the airflow panels they lie under.
* ``between_posts`` moves runs sideways into the nearest lanes between the pedestals, and down
  where they are too close to the stringers.
* ``services_between_posts`` does so for the pipes, busways and power trays of
  ``pathways.services``, and keeps them off the trays as well.
* ``check_fittings`` finds bends, tees and crosses whose corners reach a pedestal.
* ``check_stands`` finds floor stands that land on a pedestal's base.
* ``brackets`` holds a run on the pedestals beside it, and ``bracket_loads`` shares its rated load
  over them as racking overhead does.
* ``cutout`` puts an opening for a cable grommet in a panel, and ``check_cutouts`` says which ones
  are too near its edge, or cross two panels.
* ``underfloor_plan`` and ``underfloor_section`` draw it.

What it has in common with pathways overhead is one piece of code: the pieces and their stands
(``components``), what runs into what (``clashes``), the load on each support (``trapezes``,
``racking``), the trays as drawn (``detail``) and the section's view (``spaces.hall``).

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

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from math import ceil, dist
from math import floor as floor_
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, inside
from ..precision import COINCIDENT_MM, fmt, snap, within
from ..problems import Problem
from ..spaces.floor import Pathway
from ..spaces.hall import ElevationView, elevation_band
from ..spaces.raised_floor import (
    FloorLoad,
    RaisedFloor,
    RaisedFloorError,
    floor_rule,
    framing_plan,
    load_text,
)
from ..units import STANDARD_GRAVITY, in_to_mm, lbf_to_n
from .clashes import Solid, check_crossings, joined, solids, touching
from .components import Component, carrier_of, components, fitting_outline, runs
from .detail import add_pathways
from .racking import load_kg_per_m
from .trapezes import carried_mm, rated_kg_per_m
from .tray_supports import size_for, support, supports

if TYPE_CHECKING:
    from ..draw import Drawing
    from ..spaces.floor import Layout
    from ..spaces.hall import SectionLine

__all__ = ["Space", "space", "posts_to_clear", "check_underfloor", "between_posts",
           "services_between_posts",
           "check_fittings", "check_stands", "BracketLoad", "on_posts", "brackets",
           "bracket_loads", "check_brackets", "cutout", "with_cutouts", "check_cutouts",
           "underfloor_plan", "underfloor_section"]  # fmt: skip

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
    return in_to_mm(by_slug("raised_floors", "understructure")["bolted-stringer"]["post_in"])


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
    return Space(
        -floor_rule("framing-depth-mm"), -float(floor.height_mm), round(pitch - _post_mm(), 1)
    )


def _some(names: Sequence[str]) -> str:
    return ", ".join(names[:4]) + (f" and {len(names) - 4} more" if len(names) > 4 else "")


def _mm(v: float) -> str:
    return fmt(v, "length_mm", places=0)


def _ours(pathways: Iterable[Pathway]) -> list[Pathway]:
    return [w for w in pathways if w.kind == "underfloor"]


def _posts(floor: RaisedFloor, half_mm: float) -> list[Solid]:
    """The pedestals as solids, ``half_mm`` each way from their middles."""
    room = space(floor)
    return [Solid(p.name, (p.x_mm - half_mm, p.y_mm - half_mm, p.x_mm + half_mm, p.y_mm + half_mm),
                  room.slab_mm, 0.0) for p in floor.pedestals]  # fmt: skip


def posts_to_clear(floor: RaisedFloor) -> list[Solid]:
    """The pedestals of a floor, each with the room that a pathway keeps to it.

    Parameters
    ----------
    floor
        The floor.

    Returns
    -------
    list[Solid]
        A box for each, from the slab up to the top of the floor.
    """
    return _posts(floor, _post_mm() / 2 + floor_rule("post-clear-mm"))


def check_underfloor(floor: RaisedFloor, pathways: Iterable[Pathway]) -> list[Problem]:
    """What is in the way of the pathways under a floor. Those of another kind are left out.

    The kinds of problem are ``underfloor-depth`` (a run reaches up into the stringers or down into
    the slab, and as a warning, it is nearer the stringers than the ``tray-clear-mm`` rule),
    ``underfloor-post`` (it runs into pedestals), ``underfloor-column`` (it runs into a column, a
    shaft or a ramp), ``pathway-crossing`` (``clashes.check_crossings``) and as warnings
    ``underfloor-airflow`` (it lies under an airflow panel) and ``underfloor-reach`` (the pedestals
    are out of reach of the brackets it is ``held_by``, so it stands on the slab: ``on_posts``).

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
    clear, e = floor_rule("tray-clear-mm"), COINCIDENT_MM
    posts = posts_to_clear(floor)
    out: list[Problem] = []
    for w in ways:
        top, boxes = w.elevation_mm + w.depth_mm, w.boxes()
        hit = touching(posts, solids(w))
        if hit:
            wide = w.width_mm + 2 * floor_rule("post-clear-mm") > room.between_mm + e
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
        out += _far_from_posts(floor, w)
    return out + check_crossings(ways)


def _far_from_posts(floor: RaisedFloor, w: Pathway) -> list[Problem]:
    """A raceway that is to be held by the pedestals, and lies too far from them."""
    kind = support(w.held_by) if w.held_by else None
    if kind is None or kind.mount != "post":
        return []
    prod = carrier_of(w)[1]
    size = size_for(kind, prod.width_mm)
    if size is None or prod.carrier not in kind.carriers:
        return [Problem("underfloor-reach", f"No {kind.slug} is made for {prod.name}, so {w.name} "
                        "stands on the slab.", (w.name,), "warning", kind.source)]  # fmt: skip
    most = size.arm_mm - prod.width_mm + (prod.width_mm + _post_mm()) / 2
    for a, b in pairwise(w.points):
        i = 1 if _level(a, b) else 0
        off = min(abs((p.x_mm, p.y_mm)[i] - a[i]) for p in floor.pedestals)
        if off > most + COINCIDENT_MM:
            return [Problem("underfloor-reach", f"{w.name} runs {_mm(off)} from the nearest "
                            f"pedestals, and a {kind.slug} reaches {_mm(floor_(most))}, so it "
                            "stands on the slab: move it nearer to one row of them.",
                            (w.name,), "warning", kind.source)]  # fmt: skip
    return []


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
    beside = _post_mm() / 2 + floor_rule("post-clear-mm")

    def lane(w: Pathway, v: float, start: float, pitch: float) -> float:
        slack = beside + w.width_mm / 2
        if 2 * slack > pitch + COINCIDENT_MM:
            raise RaisedFloorError(f"{w.name} is {_mm(w.width_mm)} wide: too wide for the "
                                   f"{_mm(room.between_mm)} between two posts.")  # fmt: skip
        off = floor_rule("base-mm") / 2 + floor_rule("post-clear-mm") + w.width_mm / 2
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
        top = room.top_mm - floor_rule("tray-clear-mm") - w.depth_mm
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
        level = [(o, n) for o, n in pairs if joined(o, w)]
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


def services_between_posts(floor: RaisedFloor, layout: Layout, names: Iterable[str],
                           others: Iterable[Pathway] = (), posts: Iterable[Box] = ()
                           ) -> Layout:  # fmt: skip
    """A layout with some of its services under the floor moved sideways, each to the nearest place
    where it passes between the pedestals and beside the columns, the trays and the services already
    there. They
    are placed in the order given, and keep their heights. One that finds no such place within a
    tile of where it is meant to be only clears the pedestals: ``services.check_services`` names
    what it runs into.

    Parameters
    ----------
    floor
        The floor.
    layout
        The layout. It is left as it is.
    names
        The services: names of its ``service_runs``, or of power trays among its pathways. Those
        overhead stay where they are.
    others
        More under the floor to keep off, such as the upper tiers of its trays.
    posts
        What goes down to the slab beside the columns, such as racking posts, as boxes in plan.

    Returns
    -------
    Layout
        A copy with them in their places.

    Raises
    ------
    RaisedFloorError
        One is too wide to pass between two pedestals.
    """
    from .services import as_pathways, column_boxes, service_rule

    gap, g = service_rule("service-gap-mm"), floor.grid
    beside = _post_mm() / 2 + floor_rule("post-clear-mm")
    names, columns = list(dict.fromkeys(names)), [*column_boxes(layout), *posts]
    every = {w.name: w for w in [*layout.pathways, *as_pathways(layout)] if w.elevation_mm < 0}
    # The tray a carrier of the catalog is, not the size its pathway was given.
    sizes = {c.pathway: (c.width_mm, c.depth_mm) for c in components(
        replace(layout, pathways=list(every.values()), service_runs=[]))
        if c.kind == "segment"}  # fmt: skip
    every = {n: replace(w, width_mm=sizes[n][0], depth_mm=sizes[n][1]) if n in sizes else w
             for n, w in every.items()}  # fmt: skip
    there = [w for n, w in every.items() if n not in names] + list(others)
    at: dict[str, float] = {}
    for name in names:
        w = every.get(name)
        if w is None:
            continue
        along_x = _level(*w.points)
        k = 1 if along_x else 0  # the axis it may move along
        start, pitch = g.origin_mm[k], g.py if along_x else g.pitch_mm
        half, want = w.width_mm / 2, w.points[0][k]
        if 2 * (beside + half) > pitch + COINCIDENT_MM:
            raise RaisedFloorError(f"{name} is {_mm(w.width_mm)} wide: too wide for the "
                                   f"{_mm(space(floor).between_mm)} between two "
                                   "posts.")  # fmt: skip
        first = floor_((want - start) / pitch)
        shut = [(start + n * pitch - beside - half, start + n * pitch + beside + half)
                for n in range(first - 1, first + 4)]  # fmt: skip
        lo, hi = sorted((w.points[0][1 - k], w.points[1][1 - k]))
        shut += [(c[k] - gap - half, c[k + 2] + gap + half) for c in columns
                 if c[1 - k] < hi + gap and c[3 - k] > lo - gap]  # fmt: skip
        fixed = len(shut)
        for o in there:
            if (o.elevation_mm < w.elevation_mm + w.depth_mm + gap
                    and w.elevation_mm < o.elevation_mm + o.depth_mm + gap):  # fmt: skip
                shut += [(b[k] - gap - half, b[k + 2] + gap + half) for b in o.boxes()
                         if b[1 - k] < hi and b[3 - k] > lo]  # fmt: skip

        def nearest(bars: Sequence[tuple[float, float]], want: float = want) -> float | None:
            """The place nearest the one wanted that is in none of some stretches."""
            ends = [want, *(ceil(b) for _, b in bars), *(floor_(a) for a, _ in bars)]
            free = [v for v in ends if not any(a + COINCIDENT_MM < v < b - COINCIDENT_MM
                                               for a, b in bars)]  # fmt: skip
            return min(free, key=lambda v: (abs(v - want), v), default=None)

        v = nearest(shut)
        if v is None or abs(v - want) > pitch:
            v = nearest(shut[:fixed])
            if v is None or abs(v - want) > pitch:
                v = nearest(shut[:5])
        assert v is not None  # a lane it fits in is always free of posts
        at[name] = v
        there.append(replace(w, points=_across(w.points, k, v)))
    return replace(
        layout,
        pathways=[replace(w, points=_across(w.points, 1 if _level(*w.points[:2]) else 0,
                                            at[w.name])) if w.name in at else w
                  for w in layout.pathways],
        service_runs=[replace(r, points=_across(r.points, 1 if _level(*r.points) else 0,
                                                at[r.name])) if r.name in at else r
                      for r in layout.service_runs])  # fmt: skip


def _across(points: Sequence[Point], k: int, v: float) -> Any:
    """A straight run's points, moved to ``v`` across it."""
    return tuple((p[0], v) if k else (v, p[1]) for p in points)


def check_fittings(floor: RaisedFloor, parts: Iterable[Component]) -> list[Problem]:
    """Bends, tees and crosses under the floor that reach a pedestal's post. Two trays that each
    pass between the posts can still meet in a fitting whose inside corner sweeps too wide for
    them.

    Parameters
    ----------
    floor
        The floor.
    parts
        A layout's installed pieces, from ``pathways.components.components``.

    Returns
    -------
    list[Problem]
        An ``underfloor-fitting`` problem for each fitting in the way.
    """
    free = _post_mm() / 2 + floor_rule("post-clear-mm")
    posts = _posts(floor, free)
    out = []
    for c in parts:
        if c.kind in ("segment", "support") or c.points[0][2] >= 0:
            continue
        outline = _outline(c)
        if not outline:
            continue
        x0, y0, x1, y1 = bounding_box(outline)
        hit = [s.name for s in posts for a, b, c1, d in [s.box]
               if boxes_overlap(s.box, (x0, y0, x1, y1))
               and (any(inside(p, outline) for p in ((a, b), (c1, b), (c1, d), (a, d)))
                    or any(a < x < c1 and b < y < d for x, y in outline))]  # fmt: skip
        if hit:
            out.append(Problem("underfloor-fitting", f"The {c.kind} {c.key} reaches "
                               f"{'a pedestal' if len(hit) == 1 else 'pedestals'} "
                               f"({_some(hit)}): give its trays a smaller bend_radius_mm, or "
                               "narrower trays.", (c.pathway, *hit), source=_SOURCE))  # fmt: skip
    return out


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
    around = floor_rule("base-mm") / 2
    bases, free = _posts(floor, around), floor_rule("post-clear-mm")
    out = []
    for c in parts:
        if c.kind != "support" or c.mount != "stand":
            continue
        (x, y, z), (ux, uy) = c.points[0], c.arms[0]
        w, h = abs(uy) * c.width_mm / 2 + free, abs(ux) * c.width_mm / 2 + free
        hit = touching(bases, [Solid(c.key, (x - w, y - h, x + w, y + h), -floor.height_mm, z)])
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
    bracket: str = ""  # a slug of ``data/tray_supports.toml``; "" for the one it is checked as
    most_kn: float | None = None  # what that one holds; None where no load is published


def on_posts(floor: RaisedFloor, layout: Layout,
             parts: Iterable[Component] | None = None) -> list[Component]:  # fmt: skip
    """A layout's installed pieces with the pathways whose ``held_by`` is ``post-bracket``, for
    fiber raceway, or ``post-clamp``, for tray, held by an arm on a pedestal at each row of them,
    in place of stands. A layout alone does not know where the pedestals are, so ``components``
    gives such a pathway stands.

    Parameters
    ----------
    floor
        The floor.
    layout
        The layout.
    parts
        Its pieces; ``components(layout)`` by default.

    Returns
    -------
    list[Component]
        The pieces. A pathway too far from the pedestals for the arms keeps its stands.
    """
    given = components(layout) if parts is None else list(parts)
    ours = {w.name: w.held_by for w in layout.pathways if w.kind == "underfloor" and w.held_by
            and support(w.held_by).mount == "post"}  # fmt: skip
    if not ours:
        return given
    held = [c for c in brackets(floor, [c for c in given if c.pathway in ours], held_by=ours)
            if c.kind == "support"]  # fmt: skip
    for c in held:
        if c.mount == "bracket":
            ours.pop(c.pathway, None)
    return [c for c in given if c.kind != "support" or c.pathway not in ours] + [
        c for c in held if c.pathway in ours]  # fmt: skip


_POST_BRACKET = "post-bracket"  # what holds a raceway on one pedestal, in data/tray_supports.toml


def _one_post(floor: RaisedFloor, run: Component, at: Point, flat: bool,
              slug: str) -> Point | None:  # fmt: skip
    """The pedestal beside a pathway whose bracket reaches past it, or None."""
    kind = support(slug)
    if run.carrier not in kind.carriers:
        return None
    row = [(p.x_mm, p.y_mm) for p in floor.pedestals
           if abs((p.x_mm - at[0]) if flat else (p.y_mm - at[1])) <= COINCIDENT_MM]  # fmt: skip
    post = min(row, key=lambda q: dist(q, at), default=None)
    if post is None:
        return None
    gap = dist(post, at) - run.width_mm / 2 - _post_mm() / 2
    return post if gap >= 0 and size_for(kind, run.width_mm, gap) else None


def brackets(floor: RaisedFloor, parts: Iterable[Component], *,
             held_by: Mapping[str, str] | None = None) -> list[Component]:  # fmt: skip
    """A layout's installed pieces with the runs under the floor held by brackets on the
    pedestals in place of stands: a pair of them at each two posts a run passes between, or for a
    fiber raceway one arm on the nearer post, where that reaches.

    Parameters
    ----------
    floor
        The floor.
    parts
        The pieces, from ``pathways.components.components``.
    held_by
        The arm on one pedestal that holds a pathway, by its name, in place of the usual ones, as
        ``post-clamp`` of ``data/tray_supports.toml`` for a tray.

    Returns
    -------
    list[Component]
        The pieces, each pair of brackets one ``support`` with the ``bracket`` mount, and an arm on
        one pedestal one with its own slug as its mount, such as ``post-bracket``, for
        ``trapezes.carried_mm`` and ``bracket_loads``.
    """
    given = list(parts)
    out = [c for c in given if c.mount != "stand"]
    for run in runs(given):
        (ax, ay, z), (bx, by, _) = run.points[0], run.points[-1]
        if run.kind != "segment" or z >= 0:
            continue
        flat = _level((ax, ay), (bx, by))
        lo, hi = sorted((ax, bx) if flat else (ay, by))
        rows = sorted({p.x_mm if flat else p.y_mm for p in floor.pedestals})
        for n, v in enumerate(
            (v for v in rows if lo - COINCIDENT_MM <= v <= hi + COINCIDENT_MM), 1
        ):
            at = (v, ay, z) if flat else (ax, v, z)
            along = (1.0, 0.0) if flat else (0.0, 1.0)
            arm = (held_by or {}).get(run.pathway, _POST_BRACKET)
            post = _one_post(floor, run, at[:2], flat, arm)
            mount, end = ("bracket", at) if post is None else (arm, (*post, z))
            out.append(replace(run, key=f"{run.key}:support:{n}", kind="support", mount=mount,
                               points=(at, end), arms=(along,), spools=()))  # fmt: skip
    return out


def bracket_loads(
    floor: RaisedFloor,
    layout: Layout,
    parts: Sequence[Component] | None = None,
    *,
    kg_per_m: Mapping[str, float] | None = None,
) -> tuple[list[BracketLoad], list[Problem]]:
    """What the brackets on the pedestals carry. As overhead (``racking.loads_on``), each pair
    takes its run from halfway to the pair before to halfway to the next, or more where the tray
    runs on over it (``trapezes.carried_mm``), at the tray's full rated load and the assumed weight
    of the tray itself. The two share it by how near each is to the run's middle.

    Parameters
    ----------
    floor
        The floor.
    layout
        The layout, its runs in lanes between the posts (``between_posts``).
    parts
        Its pieces, held by ``brackets``; None for all its underfloor runs.
    kg_per_m
        The weight of a pathway itself, by its name, in place of the assumed one; for a carrier
        with no rated load, such as conduit, the weight of its cables as well.

    Returns
    -------
    tuple[list[BracketLoad], list[Problem]]
        The loads, and a ``load-unknown`` warning for each pathway with no rated load and no weight
        given.

    Raises
    ------
    RaisedFloorError
        A run has no posts at one of its sides, or ``kg_per_m`` names no pathway.
    """
    held = brackets(floor, components(layout)) if parts is None else list(parts)
    given = kg_per_m or {}
    if unknown := sorted(set(given) - {w.name for w in layout.pathways}):
        raise RaisedFloorError(f"No pathway named {', '.join(unknown)}.")
    length_mm = carried_mm(held)
    out: list[BracketLoad] = []
    unrated = set()
    for c in held:
        arm = next((s for s in supports() if s.slug == c.mount and s.mount == "post"), None)
        if c.mount != "bracket" and arm is None:
            continue
        kg_m = load_kg_per_m(c, given.get(c.pathway))
        if rated_kg_per_m(c) is None and c.pathway not in given:
            unrated.add(c.pathway)
        (x, y, _), (ux, _) = c.points[0], c.arms[0]
        if arm is not None:  # all of it is on the one post
            post = min(floor.pedestals, key=lambda p: dist((p.x_mm, p.y_mm), c.points[1][:2]))
            kn = kg_m * length_mm[c.key] / 1000 * STANDARD_GRAVITY / 1000
            size = size_for(arm, c.width_mm)
            most = size.load_kg if size else None
            most_kn = None if most is None else most * STANDARD_GRAVITY / 1000
            out.append(BracketLoad(c.pathway, post.name, round(kn, 3), c.mount, most_kn))
            continue
        across = [((p.y_mm, y) if ux else (p.x_mm, x), p.name) for p in floor.pedestals
                  if abs((p.x_mm - x) if ux else (p.y_mm - y)) <= COINCIDENT_MM]  # fmt: skip
        low = max(((v, n) for (v, at), n in across if v <= at), default=None)
        high = min(((v, n) for (v, at), n in across if v > at), default=None)
        if low is None or high is None:
            raise RaisedFloorError(f"{c.pathway} has no posts at one of its sides.")
        kn = kg_m * length_mm[c.key] / 1000 * STANDARD_GRAVITY / 1000
        at = (y if ux else x) - low[0]
        part = at / (high[0] - low[0])
        out += [BracketLoad(c.pathway, low[1], round(kn * (1 - part), 3)),
                BracketLoad(c.pathway, high[1], round(kn * part, 3))]  # fmt: skip
    return out, [Problem("load-unknown", f"{name} has no rated load, so its brackets are checked "
                         "without its cables: give its weight in kg_per_m.", (name,), "warning")
                 for name in sorted(unrated)]  # fmt: skip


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
        A ``bracket`` problem for each run with too heavy a load, with its heaviest, and a
        ``bracket-unrated`` warning for each on brackets with no published load.

    Raises
    ------
    RaisedFloorError
        There is no such bracket.
    """
    rows = by_slug("raised_floors", "bracket")
    if bracket_slug not in rows:
        raise RaisedFloorError(f"No bracket “{bracket_slug}”; one of {', '.join(rows)}.")
    most = lbf_to_n(rows[bracket_slug]["load_lb"]) / 1000
    over: dict[str, list[BracketLoad]] = {}
    unrated: dict[str, BracketLoad] = {}
    for b in loads:
        if b.most_kn is not None:
            if not within(b.load_kn, b.most_kn):
                over.setdefault(b.pathway, []).append(b)
        elif b.bracket:
            unrated[b.pathway] = max(unrated.get(b.pathway, b), b, key=lambda b: b.load_kn)
        elif not within(b.load_kn, most):
            over.setdefault(b.pathway, []).append(b)
    return [Problem("bracket", f"{name}: {len(found)} of its brackets carry more than "
                    f"{load_text(found[0].most_kn or most)}, up to "
                    f"{load_text(max(b.load_kn for b in found))}. Hold it "
                    "with stands on the slab between them.", tuple(b.pedestal for b in found),
                    source=support(found[0].bracket).source if found[0].bracket
                    else rows[bracket_slug]["source"])
            for name, found in over.items()] + [
        Problem("bracket-unrated", f"Each bracket of {name} carries up to {load_text(b.load_kn)}, "
                f"and no load is published for a {b.bracket}: ask its maker.", (b.pedestal,),
                "warning", support(b.bracket).source)
        for name, b in unrated.items()]  # fmt: skip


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
    r = by_slug("raised_floors", "cutout")["grommet-edge" if side else "grommet-middle"]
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
    least = floor_rule("cutout-edge-mm")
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

_FILL = {"power": "#feb2b2", "telecom": "#63b3ed", "shared": "#63b3ed",
         "coolant": "#a5d8ff"}  # fmt: skip
_SWATCH = {**_FILL, "telecom": "#a1d1f4", "shared": "#a1d1f4"}  # as a tray's open mesh shows it
_LINE = {"power": "#c53030", "telecom": "#2b6cb0", "shared": "#2b6cb0",
         "coolant": "#1c7ed6"}  # fmt: skip
_LABEL = {"power": "Power pathway", "telecom": "Telecom pathway", "shared": "Telecom pathway"}


def _outline(c: Component) -> tuple[Point, ...]:
    """A straight piece's or a fitting's outline in plan; empty for a support or a waterfall."""
    if c.kind == "segment":
        (ax, ay, _), (bx, by, _) = c.points[0], c.points[-1]
        ux, uy = (bx - ax) / c.length_mm, (by - ay) / c.length_mm
        nx, ny = uy * c.width_mm / 2, -ux * c.width_mm / 2
        return ((ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny))
    return tuple(fitting_outline(c)[0]) if c.reach_mm > 0 and not c.vertical else ()


def underfloor_plan(floor: RaisedFloor, layout: Layout, loads: Iterable[FloorLoad] = (), *,
                    parts: Sequence[Component] | None = None,
                    title: str = "") -> Drawing:  # fmt: skip
    """The floor's framing with the pathways under it, drawn as installed by the code that draws
    them overhead (``detail.add_pathways``), over a tint for telecom or power. The posts a run goes
    into are ringed in red.

    Parameters
    ----------
    floor
        The floor.
    layout
        The layout. Its overhead pathways are left out.
    loads
        What stands on the floor.
    parts
        Its installed pieces; None for all its underfloor runs, on stands or, where a raceway's
        ``held_by`` says so, on the pedestals (``on_posts``).
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Circle, Polygon, Rect, Text

    ways, placed = _ours(layout.pathways), list(loads)
    under = replace(layout, pathways=ways)
    d = framing_plan(floor, placed, title=title)
    x0, y0, x1, y1 = bounding_box(floor.outline)
    em = min(floor.grid.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    line = em / 14
    names = {w.name for w in ways}
    own = [c for c in (on_posts(floor, under) if parts is None else parts) if c.pathway in names]
    own.sort(key=lambda c: c.points[0][2])  # the lowest first, so that the upper ones cross over
    over = [i for i in d.items if getattr(i, "layer", "") == "equipment"]
    d.items = [i for i in d.items if getattr(i, "layer", "") != "equipment"]
    for part in own:
        outline = _outline(part)
        if outline:
            d.add(Polygon(outline, fill=_FILL[part.service], stroke=_LINE[part.service],
                          width=line, layer="underfloor", title=part.pathway))  # fmt: skip
    add_pathways(d, under, parts=own, legend=False, problems=False, radii=False, centerlines=False)
    for i in over:  # the cabinets stand over the trays, their names clear of them
        halo = {"halo": "#ffffff"} if isinstance(i, Text) else {}
        d.add(replace(i, layer="notes", **halo))
    taken = [*(ld.box for ld in placed), *floor.cutouts]
    for w in ways:
        (ax, ay), (bx, by) = max(pairwise(w.points), key=lambda p: dist(*p))
        half = (len(w.name) * 0.25 * em, em * 0.45)
        others = [*taken, *(b for o in ways if o is not w for b in o.boxes())]
        x, y = next((q for q in ((ax + (bx - ax) * t, ay + (by - ay) * t)
                                 for t in (0.5, 0.35, 0.65, 0.2, 0.8, 0.06, 0.94))
                     if not any(boxes_overlap((q[0] - half[0], q[1] - half[1],
                                               q[0] + half[0], q[1] + half[1]), b)
                                for b in others)),
                    ((ax + bx) / 2, (ay + by) / 2))  # fmt: skip
        d.add(Text(x, y, w.name, em * 0.8, color="#1a202c", halo="#ffffff", layer="notes"))
    for a, b, c, e in floor.cutouts:  # the panels are over the trays
        d.add(Rect(a, b, c - a, e - b, stroke="#1a202c", width=1.5 * line, layer="notes"))
    hit = {r for p in check_underfloor(floor, ways) if p.kind == "underfloor-post" for r in p.refs}
    for p in floor.pedestals:
        if p.name in hit:
            d.add(Circle(p.x_mm, p.y_mm, em / 2, stroke="#c53030", width=2.5 * line,
                         layer="notes", title=f"{p.name}: in the way"))  # fmt: skip
    x, y = x0, y1 + 2.8 * em
    for service in {_LABEL[w.service]: w.service for w in ways}.values():
        label = _LABEL[service]
        d.add(Rect(x, y, em, em, fill=_SWATCH[service], stroke=_LINE[service], width=line,
                   layer="notes"),
              Text(x + 1.4 * em, y + em / 2, label, em * 0.8, color="#1a202c", anchor="start",
                   layer="notes"))  # fmt: skip
        x += (len(label) * 0.5 + 3) * em
    return d.fit(em)


def underfloor_section(floor: RaisedFloor, layout: Layout, line: SectionLine, *,
                       title: str = "") -> Drawing:  # fmt: skip
    """A cut through the floor along a line, as ``spaces.hall.section`` cuts a hall, but close up:
    the slab, the pedestals behind the cut, the stringers and panels, the pathways, pipes and
    busways it crosses, and the hoses and whips that come up from them to the cabinet there.

    Parameters
    ----------
    floor
        The floor.
    layout
        The layout. Its overhead pathways are left out.
    line
        Where to cut, and which way to look.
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
    from ..draw import Circle, Drawing, Line, Polyline, Rect, Text, text_width
    from .services import as_pathways

    v = ElevationView(line.start, line.direction)
    lo, hi = sorted((v.u(line.start), v.u(line.end)))
    (cx0, cy0, cx1, cy1), k = bounding_box((line.start, line.end)), abs(line.direction[1])
    cut = (cx0 - k, cy0 - (1 - k), cx1 + k, cy1 + (1 - k))  # 1 mm each side of the line
    tiles = [t for t in floor.tiles if boxes_overlap(t.box, cut)]
    if not tiles:
        raise RaisedFloorError(f"The section line {line.name} misses the floor.")
    room, h = space(floor), floor.height_mm
    em = min((hi - lo) / 45, h / 9)
    pen, ink, steel = em / 14, "#1a202c", "#4a5568"
    d = Drawing(title=title or f"Section {line.name}–{line.name} through the raised floor",
                stroke=pen, font=em)  # fmt: skip

    def band(b: Box, low: float, high: float) -> tuple[float, float, float, float]:
        r = elevation_band(v, b, low, high, "")
        a, c = max(r.x, lo), min(r.x + r.w, hi)
        return a, r.y, c - a, r.h

    d.add(Rect(lo, h, hi - lo, 1.5 * em, fill="#cbd5e0", stroke=ink, width=pen, layer="spaces"))
    d.add(Text((lo + hi) / 2, h + 0.75 * em, "Slab", em * 0.8, color=ink, layer="notes"))
    deep, panel_mm = -room.top_mm, -room.top_mm * 0.55
    side, ahead = (0 if line.direction[1] else 1), sum(line.look) > 0
    behind = max(t.box[side + 2] for t in tiles) if ahead else min(t.box[side] for t in tiles)
    base, post = floor_rule("base-mm"), _post_mm()
    for p in floor.pedestals:
        at, u = (p.x_mm, p.y_mm), v.u((p.x_mm, p.y_mm))
        if abs(at[side] - behind) > COINCIDENT_MM or not lo <= u <= hi:
            continue
        d.add(Rect(u - post / 2, deep, post, h - deep, fill="#a0aec0", stroke=steel, width=pen,
                   layer="underfloor/pedestals", title=p.name),
              Rect(u - base / 2, h - em / 5, base, em / 5, fill=steel, stroke="none",
                   layer="underfloor/pedestals"))  # fmt: skip
    for t in tiles:
        x, y, w, tall = band(t.box, -panel_mm, 0)
        d.add(Rect(x, y, w, tall, fill="#edf2f7" if t.cut else "#ffffff", stroke=ink, width=pen,
                   layer="underfloor/panels", title=f"{t.name}: {t.panel.label}"),
              Rect(x, panel_mm, w, deep - panel_mm, fill="#e2e8f0", stroke=steel, width=pen,
                   layer="underfloor/panels"),
              Text(x + w / 2, -0.7 * em, t.name, em * 0.7, color=steel,
                   layer="dimensions"))  # fmt: skip
    for hole in floor.cutouts:
        if boxes_overlap(hole, cut):
            d.add(Rect(*band(hole, -panel_mm, 0), fill="#2d3748", stroke=ink, width=pen,
                       layer="underfloor/panels", title="Opening"))  # fmt: skip
    near = floor.grid.pitch_mm / 2
    for c in layout.connections:
        if c.points[0][2] < 0 and all(abs(q[side] - line.start[side]) <= near for q in c.points):
            pts = tuple((v.u((q[0], q[1])), -min(q[2], 0.0)) for q in c.points)
            if all(lo <= u <= hi for u, _ in pts):
                d.add(Polyline(pts, stroke=_LINE[c.service], width=c.od_mm,
                               layer="pathways", title=c.name))  # fmt: skip
    named: list[tuple[float, float, float]] = []
    for way in _ours([*layout.pathways, *as_pathways(layout)]):
        for b in way.boxes():
            if not boxes_overlap(b, cut):
                continue
            x, y, w, tall = band(b, way.elevation_mm, way.elevation_mm + way.depth_mm)
            low = y + tall
            label = low + 0.7 * em if low + 1.2 * em < h else y - 0.7 * em
            wide = text_width(way.name, em * 0.7) / 2 + em / 4
            while any(abs(x + w / 2 - at) < wide + half and abs(label - up) < em
                      for at, up, half in named):  # fmt: skip
                label += em  # under the name of the one beside it
            named.append((x + w / 2, label, wide))
            look: dict[str, Any] = {
                "fill": _FILL[way.service], "stroke": _LINE[way.service], "width": 2 * pen,
                "layer": "pathways", "title": way.name}  # fmt: skip
            pipe = way.service == "coolant" and abs(w - tall) < COINCIDENT_MM
            d.add(Circle(x + w / 2, y + tall / 2, w / 2, **look) if pipe else
                  Rect(x, y, w, tall, **look),
                  Text(x + w / 2, label, way.name, em * 0.7, color=ink, halo="#ffffff",
                       layer="notes"))  # fmt: skip
    x = lo - 1.2 * em
    d.add(Line(x, deep, x, h, stroke=steel, width=pen, layer="dimensions"))
    for y in (deep, h):
        d.add(Line(x - em / 3, y, x + em / 3, y, stroke=steel, width=pen, layer="dimensions"))
    d.add(Text(x - 0.7 * em, (deep + h) / 2, _mm(room.clear_mm), em * 0.7, color=steel,
               rotate=-90, layer="dimensions"))  # fmt: skip
    if title:
        d.add(Text(lo, -2.4 * em, title, em * 1.2, color=ink, anchor="start", layer="notes"))
    return d.fit(em)
