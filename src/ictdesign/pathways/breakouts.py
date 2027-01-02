"""A breakout cable in the trays: where its trunk fans out, and whether each leg reaches its rack.

A breakout (``cabling.assemblies``, with its ``Legs``) runs as one cable from a rack to the
point where it fans out, then as separate legs to the racks they serve. ``place_breakout``
routes it from its rack to every one it serves (``spaces.routes``) and puts the fan-out body as
far along the way the routes share as the trunk reaches, on a straight run of tray, clear of the
bends and tees. It then compares what each leg has with what it needs: the way left to its rack,
with the slack asked for there. The ``problems`` found:

* ``breakout-leg`` (an error): legs shorter than their ways from the body to their racks;
* ``breakout-trunk`` (an error): a trunk that ends before it reaches a straight run of tray, so
  the body would hang in the drop or sit in a bend;
* ``breakout-body`` (an error): a body wider than the tray, or longer than any straight run of
  tray the trunk reaches.

``breakout_plan`` draws it over the floor plan: the trunk, the body, each leg and its spare.

An assembly's ``length_m`` is overall, so its trunk is that length less a leg
(``Legs.leg_length_m``); staggered legs are longer by the stagger, one after the other, in the
order of the racks served. Lengths follow the routing engine's way, round the centerline of each
bend, as the cable schedule's do. To count the trunk and each leg in the trays' fill, give
``pathways.routing.route_cables`` the placed breakout by its cable's name (``breakouts``).

>>> from ictdesign.cabling.assemblies import Legs, assembly
>>> from dataclasses import replace
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> lay = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3500))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for name, x in (("Leaf", 1000), ("S1", 5400), ("S2", 6000), ("S3", 6600), ("S4", 7200)):
...     p = lay.place(Rack(cab, name=name), x, 465)
>>> lay.pathways.append(Pathway("Row", ((600, 1000), (8400, 1000)), 304.8, 2700))
>>> asm = replace(assembly("mpo8-lc-breakout-os2-5m"), length=9.0, legs=Legs(3.2))
>>> b = place_breakout(lay, "Leaf", ["S1", "S2", "S3", "S4"], asm, slack_m=0.5)
>>> b.pathway, b.trunk_m, b.trunk_spare_m
('Row', 5.216, 0.584)
>>> [(leg.name, leg.needs_m, leg.spare_m) for leg in b.legs]
[('S1', 1.376, 1.824), ('S2', 1.976, 1.224), ('S3', 2.576, 0.624), ('S4', 3.176, 0.024)]
>>> b.problems
()
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..precision import EPS, PARALLEL, at_least, fmt
from ..problems import Problem
from ..spaces.routes import Leg, network, traced
from .components import Component, along, components
from .components import runs as joined_runs
from .routing import RoutingError
from .routing import _rack as rack_index

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.assemblies import Assembly
    from ..draw import Drawing
    from ..spaces.floor import Layout

__all__ = ["BreakoutLeg", "PlacedBreakout", "breakout_plan", "place_breakout"]

BODY_MM = (60.0, 20.0)  # a fan-out body's length and width; design default, needs validation


@dataclass(frozen=True, slots=True)
class BreakoutLeg:
    """The leg (or legs) of a breakout to one rack: the rack's index and ``name``, how many
    connectors go there, how long the shortest of them is, how much it ``needs`` from the
    body to the rack with its slack, the plan ``points`` it runs through from the body and the
    ``pathways`` it runs in, in order."""

    rack: int
    name: str
    connectors: int
    length_m: float
    needs_m: float
    points: tuple[tuple[float, float], ...]
    pathways: tuple[str, ...] = ()

    @property
    def spare_m(self) -> float:
        """What is left of the leg at its rack; less than 0 when it is short."""
        return round(self.length_m - self.needs_m, 3)


@dataclass(frozen=True, slots=True)
class PlacedBreakout:
    """A breakout in a layout: its ``assembly``, the rack its trunk starts from (``a``, an
    index), the pathway its ``body`` (a plan point) lies in and how far that is along the
    trunk's way (``trunk_m``, with the slack at the rack), what is left of the trunk
    (``trunk_spare_m``, to coil), its ``legs`` in the order given, the ``problems`` and the
    ``trunk_pathways`` the trunk runs in, in order."""

    assembly: Assembly
    a: int
    pathway: str
    body: tuple[float, float]
    trunk_m: float
    trunk_spare_m: float
    trunk_points: tuple[tuple[float, float], ...]
    legs: tuple[BreakoutLeg, ...]
    problems: tuple[Problem, ...]
    trunk_pathways: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class _Run:
    """One straight leg of a way, between fittings, how far along the way it starts, in mm, and
    the ``corner`` where it meets the next (None for the last)."""

    pathway: str
    start: tuple[float, float]
    end: tuple[float, float]
    at: float
    corner: tuple[float, float] | None = None

    @property
    def length(self) -> float:
        return math.dist(self.start, self.end)

    def point(self, s: float) -> tuple[float, float]:
        t = (s - self.at) / self.length if self.length else 0.0
        return (round(self.start[0] + (self.end[0] - self.start[0]) * t, 1),
                round(self.start[1] + (self.end[1] - self.start[1]) * t, 1))  # fmt: skip


def _way(layout: Layout, a: int, b: int, net: Any) -> tuple[list[_Run], float]:
    """The straight legs from rack ``a`` to rack ``b``, each placed along the way by the length
    of the routing engine's route before it, drops, bends and changes of level counted, and the
    whole way's length in mm."""
    _, found, engine = traced(layout, a, b, net=net)
    if not found:
        raise RoutingError(f"{_name(layout, a)} and {_name(layout, b)} drop out of a tray at the "
                           "same point: there is no way between them for a breakout.")  # fmt: skip
    begins: list[tuple[tuple[float, float], float]] = []  # each run of tray: where, how far along
    here, s = engine.a, 0.0
    for e in engine.edges:
        x, y, _ = (e.points if e.a == here else e.points[::-1])[0]
        if e.kind == "run" and e.length_mm:
            begins.append(((x, y), s))
        here = e.other(here)
        s += e.length_mm
    out: list[_Run] = []
    n = 0
    for i, leg in enumerate(found):
        while i and begins[n][0] != leg.start:
            n += 1
        # the first leg begins under its rack, before the run its cable sweeps onto
        at = begins[n][1] - (0.0 if i else math.dist(leg.start, begins[0][0]))
        corner = _corner(leg, found[i + 1]) if i + 1 < len(found) else None
        out.append(_Run(leg.pathway, leg.start, leg.end, at, corner))
        n += 1
    return out, float(s)


def _corner(a: Leg, b: Leg) -> tuple[float, float]:
    """Where the lines of two legs in a row meet; midway between them where they run on in line
    or side by side, as at a change of level."""
    ux, uy = a.end[0] - a.start[0], a.end[1] - a.start[1]
    vx, vy = b.end[0] - b.start[0], b.end[1] - b.start[1]
    den = ux * vy - uy * vx
    if abs(den) <= PARALLEL * math.hypot(ux, uy) * math.hypot(vx, vy):
        return (a.end[0] + b.start[0]) / 2, (a.end[1] + b.start[1]) / 2
    t = ((b.start[0] - a.start[0]) * vy - (b.start[1] - a.start[1]) * vx) / den
    return a.start[0] + ux * t, a.start[1] + uy * t


def _shared(ways: Sequence[list[_Run]]) -> float:
    """How far along, in mm, all the ways run together."""
    first = ways[0]
    end = math.inf
    for other in ways:
        far = first[0].at
        for p, q in zip(first, other, strict=False):
            if p.pathway != q.pathway or math.dist(p.start, q.start) > 1:
                break
            if along(p.start, p.end, q.end, bounded=False) is None or (
                _dot(p, q) <= 0
            ):  # they part at the start of this leg
                break
            far = p.at + min(p.length, q.length)
            if abs(p.length - q.length) > 1:
                break
        end = min(end, far)
    return end


def _dot(p: _Run, q: _Run) -> float:
    return ((p.end[0] - p.start[0]) * (q.end[0] - q.start[0])
            + (p.end[1] - p.start[1]) * (q.end[1] - q.start[1]))  # fmt: skip


def _straights(way: Sequence[_Run], parts: Sequence[Component]) -> list[tuple[float, float, _Run]]:
    """The stretches of ``way`` on straight tray, between its fittings, in mm along it."""
    out = []
    for run in way:
        for c in parts:
            if c.kind != "segment" or c.pathway != run.pathway:
                continue
            ts = [along(run.start, run.end, p[:2], bounded=False) for p in c.points[:2]]
            if any(t is None for t in ts):
                continue
            lo, hi = sorted(t for t in ts if t is not None)
            lo, hi = max(lo, 0.0), min(hi, run.length)
            if hi - lo > EPS:
                out.append((run.at + lo, run.at + hi, run))
    return sorted(out, key=lambda x: x[0])


def _name(layout: Layout, i: int) -> str:
    p = layout.racks[i]
    return p.rack.name or layout.identifier(p) or layout.location(p)


def place_breakout(layout: Layout, a: object, ends: Sequence[object], assembly: Assembly, *,
                   slack_m: float = 0.0, trunk_slack_m: float = 0.0,
                   body_mm: tuple[float, float] = BODY_MM) -> PlacedBreakout:  # fmt: skip
    """Where a breakout's trunk fans out in the trays, and what each leg has to spare.

    Parameters
    ----------
    layout
        The floor layout.
    a
        The rack its trunk starts from: its index, the rack, or its name, grid location or
        identifier, as for ``pathways.routing.Cable``.
    ends
        The racks its legs go to, in leg order. The legs are shared out evenly, so eight LC
        legs to four racks go two to each.
    assembly
        The breakout.
    slack_m
        The slack to leave on each leg at its rack, in meters.
    trunk_slack_m
        The slack to leave on the trunk at its rack, in meters.
    body_mm
        The fan-out body's length and width.

    Returns
    -------
    PlacedBreakout
        Where it goes, its legs and its problems.
    """
    fan = assembly.legs
    count = assembly.profile.b_connectors
    if fan is None:
        raise RoutingError(f"{assembly.name} is not a breakout: it has no legs.")
    if not ends or count % len(ends):
        raise RoutingError(f"{assembly.name} has {count} legs, which {len(ends)} racks can't share "
                           "evenly: name one rack a leg, or a rack for every so many.")  # fmt: skip
    each = count // len(ends)
    ia = rack_index(layout, a)
    to = [rack_index(layout, b) for b in ends]
    if ia in to:
        raise RoutingError(f"{assembly.name}: a leg ends at {_name(layout, ia)}, where its trunk "
                           "starts.")  # fmt: skip
    net = network(layout)
    ways = {b: _way(layout, ia, b, net) for b in dict.fromkeys(to)}
    parts = joined_runs(components(layout))
    first = next(iter(ways.values()))[0]
    trunk = (assembly.length_m - fan.leg_length_m - trunk_slack_m) * 1000
    shared = _shared([w for w, _ in ways.values()])
    limit = min(trunk, shared)
    half = body_mm[0] / 2
    fits = [(min(limit, hi - half), run) for lo, hi, run in _straights(first, parts)
            if at_least(min(limit, hi - half), lo + half)]  # fmt: skip
    problems: list[Problem] = []
    if fits:
        s, run = fits[-1]
    else:  # nowhere to lie: put it where the trunk ends, and say why
        s = max(min(limit, shared), 0.0)
        run = next((r for r in reversed(first) if r.at <= s), first[0])
        s = max(s, run.at)
        problems.append(_no_place(assembly, trunk, shared, first, parts, body_mm, run))
    width = next((c.width_mm for c in parts if c.kind == "segment" and c.pathway == run.pathway),
                 None)  # fmt: skip
    if width is not None and body_mm[1] > width + EPS:
        problems.append(Problem("breakout-body", f"{assembly.name}'s fan-out body is "
                                f"{fmt(body_mm[1], 'mm')} wide, more than {run.pathway}'s "
                                f"{fmt(width, 'mm')}: use a wider tray or a slimmer body.",
                                (run.pathway,), "error"))  # fmt: skip
    out = []
    for n, b in enumerate(to):
        way, total = ways[b]
        length = fan.leg_length_m + n * each * fan.stagger_m
        needs = round((total - s) / 1000 + slack_m, 3)
        beyond = dict.fromkeys(r.pathway for r in way if r.at + r.length > s + EPS)
        leg = BreakoutLeg(b, _name(layout, b), each, round(length, 3), needs, _tail(way, s),
                          tuple(beyond))  # fmt: skip
        out.append(leg)
    short = [leg for leg in out if leg.spare_m < -EPS]
    if short:
        most = max(-leg.spare_m for leg in short)
        which = ", ".join(f"{leg.name} ({fmt(-leg.spare_m, 'm')} short)" for leg in short)
        # a longer trunk moves the body along only while the ways run together
        other = (f"a trunk {fmt(most, 'm')} longer" if trunk < shared
                 and at_least(shared - s - half, most * 1000)
                 else "serve racks nearer the fan-out")  # fmt: skip
        problems.append(Problem("breakout-leg", f"{assembly.name}'s legs don't reach {which} from "
                                f"the fan-out in {run.pathway}: order legs {fmt(most, 'm')} "
                                f"longer, or {other}.",
                                (*(leg.name for leg in short), run.pathway),
                                "error"))  # fmt: skip
    head = [first[0].start, *(r.corner for r in first[: first.index(run)] if r.corner),
            run.point(s)]  # fmt: skip
    return PlacedBreakout(assembly, ia, run.pathway, run.point(s),
                          round(s / 1000 + trunk_slack_m, 3), round((trunk - s) / 1000, 3),
                          tuple(dict.fromkeys(head)), tuple(out), tuple(problems),
                          tuple(dict.fromkeys(r.pathway for r in first[: first.index(run) + 1]))
                          )  # fmt: skip


def _no_place(assembly: Assembly, trunk: float, shared: float, way: Sequence[_Run],
              parts: Sequence[Component], body_mm: tuple[float, float],
              run: _Run) -> Problem:  # fmt: skip
    """Why the body has no straight run of tray to lie on."""
    straights = _straights(way, parts)
    first = next((lo for lo, hi, _ in straights if at_least(hi - lo, body_mm[0])), None)
    if first is None or first + body_mm[0] / 2 > shared:
        return Problem("breakout-body", f"{assembly.name}'s fan-out body, {fmt(body_mm[0], 'mm')} "
                       "long, has no straight run of tray to lie on before its legs' ways part: "
                       "serve racks further along, or run separate cables.",
                       (run.pathway,), "error")  # fmt: skip
    need = first + body_mm[0] / 2 - trunk
    return Problem("breakout-trunk", f"{assembly.name}'s trunk ends {fmt(need / 1000, 'm')} short "
                   f"of a straight run of {run.pathway}, so its fan-out would hang in the drop or "
                   "sit in a bend: order a longer trunk.", (run.pathway,), "error")  # fmt: skip


def _tail(way: Sequence[_Run], s: float) -> tuple[tuple[float, float], ...]:
    """The plan points of ``way`` from ``s`` mm along it to its end."""
    here = next((r for r in reversed(way) if r.at <= s + EPS), way[0])
    out = [here.point(max(s, here.at)),
           *(r.corner for r in way[way.index(here) :] if r.corner), way[-1].end]  # fmt: skip
    return tuple(dict.fromkeys((float(x), float(y)) for x, y in out))


_LEG_COLORS = ("#0b5cad", "#b35c00", "#2b7a3d", "#8a3fa0", "#a3262e", "#0f7c86", "#6b5b00",
              "#444f9e")  # fmt: skip
_LEG_GAP_MM = 45.0  # between two legs drawn side by side in a tray


def breakout_plan(layout: Layout, placed: PlacedBreakout, *, title: str | None = None) -> Drawing:
    """The floor plan with a breakout on it: its trunk from its rack to the fan-out body, each
    leg from there to its rack in its own color, side by side so they can be told apart, and a
    table of the legs' lengths, what each needs and what it has to spare, in red where short.

    Parameters
    ----------
    layout
        The floor layout.
    placed
        The breakout, from ``place_breakout``.
    title
        The title; the assembly's name by default.

    Returns
    -------
    Drawing
        The plan.
    """
    from ..draw import Circle, Line, Meta, Polyline, Rect, Style, Text
    from ..draw.layout import open_corner
    from ..draw.text import text_width
    from ..geometry.plan import offset_curve
    from ..routing.views import swept
    from ..spaces.floor import floor_plan
    from .components import sweep_radius

    d = floor_plan(layout, title=title or f"{placed.assembly.name}: breakout in the trays")
    ink = "#1b1b1b"
    d.styles["trunk"] = Style(stroke=ink, width=70.0, layer="cabling")
    d.styles["breakout-body"] = Style(fill="#ffffff", stroke=ink, width=30.0, layer="cabling")
    d.styles["breakout-text"] = Style(color=ink, layer="notes")
    d.styles["breakout-short"] = Style(color="#b3261e", layer="notes")
    radius = max((sweep_radius(w)[0] + w.width_mm / 2 for w in layout.pathways), default=0.0)
    if len(placed.trunk_points) > 1:
        d.add(Polyline(swept(placed.trunk_points, radius), style="trunk",
                       title=f"Trunk, {fmt(placed.trunk_m, 'm')}",
                       meta=Meta(kind="trunk")))  # fmt: skip
    n = len(placed.legs)
    for i, leg in enumerate(placed.legs):
        color = _LEG_COLORS[i % len(_LEG_COLORS)]
        d.styles[f"leg-{i}"] = Style(stroke=color, width=30.0, layer="cabling")
        d.styles[f"leg-{i}-mark"] = Style(fill=color, stroke=color, width=10.0, layer="cabling")
        if len(leg.points) > 1:
            pts = offset_curve(swept(leg.points, radius), (i - (n - 1) / 2) * _LEG_GAP_MM)
            d.add(Polyline(tuple(pts), style=f"leg-{i}", title=f"Leg to {leg.name}, needs "
                           f"{fmt(leg.needs_m, 'm')}", meta=Meta(kind="leg")))  # fmt: skip
            d.add(Circle(*pts[-1], 40, style=f"leg-{i}-mark"))
        x0, y0, x1, _ = layout.racks[leg.rack].box_mm  # its name and spare, just north of it
        look = "breakout-short" if leg.spare_m < -EPS else "breakout-text"
        for k, text in enumerate((f"{leg.spare_m:+.1f} m", leg.name)):
            d.add(Text((x0 + x1) / 2, y0 - 130 - 170 * k, text, 120, style=look))
    x, y = placed.body
    d.add(Rect(x - 110, y - 110, 220, 220, rx=30, style="breakout-body", title="Fan-out",
               meta=Meta(kind="breakout")))  # fmt: skip
    size, step = 150.0, 260.0
    rows = [("Leg to", "Length", "Needs", "Spare")]
    rows += [(leg.name, fmt(leg.length_m, "m"), fmt(leg.needs_m, "m"),
              f"short {fmt(-leg.spare_m, 'm')}" if leg.spare_m < -EPS else fmt(leg.spare_m, "m"))
             for leg in placed.legs]  # fmt: skip
    head = (f"□ Fan-out in {placed.pathway}, {fmt(placed.trunk_m, 'm')} along the trunk, "
            f"{fmt(max(placed.trunk_spare_m, 0.0), 'm')} of trunk to coil")  # fmt: skip
    widths = [max(text_width(r[k], size) for r in rows) * 1.08 + 200 for k in range(4)]
    w = max(500 + sum(widths), text_width(head, size) * 1.05)
    h = step * (len(rows) + 1.5)
    d.fit(300)
    at = open_corner(d, w, h, gap=400)
    if at is None:
        bounds = d.bounds()
        at = (bounds[0], bounds[3] + 500) if bounds else (0.0, 0.0)
    left, top = at
    d.add(Text(left, top + size, head, size, anchor="start", style="breakout-text"))
    for k, row in enumerate(rows):
        yy = top + size + step * (k + 1.3)
        if k:
            d.add(Line(left, yy, left + 350, yy, style=f"leg-{k - 1}"))
        xx = left + 500
        for text, width in zip(row, widths, strict=True):
            short = text.startswith("short")
            d.add(Text(xx, yy, text, size, anchor="start",
                       style="breakout-short" if short else "breakout-text"))  # fmt: skip
            xx += width
    return d.fit(300)
