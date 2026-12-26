"""From a count on a floor plan to real outlets, and a count laid out over a room.

A count (``design.DesignMarkup``) of a symbol says where somebody wants outlets, access points or
cameras. ``fill`` lays one out over a room at a spacing, to look at and correct, and ``outlets``
makes a count into the outlets it stands for, which go in ``Layout.outlets`` once a person accepts
them. The spacing is a starting value to agree with the owner: it is not a coverage design.

>>> from ictdesign.markups.design import DesignMarkup
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> office = Layout(Floor("Level 3", rect(0, 0, 20000, 10000)))
>>> office.spaces.append(Space("work-area", "301", rect(0, 0, 20000, 10000)))
>>> points = fill(office, "301", "access-point", 10000)
>>> points
((5000, 5000), (15000, 5000))
>>> aps = DesignMarkup(1, "count", points, symbol="access-point", label="AP-01")
>>> [(o.tag, o.space, o.use, o.mounting) for o in outlets(office, aps)]
[('AP-01', '301', 'wireless', 'ceiling'), ('AP-02', '301', 'wireless', 'ceiling')]

This module is provisional: names may change before it is released.
"""

from math import ceil, dist, hypot
from typing import TYPE_CHECKING

from ..errors import ICTDesignError
from ..geometry.plan import bounding_box, grow_box, inside, line_length, point_along
from .design import SYMBOLS, DesignMarkup

if TYPE_CHECKING:
    from ..cabling.horizontal import Outlet
    from ..spaces.floor import Layout, Space

__all__ = ["CEILING", "MAX_FILL", "FillError", "fill", "outlets"]

Point = tuple[float, float]
CEILING = ("access-point", "camera", "speaker")  # laid out over a room; the rest along its walls
MAX_FILL = 200  # of one count
_WALL_MM = 200.0  # an outlet this near to the edge of its room is on the wall
_DOOR_MM = 150.0  # to keep clear beside a door
# What each symbol is as an outlet: its use, how many jacks, and the faceplate for them on a wall,
# or in the floor where it is away from the walls, or in the ceiling.
_AS = {
    "outlet": ("data", 2, "2-port-wall", "4-port-floor"),
    "floor-box": ("data", 2, "4-port-floor", "4-port-floor"),
    "access-point": ("wireless", 2, "2-port-ceiling", "2-port-ceiling"),
    "camera": ("security", 1, "2-port-ceiling", "2-port-ceiling"),
    "speaker": ("av", 1, "2-port-ceiling", "2-port-ceiling"),
    "card-reader": ("security", 1, "1-port-wall", "1-port-wall"),
    "display": ("av", 2, "2-port-wall", "2-port-wall"),
}


class FillError(ICTDesignError):
    """A room that can't be laid out, or a count that can't be made into outlets."""


def _room(layout: "Layout", name: str) -> "Space":
    found = next((s for s in layout.spaces if s.name == name), None)
    if found is None:
        raise FillError(f"There is no room “{name}” on {layout.floor.name}.")
    return found


def _to_edge(p: Point, outline: tuple[Point, ...]) -> float:
    """How far a point is from the nearest edge of an outline."""
    best = float("inf")
    for a, b in zip(outline, (*outline[1:], outline[0]), strict=True):
        dx, dy = b[0] - a[0], b[1] - a[1]
        long = dx * dx + dy * dy
        t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / long)) if long else 0.0
        best = min(best, hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
    return best


def fill(layout: "Layout", room: str, symbol: str, spacing_mm: float) -> tuple[Point, ...]:
    """Points for a count of a symbol in a room. What goes on a ceiling (``CEILING``) and floor
    boxes are laid out in rows, in the middle of equal parts of the room no wider than the spacing;
    the rest goes along its walls, no further apart than that and clear of the doors.

    Parameters
    ----------
    layout
        The floor.
    room
        The name of a space on it.
    symbol
        One of ``SYMBOLS``.
    spacing_mm
        The most between two neighbors.

    Returns
    -------
    tuple[Point, ...]
        The points, in whole millimeters: rows from the north, or along the walls from the first
        corner of the room's outline.

    Raises
    ------
    FillError
        There is no such room or symbol, the spacing isn't positive or gives more than
        ``MAX_FILL``, or no point is clear.
    """
    if symbol not in SYMBOLS:
        raise FillError(f"“{symbol}” is not a symbol: use {', '.join(SYMBOLS)}.")
    if not spacing_mm > 0:
        raise FillError("The spacing must be more than 0.")
    space = _room(layout, room)
    ring = tuple(space.outline)
    x0, y0, x1, y1 = bounding_box(ring)
    if symbol in CEILING or symbol == "floor-box":
        across, down = ceil((x1 - x0) / spacing_mm), ceil((y1 - y0) / spacing_mm)
        n = across * down
    else:
        n = ceil(line_length((*ring, ring[0])) / spacing_mm)
    if n > MAX_FILL:
        raise FillError(f"That spacing gives more than {MAX_FILL} in {room}: use a wider one.")
    if symbol in CEILING or symbol == "floor-box":
        out = _in_rows(layout, ring, across, down)
    else:
        out = _along_walls(layout, ring, n)
    if not out:
        raise FillError(f"No place in {room} is clear at that spacing.")
    return tuple((round(x), round(y)) for x, y in out)


def _in_rows(layout: "Layout", ring: tuple[Point, ...], across: int, down: int) -> list[Point]:
    """The middles of equal parts of a room's box that are in the room and on no column."""
    x0, y0, x1, y1 = bounding_box(ring)
    columns = [k.outline for k in layout.floor.keepouts if k.kind == "column"]
    found = [(x0 + (x1 - x0) * (i + 0.5) / across, y0 + (y1 - y0) * (j + 0.5) / down)
             for j in range(down) for i in range(across)]  # fmt: skip
    return [p for p in found if inside(p, ring) and not any(inside(p, c) for c in columns)]


def _along_walls(layout: "Layout", ring: tuple[Point, ...], n: int) -> list[Point]:
    """Up to ``n`` points evenly around a room, clear of its doors."""
    step = line_length((*ring, ring[0])) / n
    return _clear(layout, ring, [(i + 0.5) * step for i in range(n)], step / 2)


def _on_long_walls(layout: "Layout", ring: tuple[Point, ...], n: int) -> list[Point]:
    """A point in the middle of each of a room's ``n`` longest walls, clear of its doors."""
    at, walls = 0.0, []
    for a, b in zip(ring, (*ring[1:], ring[0]), strict=True):
        walls.append((dist(a, b), at + dist(a, b) / 2))
        at += dist(a, b)
    longest = sorted(walls, key=lambda w: -round(w[0]))[:n]
    return _clear(layout, ring, sorted(m for _, m in longest), longest[-1][0] / 2)


def _clear(
    layout: "Layout", ring: tuple[Point, ...], along: list[float], reach: float
) -> list[Point]:
    """The points at these lengths ``along`` a room's walls. Beside a door one moves along the
    wall, to the nearer side first, no further than ``reach``."""
    closed = (*ring, ring[0])
    doors = [grow_box(bounding_box(k.outline), _DOOR_MM) for k in layout.floor.keepouts
             if k.kind == "door"]  # fmt: skip
    out: list[Point] = []
    for at in along:
        for off in sorted(range(-int(reach), int(reach) + 1, 50), key=abs):
            p = point_along(closed, at + off)[0]
            if not any(d[0] < p[0] < d[2] and d[1] < p[1] < d[3] for d in doors):
                if not out or dist(out[-1], p) > 1.0:
                    out.append(p)
                break
    return out


def spread(layout: "Layout", space: "Space", symbol: str, n: int) -> tuple[Point, ...]:
    """Places for ``n`` of a symbol in a room, or a few more where rows of equal parts need them.

    What goes on a ceiling and floor boxes go in rows. The rest goes in the middle of the longest
    walls or, when there are more than walls, evenly around the room. There are fewer where doors
    leave no room, and none when nothing is clear."""
    if n > MAX_FILL:
        raise FillError(f"That is more than {MAX_FILL} in {space.name}.")
    ring = tuple(space.outline)
    if symbol not in CEILING and symbol != "floor-box":
        on_walls = (_on_long_walls if n <= len(ring) else _along_walls)(layout, ring, n)
        return tuple((round(x), round(y)) for x, y in on_walls)
    x0, y0, x1, y1 = bounding_box(ring)
    wide, deep = x1 - x0, y1 - y0
    out: list[Point] = []
    # Of a room that doesn't fill its box, the parts outside it are lost, as are those on a column.
    # So it takes more parts until there are enough.
    first = ceil(n * wide * deep / 1e6 / space.area_m2 - 1e-3)
    for parts in range(first, 2 * first + 9):
        down = ceil(parts / (across := _across(parts, wide / deep)))
        found = _in_rows(layout, ring, across, down)
        if len(found) > len(out):
            out = found
        if len(out) >= n:
            break
    if n == 1:
        middle = (x0 + x1) / 2, (y0 + y1) / 2
        out = sorted(out, key=lambda p: dist(p, middle))[:1]
    return tuple((round(x), round(y)) for x, y in out)


def _across(parts: int, shape: float) -> int:
    """How many of at least ``parts`` equal parts go across a box ``shape`` times as wide as it is
    deep: the fewest parts in all, and those nearest to square."""

    def cost(across: int) -> float:
        down = ceil(parts / across)
        ratio = shape * down / across
        return across * down * max(ratio, 1 / ratio) ** 0.5

    return min(range(1, parts + 1), key=cost)


def outlets(layout: "Layout", count: DesignMarkup, *, media: str = "cat6a") -> "list[Outlet]":
    """The outlets that a count stands for: one at each point, tagged with its label.

    Parameters
    ----------
    layout
        The floor it is on. It isn't changed: add what is accepted to ``layout.outlets``.
    count
        The count, with a symbol and a label.
    media
        The media of every jack.

    Returns
    -------
    list[Outlet]
        The outlets, each in the room its point is in. An access point's has two jacks, as a data
        outlet's, and the others one or two to start from. A data outlet away from the walls is a
        floor box.

    Raises
    ------
    FillError
        It isn't a count of a symbol, it has no labels, or an outlet there has one already.
    """
    if count.kind != "count" or not count.symbol:
        raise FillError(f"Markup {count.number} doesn't say what it counts.")
    if not count.label:
        raise FillError(f"Markup {count.number} has no labels: give it the first, such as AP-01.")
    taken = {o.tag for o in layout.outlets}
    if both := [one for one in count.labels if one in taken]:
        raise FillError(f"{layout.floor.name} already has an outlet {both[0]}.")
    out = []
    for tag, p in zip(count.labels, count.points_mm, strict=True):
        spaces = [s for s in layout.spaces if inside(p, s.outline)]
        room = min(spaces, key=lambda s: s.area_m2, default=None)
        out.append(outlet_for(count.symbol, tag, p, room, media))
    return out


def use_for(symbol: str) -> str:
    """What an outlet for a symbol serves (``horizontal.USES``)."""
    return _AS[symbol][0]


def outlet_for(symbol: str, tag: str, p: Point, room: "Space | None", media: str) -> "Outlet":
    """The outlet that a symbol stands for at a point of a room. In no room, it is in a wall."""
    from ..cabling.horizontal import Jack, Outlet

    use, jacks, on_wall, away = _AS[symbol]
    wall = room is None or _to_edge(p, tuple(room.outline)) <= _WALL_MM
    return Outlet(tag, p[0], p[1], on_wall if wall else away, (Jack(media),) * jacks,
                  space=room.name if room else "", use=use)  # fmt: skip
