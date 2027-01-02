"""Strut frames and brackets drawn to scale: from above, with the load on each anchor and foot, and
from the side.

>>> from ictdesign.supports.checks import analyze
>>> from ictdesign.supports.grids import ceiling_grid, grid_loads
>>> g = ceiling_grid("Grid", (0, 0, 4800, 3600), z_mm=3000, top_mm=4200)
>>> r = analyze(g, grid_loads(g, (1000, 600, 2200, 1200), 60, "Tray"))
>>> plan(g, r).title
'Grid'
>>> elevation(g, r, looking="x").title
'Grid'

``ifc.frames.frame_model`` has the same pieces in 3D, for ``ifc.view.model_view`` to draw.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from itertools import pairwise
from typing import Literal

from ..draw import Dim, Drawing, Line, Polygon, Rect, Text
from ..draw.drawing import INK
from ..geometry.plan import convex_hull
from ..precision import fmt
from .bars import Bar, bars
from .brackets import Bracket, BracketResult
from .checks import FrameResult
from .frames import Frame

__all__ = ["elevation", "plan"]

_UPPER, _LOWER, SOLID, LOAD = "#8d99a6", "#dfe5ec", "#c9c8c1", "#ffe8cc"
_FILLS = {"channel": _UPPER, "brace": _UPPER, "post": _LOWER, "plate": SOLID, "rod": _LOWER}
Box = tuple[float, float, float, float]


def plan(frame: Frame, result: FrameResult | None = None, *, columns: Iterable[Box] = (),
         carried: Mapping[str, Box] | None = None, title: str = "",
         text_mm: float = 90.0) -> Drawing:  # fmt: skip
    """A frame from above: the channels, the lower ones lighter, and its anchors and posts.

    Parameters
    ----------
    frame
        The frame, its channels along x or y.
    result
        Its result: writes the load on each anchor and under each post beside it, in kilograms.
    columns
        The building's columns in plan.
    carried
        What it carries: each name with its box in plan.
    title
        The drawing's title; the frame's name when left out.
    text_mm
        The text size, at full size.

    Returns
    -------
    Drawing
        The drawing, in the frame's own plan coordinates.
    """
    t = text_mm
    d = Drawing(title=title or frame.name, units="mm", stroke=t * 0.05, font=t)
    for x0, y0, x1, y1 in columns:
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=SOLID, stroke=INK, title="Column"))
    for name, (x0, y0, x1, y1) in (carried or {}).items():
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=LOAD, stroke="none", title=name))
    top = max(m.z_mm for m in frame.members)
    at: dict[int, set[float]] = {0: set(), 1: set()}  # where the channels along x and y are
    low = [min(p[a] for m in frame.members for p in (m.start, m.end)) for a in (0, 1)]
    for m in sorted(frame.members, key=lambda m: m.z_mm):
        half = m.section.width_mm / 2
        (ax, ay), (bx, by) = sorted((m.start, m.end))
        axis = 0 if ay == by else 1
        at[axis].add((ay, ax)[axis])
        wide, deep = (half, 0.0) if axis else (0.0, half)
        d.add(Rect(ax - wide, ay - deep, bx - ax + 2 * wide, by - ay + 2 * deep,
                   fill=_UPPER if m.z_mm == top else _LOWER, stroke=INK, title=m.name))  # fmt: skip
    for name, (x0, y0, x1, y1) in (carried or {}).items():
        d.add(Text((x0 + x1) / 2, (y0 + y1) / 2, name, t))
    held = {a.name: a.load_kg for a in result.anchors} if result else {}
    held |= {f.name: f.load_kg for f in result.feet} if result else {}
    marks = [(h.name, h.x_mm, h.y_mm) for h in frame.hangers if not h.hung_from]
    marks += [(s.name, *frame.member(s.member).point(s.at_mm)) for s in frame.seats]
    marks += [(p.name, p.x_mm, p.y_mm) for p in frame.posts]
    for name, x, y in marks:
        d.add(Rect(x - t * 0.3, y - t * 0.3, t * 0.6, t * 0.6, fill=INK, title=name))
        if name in held:
            d.add(Text(x + t * 0.5, y - t * 0.8,
                       fmt(held[name], "load_kg", places=0), t * 0.8,
                       anchor="start"))  # fmt: skip
    for a, b in pairwise(sorted(at[1])):
        d.add(Dim(a, low[1], b, low[1], f"{b - a:.0f}", t * 3))
    for a, b in pairwise(sorted(at[0])):
        d.add(Dim(low[0], a, low[0], b, f"{b - a:.0f}", -t * 3, vertical=True))
    d.add(Text(low[0], low[1] - t * 6, d.title, t * 1.4, anchor="start"))
    d.fit(t * 1.5)
    return d


def elevation(what: Frame | Bracket, result: FrameResult | BracketResult | None = None, *,
              looking: Literal["x", "y"] = "y", carried: Mapping[str, Box] | None = None,
              title: str = "", text_mm: float = 60.0) -> Drawing:  # fmt: skip
    """A frame or bracket from the side, every piece with its true section, the near ones over the
    far ones.

    >>> from ictdesign.supports.brackets import Bracket
    >>> elevation(Bracket("B1", 600, 2700, brace_mm=400)).title
    'B1'

    Parameters
    ----------
    what
        The frame or the bracket.
    result
        Its result: writes the load on each anchor, under each post or at each fixing, in
        kilograms.
    looking
        The way you look: along ``y``, which shows a trapeze's or a bracket's length, or along
        ``x``, which cuts across it.
    carried
        What it carries: each name with its box from the side, (left, bottom, right, top) with
        heights up.
    title
        The drawing's title; the frame's name when left out.
    text_mm
        The text size, at full size.

    Returns
    -------
    Drawing
        The drawing, with heights measured up from the frame's zero.
    """
    t, pieces = text_mm, bars(what)
    d = Drawing(title=title or what.name, units="mm", stroke=t * 0.04, font=t)
    for name, (x0, z0, x1, z1) in (carried or {}).items():
        d.add(Rect(x0, -z1, x1 - x0, z1 - z0, fill=LOAD, stroke=INK, title=name),
              Text((x0 + x1) / 2, -(z0 + z1) / 2, name, t))  # fmt: skip
    side, into = (0, 1) if looking == "y" else (1, 0)
    near = 1.0 if looking == "y" else -1.0  # seen from the south, or from the west
    for b in sorted(pieces, key=lambda b: near * (b.start[into] + b.end[into])):
        for outline in _outlines(b, side, into):
            d.add(Polygon(outline, fill=_FILLS[b.kind], stroke=INK, title=b.name))
    points = [p for b in pieces for p in b.points()]
    left, right = (f(p[side] for p in points) for f in (min, max))
    low, high = (f(p[2] for p in points) for f in (min, max))
    if isinstance(what, Bracket):
        d.add(Line(0, -high - t, 0, -low + t, stroke=INK, width=t * 0.15))
        heights = [what.z_mm]
        d.add(Dim(0, -low, what.arm_mm, -low, f"{what.arm_mm:g}", -t * 3))
        notes = [(f.name, 0.0, f.z_mm, f.down_kg, f.pull_kg) for f in result.fixings] \
            if isinstance(result, BracketResult) else []  # fmt: skip
        for name, _, z, down, pull in notes:
            out = f"{fmt(pull, 'load_kg', places=0)} out" if pull else "pushed in"
            d.add(Text(-t, -z, f"{name}: {fmt(down, 'load_kg', places=0)} down, {out}", t * 0.8,
                       anchor="end"))  # fmt: skip
    else:
        heights = sorted({m.z_mm for m in what.members})
        if isinstance(result, FrameResult):
            _loads(d, what, result, side, t)
        at = sorted({(h.x_mm, h.y_mm)[side] for h in what.hangers}
                    | {(p.x_mm, p.y_mm)[side] for p in what.posts})  # fmt: skip
        for u, v in pairwise(at):
            d.add(Dim(u, -low, v, -low, f"{v - u:.0f}", -t * 4))
    for z in heights:
        d.add(Text(right + t, -z, f"+{z:g}", t * 0.8, anchor="start"))
    d.add(Text(left, -high - t * 4, d.title, t * 1.3, anchor="start"))
    d.fit(t * 1.5)
    return d


def _outlines(b: Bar, side: int, into: int) -> list[tuple[tuple[float, float], ...]]:
    """A piece from the side: its section where it runs straight at you, or else its outline."""
    out = []
    for loop, (across, up, along) in b.solid():
        ends = [[tuple(b.start[i] + a * across[i] + u * up[i] + t * along[i] for i in range(3))
                 for a, u in loop] for t in (0.0, 1.0)]  # fmt: skip
        if abs(along[into]) > 0.999 * b.length_mm:
            out.append(tuple((p[side], -p[2]) for p in ends[0]))
        else:
            out.append(convex_hull((p[side], -p[2]) for end in ends for p in end))
    return out


def _loads(d: Drawing, f: Frame, r: FrameResult, side: int, t: float) -> None:
    """The load at each place an anchor or a foot is seen, the most of those behind each other."""
    tops: dict[tuple[float, float], float] = {}
    for a in r.anchors:
        at = ((a.x_mm, a.y_mm)[side], a.z_mm)
        tops[at] = max(tops.get(at, 0.0), a.load_kg)
    for (x, z), kg in tops.items():
        d.add(Text(x, -z - t, fmt(kg, "load_kg", places=0), t * 0.8))
    feet: dict[tuple[float, float], float] = {}
    for p in r.feet:
        at = ((p.x_mm, p.y_mm)[side], p.z_mm)
        feet[at] = max(feet.get(at, 0.0), p.load_kg)
    for (x, z), kg in feet.items():
        d.add(Text(x, -z + t, fmt(kg, "load_kg", places=0), t * 0.8))
