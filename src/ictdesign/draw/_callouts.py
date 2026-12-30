"""Where a timeline's arrows, rings and captions go (``draw.animate``)."""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Sequence
from typing import Any

from ..precision import EPS
from .drawing import Drawing, _boxes, arc_points, curve_points, outline
from .shapes import Arc, Circle, Curve, Group, Line, Meta, Polygon, Polyline, Text, Use
from .transform import IDENTITY, Transform

Point = tuple[float, float]
Box = tuple[float, float, float, float]

LAYER = "callouts"
SIDES: dict[str, Point] = {  # the side of the part that an arrow comes from
    "top-left": (-0.7071, -0.7071),
    "top-right": (0.7071, -0.7071),
    "top": (0.0, -1.0),
    "right": (1.0, 0.0),
    "left": (-1.0, 0.0),
    "bottom": (0.0, 1.0),
    "bottom-right": (0.7071, 0.7071),
    "bottom-left": (-0.7071, 0.7071),
}
CORNERS = ("top-right", "top-left", "bottom-right", "bottom-left")  # where a label's words are
_LINES = (Line, Polyline, Curve, Arc)


def text_size(d: Drawing) -> float:
    """The size of a callout's words, from the drawing's own size."""
    return math.sqrt(d.view[2] * d.view[3]) / 22


def bounds(d: Drawing, it: Any, t: Transform = IDENTITY) -> Box | None:
    """The box around a part."""
    boxes = list(_boxes(d, [it], t))
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def is_page(d: Drawing, box: Box | None) -> bool:
    """Whether a box covers the whole view, as a page's background does."""
    x, y, w, h = d.view
    near = 0.01 * max(w, h)
    return box is not None and (box[0] <= x + near and box[1] <= y + near
                                and box[2] >= x + w - near and box[3] >= y + h - near)  # fmt: skip


def line_points(it: Any, t: Transform) -> list[Point]:
    """The points a line runs through, after ``t``."""
    if isinstance(it, Line):
        points: Sequence[Point] = ((it.x1, it.y1), (it.x2, it.y2))
    elif isinstance(it, Arc):
        points = arc_points(it)
    else:
        points = curve_points(it.points) if isinstance(it, Curve) else it.points
    return [t.apply(x, y) for x, y in points]


def only_line(it: Any, t: Transform) -> list[Point]:
    """The points of a part that is one line and nothing else; none for any other part."""
    while isinstance(it, Group) and len(it.items) == 1:
        t, it = t @ it.transform, it.items[0]
    return line_points(it, t) if isinstance(it, _LINES) else []


def half_way(points: Sequence[Point]) -> Point:
    """The point half way along a line."""
    from ..geometry.plan import line_length, point_along

    return point_along(points, line_length(points) / 2)[0]


def _leaves(items: Iterable[Any], t: Transform) -> Iterable[tuple[Any, Transform]]:
    for it in items:
        if isinstance(it, Group):
            yield from _leaves(it.items, t @ it.transform)
        elif isinstance(it, Use):
            yield from _leaves(it.component.items, t @ it.transform)
        else:
            yield it, t


def obstacles(d: Drawing, aim: Point, mine: int | None = None) -> tuple[list[Box], list[Point]]:
    """What an arrow and its words should keep clear of: the boxes of shapes, and points along
    lines. A shape that holds the part itself, such as a room or a page, is no obstacle,
    and neither is the item ``mine``."""
    boxes: list[Box] = []
    points: list[Point] = []
    step = text_size(d)
    for it, t in _leaves((i for n, i in enumerate(d.items) if n != mine), IDENTITY):
        if isinstance(it, _LINES):
            pts = line_points(it, t)
            for (x0, y0), (x1, y1) in itertools.pairwise(pts):
                n = min(max(1, math.ceil(math.dist((x0, y0), (x1, y1)) / step)), 200)
                points += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]
        else:
            pts = [t.apply(x, y) for x, y in outline(it, d.font)]
            if pts:
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                box = (min(xs), min(ys), max(xs), max(ys))
                if not (box[0] <= aim[0] <= box[2] and box[1] <= aim[1] <= box[3]):
                    boxes.append(box)
    return boxes, points


def arrow(d: Drawing, box: Box, text: str, *, side: str, length: float | None, size: float,
          color: str, ride: Sequence[Point] = ((0.0, 0.0),),
          mine: int | None = None) -> list[Any]:  # fmt: skip
    """An arrow's shaft and head, and its words at its tail, pointing at ``box`` (a point is an
    empty one) from ``side``, or from the side with the most room all along its ``ride``:
    how far it goes from here with its part, the drawing's item ``mine``. Where its ``side`` has too
    little room in the view, it goes in over the box, as far as the middle."""
    long = 3.5 * size if length is None else length
    middle = ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)
    boxes, points = ([], []) if side else obstacles(d, middle, mine)
    best: tuple[float, list[Any]] | None = None
    for ux, uy in [SIDES[side]] if side else SIDES.values():
        tip = _edge(box, ux, uy, 0.25 * size)
        shapes = _arrow(tip, (ux, uy), text, long, size, color)
        if side and (over := min(_outside(d, shapes, ux, uy), math.dist(tip, middle))) > 0:
            shapes = _arrow((tip[0] - ux * over, tip[1] - uy * over), (ux, uy), text, long, size,
                            color)  # fmt: skip
        cost = 0.0 if side else _cost(d, shapes, boxes, points, size, ride)
        if best is None or cost < best[0] - EPS:  # the first of equals wins
            best = cost, shapes
    assert best is not None
    return best[1]


def _outside(d: Drawing, shapes: list[Any], ux: float, uy: float) -> float:
    """How far shapes must go back along a direction to be in the view."""
    vx, vy, vw, vh = d.view
    far = 0.0
    for own in filter(None, (bounds(d, it) for it in shapes)):
        if abs(ux) > EPS:
            far = max(far, (own[2] - vx - vw if ux > 0 else vx - own[0]) / abs(ux))
        if abs(uy) > EPS:
            far = max(far, (own[3] - vy - vh if uy > 0 else vy - own[1]) / abs(uy))
    return far


def _edge(box: Box, ux: float, uy: float, gap: float) -> Point:
    """Where a line from a box's middle leaves it, and ``gap`` further."""
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    hw, hh = (box[2] - box[0]) / 2, (box[3] - box[1]) / 2
    out = min(hw / abs(ux) if ux else math.inf, hh / abs(uy) if uy else math.inf)
    return cx + ux * (out + gap), cy + uy * (out + gap)


def _arrow(tip: Point, away: Point, text: str, long: float, size: float,
           color: str) -> list[Any]:  # fmt: skip
    (x, y), (ux, uy) = tip, away
    head, half = min(0.9 * size, 0.6 * long), 0.4 * size
    neck = (x + ux * head * 0.9, y + uy * head * 0.9)
    tail = (x + ux * long, y + uy * long)
    base = (x + ux * head, y + uy * head)
    out: list[Any] = [
        Line(*tail, *neck, stroke=color, width=0.22 * size),
        Polygon((tip, (base[0] - uy * half, base[1] + ux * half),
                 (base[0] + uy * half, base[1] - ux * half)), fill=color, stroke="none"),
    ]  # fmt: skip
    if text:
        across = "middle" if abs(ux) < 0.5 else ("start" if ux > 0 else "end")
        up = "middle" if abs(uy) < 0.5 else ("top" if uy > 0 else "bottom")
        gap = 0.4 * size
        out.append(words(text, tail[0] + ux * gap, tail[1] + uy * gap, size, color, across, up))
    return out


def words(text: str, x: float, y: float, size: float, color: str, anchor: str = "middle",
          valign: str = "bottom") -> Text:  # fmt: skip
    """Words that read over whatever is under them."""
    return Text(x, y, text, size, color=color, anchor=anchor, valign=valign, halo="#ffffff",
                halo_width=0.18 * size)  # fmt: skip


def _cost(d: Drawing, shapes: list[Any], boxes: list[Box], points: list[Point], size: float,
          ride: Sequence[Point]) -> float:  # fmt: skip
    """How much a callout hides on its ride, and far more for each part of it out of the view."""
    vx, vy, vw, vh = d.view
    total = 0.0
    for it in shapes:
        own = bounds(d, it)
        if own is None:
            continue
        weight = 3.0 if isinstance(it, Text) else 1.0  # words hide more than a thin arrow
        for dx, dy in ride:
            b = (own[0] + dx, own[1] + dy, own[2] + dx, own[3] + dy)
            out = max(vx - b[0], 0) + max(vy - b[1], 0) + max(b[2] - vx - vw, 0)
            total += 100 * (out + max(b[3] - vy - vh, 0)) / size
            for o in boxes:
                w, h = min(b[2], o[2]) - max(b[0], o[0]), min(b[3], o[3]) - max(b[1], o[1])
                if w > 0 and h > 0:
                    total += weight * (1 + w * h / size**2)
            total += weight * sum(b[0] <= x <= b[2] and b[1] <= y <= b[3] for x, y in points)
    return total


def ring(box: Box, shape: str, size: float, color: str, view: Box) -> Any:
    """A line around a box: a circle, or a box of its own, whose sides stay in view (x0, y0, x1,
    y1) where there is room between the part and the edge of the drawing."""
    x0, y0, x1, y1 = box
    w, h, gap, width = x1 - x0, y1 - y0, 0.4 * size, 0.2 * size
    if not shape:
        shape = "circle" if max(w, h) <= max(1.6 * min(w, h), size) else "box"
    if shape == "circle":
        r = math.hypot(w, h) / 2 + gap
        return Arc((x0 + x1) / 2, (y0 + y1) / 2, r, 90, 450, stroke=color, width=width)
    half = width / 2
    x0, y0 = (max(a - gap, min(a, v + half)) for a, v in zip((x0, y0), view[:2], strict=True))
    x1, y1 = (min(a + gap, max(a, v - half)) for a, v in zip((x1, y1), view[2:], strict=True))
    # It starts and ends half way along the top, so that its corners close
    points = (((x0 + x1) / 2, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0), ((x0 + x1) / 2, y0))
    return Polyline(points, stroke=color, width=width)


def marked(items: Sequence[Any], name: str, moved: Point) -> Group:
    """The shapes of one callout, as a part of the drawing; ``moved`` is how far from its own
    place the part it belongs to was when it was laid out."""
    return Group(
        tuple(items),
        Transform.translate(-moved[0], -moved[1]),
        layer=LAYER,
        meta=Meta(name, "callout"),
    )


def label(d: Drawing, box: Box, text: str, *, side: str, size: float, color: str,
          ride: Sequence[Point] = ((0.0, 0.0),), mine: int | None = None) -> list[Any]:  # fmt: skip
    """A dot on a part, a leader that bends away from it, and words on the leader's end, on the
    side with the most room as for ``arrow``."""
    x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    boxes, points = ([], []) if side else obstacles(d, (x, y), mine)
    best: tuple[float, list[Any]] | None = None
    for name in (side,) if side else CORNERS:
        right, down = "right" in name, "bottom" in name
        ex = x + (2 if right else -2) * size
        ey = y + (2.4 if down else -2.4) * size
        said = words(text, ex, ey - 0.4 * size, size, color, "start" if right else "end")
        b = bounds(d, said)
        end = ex if b is None else (b[2] if right else b[0])
        shapes: list[Any] = [
            said,
            Polyline(((x, y), (ex, ey), (end, ey)), stroke=color, width=0.12 * size),
            Circle(x, y, 0.28 * size, fill=color, stroke="#ffffff", width=0.08 * size),
        ]
        cost = 0.0 if side else _cost(d, shapes, boxes, points, size, ride)
        if best is None or cost < best[0] - EPS:
            best = cost, shapes
    assert best is not None
    return best[1]
