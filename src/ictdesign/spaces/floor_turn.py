"""A building's floor turned in plan, so that a room that stands at an angle to it is square:
``turned`` and ``square_turn``.

A rack faces one of four ways and a room plan measures from walls that run up and down the plan. A
room in a wing at 30 degrees has neither until the floor is turned:

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> room = Space("telecommunications-room", "TR 1", ((3000, 1000), (6464.102, 3000),
...                                                   (4964.102, 5598.076), (1500, 3598.076)))
>>> site = Layout(Floor("Level 1", rect(0, 0, 9000, 7000)), [room])
>>> square_turn(room.outline)
-30.0
>>> there, left_out = turned(site, -30)
>>> there.spaces[0].outline[:2], there.turned_deg
(((3098.076, -633.975), (7098.077, -633.975)), -30.0)

The layout remembers how far it is turned. ``turned_point`` turns one place back to the building,
and the IFC writers (``ifc.write``, ``ifc.beside``) put all of it back at the building's angle.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Sequence
from dataclasses import fields, replace
from itertools import pairwise
from math import atan2, cos, degrees, hypot, radians, sin
from typing import TYPE_CHECKING, Any

from ..geometry.plan import Point
from .floor import LayoutError
from .floor_move import _INSIDE, PLACES

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .floor import Layout

__all__ = ["square_turn", "turned", "turned_point"]

# A wall this far off square at its end is square: a model's places are read to 0.1 mm, which puts
# both ends of a wall at an angle a little off.
SQUARE_MM = 0.5
# What a turn keeps besides the floor, its rooms and its rated walls: names and settings.
_KEPT = ("floor", "spaces", "barriers", "racks", "pathways", "name", "power_separation_mm",
         "heights", "profile", "basis", "building", "mirrored_from", "turned_deg")  # fmt: skip


def turned_point(p: Point, deg: float) -> Point:
    """A place turned about the plan's origin.

    Parameters
    ----------
    p
        The place, in mm: east, then south.
    deg
        How far, clockwise on the plan.

    Returns
    -------
    Point
        Where it is then, to 0.001 mm.

    Examples
    --------
    >>> turned_point((1000, 0), 90)
    (0.0, 1000.0)
    """
    c, s = cos(radians(deg)), sin(radians(deg))
    return round(p[0] * c - p[1] * s, 3) + 0.0, round(p[0] * s + p[1] * c, 3) + 0.0


def square_turn(outline: Sequence[Point], near_deg: float = 0.0) -> float | None:
    """How far to turn a room for two of its walls to run up and across the plan.

    Parameters
    ----------
    outline
        The room's corners.
    near_deg
        The turn to stay nearest to, of the four that are a quarter of a circle apart.

    Returns
    -------
    float | None
        The turn in degrees, clockwise; 0 for a room that is square already, and None for one that
        has no two walls square to each other. The longest wall that has another square to it
        decides.

    Examples
    --------
    >>> square_turn([(0, 0), (4000, 0), (4000, 3000), (0, 3000)])
    0.0
    >>> square_turn([(0, 0), (4000, 0), (1000, 3000)]) is None
    True
    """
    walls = [(b[0] - a[0], b[1] - a[1]) for a, b in pairwise((*outline, outline[0])) if a != b]
    walls.sort(key=lambda w: -round(hypot(*w), 3))
    quarters = 90.0 * round(near_deg / 90)

    def squared(x: float, y: float) -> bool:
        """Whether a wall square to this one is there."""
        long = hypot(x, y)
        return any(abs(x * u + y * v) / long <= SQUARE_MM for u, v in walls)

    if near_deg == quarters and {0, 1} <= {
            axis for w in walls for axis in (0, 1) if abs(w[axis]) <= SQUARE_MM}:  # fmt: skip
        return quarters + 0.0
    for x, y in walls:
        if squared(x, y):
            by = -degrees(atan2(y, x))
            by += 90 * round((near_deg - by) / 90)
            # the shortest way to say it that still leaves the wall square
            return next((r + 0.0 for n in range(7)
                         if radians(abs((r := round(by, n)) - by)) * hypot(x, y) < SQUARE_MM / 2),
                        by)  # fmt: skip
    return None


def turned(layout: Layout, deg: float) -> tuple[Layout, tuple[str, ...]]:
    """A copy of a building's floor, turned about the plan's origin.

    Parameters
    ----------
    layout
        The layout, such as ``ifc.site.site_from_ifc`` gives. It is left as it is.
    deg
        How far, clockwise on the plan.

    Returns
    -------
    tuple[Layout, tuple[str, ...]]
        The floor, its rooms, what stands on it and its rated walls, turned; and what of the
        building can't stand at an angle and is left out: its tiles and column lines, and the racks
        and trays of its model.

    Raises
    ------
    LayoutError
        Something you planned is in the layout already, such as a rack, which would be lost.
    """
    planned = [f.name for f in fields(layout) if f.name not in _KEPT and getattr(layout, f.name)]
    planned += [p.rack.name or "a rack" for p in layout.racks if not p.source_id.startswith("ifc:")]
    planned += [w.name for w in layout.pathways if not w.source_id.startswith("ifc:")]
    if planned:
        raise LayoutError(f"This layout holds {', '.join(planned)}, which can't be turned. Plan a "
                          "room at an angle in a copy of the building's floor without "
                          "them.")  # fmt: skip
    bare = replace(layout, racks=[], pathways=[], floor=replace(layout.floor, grids=()))
    there: Layout = copy.deepcopy(bare)
    there.turned_deg = round(layout.turned_deg + deg, 9) + 0.0

    def to(p: Point) -> Point:
        return turned_point(p, deg)

    for thing in (there.floor, *there.spaces, *there.barriers):
        _turn(thing, to)
    left_out = [f"{g.name} can't stand at an angle." for g in layout.floor.grids]
    left_out += [f"{p.rack.name or 'A rack'} can't stand at an angle." for p in layout.racks]
    left_out += [f"{w.name} can't run at an angle." for w in layout.pathways]
    return there, tuple(left_out)


def _turn(thing: Any, to: Callable[[Point], Point]) -> None:
    """Turns one thing where it is: it is a copy already, and other things point to it."""
    for f in fields(thing):
        value = getattr(thing, f.name)
        if f.name in _INSIDE:
            for x in value:
                _turn(x, to)
        elif f.name in PLACES:
            object.__setattr__(thing, f.name, _places(value, to))


def _places(value: Any, to: Callable[[Point], Point]) -> Any:
    """Places turned, however deep they are held."""
    if isinstance(value, list | tuple) and value:
        if isinstance(value[0], int | float):
            return (*to((value[0], value[1])), *value[2:])
        return type(value)(_places(v, to) for v in value)
    return value
