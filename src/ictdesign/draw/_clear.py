"""Clear places on a drawing for labels and cards: the nearest box that covers nothing drawn, and
the leader that ties it to its subject."""

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import replace
from itertools import pairwise

from .drawing import Drawing, shape_bounds, text_box
from .labels import _box, _overlap
from .shapes import Dim, Group, Line, Polygon, Rect, Text

Box = tuple[float, float, float, float]


def hits(a: Box, boxes) -> bool:
    return any(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3] for b in boxes)


class Texts:
    """Outlines of the texts drawn so far, kept by place (in squares ``cell`` wide) so that a plan
    with thousands of them is searched quickly. Text under ``smallest`` is measured at that size,
    as a sheet prints it (``View.min_text_mm``)."""

    def __init__(self, cell: float, d: Drawing | None = None, smallest: float = 0.0):
        self.cell, self.smallest = cell, smallest
        self._at: dict[tuple[int, int], list[list[tuple[float, float]]]] = {}
        for it, t, _ in d.walk() if d else ():
            if isinstance(it, Text):
                self.add([t.apply(x, y) for x, y in self._ring(it)])

    def _ring(self, it: Text) -> list[tuple[float, float]]:
        a, b, c, e = text_box(replace(it, size=max(it.size, self.smallest)))
        return [a, b, e, c]

    def _squares(self, ring) -> Iterator[tuple[int, int]]:
        x0, y0, x1, y1 = (math.floor(v / self.cell) for v in _box(ring))
        return ((i, j) for i in range(x0, x1 + 1) for j in range(y0, y1 + 1))

    def add(self, ring: list[tuple[float, float]]) -> None:
        for square in self._squares(ring):
            self._at.setdefault(square, []).append(ring)

    def hits(self, ring) -> bool:
        return any(_overlap(ring, r) for sq in self._squares(ring) for r in self._at.get(sq, ()))

    def place(self, options: Sequence[Text], marks: "Texts | None" = None) -> Text:
        """The first of ``options``, places for one label in the order they are liked, that is
        clear of every text; a later one is better clear of ``marks`` too. The first option when
        none is clear. The label chosen counts as drawn."""
        rings = [self._ring(it) for it in options]
        clear = [k for k, ring in enumerate(rings) if not self.hits(ring)]
        k = clear[0] if clear else 0
        if k and marks is not None:
            k = next((c for c in clear if not marks.hits(rings[c])), k)
        self.add(rings[k])
        return options[k]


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


def obstacles(d: Drawing, area: float, pad: float = 200.0, *, grid: bool = True) -> list[Box]:
    """The boxes of what a card must not cover on a plan of ``area``: racks, labels and symbols,
    not the floor, the spaces or the grid lines behind them. A long dimension counts as its line
    and figure, ``pad`` to each side. ``grid`` counts the floor's tiles too."""
    out = []
    for it, t, layer in d.walk():
        if not grid and layer.startswith("grid"):
            continue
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


def outlines(d: Drawing, area: float, pad: float) -> list[Box]:
    """Boxes ``pad`` wide along the upright and level edges of what ``obstacles`` leaves out for
    its size, such as a floor's walls, and along long lines, so that no label lies across them."""

    def along(a: tuple[float, float], b: tuple[float, float]) -> None:
        if min(abs(a[0] - b[0]), abs(a[1] - b[1])) < pad / 2:
            out.append((min(a[0], b[0]) - pad / 2, min(a[1], b[1]) - pad / 2,
                        max(a[0], b[0]) + pad / 2, max(a[1], b[1]) + pad / 2))  # fmt: skip

    out: list[Box] = []
    for it, t, layer in d.walk():
        if layer.startswith("grid"):
            continue
        if isinstance(it, Line):
            a, b = t.apply(it.x1, it.y1), t.apply(it.x2, it.y2)
            if math.dist(a, b) > math.sqrt(area) / 4:
                along(a, b)
            continue
        if not isinstance(it, Rect | Polygon):
            continue
        box = shape_bounds(it, t, d.font)
        if box is None or (box[2] - box[0]) * (box[3] - box[1]) < area / 12:
            continue
        x0, y0, x1, y1 = box
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        if isinstance(it, Polygon):
            ring = [t.apply(x, y) for x, y in it.points]
        for a, b in pairwise([*ring, ring[0]]):
            along(a, b)
    return out


def _swapped(items: Iterable, new: Mapping[int, tuple]) -> list:
    """Items with others in place of those named by ``id``, in the groups they are in."""
    out: list = []
    for it in items:
        if id(it) in new:
            out += new[id(it)]
        elif isinstance(it, Group):
            inside = _swapped(it.items, new)
            same = len(inside) == len(it.items) and all(
                a is b for a, b in zip(inside, it.items, strict=True))  # fmt: skip
            out.append(it if same else replace(it, items=tuple(inside)))
        else:
            out.append(it)
    return out


def _tags(items: Sequence, over: Sequence[Box]) -> Iterator[tuple[Rect, Text]]:
    """The tags of pathways, a box and its text, that ``over`` would cover, in groups too."""
    for a, b in pairwise(items):
        if (isinstance(a, Rect) and isinstance(b, Text) and a.style == "pathway-tag"
                and hits((a.x, a.y, a.x + a.w, a.y + a.h), over)):  # fmt: skip
            yield a, b
    for it in items:
        if isinstance(it, Group) and it.transform.is_identity:
            yield from _tags(it.items, over)


def clear_tags(d: Drawing, over: Sequence[Box], pad: float, area: Box | None = None) -> None:
    """Move each pathway's tag that ``over`` would cover to a clear place in ``area`` (the view
    when None), level, with a line from the tray it names. The drawing is changed. A tag stays in
    the group it is in."""
    pairs = list(_tags(d.items, over))
    if not pairs:
        return
    before = list(d.items)
    new: dict[int, tuple] = {id(it): () for pair in pairs for it in pair}
    d.items[:] = _swapped(before, new)
    if area is None:
        x, y, w, h = d.view
        area = (x, y, x + w, y + h)
    size = (area[2] - area[0]) * (area[3] - area[1])
    taken = [*over, *obstacles(d, size, pad, grid=False), *outlines(d, size, pad)]
    look = d.styles["pathway-tag"]
    for tag, text in pairs:
        wide, tall = max(tag.w, tag.h), min(tag.w, tag.h)
        near = (tag.x + tag.w / 2, tag.y + tag.h / 2)
        gap = pad * 0.3
        found = spot(wide + 2 * gap, tall + 2 * gap, near, taken, area, pad * 0.5)
        box = (found[0] + gap, found[1] + gap, found[2] - gap, found[3] - gap)
        taken.append(box)
        new[id(tag)] = (
            Line(*near, *leader(near, box)[1], stroke=look.stroke, width=look.width,
                 layer=look.layer or "labels"),
            replace(tag, x=box[0], y=box[1], w=wide, h=tall),
            replace(text, x=box[0] + tall / 4, y=(box[1] + box[3]) / 2, rotate=0.0,
                    anchor="start"))  # fmt: skip
    d.items[:] = _swapped(before, new)
