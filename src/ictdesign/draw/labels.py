"""Labels: set along lines (#540 step 4) and placed clear of the drawing (step 5), as QGIS
curved labels and its placement engine are.

``text_along(points, text, size)`` sets a label letter by letter along a line, each letter
turned to the line's direction where it stands, so a label follows a cable route round its
bends. It gives a ``Group`` of plain ``Text`` shapes, so every output (DXF too) draws it, and
a style gives it a color and halo as it gives any label.

>>> from ictdesign.draw import Drawing
>>> g = text_along([(0, 0), (40, 0), (40, 30)], "FIBER", 4)
>>> [t.text for t in g.items]
['F', 'I', 'B', 'E', 'R']
>>> [round(t.rotate) for t in g.items]  # the R, across the corner, starts to turn down
[0, 0, 0, 0, 340]

``place_labels(drawing, labels)`` places ``Label``\\s for points, lines and areas where they
touch nothing: no text, no line, no shape's edge, and no shape of a kind to ``avoid``
(cabinets, racks). Each tries its places in turn (round a point in the order cartographers
use, along a line turned to it, inside an area), highest priority first. One that finds no
room nearby moves further off with a leader back to its target (a callout); what finds no
room at all is listed, never drawn over something.
"""

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..geometry.plan import line_length, offset_curve, point_along
from .drawing import text_box
from .shapes import Group, Meta, Style, Text
from .text import text_width

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from . import Drawing


__all__ = [
    "ALIGNS",
    "AROUND",
    "Label",
    "LabelError",
    "Placement",
    "place_labels",
    "scale_label",
    "text_along",
]

ALIGNS = ("start", "middle", "end")
_NO_META = Meta()


class LabelError(ICTDesignError):
    """A label that can't be set as asked: on a line too short for it, or with a bad value."""


def text_along(points: Sequence[tuple[float, float]], text: str, size: float, *,
               align: str = "middle", start: float = 0.0, distance: float | None = None,
               upright: bool = True, color: str | None = None, style: str = "",
               layer: str = "0", meta: Meta | None = None) -> Group:  # fmt: skip
    """A label set along a line, a letter at a time, each turned to the line where it stands.

    Parameters
    ----------
    points
        The line's points, in order, two or more.
    text
        The label, one line of it.
    size
        The text size, in drawing units.
    align
        Where along the line: from ``start`` (``"start"``), centered on the line's middle
        moved ``start`` along (``"middle"``), or ending ``start`` before its end (``"end"``).
    start
        How far along, as ``align`` says.
    distance
        How far the letters' baseline sits off the line, to the left of its direction as the
        text reads (above a line drawn left to right); None for a fifth of ``size``, so the
        letters sit just clear of it. A negative value sets them below.
    upright
        Turn a line that runs right to left (or straight down the page) round first, so the
        label never reads upside down and reads up a vertical line, as drawings do.
    color, style, layer
        The letters' color, style and layer, as a ``Text``'s.
    meta
        The group's meta.

    Returns
    -------
    Group
        The letters, one ``Text`` each (spaces take their room but draw nothing).

    Raises
    ------
    LabelError
        If the line is shorter than the label, or ``align`` isn't one of ``ALIGNS``.

    Examples
    --------
    >>> g = text_along([(0, 0), (0, 50)], "UP", 5)  # a line down the page reads up it
    >>> [round(t.rotate) for t in g.items]
    [90, 90]
    """
    if align not in ALIGNS:
        raise LabelError(f"align is one of {', '.join(ALIGNS)}, not {align!r}.")
    if "\n" in text:
        raise LabelError("A label along a line is one line of text.")
    pts = [(float(x), float(y)) for x, y in points]
    if len(pts) < 2:
        raise LabelError("A label along a line needs a line of two or more points.")
    if upright:
        (_, a), (_, b) = point_along(pts, 0.0), point_along(pts, line_length(pts))
        across = math.cos(math.radians(a)) + math.cos(math.radians(b))
        down = math.sin(math.radians(a)) + math.sin(math.radians(b))
        if across < -1e-9 or (abs(across) <= 1e-9 and down > 0):
            pts = pts[::-1]  # right to left, or straight down: read it the other way, upward
    lift = size * 0.2 if distance is None else distance
    path = offset_curve(pts, lift) if lift else pts  # left of the direction: up the page
    total, need = line_length(path), text_width(text, size)
    if need > total + 1e-9:
        raise LabelError(f"The label {text!r} is {need:.4g} long; the line is only "
                         f"{total:.4g}.")  # fmt: skip
    first = {"start": start, "middle": (total - need) / 2 + start,
             "end": total - need - start}[align]  # fmt: skip
    if first < -1e-9 or first + need > total + 1e-9:
        raise LabelError(f"The label {text!r} runs off the line at start {start!r}.")
    letters = []
    run = first
    for ch in text:
        w = text_width(ch, size)
        if not ch.isspace():
            # Each letter sits on the chord across its own width, so it turns smoothly
            # round a bend.
            (x0, y0), d0 = point_along(path, run)
            (x1, y1), _ = point_along(path, run + w)
            dx, dy = x1 - x0, y1 - y0
            if math.hypot(dx, dy) < 1e-12:
                t = math.radians(d0)
                dx, dy = math.cos(t), math.sin(t)
            angle = math.degrees(math.atan2(dy, dx))
            x, y = (x0 + x1) / 2, (y0 + y1) / 2
            letters.append(Text(round(x, 9) + 0.0, round(y, 9) + 0.0, ch, size, color=color,
                                rotate=round(-angle, 9) % 360 + 0.0, layer=layer,
                                style=style, valign="baseline"))  # fmt: skip
        run += w
    return Group(tuple(letters), meta=meta or Meta())


def scale_label(style: Style, k: float) -> Style:
    """A style's label lengths ``k`` times: its halo's width, its background's padding and
    stroke width and its shadow's offsets, as a view at a scale draws them (lengths left to
    the text's size scale with it already).

    Parameters
    ----------
    style
        The style.
    k
        The scale factor.

    Returns
    -------
    Style
        The style, scaled.

    Examples
    --------
    >>> from ictdesign.draw import TextShadow
    >>> scale_label(Style(halo_width=0.4, shadow=TextShadow(dx=1.0)), 0.5).shadow.dx
    0.5
    """

    def times(v):
        return None if v is None else v * k

    out = style
    if style.halo_width is not None:
        out = replace(out, halo_width=style.halo_width * k)
    if style.background is not None:
        bg = style.background
        out = replace(out, background=replace(bg, padding=times(bg.padding), width=times(bg.width)))
    if style.shadow is not None:
        sh = style.shadow
        out = replace(out, shadow=replace(sh, dx=times(sh.dx), dy=times(sh.dy)))
    return out


# --- placement ------------------------------------------------------------------------------

# Around a point, in the order cartographers try them (as QGIS's cartographic placement does):
# above right, above left, below right, below left, right, left, above, below. Each is a
# direction (x right, y down) the label's box moves out from the point.
AROUND = ((1, -1), (-1, -1), (1, 1), (-1, 1), (1, 0), (-1, 0), (0, -1), (0, 1))
ALONG = (0.5, 0.375, 0.625, 0.25, 0.75, 0.125, 0.875)  # fractions along a line, middle first


@dataclass(frozen=True, slots=True)
class Label:
    """A label to place: ``text`` at ``size`` for a ``target``, a point ``(x, y)``, a line of
    points, or an area (``area=True``: a closed outline).

    A point's label goes round it, ``clearance`` from it (a marker's radius); a line's along
    it, turned to it and lifted clear of it; an area's inside it, or round it when it won't
    fit. ``priority`` places it before lower ones; ``callout`` lets it move further off,
    with a leader back to its target, when nowhere near is free. ``style``, ``color`` and
    ``meta`` go on the ``Text``.
    """

    text: str
    size: float
    target: tuple
    area: bool = False
    priority: int = 0
    clearance: float = 0.0
    callout: bool = True
    style: str = ""
    color: str | None = None
    meta: Meta = _NO_META


@dataclass(frozen=True, slots=True)
class Placement:
    """What ``place_labels`` did: the ``items`` to add to the drawing (each label's ``Text``
    and its callout leader, if it has one), each placed label with its ``Text`` in ``placed``,
    and the labels it found no room for in ``unplaced``, highest priority first."""

    items: tuple
    placed: tuple[tuple[Label, Text], ...]
    unplaced: tuple[Label, ...]


def _ring(it: Text) -> list[tuple[float, float]]:
    a, b, c, d = text_box(it)  # (left, top), (left, bottom), (right, top), (right, bottom)
    return [a, c, d, b]


def _grow(poly, by: float):
    """A label's box (a rectangle, turned or not) grown ``by`` all round, along its own
    sides."""
    if not by:
        return poly
    (ax, ay), (bx, by_), (cx, cy) = poly[0], poly[1], poly[2]
    lu, lv = math.dist(poly[0], poly[1]) or 1.0, math.dist(poly[1], poly[2]) or 1.0
    ux, uy = (bx - ax) / lu * by, (by_ - ay) / lu * by  # along the text
    vx, vy = (cx - bx) / lv * by, (cy - by_) / lv * by  # across it
    signs = ((-1, -1), (1, -1), (1, 1), (-1, 1))
    return [(x + su * ux + sv * vx, y + su * uy + sv * vy)
            for (x, y), (su, sv) in zip(poly, signs, strict=True)]  # fmt: skip


def _box(poly) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def _axes(poly):
    n = len(poly)
    for i in range(n if n > 2 else 1):
        (x1, y1), (x2, y2) = poly[i], poly[(i + 1) % n]
        yield (y1 - y2, x2 - x1)


def _overlap(a, b) -> bool:
    """Whether two convex outlines (or segments, as two points) share any area, by the
    separating axis test: touching doesn't count."""
    for ax, ay in (*_axes(a), *_axes(b)):
        if not ax and not ay:
            continue
        pa = [x * ax + y * ay for x, y in a]
        pb = [x * ax + y * ay for x, y in b]
        if max(pa) <= min(pb) + 1e-9 or max(pb) <= min(pa) + 1e-9:
            return False
    return True


class _Obstacles:
    """What labels must keep off: each a convex outline or a segment, with its box."""

    def __init__(self):
        self.parts: list[tuple[tuple[float, float, float, float], list]] = []

    def add(self, poly) -> None:
        if len(poly) >= 2:
            self.parts.append((_box(poly), list(poly)))

    def hits(self, poly) -> bool:
        x0, y0, x1, y1 = _box(poly)
        for (a0, b0, a1, b1), part in self.parts:
            if a0 < x1 and x0 < a1 and b0 < y1 and y0 < b1 and _overlap(poly, part):
                return True
        return False


def _obstacles(drawing, avoid: tuple[str, ...]) -> _Obstacles:
    from .drawing import shape_bounds
    from .shapes import Arc, Circle, Curve, Line, Polygon, Polyline, Rect
    from .symbols import shape_points

    obs = _Obstacles()
    for it, t, _ in drawing.walk():
        if isinstance(it, Text):
            obs.add([t.apply(x, y) for x, y in _ring(it)])
        elif isinstance(it, Rect | Circle | Polygon | Polyline | Line | Curve | Arc):
            pts = [t.apply(x, y) for x, y in shape_points(it)]
            closed = isinstance(it, Rect | Circle | Polygon)
            if closed and it.meta.kind in avoid:  # a solid: keep off all of it
                x0, y0, x1, y1 = _box(pts)
                obs.add([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])
                continue
            ring = [*pts, pts[0]] if closed else pts
            for a, b in itertools.pairwise(ring):  # lines and edges: keep off, not out
                obs.add([a, b])
        else:
            b = shape_bounds(it, t, drawing.font)
            if b:
                obs.add([(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])])
    return obs


def _text(label: Label, x: float, y: float, rotate: float = 0.0) -> Text:
    return Text(round(x, 9) + 0.0, round(y, 9) + 0.0, label.text, label.size,
                color=label.color, rotate=round(rotate, 9) % 360 + 0.0, style=label.style,
                meta=label.meta)  # fmt: skip


def _size(label: Label) -> tuple[float, float]:
    box = _box(_ring(_text(label, 0.0, 0.0)))
    return box[2] - box[0], box[3] - box[1]


def _around(label: Label, x: float, y: float, gap: float):
    """Candidates round a point, ``gap`` clear of it, in the cartographers' order."""
    w, h = _size(label)
    for dx, dy in AROUND:
        k = 1 / math.sqrt(2) if dx and dy else 1.0
        cx = x + dx * (gap * k + w / 2)
        cy = y + dy * (gap * k + h / 2)
        yield _text(label, cx, cy)


def _along(label: Label, pts, gap: float):
    """Candidates along a line, turned to it and upright, above it then below."""
    total = line_length(pts)
    h = _size(label)[1]
    for f in ALONG:
        (x, y), d = point_along(pts, total * f)
        angle = -d
        if math.cos(math.radians(d)) < -1e-9 or (abs(math.cos(math.radians(d))) <= 1e-9
                                                 and math.sin(math.radians(d)) > 0):  # fmt: skip
            angle += 180  # keep it upright
        t = math.radians(-angle)
        ux, uy = math.sin(t), -math.cos(t)  # up the turned text, as drawn
        for side in (1, -1):
            off = gap + h / 2
            yield _text(label, x + side * ux * off, y + side * uy * off, angle)


def _inside(label: Label, pts):
    """Candidates inside an area: its middle, then a grid over it."""
    from ..geometry.plan import area_and_centroid

    _, (cx, cy) = area_and_centroid(pts)
    yield _text(label, cx, cy)
    x0, y0, x1, y1 = _box(pts)
    for fy in (0.5, 0.25, 0.75):
        for fx in (0.5, 0.25, 0.75, 0.125, 0.875):
            yield _text(label, x0 + (x1 - x0) * fx, y0 + (y1 - y0) * fy)


def _anchor(label: Label) -> tuple[float, float]:
    from ..geometry.plan import area_and_centroid

    t = label.target
    if len(t) == 2 and not isinstance(t[0], tuple | list):
        return float(t[0]), float(t[1])
    pts = [(float(x), float(y)) for x, y in t]
    if label.area:
        return area_and_centroid(pts)[1]
    return point_along(pts, line_length(pts) / 2)[0]


def _leader(anchor, ring) -> tuple[float, float]:
    """Where a callout's leader meets a label's box: the middle of its nearest side."""
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(ring, [*ring[1:], ring[0]],
                                                                    strict=True)]  # fmt: skip
    return min(mids, key=lambda m: math.dist(m, anchor))


def place_labels(
    drawing: "Drawing",
    labels: Sequence[Label],
    *,
    avoid: Sequence[str] = (),
    margin: float | None = None,
    leader_style: str = "",
) -> Placement:
    """Place labels where they are clear of the drawing and of each other, as QGIS's
    placement engine does: each tries its candidates in turn (round a point, along a line,
    inside an area), highest ``priority`` first, and takes the first that touches nothing.

    Nothing a label lands on may cross it: other text, lines and the edges of shapes (a
    label may sit inside a room, not across its wall), and the whole of any closed shape
    whose ``Meta.kind`` is in ``avoid`` (cabinets, racks, equipment). A label with
    ``callout`` that finds nowhere near moves further off, round its target, with a leader
    line back to it that crosses no label (it may cross lines, as a leader does). What finds
    no room at all is listed in ``unplaced``; nothing is drawn
    over anything to force it.

    Parameters
    ----------
    drawing
        The drawing the labels go on; it is left unchanged.
    labels
        The labels.
    avoid
        Kinds of closed shape a label must keep off entirely.
    margin
        How far a label keeps from what it avoids; None for a fifth of its size.
    leader_style
        A style for the callout leaders (a thin line otherwise).

    Returns
    -------
    Placement
        The placed labels' texts and leaders, and what couldn't be placed.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Meta, Rect
    >>> d = Drawing().add(Rect(0, 0, 20, 10, meta=Meta.of("A01", "rack")))
    >>> got = place_labels(d, [Label("A01", 3, (20, 5))], avoid=("rack",))
    >>> text = got.placed[0][1]
    >>> text.x > 20, text.y < 5, got.unplaced  # above right of the point, clear of the rack
    (True, True, ())
    """
    from .shapes import Line

    obs = _obstacles(drawing, tuple(avoid))
    texts = _Obstacles()  # what a leader may not cross: labels, its own and others
    for it, t, _ in drawing.walk():
        if isinstance(it, Text):
            texts.add([t.apply(x, y) for x, y in _ring(it)])
    order = sorted(range(len(labels)), key=lambda i: -labels[i].priority)
    items: list = []
    placed: list[tuple[Label, Text]] = []
    unplaced: list[Label] = []
    for i in order:
        label = labels[i]
        keep = label.size * 0.2 if margin is None else margin
        gap = label.clearance + keep * 2  # clear of its own target, past the margin
        spot = label.target
        if len(spot) == 2 and not isinstance(spot[0], tuple | list):
            near = _around(label, float(spot[0]), float(spot[1]), gap)
        elif label.area:
            near = _inside(label, [(float(x), float(y)) for x, y in spot])
        else:
            near = _along(label, [(float(x), float(y)) for x, y in spot], gap)
        chosen = None
        for cand in near:
            ring = _ring(cand)
            if not obs.hits(_grow(ring, keep)):
                chosen = cand
                break
        leader = None
        if chosen is None and label.callout:
            ax, ay = _anchor(label)
            w, h = _size(label)
            for ring_k in (2, 3, 4, 6):
                for step in range(16):
                    a = math.radians(step * 22.5 - 45)
                    r = ring_k * (h + gap) + label.clearance
                    cand = _text(label, ax + math.cos(a) * (r + w / 2), ay + math.sin(a) * r)
                    ring = _ring(cand)
                    end = _leader((ax, ay), ring)
                    if obs.hits(_grow(ring, keep)) or texts.hits([(ax, ay), end]):
                        continue
                    chosen, leader = cand, Line(ax, ay, end[0], end[1], style=leader_style,
                                                meta=label.meta)  # fmt: skip
                    break
                if chosen is not None:
                    break
        if chosen is None:
            unplaced.append(label)
            continue
        ring = _ring(chosen)
        obs.add(ring)
        texts.add(ring)
        if leader is not None:
            obs.add([(leader.x1, leader.y1), (leader.x2, leader.y2)])
            items.append(leader)
        items.append(chosen)
        placed.append((label, chosen))
    return Placement(tuple(items), tuple(placed), tuple(unplaced))
