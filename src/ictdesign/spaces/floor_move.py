"""A whole layout moved in plan, with everything on it: ``moved``.

A building's model is sometimes issued again with its origin somewhere else. The layouts planned in
its rooms then have to go the same way (``planning.floor.recheck``).

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> column = Keepout("C1", rect(3000, 3000, 400, 400), "column")
>>> room = Layout(Floor("Hall", rect(0, 0, 9000, 6000), [column]))
>>> room.pathways.append(Pathway("Tray 1", ((500, 600), (8500, 600))))
>>> there = moved(room, (1000, -200))
>>> there.floor.bounds, there.floor.keepouts[0].outline[0], there.pathways[0].points
((1000, -200, 10000, 5800), (4000, 2800), ((1500, 400), (9500, 400)))
"""

from __future__ import annotations

import copy
from dataclasses import fields
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..geometry.plan import Point
    from .floor import Layout

__all__ = ["moved"]

# The fields that hold places on the floor, whatever holds them. A place is x and y; a connection's
# has a height too, which stays.
PLACES = ("points", "outline", "openings", "origin_mm", "start", "end", "without", "broken",
          "perforated", "slack_at", "box_mm")  # fmt: skip
ALONG = (("x_mm", 0), ("y_mm", 1), ("xs_mm", 0), ("ys_mm", 1))
_INSIDE = ("keepouts", "grids", "joists", "joints")  # the fields that hold more things with places


def moved(layout: Layout, by: Point) -> Layout:
    """A copy of a layout with its floor, its rooms and everything on it moved.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    by
        How far, in mm: east, then south.

    Returns
    -------
    Layout
        The copy. It shares the racks themselves with the first, not where they stand.

    Raises
    ------
    LayoutError
        The layout is turned from how its building stands (``spaces.floor_turn``).
    """
    if layout.turned_deg:
        from .floor import LayoutError

        raise LayoutError("This layout is turned to suit a room at an angle, so it can't be moved "
                          "with its building. Take its room plan to the newer model with "
                          "spaces.placing_layout.next_issue.")  # fmt: skip
    racks = {id(p.rack): p.rack for p in layout.racks}
    there: Layout = copy.deepcopy(layout, racks)
    there.perforated = _shifted(there.perforated, by)
    _move(there.floor, by)
    for f in fields(there):
        held = getattr(there, f.name)
        if isinstance(held, list) and f.name != "perforated":
            for thing in held:
                _move(thing, by)
    return there


def _move(thing: Any, by: Point) -> None:
    """Moves one thing where it is: it is a copy already, and rebuilding it would lose what else
    points to it, as a rack does to its space."""
    for f in fields(thing):
        value = getattr(thing, f.name)
        if f.name in _INSIDE:
            for x in value:
                _move(x, by)
        elif f.name == "box_mm":
            object.__setattr__(thing, f.name, (*_shifted(value[:2], by), *_shifted(value[2:], by)))
        elif f.name in PLACES:
            object.__setattr__(thing, f.name, _shifted(value, by))
        else:
            for name, axis in ALONG:
                if f.name == name and value is not None:
                    new = tuple(v + by[axis] for v in value) if name[1] == "s" else value + by[axis]
                    object.__setattr__(thing, name, new)


def _shifted(value: Any, by: Point) -> Any:
    """Places moved, however deep they are held; words, such as a cable's end, as they are."""
    if isinstance(value, list | tuple) and value:
        if isinstance(value[0], int | float):
            return (value[0] + by[0], value[1] + by[1], *value[2:])
        return type(value)(_shifted(v, by) for v in value)
    return value
