"""Strut frames drawn to scale in plan (#1099): their channels, rods and the load on each anchor.

>>> from ictdesign.supports.checks import analyze
>>> from ictdesign.supports.grids import ceiling_grid, grid_loads
>>> g = ceiling_grid("Grid", (0, 0, 4800, 3600), z_mm=3000, top_mm=4200)
>>> r = analyze(g, grid_loads(g, (1000, 600, 2200, 1200), 60, "Tray"))
>>> plan(g, r).title
'Grid'
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from itertools import pairwise

from ..draw import Dim, Drawing, Rect, Text
from ..draw.drawing import INK
from ..precision import fmt
from .checks import FrameResult
from .frames import Frame

__all__ = ["plan"]

_UPPER, _LOWER, SOLID, LOAD = "#8d99a6", "#dfe5ec", "#c9c8c1", "#ffe8cc"
Box = tuple[float, float, float, float]


def plan(frame: Frame, result: FrameResult | None = None, *, columns: Iterable[Box] = (),
         carried: Mapping[str, Box] | None = None, title: str = "",
         text_mm: float = 90.0) -> Drawing:  # fmt: skip
    """A frame from above: the channels, the lower ones lighter, and its anchors.

    Parameters
    ----------
    frame
        The frame, its channels along x or y.
    result
        Its result: writes the load on each anchor beside it, in kilograms.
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
    held = {a.name: a for a in result.anchors} if result else {}
    marks = [(h.name, h.x_mm, h.y_mm) for h in frame.hangers if not h.hung_from]
    marks += [(s.name, *frame.member(s.member).point(s.at_mm)) for s in frame.seats]
    for name, x, y in marks:
        d.add(Rect(x - t * 0.3, y - t * 0.3, t * 0.6, t * 0.6, fill=INK, title=name))
        if name in held:
            d.add(Text(x + t * 0.5, y - t * 0.8,
                       fmt(held[name].load_kg, "load_kg", places=0), t * 0.8,
                       anchor="start"))  # fmt: skip
    for a, b in pairwise(sorted(at[1])):
        d.add(Dim(a, low[1], b, low[1], f"{b - a:.0f}", t * 3))
    for a, b in pairwise(sorted(at[0])):
        d.add(Dim(low[0], a, low[0], b, f"{b - a:.0f}", -t * 3, vertical=True))
    d.add(Text(low[0], low[1] - t * 6, d.title, t * 1.4, anchor="start"))
    d.fit(t * 1.5)
    return d
