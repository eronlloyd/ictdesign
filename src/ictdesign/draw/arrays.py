"""Arrays of symbols: one ``Component`` placed many times as one object, in a grid, in rows of
seats (straight or curved, with aisles and numbering) or along a path at a spacing.

Each array is a ``Group`` of ``Use``\\s, so SVG writes the component once and DXF inserts its
block once per item, and every item carries its own tag in its ``Meta`` id. ``grid`` places a
grid of ceiling speakers:

>>> from ictdesign.draw import Circle, Component
>>> spk = Component("speaker", (Circle(0, 0, 150, stroke="#000"),))
>>> g = grid(spk, (1500, 1500), cols=3, rows=2, dx=3000, dy=3000, prefix="SPK-")
>>> [(u.meta.id, u.transform.e, u.transform.f) for u in g.items][2:4]
[('SPK-3', 7500.0, 1500.0), ('SPK-4', 1500.0, 4500.0)]

``rows`` places a seating block: seats per row, row and seat spacing, aisle gaps after given
seats, rows lettered from the front and seats numbered from the left; with ``radius`` the rows
curve about a center in front of the block, each seat turned to face it:

>>> chair = Component("chair", (Circle(0, 0, 230, stroke="#000"),))
>>> block = rows(chair, (0, 0), [4, 4], seat_mm=600, row_mm=1000, aisles={2: 1200})
>>> [u.meta.id for u in block.items]
['A1', 'A2', 'A3', 'A4', 'B1', 'B2', 'B3', 'B4']
>>> [u.transform.e for u in block.items[:4]]
[0.0, 600.0, 2400.0, 3000.0]

``along`` repeats a symbol along a line or curve at a spacing, turned to the path or not
(bollards, fence posts, perimeter sensors, lights):

>>> post = Component("post", (Circle(0, 0, 50, stroke="#000"),))
>>> fence = along(post, [(0, 0), (10000, 0), (10000, 5000)], spacing_mm=2500)
>>> [(u.transform.e, u.transform.f) for u in fence.items][3:]
[(7500.0, 0.0), (10000.0, 0.0), (10000.0, 2500.0), (10000.0, 5000.0)]
"""

from collections.abc import Mapping, Sequence
from itertools import pairwise
from math import atan2, cos, degrees, hypot, sin

from ..errors import ICTDesignError
from ..precision import COINCIDENT_MM, EPS
from .shapes import Component, Group, Meta, Use
from .transform import Transform

__all__ = ["ArrayError", "along", "grid", "row_letters", "rows"]

Point = tuple[float, float]


class ArrayError(ICTDesignError, ValueError):
    """An array the library cannot place."""


def _use(c: Component, x: float, y: float, deg: float, tag: str, kind: str,
         layer: str) -> Use:  # fmt: skip
    t = Transform.translate(round(x, 3) + 0.0, round(y, 3) + 0.0)
    if deg:
        t = t @ Transform.rotate(deg)
    return Use(c, t, tag, layer, Meta(tag, kind or c.name))


def row_letters(n: int, skip: str = "IO") -> list[str]:
    """``n`` row letters from the front: A, B, …, Z, then AA, AB, …, leaving out ``skip``
    (I and O, as theaters do, so they aren't read as 1 and 0).

    Parameters
    ----------
    n
        How many rows.
    skip
        Letters not used.

    Returns
    -------
    list[str]
        The letters.

    Examples
    --------
    >>> row_letters(10)
    ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'J', 'K']
    """
    alphabet = [c for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if c not in skip]
    out: list[str] = []
    i = 0
    while len(out) < n:
        q, r = divmod(i, len(alphabet))
        out.append((alphabet[q - 1] if q else "") + alphabet[r])
        i += 1
    return out


def grid(component: Component, origin: Point, *, cols: int, rows: int, dx: float, dy: float,
         prefix: str = "", start: int = 1, facing_deg: float = 0.0, kind: str = "",
         layer: str = "") -> Group:  # fmt: skip
    """``component`` in ``cols`` × ``rows``, the first at ``origin``, ``dx`` across and ``dy``
    down, tagged ``prefix`` and a number from ``start``, left to right then down.

    Parameters
    ----------
    component
        What to place.
    origin
        Where the first goes.
    cols, rows
        How many across and down.
    dx, dy
        The spacing across and down.
    prefix
        The start of each tag.
    start
        The first number.
    facing_deg
        How every item is turned, counter-clockwise on the page.
    kind
        Each item's ``Meta`` kind; the component's name when empty.
    layer
        The layer of the array.

    Returns
    -------
    Group
        The array.
    """
    if cols < 1 or rows < 1:
        raise ArrayError("A grid needs at least one column and one row.")
    x0, y0 = origin
    items = [_use(component, x0 + c * dx, y0 + r * dy, facing_deg,
                  f"{prefix}{start + r * cols + c}", kind, layer)
             for r in range(rows) for c in range(cols)]  # fmt: skip
    return Group(tuple(items), title=f"{component.name} grid", layer=layer,
                 meta=Meta(kind="array"))  # fmt: skip


def rows(component: Component, origin: Point, seats: Sequence[int], *, seat_mm: float,
         row_mm: float, aisles: Mapping[int, float] | None = None,
         radius_mm: float | None = None, letters: Sequence[str] | None = None,
         facing_deg: float = 90.0, kind: str = "seat", layer: str = "") -> Group:  # fmt: skip
    """A block of seats: row ``i`` holds ``seats[i]`` seats, ``seat_mm`` apart, the rows
    ``row_mm`` apart going down the page from the front row at ``origin`` (its first seat's
    center), each row centered on the front row's middle.

    Parameters
    ----------
    component
        The seat, drawn facing up the page.
    origin
        The front row's first seat (straight rows), as seen on the page.
    seats
        Seats in each row, front first.
    seat_mm
        Center to center along a row (along the arc when curved).
    row_mm
        Row to row.
    aisles
        An aisle's extra width after seat ``n`` of every row (counted from 1), ``{n: width}``.
    radius_mm
        Curve the rows about a center ``radius_mm`` in front of the front row (up the page),
        each row a larger arc, every seat turned to face the center. None for straight rows.
    letters
        The row names; ``row_letters`` when None.
    facing_deg
        Which way a seat faces when its rows are straight (90: up the page, to the front, as
        drawn); curved rows face their center.
    kind
        Each seat's ``Meta`` kind.
    layer
        The layer of the block.

    Returns
    -------
    Group
        The seats, tagged row letter and seat number (``A1``), front row first, left to
        right.
    """
    if not seats or any(n < 1 for n in seats):
        raise ArrayError("Every row needs at least one seat.")
    if radius_mm is not None and radius_mm <= 0:
        raise ArrayError("A curved block needs a positive radius.")
    names = list(letters) if letters is not None else row_letters(len(seats))
    if len(names) < len(seats):
        raise ArrayError(f"{len(seats)} rows need {len(seats)} row names.")
    gaps = dict(aisles or {})
    x0, y0 = origin

    def offsets(n: int) -> list[float]:
        out, s = [], 0.0
        for i in range(1, n + 1):
            out.append(s)
            s += seat_mm + gaps.get(i, 0.0)
        return out

    front = offsets(seats[0])
    mid = x0 + (front[-1]) / 2
    items: list[Use] = []
    for r, n in enumerate(seats):
        offs = offsets(n)
        half = offs[-1] / 2
        for i, o in enumerate(offs, 1):
            tag = f"{names[r]}{i}"
            if radius_mm is None:
                items.append(_use(component, mid - half + o, y0 + r * row_mm, facing_deg - 90.0,
                                  tag, kind, layer))  # fmt: skip
                continue
            rad = radius_mm + r * row_mm
            a = (o - half) / rad  # radians along the arc from the block's middle
            cx, cy = mid, y0 - radius_mm
            x, y = cx + rad * sin(a), cy + rad * cos(a)
            items.append(_use(component, x, y, degrees(a), tag, kind, layer))
    return Group(tuple(items), title=f"{component.name} rows", layer=layer,
                 meta=Meta(kind="array"))  # fmt: skip


def along(component: Component, path: Sequence[Point], spacing_mm: float, *,
          offset_mm: float = 0.0, ends: bool = True, turn: bool = False, prefix: str = "",
          start: int = 1, kind: str = "", layer: str = "") -> Group:  # fmt: skip
    """``component`` every ``spacing_mm`` along ``path`` (a polyline), from ``offset_mm`` in,
    and at the end too with ``ends``, turned along the path with ``turn``.

    Parameters
    ----------
    component
        What to place.
    path
        The line, two points or more.
    spacing_mm
        The distance between items, along the path.
    offset_mm
        Where the first goes, from the start.
    ends
        Also place one at the path's end when the spacing doesn't land there.
    turn
        Turn each item to the path's direction where it stands (0° along east).
    prefix, start
        Tags: ``prefix`` and a number from ``start``; none when ``prefix`` is empty.
    kind
        Each item's ``Meta`` kind; the component's name when empty.
    layer
        The layer of the array.

    Returns
    -------
    Group
        The items, from the path's start.
    """
    if len(path) < 2:
        raise ArrayError("A path needs two points or more.")
    if spacing_mm <= 0:
        raise ArrayError("The spacing must be positive.")
    segs = [(a, b, hypot(b[0] - a[0], b[1] - a[1])) for a, b in pairwise(path)]
    total = sum(s for _, _, s in segs)
    places = []
    d = offset_mm
    while d <= total + COINCIDENT_MM:
        places.append(d)
        d += spacing_mm
    if ends and places and total - places[-1] > COINCIDENT_MM:
        places.append(total)
    items: list[Use] = []
    for k, dist in enumerate(places):
        run = 0.0
        for a, b, s in segs:
            if dist <= run + s + EPS or (a, b, s) == segs[-1]:
                f = 0.0 if s == 0 else min(1.0, max(0.0, (dist - run) / s))
                x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
                deg = -degrees(atan2(b[1] - a[1], b[0] - a[0])) if turn else 0.0
                break
            run += s
        tag = f"{prefix}{start + k}" if prefix else ""
        items.append(_use(component, x, y, round(deg, 6) + 0.0, tag, kind, layer))
    return Group(tuple(items), title=f"{component.name} along a path", layer=layer,
                 meta=Meta(kind="array"))  # fmt: skip
