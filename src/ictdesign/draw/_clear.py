"""Clear places on a drawing for labels and cards: the nearest box that covers nothing drawn, and
the leader that ties it to its subject."""

import math
from collections.abc import Sequence

from .drawing import Drawing, shape_bounds
from .shapes import Dim, Line

Box = tuple[float, float, float, float]


def hits(a: Box, boxes) -> bool:
    return any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for b in boxes)


def leader(near, box: Box) -> tuple[tuple[float, float], tuple[float, float]]:
    """The line from ``near`` to the closest point of ``box``."""
    return near, (min(max(near[0], box[0]), box[2]), min(max(near[1], box[1]), box[3]))


def meets(line, box: Box) -> bool:
    """Whether a leader runs under ``box``, by points along it."""
    (ax, ay), (bx, by) = line
    points = ((ax + (bx - ax) * k / 24, ay + (by - ay) * k / 24) for k in range(1, 24))
    return any(box[0] < x < box[2] and box[1] < y < box[3] for x, y in points)


def spot(w: float, h: float, near, taken: list[Box], area: Box, step: float,
          cards: Sequence[tuple[Box, tuple]] = ()) -> Box:  # fmt: skip
    """The clear ``w`` by ``h`` box nearest to ``near``, better inside ``area`` than in the
    margin round it by ten steps, with a margin that grows until there is one. One whose
    leader would run under one of the ``cards`` (each with its own leader), or that would
    cover theirs, counts as forty steps farther."""
    x0, y0, x1, y1 = area
    grow = max(w, h) + step
    while True:
        best = None
        nx, ny = math.floor((x1 - x0 + 2 * grow - w) / step), math.floor(
            (y1 - y0 + 2 * grow - h) / step)  # fmt: skip
        for i in range(max(nx, 0) + 1):
            for j in range(max(ny, 0) + 1):
                x, y = x0 - grow + i * step, y0 - grow + j * step
                dx = max(x - near[0], near[0] - x - w, 0.0)
                dy = max(y - near[1], near[1] - y - h, 0.0)
                out = x < x0 or y < y0 or x + w > x1 or y + h > y1
                got = (round(math.hypot(dx, dy) + 10 * step * out), y, x)
                box = (x, y, x + w, y + h)
                if (best is None or got < best) and not hits(box, taken):
                    line = leader(near, box)
                    if any(meets(line, other) or meets(its, box) for other, its in cards):
                        got = (round(got[0] + 40 * step), y, x)
                    if best is None or got < best:
                        best = got
        if best is not None:
            _, y, x = best
            return x, y, x + w, y + h
        grow += max(w, h) + step


def obstacles(d: Drawing, area: float, pad: float = 200.0) -> list[Box]:
    """The boxes of what a card must not cover on a plan of ``area``: racks, labels and symbols,
    not the floor, the spaces or the grid lines behind them. A long dimension counts as its line
    and figure, ``pad`` to each side."""
    out = []
    for it, t, _ in d.walk():
        box = shape_bounds(it, t, d.font)
        if box is None or isinstance(it, Line):
            continue
        if (box[2] - box[0]) * (box[3] - box[1]) < area / 12:
            out.append(box)
        elif isinstance(it, Dim) and it.vertical:
            out.append((it.x1 + it.offset - pad, box[1], it.x1 + it.offset + pad, box[3]))
        elif isinstance(it, Dim):
            out.append((box[0], it.y1 - it.offset - pad, box[2], it.y1 - it.offset + pad))
    return out
