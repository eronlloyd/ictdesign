"""Sankey diagrams: what flows from step to step, drawn as bands as wide as their amounts, on a
chart of its own or directly on a plan or an elevation (#1059).

Both start from the same ``Flow`` records: a source, a target and an amount of anything that
adds up, such as kilowatts, liters per minute, strands or cables.

* ``SankeyChart`` puts the steps in columns, orders them so that few bands cross, and places in a
  drawing like the bar and line charts of ``draw.chart``.
* ``FlowMap`` lays the bands along the ``points`` each flow takes, over a drawing of the place:
  ``onto`` adds them to a floor plan, a site plan or an elevation, and ``corners`` takes the
  points from a cable's route. Flows that share a stretch lie
  side by side there, in an order that lets each turn off without crossing the rest.

``differences`` compares what goes into each step with what comes out. Both drawings state any
difference, and a chart draws it as a band of its own when its ``losses`` are named.

>>> from ictdesign.draw.sankey import Flow, SankeyChart, differences
>>> flows = (Flow("Utility", "UPS", 500), Flow("UPS", "Racks", 380), Flow("UPS", "Cooling", 95))
>>> differences(flows)
{'UPS': 25}
>>> chart = SankeyChart(flows, unit="kW", losses="Losses", title="Power")
>>> chart.columns()
(('Utility',), ('UPS',), ('Racks', 'Cooling', 'Losses'))
>>> chart.drawing().view
(-4.0, -4.0, 168.0, 98.0)
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import math
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import KW_ONLY, dataclass

from ..precision import at_least, close, within
from ._clear import Box, clear_tags, leader, obstacles, outlines, spot
from .chart import PALETTE, ChartError, Series, _Chart, _slug, _tidy, nice_ticks
from .drawing import INK, MUTED, Drawing, Layer, annotation, hex6
from .shapes import Line, Meta, Polygon, Rect, Text
from .text import text_width, wrap

__all__ = ["Flow", "FlowMap", "SankeyChart", "corners", "differences", "flow_band"]

Point = tuple[float, float]
Span = tuple[float, float]
Edge = tuple[Point, Point]

_LOSS_COLOR = "#8a8a86"
_STEP, _STEP_LINE = "#eceae5", "#b9b7b0"
_HAIR = 0.08  # the least width of a band, as a share of the text size


@dataclass(frozen=True, slots=True)
class Flow:
    """``amount`` going from ``source`` to ``target``. ``kind`` sorts flows into colors, with a
    key (``"Liquid"`` and ``"Air"``), and ``color`` sets the kind's own. ``points`` is the way it
    takes over a plan or an elevation, for a ``FlowMap``: (x, y) points in the drawing's
    coordinates, or (x, y, z) points, whose z is left out.

    >>> Flow("UPS", "Racks", 380).amount
    380
    """

    source: str
    target: str
    amount: float
    _: KW_ONLY
    kind: str = ""
    color: str | None = None
    points: tuple[tuple[float, ...], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "points", tuple(tuple(p) for p in self.points))
        if not (math.isfinite(self.amount) and self.amount > 0):
            raise ChartError(f"The flow from {self.source!r} to {self.target!r} needs an amount "
                             f"above zero, not {self.amount}.")  # fmt: skip
        if self.source == self.target:
            raise ChartError(f"The flow of {self.source!r} ends where it starts.")


def _totals(flows: Iterable[Flow]) -> tuple[dict[str, float], dict[str, float]]:
    """What goes into each step and what comes out, for every step, in order of appearance."""
    into: dict[str, float] = {}
    out: dict[str, float] = {}
    for f in flows:
        for name in (f.source, f.target):
            into.setdefault(name, 0)
            out.setdefault(name, 0)
        out[f.source] += f.amount
        into[f.target] += f.amount
    return into, out


def differences(flows: Iterable[Flow]) -> dict[str, float]:
    """What goes into each step less what comes out, for the steps where they differ. The first
    steps, which nothing goes into, and the last, which nothing leaves, are not compared.

    Parameters
    ----------
    flows
        The flows.

    Returns
    -------
    dict[str, float]
        The difference by step: positive where some is lost or stays, negative where more comes
        out than goes in.

    >>> differences([Flow("Trunk", "Panel", 144), Flow("Panel", "Switches", 96)])
    {'Panel': 48}
    """
    into, out = _totals(flows)
    return {n: _tidy(into[n] - out[n]) for n in into
            if into[n] and out[n] and not close(into[n], out[n])}  # fmt: skip


def flow_band(x0: float, a: Span, x1: float, b: Span, *, steps: int = 24) -> tuple[Point, ...]:
    """The outline of a band that goes across from the heights ``a`` at ``x0`` to ``b`` at
    ``x1``, level at both ends.

    Parameters
    ----------
    x0
        Where it starts.
    a
        Its top and bottom there.
    x1
        Where it ends.
    b
        Its top and bottom there.
    steps
        How many straight pieces each edge is drawn with.

    Returns
    -------
    tuple[Point, ...]
        The outline: along the top, then back along the bottom.

    >>> flow_band(0, (0, 4), 10, (6, 10), steps=2)
    ((0.0, 0.0), (5.0, 3.0), (10.0, 6.0), (10.0, 10.0), (5.0, 7.0), (0.0, 4.0))
    """
    ways = [(k / steps, _smooth(k / steps)) for k in range(steps + 1)]
    top = [(x0 + (x1 - x0) * t, a[0] + (b[0] - a[0]) * e) for t, e in ways]
    low = [(x0 + (x1 - x0) * t, a[1] + (b[1] - a[1]) * e) for t, e in ways]
    return (*top, *reversed(low))


def _smooth(t: float) -> float:
    return t * t * (3 - 2 * t)


def _mix(color: str, share: float, other: str = "#ffffff") -> str:
    """``color`` with ``share`` of ``other`` in it."""
    a, b = hex6(color), hex6(other)
    pairs = ((int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * share):02x}" for x, y in pairs)


def _kinds(flows: Iterable[Flow]) -> dict[str, str]:
    """The color of each kind of flow, in order of appearance."""
    named: dict[str, str | None] = {}
    for f in flows:
        named[f.kind] = named.get(f.kind) or f.color
    free = [k for k, c in named.items() if c is None]
    if len(free) > len(PALETTE):
        raise ChartError(f"{len(free)} kinds of flow are more than the {len(PALETTE)} colors of "
                         "the palette: join some, or give each a color.")  # fmt: skip
    return {k: c or PALETTE[free.index(k)] for k, c in named.items()}


class _Amounts:
    """How the drawings of flows write an amount."""

    unit: str = ""
    format: str = "{:,g}"

    def text(self, amount: float) -> str:
        """``amount`` with its unit."""
        return f"{self.format.format(amount)} {self.unit}".rstrip()

    def _imbalances(self, but: str = "") -> tuple[str, ...]:
        """A note for each step whose flows don't add up, but for the losses drawn."""
        out = []
        for name, lost in differences(self.flows).items():  # type: ignore[attr-defined]
            if lost < 0:
                out.append(f"{name}: {self.text(-lost)} more comes out than goes in.")
            elif not but:
                out.append(f"{name}: {self.text(lost)} of what goes in does not come out.")
        return tuple(out)


@dataclass(slots=True)
class _Node:
    """A step on the chart, or (``name`` is None) the room a band takes through a column."""

    name: str | None
    label: str
    column: int
    amount: float
    lines: tuple[str, ...] = ()
    least: float = 0.0
    y: float = 0.0
    h: float = 0.0
    into: list[_Link] = dataclasses.field(default_factory=list)
    out: list[_Link] = dataclasses.field(default_factory=list)

    @property
    def mid(self) -> float:
        return self.y + self.h / 2


@dataclass(slots=True, eq=False)
class _Link:
    """One stretch of a flow, from a column to the next."""

    flow: Flow
    a: _Node
    b: _Node
    at: Span = (0.0, 0.0)
    to: Span = (0.0, 0.0)


@dataclass(frozen=True, slots=True)
class SankeyChart(_Amounts, _Chart):
    """Flows from step to step: each step a box with its name and amount, each flow a band as
    wide as its amount, all to one scale.

    A step's column is one past the last step that feeds it; a step nothing feeds stands just
    before the first it feeds. ``stages`` names the columns above them. ``losses`` names what goes
    into a step and does not come out, and draws it as a gray band; left empty, a note states it.
    ``format`` writes the amounts, before the ``unit``. ``step_mm`` is how wide the boxes are,
    from their names when None.

    Each kind of flow is on a layer of its own (``"data/<kind>"``). A band carries a ``title``
    (hover text) and a ``Meta`` of kind ``"flow"``. Its amount is written on it where the boxes
    at its ends don't already give it and the band is wide enough.

    Name steps in ``keep`` to have them stand in one column in that order from the top down, as a
    rack's equipment does; the chart arranges the other steps around them. Set ``balance`` to False
    where a step passes nothing on, such as equipment whose cables leave it at both sides: its
    amount is then all that joins it, and what goes in is not compared with what comes out.

    >>> c = SankeyChart((Flow("Rack", "Liquid", 417), Flow("Rack", "Air", 74)), unit="kW")
    >>> c.amounts()
    {'Rack': 491, 'Liquid': 417, 'Air': 74}
    """

    flows: tuple[Flow, ...]
    _: KW_ONLY
    unit: str = ""
    stages: tuple[str, ...] = ()
    losses: str = ""
    keep: tuple[str, ...] = ()
    balance: bool = True
    format: str = "{:,g}"
    step_mm: float | None = None
    title: str = ""
    notes: tuple[str, ...] = ()
    legend: bool | None = None
    width_mm: float = 160.0
    height_mm: float = 90.0
    font_mm: float = 2.5

    def __post_init__(self) -> None:
        for name in ("flows", "stages", "keep", "notes"):
            object.__setattr__(self, name, tuple(getattr(self, name)))
        if not self.flows:
            raise ChartError("A Sankey diagram needs at least one flow.")
        known = self.amounts()
        for name in self.keep:
            if name not in known or self.keep.count(name) > 1:
                raise ChartError(f"Keep {name!r} in its place once, and only if a flow names it.")
        n = len(self.columns())
        if self.stages and len(self.stages) != n:
            raise ChartError(
                f"The steps stand in {n} columns; {len(self.stages)} stages are named."
            )
        if self.balance:
            object.__setattr__(self, "notes", self.notes + self._imbalances(self.losses))
        elif self.losses:
            raise ChartError("Losses are what a balance leaves: name them only with balance on.")

    @property
    def series(self) -> tuple[Series, ...]:
        """The kinds of flow, the losses last, each with its total over all its flows."""
        out = [Series(k or "Flows", (_tidy(sum(f.amount for f in self.flows if f.kind == k)),), c)
               for k, c in _kinds(self.flows).items()]  # fmt: skip
        lost = [v for v in differences(self.flows).values() if v > 0]
        if self.losses and lost:
            out.append(Series(self.losses, (_tidy(sum(lost)),), _LOSS_COLOR))
        return tuple(out)

    def _show_legend(self) -> bool:
        if self.legend is None:  # the losses are named where they end
            return len(_kinds(self.flows)) > 1
        return self.legend

    def colors(self) -> tuple[str, ...]:
        """Each kind's color as its bands are filled."""
        return tuple(_mix(s.color or _LOSS_COLOR, 0.45) for s in self.series)

    def amounts(self) -> dict[str, float]:
        """Each step's amount: what goes in, or what comes out where that is more; both
        together without a ``balance``.

        Returns
        -------
        dict[str, float]
            The amounts, by step.
        """
        into, out = _totals(self.flows)
        joined = max if self.balance else (lambda a, b: a + b)
        return {n: _tidy(joined(into[n], out[n])) for n in into}

    def _places(self) -> dict[str, int]:
        """The column of each step."""
        after: dict[str, list[str]] = {}
        waiting: Counter[str] = Counter()
        for f in self.flows:
            after.setdefault(f.source, []).append(f.target)
            after.setdefault(f.target, [])
            waiting[f.target] += 1
        at = dict.fromkeys(after, 0)
        ready = first = [n for n in after if not waiting[n]]
        done = 0
        while ready:
            done += len(ready)
            nxt = []
            for n in ready:
                for t in after[n]:
                    at[t] = max(at[t], at[n] + 1)
                    waiting[t] -= 1
                    if not waiting[t]:
                        nxt.append(t)
            ready = nxt
        if done < len(after):
            round_ = next(n for n in after if waiting[n])
            raise ChartError(f"The flows go round in a circle through {round_!r}: a Sankey "
                             "diagram runs one way. Name the return as a step of its "
                             "own.")  # fmt: skip
        if self.keep:
            one = max(at[n] for n in self.keep)
            at |= dict.fromkeys(self.keep, one)
            for _ in at:  # what they feed moves on with them
                for f in self.flows:
                    at[f.target] = max(at[f.target], at[f.source] + 1)
            if any(at[n] != one for n in self.keep):
                raise ChartError("The steps to keep in order stand in one column, so none of "
                                 "them may feed another.")  # fmt: skip
        for n in (n for n in first if n not in self.keep):
            at[n] = min(at[t] for t in after[n]) - 1
        return at

    def columns(self) -> tuple[tuple[str, ...], ...]:
        """The steps in each column, from left to right, in the order the flows name them, each
        step's losses after them.

        Returns
        -------
        tuple[tuple[str, ...], ...]
            The names.
        """
        at = self._places()
        lost = [at[n] + 1 for n, v in differences(self.flows).items() if v > 0 and self.losses]
        return tuple(tuple(n for n in at if at[n] == c) + (self.losses,) * lost.count(c)
                     for c in range(max([*at.values(), *lost]) + 1))  # fmt: skip

    def _graph(self) -> tuple[list[list[_Node]], list[_Link]]:
        """The steps by column and the stretches between them, a flow that passes columns given
        room in each."""
        at, amounts = self._places(), self.amounts()
        nodes = {n: _Node(n, n, c, amounts[n]) for n, c in at.items()}
        cols: list[list[_Node]] = [[] for _ in self.columns()]
        for n in nodes.values():
            cols[n.column].append(n)
        links: list[_Link] = []

        def join(flow: Flow, a: _Node, b: _Node) -> None:
            link = _Link(flow, a, b)
            a.out.append(link)
            b.into.append(link)
            links.append(link)

        for f in self.flows:
            a, b = nodes[f.source], nodes[f.target]
            while a.column + 1 < b.column:
                room = _Node(None, "", a.column + 1, f.amount)
                cols[room.column].append(room)
                join(f, a, room)
                a = room
            join(f, a, b)
        if self.losses:
            for name, v in differences(self.flows).items():
                if v > 0:
                    a = nodes[name]
                    end = _Node(f"{name}\n{self.losses}", self.losses, a.column + 1, v)
                    cols[end.column].append(end)
                    join(Flow(name, self.losses, v, kind=self.losses), a, end)
        return cols, links

    def _told(self, k: _Link) -> bool:
        """Whether a box at an end of the flow gives its amount: nothing else joins it there."""
        both = not self.balance
        return (len(k.a.out) == 1 and not (both and k.a.into)) or _ends_alone(k, both)

    def items(self) -> list:
        """The chart's shapes, its top-left corner at the origin."""
        out: list = []
        f = self.font_mm
        top = self._header(out, line=False)
        if self.stages:
            top += f * 1.8
        bottom = self.height_mm - self._notes(out)
        cols, links = self._graph()
        n = len(cols)
        steps = [x for c in cols for x in c if x.name is not None]
        need = max(max(text_width(x.label, f), text_width(self.text(x.amount), f)) for x in steps)
        wide = self.step_mm or min(need + f * 1.4, self.width_mm / (1.75 * n - 0.75))
        gap = (self.width_mm - n * wide) / (n - 1)
        if gap < f * 2:
            raise ChartError(f"{n} columns don't fit in {self.width_mm:g} mm; make the chart "
                             "wider, or the boxes narrower.")  # fmt: skip
        for x in steps:
            x.lines = (*wrap(x.label, f, wide - f * 0.8), self.text(x.amount))
            x.least = f * (1.25 * len(x.lines) + 0.7)
        scale = _fit(cols, bottom - top, f)
        _order(cols, self.keep)
        _settle(cols, top, bottom, f)
        _attach(cols, scale)

        colors = {s.name: s.color or _LOSS_COLOR for s in self.series}
        layers = dict(zip(colors, self.slugs(), strict=True))
        hair = f * _HAIR
        for nth, k in enumerate(sorted(links, key=lambda k: -k.flow.amount)):
            x0, x1 = k.a.column * (wide + gap) + wide, k.b.column * (wide + gap)
            outline = flow_band(x0, k.at, x1, k.to)
            if k.b.name is None:  # straight on, through the column it passes
                m = len(outline) // 2
                on = x1 + wide
                outline = (*outline[:m], (on, k.to[0]), (on, k.to[1]), *outline[m:])
            fl = k.flow
            kind = fl.kind or "Flows"
            color, thin = colors[kind], k.at[1] - k.at[0] < hair
            out.append(Polygon(
                outline, fill=_mix(color, 0.45), stroke=color, width=hair if thin else f * 0.05,
                layer=f"data/{layers[kind]}",
                title=f"{fl.source} to {fl.target}: {self.text(fl.amount)}",
                meta=Meta.of(f"flow-{nth}", "flow", source=fl.source, target=fl.target,
                             amount=fl.amount)))  # fmt: skip
        for k in links:
            high = k.at[1] - k.at[0]
            if k.a.name is None or self._told(k) or high < f * 0.95:
                continue
            start = k.a.column * (wide + gap) + wide + f * 0.5
            kind = k.flow.kind or "Flows"
            out.append(Text(start, (k.at[0] + k.at[1]) / 2, self.format.format(k.flow.amount),
                            f * 0.9, color=INK, anchor="start",
                            layer=annotation(f"data/{layers[kind]}")))  # fmt: skip
        for i, name in enumerate(self.stages):
            out.append(Text(i * (wide + gap) + wide / 2, top - f * 0.9, name, f * 0.9, color=MUTED,
                            layer="labels"))  # fmt: skip
        for x in steps:
            left = x.column * (wide + gap)
            out.append(Rect(left, x.y, wide, x.h, fill=_STEP, stroke=_STEP_LINE, width=f * 0.05,
                            rx=f * 0.2, layer="data",
                            title=f"{x.label}: {self.text(x.amount)}"))  # fmt: skip
            y = x.mid - f * 1.25 * (len(x.lines) - 1) / 2
            for i, ln in enumerate(x.lines):
                last = i == len(x.lines) - 1
                out.append(Text(left + wide / 2, y + f * 1.25 * i, ln, f,
                                color=MUTED if last else INK, layer="labels"))  # fmt: skip
        return out


def _ends_alone(k: _Link, both: bool = False) -> bool:
    """Whether the box at the far end of the flow gives its amount: nothing else goes in, or,
    with ``both``, nothing else goes in or out."""
    b = k.b
    while b.name is None:
        b = b.out[0].b
    return len(b.into) == 1 and not (both and b.out)


def _fit(cols: list[list[_Node]], room: float, f: float) -> float:
    """Every step's height at the largest scale (drawing units for each unit of the amount) that
    fits the ``room``; returns the scale."""

    def tall(scale: float) -> float:
        return max(sum(max(n.amount * scale, n.least) for n in c) + f * 1.2 * (len(c) - 1)
                   for c in cols)  # fmt: skip

    if room <= 0 or tall(0) > room:
        raise ChartError(f"The steps of a column need {tall(0):.0f} mm and the chart has "
                         f"{max(room, 0):.0f} mm; make it taller.")  # fmt: skip
    lo, hi = 0.0, room / max(n.amount for c in cols for n in c)
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if tall(mid) <= room else (lo, mid)
    for c in cols:
        for n in c:
            n.h = max(n.amount * lo, n.least)
    return lo


def _crossings(cols: list[list[_Node]]) -> float:
    """How much the bands cross: over each pair that does, the smaller amount."""
    total = 0.0
    for c in cols:
        rank = {id(n): i for col in cols for i, n in enumerate(col)}
        ends = [(rank[id(k.a)], rank[id(k.b)], k.flow.amount) for n in c for k in n.out]
        for (a, b, x), (c_, d, y) in itertools.combinations(ends, 2):
            if (a - c_) * (b - d) < 0:
                total += min(x, y)
    return total


def _order(cols: list[list[_Node]], kept: tuple[str, ...] = ()) -> None:
    """Order the steps of each column by the middle of what they join, back and forth, and keep
    the order with the least crossing. The ``kept`` steps stay in their own order: they take the
    places that they have in their column between them."""
    place = {name: i for i, name in enumerate(kept)}

    def put_back(c: list[_Node]) -> None:
        mine = [i for i, n in enumerate(c) if n.name in place]
        for i, n in zip(mine, sorted((c[i] for i in mine), key=lambda n: place[n.name or ""]),
                        strict=True):  # fmt: skip
            c[i] = n

    for c in cols:
        put_back(c)
    best, keep = _crossings(cols), [list(c) for c in cols]
    for turn in range(12):
        back = turn % 2
        for c in reversed(cols) if back else cols:
            rank = {id(n): i for col in cols for i, n in enumerate(col)}

            def middle(n: _Node, rank: Mapping[int, int] = rank, back: int = back) -> float:
                ends = [(rank[id(k.b if back else k.a)], k.flow.amount)
                        for k in (n.out if back else n.into)]  # fmt: skip
                whole = sum(w for _, w in ends)
                return sum(r * w for r, w in ends) / whole if ends else rank[id(n)]

            c.sort(key=middle)
            put_back(c)
        now = _crossings(cols)
        if now < best:
            best, keep = now, [list(c) for c in cols]
    for c, was in zip(cols, keep, strict=True):
        c[:] = was


def _settle(cols: list[list[_Node]], top: float, bottom: float, f: float) -> None:
    """Place the steps up and down: each level with what it joins, as near as the others of its
    column allow."""
    space = f * 1.2

    def clear(c: list[_Node]) -> None:
        y = top
        for n in c:
            n.y = max(n.y, y)
            y = n.y + n.h + space
        y = bottom
        for n in reversed(c):
            n.y = min(n.y, y - n.h)
            y = n.y - space

    for c in cols:
        y = (top + bottom - sum(n.h for n in c) - space * (len(c) - 1)) / 2
        for n in c:
            n.y = y
            y += n.h + space
    for turn in range(40):
        for c in reversed(cols) if turn % 2 else cols:
            for n in c:
                ends = [(k.b.mid, k.flow.amount) for k in n.out]
                ends += [(k.a.mid, k.flow.amount) for k in n.into]
                n.y = sum(m * w for m, w in ends) / sum(w for _, w in ends) - n.h / 2
            clear(c)


def _attach(cols: list[list[_Node]], scale: float) -> None:
    """Where each band meets the sides of its steps: in the order of what is at its far end."""
    for c in cols:
        for n in c:
            y = n.mid - sum(k.flow.amount for k in n.out) * scale / 2
            for k in sorted(n.out, key=lambda k: k.b.mid):
                k.at = (y, y + k.flow.amount * scale)
                y = k.at[1]
            y = n.mid - sum(k.flow.amount for k in n.into) * scale / 2
            for k in sorted(n.into, key=lambda k: k.a.mid):
                k.to = (y, y + k.flow.amount * scale)
                y = k.to[1]


def corners(points: Iterable[tuple[float, ...]], least: float) -> tuple[Point, ...]:
    """The corners of a route: its straight runs of at least ``least``, each carried on to where
    it meets the next, between its two ends. A cable's route through trays
    (``routing.Route.points``) sweeps through every fitting and drops over every waterfall; its
    corners let the flows that share a tray lie side by side in a ``FlowMap``.

    Parameters
    ----------
    points
        The route, as (x, y) or (x, y, z) points; z is left out.
    least
        The shortest run to keep, in the units of the points.

    Returns
    -------
    tuple[Point, ...]
        The two ends and the corners between them.

    >>> corners([(0, 0), (900, 0), (970, 30), (1000, 100), (1000, 900)], 500)
    ((0, 0), (1000, 0), (1000, 900))
    """
    line = _flat(points)
    runs: list[Edge] = []  # the ends of each run, stretches in one line joined
    for p, q in itertools.pairwise(line):
        if runs and _straight_on(*runs[-1], q) and _straight_on(runs[-1][0], p, q):
            runs[-1] = (runs[-1][0], q)
        else:
            runs.append((p, q))
    long = [r for r in runs if at_least(math.dist(*r), least)]
    joined: list[Edge] = []
    for a, b in long:
        if joined and _straight_on(*joined[-1], a) and _straight_on(*joined[-1], b):
            joined[-1] = (joined[-1][0], b)
        else:
            joined.append((a, b))
    if not joined:
        return tuple(line)
    out = [line[0], _foot(line[0], *joined[0])]
    for (p, q), (r, end) in itertools.pairwise(joined):
        meet = _meet(p, q, r, end)
        if meet is None or math.dist(q, meet) + math.dist(meet, r) > 2 * math.dist(q, r) + least:
            out += [q, r]
        else:
            out.append(meet)
    out += [_foot(line[-1], *joined[-1]), line[-1]]
    return tuple((_tidy(x), _tidy(y)) for x, y in _flat(out))


def _straight_on(p: Point, q: Point, r: Point) -> bool:
    """Whether ``r`` lies straight on past ``q``, seen from ``p``."""
    ux, uy, vx, vy = q[0] - p[0], q[1] - p[1], r[0] - q[0], r[1] - q[1]
    size = math.hypot(ux, uy) * math.hypot(vx, vy)
    return ux * vx + uy * vy > 0 and abs(ux * vy - uy * vx) <= size / 100


def _foot(c: Point, p: Point, q: Point) -> Point:
    """The point nearest to ``c`` on the line through ``p`` and ``q``."""
    ux, uy = q[0] - p[0], q[1] - p[1]
    t = ((c[0] - p[0]) * ux + (c[1] - p[1]) * uy) / (ux * ux + uy * uy)
    return p[0] + t * ux, p[1] + t * uy


def _meet(p: Point, q: Point, r: Point, s: Point) -> Point | None:
    """Where the line through ``p`` and ``q`` meets the one through ``r`` and ``s``; None when
    they are nearly parallel."""
    ux, uy, vx, vy = q[0] - p[0], q[1] - p[1], s[0] - r[0], s[1] - r[1]
    cross = ux * vy - uy * vx
    if abs(cross) < math.hypot(ux, uy) * math.hypot(vx, vy) / 20:
        return None
    t = ((r[0] - p[0]) * vy - (r[1] - p[1]) * vx) / cross
    return p[0] + t * ux, p[1] + t * uy


# --- over a drawing ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FlowMap(_Amounts):
    """Flows over a drawing of the place: each a band along its ``points``, as wide as its
    amount, pointed at the end it goes to.

    The bands are to one scale: the most that passes any one place is ``widest`` wide, in the
    drawing's units (a 30th of its longer side when None). Flows that share a stretch lie side by
    side, centered on it, and those that turn off first lie outermost. ``font`` is the size of the
    labels (an 85th of the longer side when None). ``bend`` is the radius that a band turns at,
    measured on the middle of its way (one and a half times ``widest`` when None): give it the
    trays' own (``pathways.components.sweep_radius`` and half a tray's width) and the bands
    follow their fittings. A turn with less room is tighter.

    ``onto`` puts it on a drawing, with a label at each place a flow starts or ends, laid in the
    clear, and a key. A pathway's tag that a band would cover moves to a clear place beside it,
    with a line back to its tray. The bands of each kind go on a layer of their own
    (``"flows/<kind>"``) and the labels and the key on ``"flows/labels"``.

    >>> from ictdesign.draw import Drawing
    >>> feed = Flow("PDU 1", "Row A", 120, points=((0, 0), (4000, 0), (4000, 3000)))
    >>> two = Flow("PDU 1", "Row B", 60, points=((0, 0), (9000, 0)))
    >>> m = FlowMap((feed, two), unit="kW")
    >>> m.most()
    180
    >>> d = m.onto(Drawing(view=(0, -2000, 10000, 6000)))
    >>> list(d.layers)
    ['flows', 'flows/flows', 'flows/labels']
    """

    flows: tuple[Flow, ...]
    _: KW_ONLY
    unit: str = ""
    title: str = ""
    widest: float | None = None
    font: float | None = None
    bend: float | None = None
    format: str = "{:,g}"
    labels: bool = True
    key: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "flows", tuple(self.flows))
        if not self.flows:
            raise ChartError("A map of flows needs at least one flow.")
        for f in self.flows:
            if len(_flat(f.points)) < 2:
                raise ChartError(f"The flow from {f.source!r} to {f.target!r} needs the points it "
                                 "goes along, two or more.")  # fmt: skip
        for name in ("widest", "font", "bend"):
            value = getattr(self, name)
            if value is not None and value <= 0:
                raise ChartError(f"{name} is above zero, not {value:g}.")

    def most(self) -> float:
        """The most that passes any one place, both ways together.

        Returns
        -------
        float
            The amount.
        """
        return _tidy(
            max(sum(self.flows[i].amount for i in on) for on in _Ways(self.flows).on.values())
        )

    def onto(self, drawing: Drawing, *, avoid: Iterable[Box] = ()) -> Drawing:
        """``drawing`` with the flows over it.

        Parameters
        ----------
        drawing
            The plan or elevation, in the coordinates of the flows' ``points``. It is not changed.
        avoid
            Boxes (left, top, right, bottom) that labels must keep clear of, besides what the
            drawing already has there.

        Returns
        -------
        Drawing
            A new drawing: the shapes of the first, then the flows, framed to show both.
        """
        d = dataclasses.replace(drawing, items=list(drawing.items), layers=dict(drawing.layers),
                                styles=dict(drawing.styles))  # fmt: skip
        x, y, w, h = d.view
        size = max(w, h)
        font, widest = self.font or size / 85, self.widest or size / 30
        slugs, taken = {}, {"labels"}
        colors = _kinds(self.flows)
        d.layers["flows"] = Layer(3, label=self.title or "Flows")
        for k in colors:
            slugs[k] = _slug(k or "Flows", taken)
            d.layers[f"flows/{slugs[k]}"] = Layer(3, label=k or "Flows")
        d.layers["flows/labels"] = Layer(7, label="Labels and key")
        bend = self.bend or 1.5 * widest
        ways = _Ways(self.flows)
        scale = widest / self.most()
        hair = font * _HAIR
        thin = False
        shapes = {i: ways.band(i, scale, bend) for i in range(len(self.flows))}
        clear_tags(d, [*avoid, *(b for _, boxes in shapes.values() for b in boxes)], font)
        blocked = [*avoid, *obstacles(d, w * h, font), *outlines(d, w * h, font)]
        for i in sorted(range(len(self.flows)), key=lambda i: -self.flows[i].amount):
            f = self.flows[i]
            shape, boxes = shapes[i]
            blocked += boxes
            fine = f.amount * scale < hair
            thin = thin or fine
            color = colors[f.kind]
            d.add(Polygon(shape, fill=_mix(color, 0.25), stroke=color,
                          width=hair if fine else font * 0.05, layer=f"flows/{slugs[f.kind]}",
                          title=f"{f.source} to {f.target}: {self.text(f.amount)}",
                          meta=Meta.of(f"flow-{i}", "flow", source=f.source, target=f.target,
                                       amount=f.amount)))  # fmt: skip
        area = (x, y, x + w, y + h)
        if self.labels:
            self._name(d, blocked, area, font)
        if self.key:
            self._key(d, blocked, area, font, scale, colors, thin)
        found = d.bounds()
        if found and (found[0] < x or found[1] < y or found[2] > x + w or found[3] > y + h):
            x0, y0 = min(x, found[0] - font), min(y, found[1] - font)
            x1, y1 = max(x + w, found[2] + font), max(y + h, found[3] + font)
            d.view = (x0, y0, x1 - x0, y1 - y0)
        return d

    def _name(self, d: Drawing, blocked: list[Box], area: Box, font: float) -> None:
        """A label at each place a flow starts or ends: its name and its amount."""
        into, out = _totals(self.flows)
        spots: dict[str, Point] = {}
        for f in self.flows:
            line = _flat(f.points)
            spots.setdefault(f.source, line[0])
            spots.setdefault(f.target, line[-1])
        for name, near in spots.items():
            lines = (*name.split("\n"), self.text(_tidy(max(into[name], out[name]))))
            w = max(text_width(ln, font) for ln in lines) + font * 0.8
            h = font * (1.25 * len(lines) + 0.5)
            pad = font * 0.3  # clear of what is beside it
            x, y, *_ = spot(w + 2 * pad, h + 2 * pad, near, blocked, area, font * 0.5)
            box = (x + pad, y + pad, x + pad + w, y + pad + h)
            blocked.append(box)
            a, b = leader(near, box)
            if math.dist(a, b) > font * 0.8:
                d.add(Line(*a, *b, stroke=MUTED, width=font * 0.06, layer="flows/labels"))
            d.add(Rect(box[0], box[1], w, h, fill="#ffffff", stroke=_STEP_LINE, width=font * 0.05,
                       rx=font * 0.2, layer="flows/labels"))  # fmt: skip
            for i, ln in enumerate(lines):
                last = i == len(lines) - 1
                d.add(Text(box[0] + w / 2, box[1] + font * (0.875 + 1.25 * i), ln, font,
                           color=MUTED if last else INK, layer="flows/labels"))  # fmt: skip

    def _key(self, d: Drawing, blocked: list[Box], area: Box, font: float, scale: float,
             colors: Mapping[str, str], thin: bool) -> None:  # fmt: skip
        """What the bands stand for: their scale, their kinds and what does not add up."""
        bar = max(t for t in nice_ticks(0, self.most(), count=3) if within(t, self.most()))
        bar = bar or self.most()
        notes = [f"A band this wide is {self.text(bar)}", *self._imbalances()]
        if thin:
            notes.append("An amount too small to see at that scale is a thin line.")
        named = [(k, c) for k, c in colors.items() if k] if len(colors) > 1 else []
        tall, row, pad = bar * scale, font * 1.5, font * 0.8
        head = [self.title] if self.title else []
        text_x = font * 2.6
        w = pad * 2 + max([text_x + text_width(notes[0], font),
                           *(text_width(t, font) for t in (*head, *notes[1:])),
                           *(text_x + text_width(k, font) for k, _ in named)])  # fmt: skip
        first = max(tall, font) + font * 0.5
        h = pad * 2 + row * (len(head) + len(named) + len(notes) - 1) + first
        ends = [p for f in self.flows for p in _flat(f.points)]
        near = max(x for x, _ in ends), max(y for _, y in ends)
        box = spot(w, h, near, blocked, area, font)
        if box[0] < area[0] or box[1] < area[1] or box[2] > area[2] or box[3] > area[3]:
            box = spot(w, h, near, [*blocked, area], area, font)  # no room: beside it
        x, y = box[0] + pad, box[1] + pad
        layer = "flows/labels"
        d.add(Rect(box[0], box[1], w, h, fill="#ffffff", stroke=_STEP_LINE, width=font * 0.05,
                   rx=font * 0.2, layer=layer))  # fmt: skip
        for t in head:
            d.add(Text(x, y + row / 2, t, font, color=INK, anchor="start", layer=layer))
            y += row
        d.add(Rect(x, y + (first - tall) / 2, font * 2, tall, fill=_mix(INK, 0.6), layer=layer),
              Text(x + text_x, y + first / 2, notes[0], font, color=INK, anchor="start",
                   layer=layer))  # fmt: skip
        y += first
        for k, c in named:
            d.add(Rect(x, y + row / 2 - font / 2, font * 2, font, fill=_mix(c, 0.25), layer=layer),
                  Text(x + text_x, y + row / 2, k, font, color=INK, anchor="start",
                       layer=layer))  # fmt: skip
            y += row
        for t in notes[1:]:
            d.add(Text(x, y + row / 2, t, font, color=MUTED, anchor="start", layer=layer))
            y += row


def _flat(points: Iterable[tuple[float, ...]]) -> list[Point]:
    """The points in plan, with those that repeat (a rise or a drop) left out."""
    out: list[Point] = []
    for p in points:
        here = (round(p[0], 3), round(p[1], 3))
        if not out or out[-1] != here:
            out.append(here)
    return out


class _Ways:
    """The stretches the flows take, and where each flow lies across each of them."""

    def __init__(self, flows: tuple[Flow, ...]):
        self.flows = flows
        lines = [_flat(f.points) for f in flows]
        corners = dict.fromkeys(p for line in lines for p in line)
        self.paths = [self._split(line, corners) for line in lines]
        self.on: dict[Edge, list[int]] = {}  # the flows on each stretch, by its one direction
        for i, path in enumerate(self.paths):
            for p, q in itertools.pairwise(path):
                on = self.on.setdefault((min(p, q), max(p, q)), [])
                if i not in on:
                    on.append(i)
        for edge, on in self.on.items():
            on.sort(key=functools.cmp_to_key(functools.partial(self._before, edge)))

    @staticmethod
    def _split(line: list[Point], corners: Iterable[Point]) -> list[Point]:
        """``line`` with a point at every corner of any flow that lies on it."""
        out = line[:1]
        for p, q in itertools.pairwise(line):
            long = math.dist(p, q)
            ux, uy = (q[0] - p[0]) / long, (q[1] - p[1]) / long
            on = []
            for c in corners:
                dx, dy = c[0] - p[0], c[1] - p[1]
                along = dx * ux + dy * uy
                if c not in (p, q) and 0 < along < long and abs(dx * uy - dy * ux) < long / 10_000:
                    on.append((along, c))
            out += [c for _, c in sorted(on)] + [q]
        return out

    def _way(self, i: int, edge: Edge, on: bool) -> list[Point]:
        """Flow ``i`` from the start of ``edge`` as far as it goes past its end (``on``), or
        back the other way."""
        path = self.paths[i]
        u, v = edge if on else edge[::-1]
        for k, (p, q) in enumerate(itertools.pairwise(path)):
            if (p, q) == (u, v):
                return path[k:]
            if (p, q) == (v, u):
                return path[k + 1 :: -1]
        raise AssertionError  # it is on the edge

    def _before(self, edge: Edge, i: int, j: int) -> int:
        """Which of two flows on ``edge`` lies to the left, looking along it: the one that turns
        off to the left where they part, ahead or, if they end together, behind."""
        for on in (True, False):
            a, b = self._way(i, edge, on), self._way(j, edge, on)
            k = next((n for n, (p, q) in enumerate(zip(a, b, strict=False)) if p != q),
                     min(len(a), len(b)))  # fmt: skip
            ta, tb = _turn(a, k), _turn(b, k)
            if ta is None and tb is None:
                continue
            # one that ends lies outside one that goes on, on the side it doesn't turn to
            ta = ta if ta is not None else (1.0 if (tb or 0) <= 0 else -1.0)
            tb = tb if tb is not None else (1.0 if ta <= 0 else -1.0)
            if not close(ta, tb):
                return (-1 if ta < tb else 1) * (1 if on else -1)
        return -1 if i < j else 1

    def _spans(self, i: int, scale: float) -> list[tuple[Point, Point, float, float, float]]:
        """Each stretch of flow ``i``: its ends, its left and right offsets looking along it,
        and half the width of all that is on it."""
        out = []
        for p, q in itertools.pairwise(self.paths[i]):
            edge = (min(p, q), max(p, q))
            on = self.on[edge]
            whole = sum(self.flows[j].amount for j in on) * scale
            lo = sum(self.flows[j].amount for j in on[: on.index(i)]) * scale - whole / 2
            hi = lo + self.flows[i].amount * scale
            if (p, q) != edge:
                lo, hi = -hi, -lo
            out.append((p, q, lo, hi, whole / 2))
        return out

    def band(self, i: int, scale: float, bend: float) -> tuple[tuple[Point, ...], list[Box]]:
        """The outline of flow ``i``, which turns at the radius ``bend``, and the boxes of its
        stretches."""
        spans = self._spans(i, scale)
        p, q, lo, hi, _ = spans[-1]
        long = math.dist(p, q)
        tip = min((hi - lo) * 0.6, long * 0.5)
        left = _side(spans, 2, tip, bend)
        right = _side(spans, 3, tip, bend)
        point = _at(p, q, long, (lo + hi) / 2)
        boxes = []
        for p, q, lo, hi, _ in spans:
            m = math.dist(p, q)
            xs, ys = zip(*(_at(p, q, s, o) for s in (0, m) for o in (lo, hi)), strict=True)
            boxes.append((min(xs), min(ys), max(xs), max(ys)))
        return (*left, point, *reversed(right)), boxes


def _turn(way: list[Point], k: int) -> float | None:
    """How far ``way`` turns to the right (up to 1, and to the left, down to -1) at its point
    ``k`` - 1; None when it ends there."""
    if k >= len(way):
        return None
    a, b, c = way[k - 2], way[k - 1], way[k]
    ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], c[0] - b[0], c[1] - b[1]
    return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy) / math.pi


def _at(p: Point, q: Point, along: float, off: float) -> Point:
    """The point ``along`` the way from ``p`` to ``q`` and ``off`` to its right."""
    long = math.dist(p, q)
    ux, uy = (q[0] - p[0]) / long, (q[1] - p[1]) / long
    return p[0] + ux * along - uy * off, p[1] + uy * along + ux * off


def _side(spans, edge: int, tip: float, bend: float) -> list[Point]:
    """One edge of a band: straight along each stretch, round the middle of the bend where it
    turns, and eased across where the band moves over because others joined or left."""
    p, q, *_ = spans[0]
    out = [_at(p, q, 0, spans[0][edge])]
    room = 0.5  # how much of the stretch a turn at its end may take
    for one, two in itertools.pairwise(spans):
        (p, q), (_, r) = one[:2], two[:2]
        a, b = one[edge], two[edge]
        long, on = math.dist(p, q), math.dist(q, r)
        ux, uy, vx, vy = ((q[0] - p[0]) / long, (q[1] - p[1]) / long,
                          (r[0] - q[0]) / on, (r[1] - q[1]) / on)  # fmt: skip
        cross = ux * vy - uy * vx
        if abs(cross) > 0.05:  # a turn: an arc that touches both edges
            # they meet where q + a·n1 + s·u = q + b·n2 + t·v, with n = (-uy, ux)
            dx, dy = b * -vy + a * uy, b * vx - a * ux
            s = (dx * vy - dy * vx) / cross
            meet = (q[0] - uy * a + ux * s, q[1] + ux * a + uy * s)
            half = math.tan(math.atan2(abs(cross), ux * vx + uy * vy) / 2)
            middle = min(bend, long * room / half, on * 0.5 / half)
            inside = (a + b) / 2 * math.copysign(1, cross)  # how far this edge is toward it
            out += _arc(meet, (ux, uy), (vx, vy), max(middle - inside, 0.0) * half)
            room = 0.5
        elif close(a, b):
            out.append(_at(q, r, 0, b))
        else:
            start = min(one[4], on * 0.25)
            ease = min(max(abs(a - b) * 4, one[4]), on * 0.5)
            out += [_at(q, r, start + ease * k / 8, a + (b - a) * _smooth(k / 8)) for k in range(9)]
            room = 0.25
    p, q, *_ = spans[-1]
    out.append(_at(p, q, math.dist(p, q) - tip, spans[-1][edge]))
    return out


def _arc(meet: Point, u: Point, v: Point, reach: float, steps: int = 12) -> list[Point]:
    """The arc that leaves the direction ``u`` and joins ``v``, touching each ``reach`` from where
    they ``meet``."""
    if close(reach, 0):
        return [meet]
    turn = math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])
    radius = reach / math.tan(abs(turn) / 2)
    x, y = meet[0] - u[0] * reach, meet[1] - u[1] * reach
    side = math.copysign(radius, turn)
    cx, cy = x - u[1] * side, y + u[0] * side
    return [(cx + (x - cx) * math.cos(t) - (y - cy) * math.sin(t),
             cy + (x - cx) * math.sin(t) + (y - cy) * math.cos(t))
            for t in (turn * k / steps for k in range(steps + 1))]  # fmt: skip
