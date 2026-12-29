"""Placing things: grids, stacks, rack units, outlines around groups of circles, and a free
corner for a legend or a note (``open_corner``)."""

import math
from collections.abc import Iterable
from typing import TYPE_CHECKING

from .._compat import keywords
from ..errors import ICTDesignError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from . import Drawing


class PlacementError(ICTDesignError):
    """A placement on a sheet or in a rack the library can't make."""


RACK_UNIT_MM = 44.45  # one rack unit (U), EIA/ECA-310
RACK_WIDTH_MM = 482.6  # 19 in panel width, EIA/ECA-310


@keywords("x", "y")
def grid(count: int, columns: int, pitch_x: float, pitch_y: float, *, x: float = 0.0,
         y: float = 0.0) -> list[tuple[float, float]]:  # fmt: skip
    """``count`` positions filling rows of ``columns`` left to right, then top to bottom.

    Parameters
    ----------
    count
        How many positions.
    columns
        How many in a row.
    pitch_x
        The distance between columns.
    pitch_y
        The distance between rows.
    x
        The first position's x.
    y
        The first position's y.

    Returns
    -------
    list[tuple[float, float]]
        The positions, row by row.
    """
    if columns < 1:
        raise PlacementError("columns must be at least 1")
    return [(x + (i % columns) * pitch_x, y + (i // columns) * pitch_y) for i in range(count)]


@keywords("start")
def stack(sizes: list[float], gap: float = 0.0, *, start: float = 0.0) -> list[float]:
    """Where each of a run of sizes starts when laid end to end with ``gap`` between them.

    Parameters
    ----------
    sizes
        The sizes, in order.
    gap
        The space between one and the next.
    start
        Where the first starts.

    Returns
    -------
    list[float]
        Where each starts.
    """
    out, at = [], start
    for s in sizes:
        out.append(at)
        at += s + gap
    return out


@keywords("start")
def centered(sizes: list[float], gap: float, span: float, *, start: float = 0.0) -> list[float]:
    """Like ``stack``, with the run centered in ``span``.

    Parameters
    ----------
    sizes
        The sizes, in order.
    gap
        The space between one and the next.
    span
        The length to center the run in.
    start
        Where the span starts.

    Returns
    -------
    list[float]
        Where each starts.
    """
    used = sum(sizes) + gap * max(len(sizes) - 1, 0)
    return stack(sizes, gap, start=start + (span - used) / 2)


@keywords("top")
def rack_y(u: float, height_u: float, rack_u: int, *, top: float = 0.0) -> float:
    """The top edge of equipment ``height_u`` high whose lowest unit is ``u`` (numbered 1 from
    the bottom, as on the rails) in a rack ``rack_u`` high drawn from ``top`` down.

    Parameters
    ----------
    u
        The equipment's lowest unit, from 1 at the bottom.
    height_u
        Its height in units.
    rack_u
        The rack's height in units.
    top
        Where the rack's top is drawn.

    Returns
    -------
    float
        The equipment's top edge, in units down from the top of the drawing.
    """
    if not (1 <= u and u + height_u - 1 <= rack_u):
        raise PlacementError(f"U{u:g} to U{u + height_u - 1:g} is outside a {rack_u}U rack.")
    return top + (rack_u - (u + height_u - 1)) * RACK_UNIT_MM


def convex_hull(points: Iterable[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    """The convex outline around points, anticlockwise (Andrew's monotone chain).

    Parameters
    ----------
    points
        The points, (x, y) each.

    Returns
    -------
    tuple[tuple[float, float], ...]
        The hull's corners.
    """
    pts = sorted(set(points))
    if len(pts) < 3:
        return tuple(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    upper: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return tuple(lower[:-1] + upper[:-1])


def circle_hull(
    circles: Iterable[tuple[float, float, float]], steps: int = 72
) -> tuple[tuple[float, float], ...]:
    """The convex outline around circles (cx, cy, r): how a sheath shrinks onto what it
    holds, whatever their sizes.

    Parameters
    ----------
    circles
        The circles, (cx, cy, r) each.
    steps
        Points for a whole turn of each circle.

    Returns
    -------
    tuple[tuple[float, float], ...]
        The hull's points.
    """
    return convex_hull(
        (round(cx + r * math.cos(a), 9), round(cy + r * math.sin(a), 9))
        for cx, cy, r in circles
        for a in (2 * math.pi * i / steps for i in range(steps))
    )


CORNERS = ("bottom-right", "top-right", "bottom-left", "top-left")
_LEGEND_GAP_MM = 6.0  # the clear space a legend keeps from everything else on the page


def _apart(items) -> list:
    """Items with a group of parts taken apart, since what is between a room's rows is open."""
    from .shapes import Group
    from .transform import IDENTITY

    out: list = []
    for it in items:
        if (isinstance(it, Group) and it.transform == IDENTITY
                and any(isinstance(i, Group) for i in it.items)):  # fmt: skip
            out += _apart(it.items)
        else:
            out.append(it)
    return out


def open_corner(
    drawing: "Drawing",
    w: float,
    h: float,
    *,
    gap: float = _LEGEND_GAP_MM,
    corner: str = "bottom-right",
    margin: float | None = None,
    ignore: tuple[str, ...] = (),
) -> tuple[float, float] | None:
    """Where to put a ``w`` × ``h`` box (a legend, a key, a block of notes) so it sits in the
    corner of an open area of ``drawing``, at least ``gap`` from everything already drawn and
    ``margin`` (default ``gap``) inside the view: the top-left point of the box, or None when
    nothing that size fits.

    Each top-level item is one obstacle (a placed component counts as its whole extent), so a
    legend never lands inside a part. Of the places that fit, the one nearest the view's
    ``corner`` wins (``"bottom-right"``, ``"top-right"``, ``"bottom-left"`` or ``"top-left"``):
    the box is pushed against the edges of its open area, toward that corner, never left
    floating beside the content. Items on a layer named in ``ignore`` (a page background) are
    not obstacles.

    Parameters
    ----------
    drawing
        The drawing, with its ``view``.
    w
        The box's width.
    h
        The box's height.
    gap
        The least space between the box and anything drawn.
    corner
        ``bottom-right``, ``top-right``, ``bottom-left`` or ``top-left``: the corner it goes
    toward.
    margin
        The least space inside the view's edges; ``gap`` by default.
    ignore
        Layers whose items are not obstacles.

    Returns
    -------
    tuple[float, float] | None
        The box's top-left point, or None when nothing that size fits.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Rect
    >>> d = Drawing(view=(0, 0, 200, 100))
    >>> _ = d.add(Rect(0, 0, 200, 40), Rect(0, 40, 60, 60))  # an L of content
    >>> open_corner(d, 50, 20)  # in the open bottom right, 6 mm from the edges
    (144.0, 74.0)
    >>> open_corner(d, 50, 20, corner="top-left")  # nearest the top left of the open area
    (66.0, 46.0)
    >>> open_corner(d, 150, 80) is None
    True
    """
    from .drawing import Drawing, shape_bounds, walk

    if corner not in CORNERS:
        raise PlacementError(f"corner is one of {', '.join(CORNERS)}, not {corner!r}.")
    if w <= 0 or h <= 0:
        raise PlacementError("w and h must be positive.")
    margin = gap if margin is None else margin
    if drawing.view:
        vx, vy, vw, vh = drawing.view
    elif (b := drawing.bounds()) is not None:
        vx, vy, vw, vh = b[0], b[1], b[2] - b[0], b[3] - b[1]
    else:
        return None
    x0, y0, x1, y1 = vx + margin, vy + margin, vx + vw - margin - w, vy + vh - margin - h
    if x1 < x0 or y1 < y0:
        return None
    d = drawing if isinstance(drawing, Drawing) else Drawing()
    boxes = []
    for item in _apart(d.items):
        found = [b for it, t, layer in walk((item,), drawing=d)
                 if layer not in ignore and (b := shape_bounds(it, t, d.font))]  # fmt: skip
        if found:
            xs0, ys0, xs1, ys1 = zip(*found, strict=True)
            boxes.append((min(xs0) - gap, min(ys0) - gap, max(xs1) + gap, max(ys1) + gap))
    # A box that fits can slide until it meets an edge or an obstacle on each axis, so the
    # candidates are the view's edges and the obstacles' sides, offset by the box's size.
    xs = sorted({x0, x1, *(b[2] for b in boxes), *(b[0] - w for b in boxes)})
    ys = sorted({y0, y1, *(b[3] for b in boxes), *(b[1] - h for b in boxes)})
    right, bottom = corner.endswith("right"), corner.startswith("bottom")
    tx, ty = (x1 if right else x0), (y1 if bottom else y0)
    best = None
    for x in xs:
        if not x0 - 1e-9 <= x <= x1 + 1e-9:
            continue
        for y in ys:
            if not y0 - 1e-9 <= y <= y1 + 1e-9:
                continue
            if any(x < b[2] and x + w > b[0] and y < b[3] and y + h > b[1] for b in boxes):
                continue
            key = (abs(x - tx) + abs(y - ty), abs(y - ty))
            if best is None or key < best[0]:
                best = (key, (round(x, 6), round(y, 6)))
    return best[1] if best else None
