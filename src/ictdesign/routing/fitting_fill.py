"""How full the cables leave the fittings and the waterfalls they pass, not only the straight runs.

``routing.assign`` keeps every straight run within its fill limit and its stacking depth, and a
fitting's mouths with them. Inside a tee or a cross the cables from several mouths lie over each
other, so its middle can be fuller than any run that meets it. ``fitting_fills`` measures that
once the cables are placed:

* a **fitting** is measured at its fullest point. The cables of each way through it lie spread over
  the width of its narrower mouth, as in a run, and the ways that pass over a point add up
  there. A bend comes out as full as its runs, and a cross that two runs pass straight over each
  other as full as the two together;
* a **riser** between two levels is measured as a run;
* a **waterfall** has no rails to fill, so the cables over it are measured by how deep they pile
  across its lip, by the same packing and depth as the ``stacking-depth`` rule. A rack with vertical
  cable managers has one over each, and its cables are taken to be shared evenly between them.

Nothing here changes a route: ``check`` warns of what is over, for the designer to
widen the fitting or split the crossing between two tray tiers.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import Request, assign
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 9000), ceiling_mm=3500))
>>> hall.pathways += [
...     Pathway("East", ((500, 4500), (8500, 4500)), 300, 2700, depth_mm=100),
...     Pathway("South", ((4500, 500), (4500, 8500)), 300, 2700, depth_mm=100),
... ]
>>> cabinet = Rack(rack_type("generic-cabinet-42u-600x1070"))
>>> for name, x, y in (("W", 700, 4000), ("E", 7700, 4000), ("N", 4200, 700), ("S", 4200, 7200)):
...     hall.place(cabinet, x, y).facility_id = name
>>> trunks = CableLine("trunk", 10, 150)
>>> wanted = [
...     Request("W-E", "rack:W", "rack:E", trunks),
...     Request("N-S", "rack:N", "rack:S", trunks),
... ]
>>> done = assign(build(hall), hall, wanted)
>>> sorted({round(f.fill_pct) for f in done.fills})
[39]
>>> for f in fitting_fills(done, hall):
...     if f.kind == "cross":
...         print(f.key, round(f.fill_pct), f.limit_pct)
fitting:East:r1+South:r1 79 50.0
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import pairwise

from ..cabling.cables import CableLine
from ..pathways.components import Component, components
from ..precision import fmt
from ..problems import Problem
from ..spaces.floor import Layout, Pathway
from .assign import _TRAYS, Assignment, _carrier, _State
from .graph import told_apart

__all__ = ["FittingFill", "check", "fitting_fills"]


Path = tuple[tuple[float, ...], ...]  # the points along a way through a fitting


@dataclass(frozen=True, slots=True)
class FittingFill:
    """A fitting, riser or waterfall once every cable is in: its component ``key`` and ``kind``,
    the ``pathways`` it joins and the requests through it (``cables``).

    ``fill_pct`` against ``limit_pct`` is that of its fullest point, and None for a waterfall.
    ``depth_mm`` is how deep the cables lie there, against ``most_depth_mm``, and is None where they
    don't lie on anything: in a riser or a vertical bend."""

    key: str
    kind: str
    pathways: tuple[str, ...]
    cables: tuple[str, ...]
    fill_pct: float | None
    limit_pct: float | None
    depth_mm: float | None
    most_depth_mm: float

    @property
    def over(self) -> bool:
        """Whether it is over its fill limit, or its cables lie deeper than the rule allows."""
        full = None not in (self.fill_pct, self.limit_pct) and self.fill_pct > self.limit_pct  # type: ignore[operator]
        return full or (self.depth_mm is not None and self.depth_mm > self.most_depth_mm)


def fitting_fills(assignment: Assignment, layout: Layout, *, standard: str = "tia",
                  fill_limit_pct: float | None = None) -> list[FittingFill]:  # fmt: skip
    """Every tray fitting, riser and waterfall the placed cables pass, in key order.

    Parameters
    ----------
    assignment
        The cables, placed by ``routing.assign``.
    layout
        The layout they were placed in.
    standard
        The tray fill standard, as ``assign`` was given it.
    fill_limit_pct
        A project's own tray fill limit, in place of the standard's.

    Returns
    -------
    list[FittingFill]
        One for each fitting, riser and waterfall with a cable in it. Conduits and J-hooks have
        none: a conduit's bend is as full as the conduit.
    """
    apart = told_apart(layout)
    state = _State(apart, standard, fill_limit_pct, {}, 0)
    ways = {w.name: w for w in apart.pathways}
    parts = {c.key: c for c in components(apart)}
    falls: dict[tuple[str, str], list[Component]] = {}  # one over each vertical manager
    for c in parts.values():
        if c.kind == "waterfall":
            falls.setdefault((c.mount, c.pathway), []).append(c)
    shares = {c.key: len(cs) for cs in falls.values() for c in cs}
    first: dict[str, list[Component]] = {}  # under a fitting, a rack uses any waterfall it has
    for (mount, _), cs in sorted(falls.items()):
        first.setdefault(mount, cs)
    ways_in: dict[str, dict[Path, list[CableLine]]] = {}  # by component, then the way through it
    names: dict[str, list[str]] = {}
    for p in assignment.placed:
        if p.route is None:
            continue
        inside: dict[str, dict[Path, None]] = {}
        for e in p.route.edges:
            if e.kind in ("fitting", "riser"):
                inside.setdefault(e.key, {})[e.points] = None
            elif e.kind == "drop":
                for fall in falls.get((e.key, e.pathway)) or first.get(e.key, []):
                    inside[fall.key] = {(): None}
        for key, paths in inside.items():
            for path in paths:
                ways_in.setdefault(key, {}).setdefault(path, []).append(p.request.cable)
            names.setdefault(key, []).append(p.request.name)
    return [f for key in sorted(ways_in) if key in parts
            and (f := _measured(parts[key], ways_in[key], names[key], state, ways,
                              shares.get(key, 1)))]  # fmt: skip


def check(assignment: Assignment, layout: Layout, *, standard: str = "tia",
          fill_limit_pct: float | None = None) -> list[Problem]:  # fmt: skip
    """The fittings, risers and waterfalls the cables fill too far, as warnings of kind
    ``fitting-fill`` and ``fitting-depth``.

    Parameters
    ----------
    assignment
        The cables, placed by ``routing.assign``.
    layout
        The layout they were placed in.
    standard
        The tray fill standard, as ``assign`` was given it.
    fill_limit_pct
        A project's own tray fill limit, in place of the standard's.

    Returns
    -------
    list[Problem]
        A warning for each that is over.
    """
    out = []
    for f in fitting_fills(assignment, layout, standard=standard, fill_limit_pct=fill_limit_pct):
        if not f.over:
            continue
        where = f"{_NAMES.get(f.kind, f.kind.replace('-', ' '))} {f.key}"
        if f.fill_pct is not None and f.limit_pct is not None and f.fill_pct > f.limit_pct:
            kind = "fitting-fill"
            what = (f"is {fmt(f.fill_pct, 'pct')} full, over its "
                    f"{fmt(f.limit_pct, 'pct')} limit")  # fmt: skip
        else:
            kind = "fitting-depth"
            what = (f"has cables {fmt(f.depth_mm or 0.0, 'mm')} deep, over "
                    f"{fmt(f.most_depth_mm, 'mm')}")  # fmt: skip
        fix = ("widen it or share the cables between more cabinets" if f.kind == "waterfall" else
               "widen it, or take one of the ways through it on another tray tier")  # fmt: skip
        out.append(Problem(kind, f"The {where} {what}: {fix}.", (f.key, *f.pathways), "warning"))
    return out


_STEP_MM = 25.0  # how close together the points of a way are looked at
_NAMES = {"cross": "4-way cross", "tee": "3-way tee"}


def _measured(c: Component, through: Mapping[Path, list[CableLine]], names: list[str],
              state: _State, ways: Mapping[str, Pathway],
              shared_by: int = 1) -> FittingFill | None:  # fmt: skip
    """``c`` with the cables that take each way ``through`` it, which it shares evenly with the
    rack's others when it is a waterfall ``shared_by`` several managers; None for a conduit's or a
    J-hook's."""
    owners = [n for n in (c.pathways or (c.pathway,)) if n in ways]
    if not owners or _carrier(ways[owners[0]]) not in _TRAYS:
        return None
    w = max((ways[n] for n in owners), key=lambda w: w.width_mm)
    falls, flat = c.kind == "waterfall", not c.vertical and c.kind != "riser"
    bands = []  # each way: its points, half the width it covers, its fill and depth
    for path, lines in through.items():
        got = state.measure(w.name, lines)
        if got is None:
            return None
        wide = c.width_mm if falls or not flat else _narrower(c, path)
        part = (w.width_mm if falls else max(c.arm_widths_mm, default=c.width_mm)) / wide
        part /= shared_by
        half = (wide if flat else c.depth_mm) / 2
        bands.append((_dense(path), half, got[0] * part, (got[2] or 0.0) * part))
    fill = depth = 0.0
    for at in [q for points, *_ in bands for q in points]:
        over = [b for b in bands if any(math.dist(at, q) <= b[1] for q in b[0])]
        fill = max(fill, sum(b[2] for b in over))
        depth = max(depth, sum(b[3] for b in over))
    whole = state.measure(w.name, [line for lines in through.values() for line in lines])
    limit = None if whole is None or falls else whole[1]
    return FittingFill(c.key, c.kind, tuple(sorted(owners)), tuple(names),
                       None if falls else round(fill, 2), limit,
                       round(depth, 1) if flat or falls else None, state.max_depth_mm)  # fmt: skip


def _narrower(c: Component, path: Path) -> float:
    """The width of the narrower of the two mouths of ``c`` that ``path`` joins."""
    x, y = c.points[0][:2]
    if not c.arm_widths_mm:
        return c.width_mm

    def mouth(q: tuple[float, ...]) -> float:
        return max(zip(c.arms, c.arm_widths_mm, strict=False),
                   key=lambda a: a[0][0] * (q[0] - x) + a[0][1] * (q[1] - y))[1]  # fmt: skip

    return min(mouth(path[0]), mouth(path[-1]))


def _dense(path: Path) -> list[tuple[float, ...]]:
    """``path`` with a point at least every ``_STEP_MM``; one point for no path."""
    if len(path) < 2:
        return [path[0] if path else (0.0, 0.0, 0.0)]
    out = [path[0]]
    for a, b in pairwise(path):
        n = max(math.ceil(math.dist(a, b) / _STEP_MM), 1)
        out += [tuple(p + (q - p) * k / n for p, q in zip(a, b, strict=True))
                for k in range(1, n + 1)]  # fmt: skip
    return out
