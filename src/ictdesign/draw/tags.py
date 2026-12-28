"""Tags and callouts on plans: a short label in a frame beside the thing it names (a door number,
a hardware set, a device tag), placed clear of other tags and of what the drawing already shows,
with a leader back to it when it had to move away.

A ``Tag`` says what it names (``at``, the point it belongs to), its text and the frame's shape:
``circle``, ``hexagon``, ``box``, ``diamond`` or ``none``. ``place`` sets each tag at the first
position, around its point and stepping outward, where it overlaps no tag placed before it and
no obstacle box; a tag set farther than ``leader_from`` its own size away gets a leader line:

>>> tags = [Tag((0, 0), "101"), Tag((12, 0), "102"), Tag((6, 0), "S1", shape="hexagon")]
>>> placed = place(tags, size=2.5)
>>> [p.tag.text for p in placed]
['101', '102', 'S1']
>>> any(boxes_overlap(a.box, b.box) for a in placed for b in placed if a is not b)
False
>>> [p.leader for p in placed]
[False, False, True]

``shapes`` draws a placed tag (frame, text, and a leader ending in a dot) on the ``labels``
sublayer of the layer it annotates, so it shows and hides with it:

>>> [type(s).__name__ for s in placed[2].shapes()]
['Polygon', 'Text', 'Line', 'Circle']
>>> placed[2].shapes()[1].layer
'doors/labels'
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import cos, hypot, pi, sin

from ..errors import ICTDesignError
from ..geometry.plan import Box, Point, boxes_overlap
from .drawing import INK, annotation
from .shapes import Circle, Line, Meta, Polygon, Rect, Text
from .text import text_width

__all__ = ["SHAPES", "Tag", "Placed", "TagError", "place", "boxes_overlap"]

SHAPES = ("circle", "hexagon", "box", "diamond", "none")


class TagError(ICTDesignError):
    """A tag that can't be drawn or placed."""


@dataclass(frozen=True, slots=True)
class Tag:
    """A label for the thing at ``at``: its ``text``, frame ``shape``, the ``layer`` of what it
    annotates (the tag goes on that layer's ``labels`` sublayer) and a ``Meta`` for pages that
    make it interactive."""

    at: Point
    text: str
    shape: str = "circle"
    layer: str = "doors"
    meta: Meta = field(default_factory=Meta)

    def __post_init__(self):
        if self.shape not in SHAPES:
            raise TagError(f"shape must be one of {', '.join(SHAPES)}, not {self.shape!r}.")
        if not str(self.text).strip():
            raise TagError("A tag needs text.")


@dataclass(frozen=True, slots=True)
class Placed:
    """A tag where ``place`` put it: its ``center``, the ``box`` it takes, its frame's half
    width and half height, and whether it needs a ``leader`` back to its point."""

    tag: Tag
    center: Point
    half_w: float
    half_h: float
    size: float
    leader: bool

    @property
    def box(self) -> Box:
        x, y = self.center
        return (x - self.half_w, y - self.half_h, x + self.half_w, y + self.half_h)

    def shapes(self) -> list:
        """The frame, the text and, when moved, a leader from the frame to the tag's point,
        ending there in a dot."""
        t, (x, y) = self.tag, self.center
        layer = annotation(t.layer)
        out: list = []
        w, h = self.half_w, self.half_h
        if t.shape == "circle":
            out.append(Circle(x, y, w, stroke=INK, width=self.size * 0.06, layer=layer,
                              meta=t.meta))  # fmt: skip
        elif t.shape == "box":
            out.append(Rect(x - w, y - h, 2 * w, 2 * h, stroke=INK, width=self.size * 0.06,
                            layer=layer, meta=t.meta))  # fmt: skip
        elif t.shape == "hexagon":
            pts: tuple[Point, ...] = (
                (x - w, y), (x - w / 2, y - h), (x + w / 2, y - h),
                (x + w, y), (x + w / 2, y + h), (x - w / 2, y + h),
            )  # fmt: skip
            out.append(Polygon(pts, stroke=INK, width=self.size * 0.06, layer=layer,
                               meta=t.meta))  # fmt: skip
        elif t.shape == "diamond":
            pts = ((x - w, y), (x, y - h), (x + w, y), (x, y + h))
            out.append(Polygon(pts, stroke=INK, width=self.size * 0.06, layer=layer,
                               meta=t.meta))  # fmt: skip
        out.append(Text(x, y, t.text, self.size, color=INK, layer=layer, title=t.text))
        if self.leader:
            ax, ay = t.at
            d = hypot(x - ax, y - ay)
            ux, uy = (ax - x) / d, (ay - y) / d
            # From the frame's edge along the line to the point (the box's edge, near enough
            # for every frame), ending on the point in a dot, as a drafter's leader does.
            k = min(w / abs(ux) if ux else float("inf"), h / abs(uy) if uy else float("inf"))
            out.append(Line(x + ux * k, y + uy * k, ax, ay, stroke=INK, width=self.size * 0.04,
                            layer=layer))  # fmt: skip
            out.append(Circle(ax, ay, self.size * 0.14, fill=INK, stroke=INK,
                              width=self.size * 0.04, layer=layer))  # fmt: skip
        return out


def _half(tag: Tag, size: float) -> tuple[float, float]:
    tw = text_width(tag.text, size)
    if tag.shape == "circle":
        r = max(tw / 2 + size * 0.45, size * 0.9)
        return r, r
    if tag.shape == "hexagon":
        return tw / 2 + size * 0.9, size * 0.85
    if tag.shape == "diamond":
        return tw / 2 + size * 1.1, size * 1.1
    if tag.shape == "box":
        return tw / 2 + size * 0.4, size * 0.75
    return tw / 2 + size * 0.1, size * 0.6


def place(
    tags: Iterable[Tag],
    *,
    size: float = 2.5,
    obstacles: tuple[Box, ...] = (),
    gap: float | None = None,
    leader_from: float = 1.5,
    rings: int = 8,
) -> list[Placed]:
    """Place ``tags`` in order, each clear of those before it and of ``obstacles`` (boxes x0,
    y0, x1, y1), at least ``gap`` (default a fifth of ``size``) apart. Each tag tries its own
    point first, then 8 directions around it at ``rings`` growing distances; a tag set more
    than ``leader_from`` times its size from its point gets a leader. Raises ``TagError`` when
    a tag finds no free place."""
    if size <= 0:
        raise TagError("size must be above 0.")
    gap = size * 0.2 if gap is None else gap
    taken: list[Box] = [(b[0] - gap, b[1] - gap, b[2] + gap, b[3] + gap) for b in obstacles]
    out: list[Placed] = []
    for t in tags:
        hw, hh = _half(t, size)
        step = max(hw, hh) * 2 + gap
        ax, ay = t.at
        tries: list[Point] = [(ax, ay)]
        for ring in range(1, rings + 1):
            tries += [(ax + ring * step * cos(k * pi / 4), ay + ring * step * sin(k * pi / 4))
                      for k in (0, 4, 6, 2, 7, 5, 1, 3)]  # fmt: skip  # right, left, up, down…
        for cx, cy in tries:
            box = (cx - hw, cy - hh, cx + hw, cy + hh)
            if not any(boxes_overlap(box, b) for b in taken):
                break
        else:
            raise TagError(f"No room to place tag {t.text!r} near {t.at}.")
        cx, cy = round(cx, 6), round(cy, 6)
        lead = hypot(cx - ax, cy - ay) > leader_from * size
        p = Placed(t, (cx, cy), hw, hh, size, lead)
        out.append(p)
        taken.append((box[0] - gap, box[1] - gap, box[2] + gap, box[3] + gap))
    return out
