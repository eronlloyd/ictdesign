"""Coolant mains under a raised floor (#994, #980).

Where the pipes of a hall run under its rows, so do the mains that join a pod's cooling units to
them: a supply and a return main across the rows, each in a lane between two lines of pedestals,
under the pipes or over them. Both are clear of every pedestal, cable tray, pipe and column down
there. A pod with rows on both sides of a corridor has its mains in that corridor, and the pipes
of both sides come to them.

Each row's pipe is carried on to its main, with a short riser between the two and a shutoff valve on
the row's side. A hand reaches that valve through the panel over it, so the valve goes where the
panel can be lifted: where no cabinet, cooling unit, racking post or column stands on it. ``mains``
(``planning.floor.mains``) calls ``lay_under``, ``with_joins`` calls ``valve_under``, and the guide
[Power and cool a hall from under its floor](https://www.ictdesign.dev/howto/power-and-cool-from-below/)
shows the result.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ...geometry.plan import Box, Point, bounding_box, boxes_overlap, grow_box
from ...pathways.pipe_fittings import PipeFitting, riser, valve_for
from ...pathways.services import RowService, ServiceRun, column_boxes, run_of, service_rule
from ...pathways.underfloor import posts_to_clear, space
from ...precision import COINCIDENT_MM
from ...spaces.keys import rack_name
from ...spaces.raised_floor import floor_rule
from .mains import KINDS, Join, MainRow, row_sides

if TYPE_CHECKING:
    from ...spaces.floor import Layout, Pathway
    from ...spaces.raised_floor import RaisedFloor

__all__ = ["UnderMains", "lay_under", "on_panels", "solids_under", "valve_under"]

Thing = tuple[str, Box, float, float]  # its name, its box in plan, its underside and its top
_STEP_MM = 25.0  # how far apart the places tried are
_FAR_MM = 4000.0  # the farthest past the rows' ends
_VALVE_FAR_MM = 1500.0  # the farthest a valve stands from its main
_GAP_MM = 25.0  # between a valve and the riser
_POST = "pedestal "


@dataclass(frozen=True, slots=True)
class UnderMains:
    """A pod's ``mains`` under the floor, its rows' pipes carried on to them (``longer``), and the
    ``joins`` of each main, by its name. A join's ``rise_mm`` is below 0 where the main lies under
    the pipe."""

    longer: tuple[ServiceRun, ...]
    mains: tuple[ServiceRun, ...]
    joins: Mapping[str, tuple[Join, ...]]


@dataclass(frozen=True, slots=True)
class _One:
    """One main in one place: how many of its valves are out of reach (``stuck``), its rows' pipes
    carried on, its joins and its valves."""

    stuck: int
    main: ServiceRun
    longer: tuple[ServiceRun, ...]
    joins: tuple[Join, ...]
    valves: tuple[PipeFitting, ...]


def solids_under(layout: Layout, floor: RaisedFloor, trays: Iterable[Pathway] = ()) -> list[Thing]:
    """Everything that fills some of the room under a raised floor.

    Parameters
    ----------
    layout
        The hall.
    floor
        Its raised floor.
    trays
        More trays down there, such as the upper tray tiers.

    Returns
    -------
    list[Thing]
        The name, the box in plan, the underside and the top of each tray, pipe, valve, column,
        pedestal and racking post. A pedestal's box has the room to keep round it.
    """
    from .raised import _posts

    out: list[Thing] = [(r.name, r.box_mm, r.elevation_mm, r.elevation_mm + r.height_mm)
                        for r in layout.service_runs if r.elevation_mm < 0]  # fmt: skip
    out += [(w.name, b, w.elevation_mm, w.elevation_mm + w.depth_mm)
            for w in {t.name: t for t in (*layout.pathways, *trays)}.values()
            if w.elevation_mm < 0 for b in w.boxes()]  # fmt: skip
    out += [(f.name, f.box_mm, f.elevation_mm, f.elevation_mm + f.height_mm)
            for f in layout.service_fittings if f.elevation_mm < 0]  # fmt: skip
    low = space(floor).slab_mm
    out += [("a column", b, low, 0.0) for b in column_boxes(layout)]
    out += [(name, b, low, 0.0) for name, b in _posts(layout).items()]
    return out + [(_POST + s.name, s.box, low, 0.0) for s in posts_to_clear(floor)]


def on_panels(layout: Layout, more: Iterable[tuple[str, Box]] = ()) -> list[tuple[str, Box]]:
    """What stands on a hall's panels or goes through them, so that one under it can't be lifted.

    Parameters
    ----------
    layout
        The hall.
    more
        Other things on the floor, by name, such as its cooling units.

    Returns
    -------
    list[tuple[str, Box]]
        The name and the footprint of each cabinet, racking post, column and wall.
    """
    from .raised import _posts

    return [*((rack_name(layout, p), p.box_mm) for p in layout.racks),
            *_posts(layout).items(), *more,
            *((k.name or "a column", bounding_box(k.outline)) for k in layout.floor.keepouts
              if k.kind in ("column", "shaft", "equipment"))]  # fmt: skip


def lay_under(layout: Layout, pod: str, rows: Sequence[MainRow], size: str, floor: RaisedFloor,
              trays: Iterable[Pathway] = (), on: Sequence[tuple[str, Box]] = ()
              ) -> UnderMains | None:  # fmt: skip
    """The mains of one pod under the floor, in the clear places nearest its rows' ends where the
    most shutoff valves are under a panel that can be lifted.

    Parameters
    ----------
    layout
        The layout, with the pipes under its rows. It is left as it is.
    pod
        The pod.
    rows
        Its rows that take coolant or have cooling units in them.
    size
        The mains' size.
    floor
        The raised floor.
    trays
        More trays under it.
    on
        What stands on its panels (``on_panels``).

    Returns
    -------
    UnderMains | None
        The mains, or None when they have no clear place.
    """
    runs = {r.name: r for r in layout.service_runs}
    ours = [runs[n] for r in rows for n in (*r.supply, *r.back)]
    k = 0 if ours[0].points[0][1] == ours[0].points[1][1] else 1  # the axis the rows run along
    round_it = grow_box(bounding_box([q for p in ours for q in p.points]), _FAR_MM)
    mine = {p.name for p in ours}
    solid = [s for s in solids_under(layout, floor, trays)
             if s[0] not in mine and boxes_overlap(s[1], round_it)]  # fmt: skip
    stand = [(n, b) for n, b in on if boxes_overlap(b, round_it)]
    od = run_of("", RowService(KINDS[0], 0, 0, size), ((0, 0), (1, 0))).height_mm
    for z in _heights(ours, od, floor):
        at_z = _Lanes(layout, floor, pod, rows, size, k, z, od, solid, stand)
        if laid := at_z.lay():
            return laid
    return None


def _heights(pipes: Sequence[ServiceRun], od: float, floor: RaisedFloor) -> list[float]:
    """The heights a main may lie at, clear under all of the rows' pipes or over them, the nearest
    to them first."""
    gap, room = service_rule("service-gap-mm"), space(floor)
    under = min(p.elevation_mm for p in pipes) - gap - od
    over = max(p.elevation_mm + p.height_mm for p in pipes) + gap
    top = room.top_mm - floor_rule("tray-clear-mm") - od
    down = [under - n * _STEP_MM for n in range(40)]
    return [*(z for z in down if z >= room.slab_mm),
            *(z for z in (over + n * _STEP_MM for n in range(40)) if z <= top)]  # fmt: skip


@dataclass(frozen=True)
class _Lanes:
    """The places for one pod's mains at one height."""

    layout: Layout
    floor: RaisedFloor
    pod: str
    rows: Sequence[MainRow]
    size: str
    k: int
    z: float
    od: float
    solid: Sequence[Thing]
    stand: Sequence[tuple[str, Box]]

    def lay(self) -> UnderMains | None:
        """Both mains at this height, or None when one has no clear place."""
        longer: dict[str, ServiceRun] = {}
        made: list[_One] = []
        fixed: list[Thing] = list(self.solid)
        runs = {r.name: r for r in self.layout.service_runs}
        for kind in KINDS:
            pipes = [(r, runs[n]) for r in self.rows
                     for n in (r.supply if kind == KINDS[0] else r.back)]  # fmt: skip
            others = [runs[n] for r in self.rows
                      for n in (r.back if kind == KINDS[0] else r.supply)]  # fmt: skip
            there = [*fixed, *(_thing(longer.get(o.name, o)) for o in others)]
            best: _One | None = None
            for at in self._places():  # the nearest first
                got = self._one(kind, pipes, at, there)
                if got and (best is None or got.stuck < best.stuck):
                    best = got
                if best and not best.stuck:
                    break
            if best is None:
                return None
            longer |= {p.name: p for p in best.longer}
            made.append(best)
            fixed += [_thing(best.main), *map(_thing, best.valves)]
        return UnderMains(tuple(longer.values()), tuple(m.main for m in made),
                          {m.main.name: m.joins for m in made})  # fmt: skip

    def _places(self) -> list[float]:
        """The places along the rows, the best first: nearest the middle of the corridor between
        the rows on its two sides, or nearest the rows' ends past either of them."""
        ends = [(min(r.ends_mm[0] for r in s), max(r.ends_mm[1] for r in s))
                for s in row_sides(self.rows)]  # fmt: skip
        half = math.ceil(self.od / 2)
        if len(ends) == 1:
            lo, hi = ends[0]
            steps = [half + n * _STEP_MM for n in range(int((_FAR_MM - half) // _STEP_MM))]
            return [v for d in steps for v in (hi + d, lo - d)]
        if len(ends) > 2:
            return []  # no one corridor has the ends of all of them
        a, b = ends[0][1] + half, ends[1][0] - half
        many = int((b - a) // _STEP_MM) + 1 if b > a else 0
        return sorted((a + n * _STEP_MM for n in range(many)), key=lambda v: abs(v - (a + b) / 2))

    def _one(self, kind: str, pipes: Sequence[tuple[MainRow, ServiceRun]], at: float,
             there: Sequence[Thing]) -> _One | None:  # fmt: skip
        """One main at a place along the rows, or None when it isn't clear there."""
        k, z, gap = self.k, self.z, service_rule("service-gap-mm")

        def pt(along: float, across: float) -> Point:
            return (along, across) if k == 0 else (across, along)

        def clear(t: Thing) -> bool:
            close = grow_box(t[1], gap - COINCIDENT_MM)
            return not any(t[2] - gap < h - COINCIDENT_MM and s + COINCIDENT_MM < t[3] + gap
                           and boxes_overlap(t[1] if _firm(n) else close, b)
                           for n, b, s, h in there)  # fmt: skip

        across = [p.points[0][1 - k] for _, p in pipes]
        ends = pt(at, min(across) - self.od / 2), pt(at, max(across) + self.od / 2)
        name = f"{self.pod} {kind.replace('-', ' ')} main"
        main = run_of(name, RowService(kind, 0, z, self.size), ends)
        if not clear(_thing(main)):
            return None
        carried: list[ServiceRun] = []
        joins: list[Join] = []
        valves: list[PipeFitting] = []
        stuck = 0
        for row, p in pipes:
            lo, hi = sorted(q[k] for q in p.points)
            c = p.points[0][1 - k]
            on = replace(p, points=(pt(min(lo, at), c), pt(max(hi, at), c)))
            past = _past(on, p, k)
            rise = z - p.elevation_mm - p.height_mm if z > p.elevation_mm else (
                z + self.od - p.elevation_mm)  # fmt: skip
            if past and not clear(("", past, p.elevation_mm, p.elevation_mm + p.height_mm)):
                return None
            up = riser(on, main, pt(at, c))
            # a riser has the main and its pipe's neighbors beside it, as the pipe itself has
            if not clear(_thing(up)):
                return None
            valve, over = valve_under(on, main, pt(at, c), [*there, *map(_thing, valves)],
                                      self.floor, self.stand)  # fmt: skip
            stuck += bool(over)
            carried.append(on)
            valves.append(valve)
            many = len(row.supply if kind == KINDS[0] else row.back)
            joins.append(Join(row.name, p.name, pt(at, c), round(rise, 1),
                              round(row.flow_lpm / many, 1)))  # fmt: skip
        return _One(stuck, main, tuple(carried), tuple(joins), tuple(valves))


def _firm(name: str) -> bool:
    """A pedestal, whose box has its own room round it already, or a valve, which may be close."""
    return name.startswith(_POST) or name.endswith(" valve")


def valve_under(pipe: ServiceRun, main: ServiceRun, at: Point, there: Sequence[Thing],
                floor: RaisedFloor, on: Sequence[tuple[str, Box]]
                ) -> tuple[PipeFitting, str]:  # fmt: skip
    """The shutoff valve where a row's pipe joins a main under the floor.

    Parameters
    ----------
    pipe
        The row's pipe, carried on to its main.
    main
        The main.
    at
        Where they join.
    there
        What is under the floor (``solids_under``).
    floor
        The raised floor.
    on
        What stands on its panels (``on_panels``).

    Returns
    -------
    tuple[PipeFitting, str]
        The valve in the nearest clear place under a panel that can be lifted, with nothing between
        the two, and no words. When there is none it is next to the main, and the words say what is
        on the panel over it, or that something is in the way.
    """
    v = valve_for(pipe.size)
    k, half = 0 if pipe.points[0][1] == pipe.points[1][1] else 1, v.across_mm / 2
    lo, hi = sorted(p[k] for p in pipe.points)
    way = 1 if hi - at[k] > at[k] - lo else -1  # toward the row
    low = pipe.elevation_mm + pipe.height_mm / 2 - half
    first = pipe.width_mm / 2 + _GAP_MM + v.length_mm / 2
    far = min(_VALVE_FAR_MM, abs((hi if way > 0 else lo) - at[k]))
    round_it = grow_box((*at, *at), far + half)
    near = [t for t in there if t[0] != pipe.name and boxes_overlap(t[1], round_it)]

    def body(along: float) -> Box:
        c = at[k] + way * along, at[1 - k]
        a = v.length_mm / 2
        return ((c[0] - a, c[1] - half, c[0] + a, c[1] + half) if k == 0
                else (c[1] - half, c[0] - a, c[1] + half, c[0] + a))  # fmt: skip

    def stops(box: Box) -> str:
        """What keeps a hand from a valve there."""
        if any(h > low + COINCIDENT_MM and boxes_overlap(box, b) for _, b, _, h in near):
            return "something is in the way"  # of the valve itself, or of the way down to it
        tile = floor.tile_at(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))
        if tile is None:
            return "there is no panel over it"
        over = next((n for n, b in on if boxes_overlap(b, tile.box)), "")
        return f"{over} is on {tile.name}" if over else ""

    tries = [first + n * _STEP_MM for n in range(int(max(far - first, 0.0) // _STEP_MM) + 1)]
    found = next((b for b in map(body, tries) if not stops(b)), None)
    box = found or body(first)
    return PipeFitting(f"{pipe.name} valve", "valve", pipe.name, main.name, pipe.kind, pipe.size,
                       (round(box[0], 1), round(box[1], 1), round(box[2], 1), round(box[3], 1)),
                       round(low, 1), float(v.across_mm), float(v.weight_kg)
                       ), "" if found else stops(box)  # fmt: skip


def _thing(r: ServiceRun | PipeFitting) -> Thing:
    return r.name, r.box_mm, r.elevation_mm, r.elevation_mm + r.height_mm


def _past(on: ServiceRun, p: ServiceRun, k: int) -> Box | None:
    """What a pipe carried on has more than before."""
    b, o = on.box_mm, p.box_mm
    lo, hi = (b[k], o[k]) if b[k] < o[k] else (o[k + 2], b[k + 2])
    if hi - lo < 1:
        return None
    return (lo, b[1], hi, b[3]) if k == 0 else (b[0], lo, b[2], hi)
