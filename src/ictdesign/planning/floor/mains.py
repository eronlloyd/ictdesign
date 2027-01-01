"""Coolant mains: the pipes that join a pod's cooling units to its rows' pipes (#994, #1139).

A cooling unit that stands in a row feeds the pipes over that row, as every cabinet there is fed
from them. ``mains`` joins those rows with a supply main and a return main across them, in the
corridor at the rows' ends. Each row's pipe is carried on to its main and turns up into it. A pod
with rows on both sides of a corridor has mains on both, and a link of each kind over the
corridor's trays. All of them lie as near the rows and as low as they can while clear of every
tray, busway, pipe and column, of what hangs there and of hands reaching into a tray. They have a
drip pan, and so has a row's pipe carried on over a tray.

A main is as large as the flow in all of its rows needs, by the rule that sizes the pipe over a row
(``pipe_for``): the smallest size meant for that flow. No stretch of a main carries more than
that.

``planning.floor.hall_services.serve`` calls it when the hall has pipes over its rows and units on
its floor, and the guide
[Power and cool a planned hall](https://www.ictdesign.dev/howto/power-and-cool-a-planned-hall/)
shows the result.

>>> pipe_for(1200), pipe_for(4100), pipe_for(4100, rows=True)
('dn100', 'dn200', '')
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ...data import by_slug
from ...geometry.plan import Box, Point, bounding_box, boxes_overlap, grow_box
from ...pathways.services import RowService, ServiceRun, column_boxes, run_of, service_rule
from ...precision import fmt, within
from ...problems import Problem
from ...spaces.hall import Heights
from .hang import solids_over
from .overhead import check_overhead

if TYPE_CHECKING:
    from ...spaces.floor import Layout, Pathway
    from ...spaces.raised_floor import RaisedFloor

__all__ = ["Join", "Main", "MainRow", "mains", "pipe_for", "row_sides"]

_Thing = tuple[Box, float, float]  # its box in plan, its underside and its top
KINDS = ("coolant-supply", "coolant-return")
_STEP_MM = 25.0  # how far apart the places tried are
_FAR_MM = 4000.0  # the farthest past the rows' ends
_ROD_MM = 120.0  # room beside a pipe for its rods
_STRUT_MM = 75.0  # and under it for the strut they hold it by
_ASIDE_MM = 100.0  # how much farther from the middle a link goes with each try
_SKIPS = 6  # how many places are tried for one whose hangers are clear too


@dataclass(frozen=True, slots=True)
class MainRow:
    """A row for ``mains``: its name, its ends along the rows, the ``flow_lpm`` its cabinets take,
    the cooling ``units`` that stand in it, and its supply and return pipes by name."""

    name: str
    ends_mm: tuple[float, float]
    flow_lpm: float
    units: int
    supply: tuple[str, ...]
    back: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Join:
    """Where the ``pipe`` over a ``row`` turns up into a main: the place, how far it rises, and the
    ``flow_lpm`` of the row's cabinets that goes through it."""

    row: str
    pipe: str
    at_mm: tuple[float, float]
    rise_mm: float
    flow_lpm: float


@dataclass(frozen=True, slots=True)
class Main:
    """One main of a ``pod``: its ``name`` among the layout's ``service_runs``, its ``kind``
    (``coolant-supply`` or ``coolant-return``), its ``size``, the ``flow_lpm`` it carries, what its
    size is meant for (``nominal_lpm``) and its ``joins``, which a link between two mains has none
    of."""

    name: str
    pod: str
    kind: str
    size: str
    flow_lpm: float
    nominal_lpm: float
    joins: tuple[Join, ...]


def pipe_for(flow_lpm: float, *, rows: bool = False) -> str:
    """The smallest pipe of ``data/row_services.toml`` that is meant for a flow.

    Parameters
    ----------
    flow_lpm
        The flow.
    rows
        Only the sizes that run over a row, not those for mains.

    Returns
    -------
    str
        Its slug, or empty when none is.
    """
    pipes = by_slug("row_services", "pipe")
    return next((k for k, p in sorted(pipes.items(), key=lambda kv: kv[1]["nominal_lpm"])
                 if within(flow_lpm, p["nominal_lpm"]) and not (rows and p.get("main"))),
                "")  # fmt: skip


def mains(layout: Layout, pods: Mapping[str, Sequence[MainRow]], *,
          floor: RaisedFloor | None = None, trays: Sequence[Pathway] = (),
          on: Sequence[tuple[str, Box]] = ()
          ) -> tuple[Layout, list[Main], list[Problem]]:  # fmt: skip
    """The mains of each pod, with the pipes over its rows, or under them, carried on to them.

    Parameters
    ----------
    layout
        The layout with its pipes, trays and busways over the rows. It is left as it is.
    pods
        The rows of each pod, by its name: those whose cabinets take coolant and those where its
        cooling units stand.
    floor, trays, on
        The raised floor, when the rows' pipes run under it and so do the mains
        (``planning.floor.under_mains``), more trays down there, and what stands on its panels.

    Returns
    -------
    tuple[Layout, list[Main], list[Problem]]
        A copy with the mains among its ``service_runs``, what they are, and what is wrong:
        ``main-none``, a pod whose mains have no clear place, ``main-size``, more flow than the
        largest pipe is meant for, and ``pipe-size``, a row whose pipes are too small for what its
        cooling units send out to the others.
    """
    from .under_mains import lay_under

    out: list[Main] = []
    problems: list[Problem] = []
    for pod, rows in pods.items():
        rows = [r for r in rows if r.supply and r.back]
        flow = sum(r.flow_lpm for r in rows)
        if len(rows) < 2 or not flow or not any(r.units for r in rows):
            continue  # one row's pipes do without
        problems += _out_of(rows, flow, layout)
        size = pipe_for(flow)
        if not size:
            top, p = max(by_slug("row_services", "pipe").items(),
                         key=lambda kv: kv[1]["nominal_lpm"])  # fmt: skip
            many = math.ceil(flow / p["nominal_lpm"])
            problems.append(Problem("main-size", f"{pod} needs {_lpm(flow)} of coolant, more than "
                                    f"one main of {top} is meant for ({_lpm(p['nominal_lpm'])}): "
                                    f"run {many} of each, or split the pod's cooling in {many}.",
                                    (pod,), source=p["source"]))  # fmt: skip
            continue
        if floor:
            under = lay_under(layout, pod, rows, size, floor, trays, on)
            if under is None:
                problems.append(Problem("main-none", f"{pod} has no clear way under the floor "
                                        f"across its rows' ends for a supply and a return main of "
                                        f"{size}: a higher floor, or pipes nearer its panels, "
                                        "would make one.", (pod, *(r.name for r in rows)),
                                        "warning"))  # fmt: skip
                continue
            new = {p.name: p for p in under.longer}
            nominal = float(by_slug("row_services", "pipe")[size]["nominal_lpm"])
            out += [Main(m.name, pod, m.kind, size, round(flow, 1), nominal, under.joins[m.name])
                    for m in under.mains]  # fmt: skip
            whole = [*(new.get(r.name, r) for r in layout.service_runs), *under.mains]
            layout = replace(layout, service_runs=whole)
            continue
        laid = _lay(layout, pod, rows, size, flow)
        if laid is None:
            problems.append(Problem("main-none", f"{pod} has no clear way across its rows' ends "
                                    f"for a supply and a return main of {size}: a wider main "
                                    "corridor, a higher ceiling or lower pipes over the rows "
                                    "would make one.", (pod, *(r.name for r in rows)),
                                    "warning"))  # fmt: skip
            continue
        layout, made = laid
        out += made
    return layout, out, problems


def _lpm(v: float) -> str:
    return f"{fmt(v, 'flow_lpm', unit=False, commas=True, places=0)} L/min"


def _out_of(rows: Sequence[MainRow], flow: float, layout: Layout) -> list[Problem]:
    """The rows whose pipes are too small for what their units send out: all of the pod's flow,
    shared by the units, less what the row takes itself."""
    units = sum(r.units for r in rows)
    sizes = {r.name: r.size for r in layout.service_runs}
    pipes = by_slug("row_services", "pipe")
    out = []
    for r in rows:
        away = flow * r.units / units - r.flow_lpm
        size = min((sizes[n] for n in r.supply), key=lambda k: pipes[k]["nominal_lpm"])
        each = away / len(r.supply)
        if away <= r.flow_lpm or within(each, pipes[size]["nominal_lpm"]):
            continue  # ``RowFlow.problem`` has what the row takes itself
        most = pipes[size]["max_lpm"]
        fits = pipe_for(each)
        do = f"{fits} is the smallest that does" if fits else "stand the units in more rows"
        n = f"{r.units} cooling unit{'s' * (r.units > 1)}"
        out.append(Problem("pipe-size", f"The {n} in {r.name} send {_lpm(away)} of coolant out to "
                           f"the pod's other rows through its pipes of {size}, and one is meant "
                           f"for {_lpm(pipes[size]['nominal_lpm'])}; {do}.", (r.name, *r.supply),
                           "warning" if within(each, most) else "error",
                           pipes[size]["source"]))  # fmt: skip
    return out


@dataclass(frozen=True)
class _Way:
    """The room round one pod: what is ``solid`` there, the ``trays`` that hands have to reach, and
    the room to keep over them."""

    solid: tuple[_Thing, ...]
    trays: tuple[_Thing, ...]
    reach_mm: float
    ceiling_mm: float

    def clear(self, runs: Iterable[_Thing], more: Iterable[_Thing] = (), *,
              hung: bool = False, up: bool = False) -> bool:  # fmt: skip
        """Whether some runs keep their gap to everything and to ``more``. One ``hung`` on its own
        has room at its sides for the rods too, and only a pipe that goes ``up`` may pass close
        over a tray."""
        gap = service_rule("service-gap-mm")
        there = [*self.solid, *more]
        for b, low, high in runs:
            if high > self.ceiling_mm:
                return False
            close, wide = grow_box(b, gap - 0.01), grow_box(b, _ROD_MM)
            if any(low - gap < h and s < high + gap and boxes_overlap(close, c)
                   for c, s, h in there):  # fmt: skip
                return False
            if hung and any(low < h and boxes_overlap(wide, c) for c, _, h in self.solid):
                return False
            if not up and any(h <= low < h + self.reach_mm and boxes_overlap(b, c)
                   for c, _, h in self.trays):  # fmt: skip
                return False
        return True


@dataclass(frozen=True)
class _Try:
    """One way to lay a pod's mains: the rows' pipes carried on, the mains and links, the joins of
    each kind, and what the hangers would run into."""

    longer: tuple[ServiceRun, ...]
    new: tuple[ServiceRun, ...]
    joins: Mapping[str, tuple[Join, ...]]
    clashes: int = 0


def _lay(layout: Layout, pod: str, rows: Sequence[MainRow], size: str, flow: float
         ) -> tuple[Layout, list[Main]] | None:  # fmt: skip
    """The mains of one pod in the nearest clear places, or None. Of those, the first whose hangers
    run into nothing, or the one with the least such."""
    runs = {r.name: r for r in layout.service_runs}
    ours = {n for r in rows for n in (*r.supply, *r.back)}
    first = runs[rows[0].supply[0]]
    k = 0 if first.points[0][1] == first.points[1][1] else 1  # the axis the rows run along
    near = _near(layout, grow_box(bounding_box(
        [q for n in ours for q in runs[n].points]), _FAR_MM))  # fmt: skip
    solid = [(s.box_mm, s.low_mm, s.high_mm) for s in solids_over(near) if s.name not in ours]
    solid += [(c, 0.0, math.inf) for c in column_boxes(near)]
    trays = [(b, w.elevation_mm, w.elevation_mm + w.depth_mm) for w in near.unstacked().pathways
             if w.service != "power" for b in w.boxes()]  # fmt: skip
    way = _Way(tuple(solid), tuple(trays), (layout.heights or Heights()).above_pathway_mm,
               float(layout.floor.ceiling_mm))  # fmt: skip
    top = max(runs[n].elevation_mm + runs[n].height_mm for n in ours)
    levels = sorted({round(z, 1) for z in (top + _STRUT_MM, *(h + _STRUT_MM for *_, h in solid),
                                           *(h + way.reach_mm for *_, h in trays))
                     if z >= top + _STRUT_MM and z < way.ceiling_mm})  # fmt: skip
    best: _Try | None = None
    seen = 0
    od = run_of("", RowService(KINDS[0], 0, 0, size), ((0, 0), (1, 0))).height_mm
    for z, over in ((z, over) for over in (0.0, od + _STRUT_MM) for z in levels):
        if over and best:
            break  # side by side where they can, one over the other where they can't
        for skip in range(_SKIPS):
            t = _tried(way, pod, row_sides(rows), runs, k, (z, z + over), size, skip)
            if t is None:
                break
            t = replace(t, clashes=_hung_badly(near, t, ours))
            seen += 1
            if best is None or t.clashes < best.clashes:
                best = t
            if not t.clashes:
                break
        if best and (not best.clashes or seen >= _SKIPS):
            break
    if best is None:
        return None
    new = {p.name: p for p in best.longer}
    nominal = float(by_slug("row_services", "pipe")[size]["nominal_lpm"])
    made = [Main(m.name, pod, m.kind, size, round(flow, 1), nominal, best.joins.get(m.name, ()))
            for m in best.new]  # fmt: skip
    whole = [*(new.get(r.name, r) for r in layout.service_runs), *best.new]
    return replace(layout, service_runs=whole), made


def _near(layout: Layout, box: Box) -> Layout:
    """What of a layout is over and round one pod."""
    return replace(
        layout,
        racks=[p for p in layout.racks if boxes_overlap(p.box_mm, box)],
        pathways=[w for w in layout.pathways if any(boxes_overlap(b, box) for b in w.boxes())],
        service_runs=[r for r in layout.service_runs if boxes_overlap(r.box_mm, box)],
        connections=[],
    )


def _hung_badly(near: Layout, t: _Try, ours: set[str]) -> int:
    """How many of the things that hold the pipes up, or pass by them, run into something."""
    new = {p.name: p for p in t.longer}
    every = [*(new.get(r.name, r) for r in near.service_runs), *t.new]
    names = ours | {m.name for m in t.new}
    return sum(any(n in p.message for n in names)
               for p in check_overhead(replace(near, service_runs=every)))  # fmt: skip


def row_sides(rows: Sequence[MainRow]) -> list[list[MainRow]]:
    """The rows by where they stand along their own way: those on one side of a corridor are one
    group."""
    out: list[list[MainRow]] = []
    for r in sorted(rows, key=lambda r: r.ends_mm):
        if out and r.ends_mm[0] < max(o.ends_mm[1] for o in out[-1]):
            out[-1].append(r)
        else:
            out.append([r])
    return out


def _places(sides: Sequence[Sequence[MainRow]], i: int, od: float) -> list[float]:
    """The places along the rows to try for a main at one group of them, the nearest first: toward
    the next group, or the one before for the last, and past either end when there is no other."""
    past = _ROD_MM + od / 2
    lo, hi = min(r.ends_mm[0] for r in sides[i]), max(r.ends_mm[1] for r in sides[i])
    after = min((r.ends_mm[0] for r in sides[i + 1]), default=0.0) if i + 1 < len(sides) else None
    before = max(r.ends_mm[1] for r in sides[i - 1]) if i else None
    out: list[tuple[float, float]] = []
    if after is not None or len(sides) == 1:
        far = min(_FAR_MM, after - hi - past) if after is not None else _FAR_MM
        out += [(d, hi + d) for d in _steps(past, far)]
    if after is None:
        far = min(_FAR_MM, lo - before - past) if before is not None else _FAR_MM
        out += [(d, lo - d) for d in _steps(past, far)]
    return [at for _, at in sorted(out)]


def _steps(a: float, b: float) -> list[float]:
    return [a + n * _STEP_MM for n in range(int((b - a) // _STEP_MM) + 1)] if b >= a else []


def _thing(r: ServiceRun) -> _Thing:
    return r.box_mm, r.elevation_mm, r.elevation_mm + r.height_mm


def _tried(way: _Way, pod: str, sides: Sequence[Sequence[MainRow]], runs: Mapping[str, ServiceRun],
           k: int, heights: tuple[float, float], size: str, skip: int,
           ) -> _Try | None:  # fmt: skip
    """The pod's mains with the supply and the return at these heights, leaving out the first
    ``skip`` places; None when they have no clear place there."""
    od = run_of("", RowService(KINDS[0], 0, heights[0], size), ((0, 0), (1, 0))).width_mm
    pipes = [_thing(runs[n]) for r in (r for s in sides for r in s) for n in (*r.supply, *r.back)]

    def run(name: str, kind: str, a: Point, b: Point, up: float) -> ServiceRun:
        return run_of(name, RowService(kind, 0, up, size, drip_pan=True), (a, b))

    def pt(along: float, across: float) -> Point:
        return (along, across) if k == 0 else (across, along)

    longer: list[ServiceRun] = []
    made: list[ServiceRun] = []
    rises: list[_Thing] = []
    joins: dict[str, tuple[Join, ...]] = {}
    at_side: dict[tuple[int, str], tuple[float, float, float]] = {}  # along, and across from, to
    for i, side in enumerate(sides):
        places = _places(sides, i, od)[skip:]
        word = "" if len(sides) == 1 else f" {i + 1}"
        for kind, z in zip(KINDS, heights, strict=True):
            mine = [(r, n) for r in side for n in (r.supply if kind == KINDS[0] else r.back)]
            for at in places:
                carried, some = [], []
                for r, n in mine:
                    p = runs[n]
                    lo, hi = sorted(q[k] for q in p.points)
                    c = p.points[0][1 - k]
                    on = replace(p, points=(pt(min(lo, at), c), pt(max(hi, at), c)))
                    pan = any(h <= p.elevation_mm and boxes_overlap(on.box_mm, b)
                              and not boxes_overlap(p.box_mm, b)
                              for b, _, h in way.trays)  # fmt: skip
                    carried.append(replace(on, drip_pan=p.drip_pan or pan))
                    many = len(r.supply if kind == KINDS[0] else r.back)
                    some.append(Join(r.name, n, pt(at, c),
                                     round(z - p.elevation_mm - p.height_mm, 1),
                                     round(r.flow_lpm / many, 1)))  # fmt: skip
                across = [j.at_mm[1 - k] for j in some]
                a, b = min(across) - od / 2, max(across) + od / 2
                name = f"{pod} {kind.replace('-', ' ')} main{word}"
                main = run(name, kind, pt(at, a), pt(at, b), z)
                half = max(runs[n].width_mm for _, n in mine) / 2
                up = [(grow_box((*j.at_mm, *j.at_mm), half), z - j.rise_mm, z) for j in some]
                stubs = [_past(t, p, k) for t, (_, n) in zip(carried, mine, strict=True)
                         for p in [runs[n]]]  # fmt: skip
                others = [_thing(runs[n]) for r in side
                          for n in (r.back if kind == KINDS[0] else r.supply)]  # fmt: skip
                laid = [*map(_thing, made), *map(_thing, longer), *rises]
                if (way.clear([_thing(main)], [*pipes, *laid], hung=True)
                        and way.clear([s for s in stubs if s], [*others, *laid])
                        and way.clear(up, [*others, *laid], up=True)):  # fmt: skip
                    longer += carried
                    made.append(main)
                    rises += up
                    joins[name] = tuple(some)
                    at_side[i, kind] = at, a, b
                    break
            else:
                return None
    for i in range(len(sides) - 1):
        for kind, z in zip(KINDS, heights, strict=True):
            linked = _link(way, i, kind, at_side, made, [*pipes, *map(_thing, longer), *rises],
                           run, pt, pod, z, od, skip * _ASIDE_MM, last=len(sides) == 2)  # fmt: skip
            if linked is None:
                return None
            made = linked
    return _Try(tuple(longer), tuple(made), joins)


def _past(on: ServiceRun, p: ServiceRun, k: int) -> _Thing | None:
    """What a pipe carried on has more than before."""
    b, o = on.box_mm, p.box_mm
    lo, hi = (b[k], o[k]) if b[k] < o[k] else (o[k + 2], b[k + 2])
    if hi - lo < 1:
        return None
    box = (lo, b[1], hi, b[3]) if k == 0 else (b[0], lo, b[2], hi)
    return box, p.elevation_mm, p.elevation_mm + p.height_mm


def _link(way: _Way, i: int, kind: str, at_side: dict[tuple[int, str], tuple[float, float, float]],
          made: list[ServiceRun], more: Sequence[_Thing], run: Callable[..., ServiceRun],
          pt: Callable[[float, float], Point], pod: str, z: float, od: float, aside: float, *,
          last: bool) -> list[ServiceRun] | None:  # fmt: skip
    """The pod's mains with a link over the corridor between the ones at two groups of rows, high
    enough to leave hands their room over the trays it crosses."""
    (x0, a0, b0), (x1, a1, b1) = at_side[i, kind], at_side[i + 1, kind]
    lo, hi = min(a0, a1) - 2 * od, max(b0, b1) + 2 * od
    base = z + od + _STRUT_MM
    ups = sorted({round(v, 1) for v in (base, *(h + way.reach_mm for *_, h in way.trays),
                                        *(h + _STRUT_MM for *_, h in way.solid))
                  if v >= base and v + od <= way.ceiling_mm})  # fmt: skip
    word = pod if last else f"{pod} {i + 1}"
    for up in ups:
        mid = (lo + hi) / 2
        for y in sorted(_steps(lo, hi), key=lambda y: (abs(y - mid) < aside, abs(y - mid), y)):
            link = run(f"{word} {kind.replace('-', ' ')} link", kind, pt(x0, y), pt(x1, y), up)
            whole = []
            for m in made:
                for x, a, b, j in ((x0, a0, b0, i), (x1, a1, b1, i + 1)):
                    if m.kind == kind and pt(x, a) == m.points[0] and at_side[j, kind][0] == x:
                        m = replace(m, points=(pt(x, min(a, y - od / 2)),
                                               pt(x, max(b, y + od / 2))))  # fmt: skip
                whole.append(m)
            changed = [_thing(m) for m, o in zip(whole, made, strict=True) if m != o]
            rest = [_thing(o) for m, o in zip(whole, made, strict=True) if m == o]
            stand = [(grow_box((*pt(x, y), *pt(x, y)), od / 2), z + od, up) for x in (x0, x1)]
            still = [t for t in more if t[2] != z]  # but for the pipes that turn up into them
            past = [*more, *(t for t in rest if not _under(t, stand, z))]
            if (way.clear([_thing(link)], past, hung=True) and way.clear(stand, past, up=True)
                    and way.clear(changed, [*still, *rest], hung=True)):  # fmt: skip
                for x, j in ((x0, i), (x1, i + 1)):
                    _, a, b = at_side[j, kind]
                    at_side[j, kind] = x, min(a, y - od / 2), max(b, y + od / 2)
                return [*whole, link]
    return None


def _under(t: _Thing, stand: Sequence[_Thing], z: float) -> bool:
    """Whether a run is the main that a link stands on."""
    return t[1] == z and any(boxes_overlap(t[0], b) for b, *_ in stand)
