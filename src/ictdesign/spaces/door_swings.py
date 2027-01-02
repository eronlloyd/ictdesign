"""Which way the doors of a floor swing, for the plans that draw them.

A building model read by ``ifc.site`` says where each door is and how wide, and which way it swings
when the model has the door's operation. ``hang_doors`` adds the swing, or corrects it, from the
architect's door schedule: the side of the opening its hinge is on, and the way it opens.
``floor_plan`` then draws the leaf standing open and the arc it swings through.

>>> from ictdesign.spaces.door_swings import hang_doors
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> door = Keepout("103A", rect(1000, 3400, 915, 150), "door")
>>> level = Layout(Floor("Level 1", rect(0, 0, 8000, 6000), [door]))
>>> hang_doors(level, {"103A": ("west", "south")})  # hinge on the west side, opens south
>>> [(leaf.hinge, leaf.closed, leaf.open) for leaf in leaves(level.floor.keepouts[0])]
[((1000.0, 3550.0), (1915.0, 3550.0), (1000.0, 4465.0))]
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import TYPE_CHECKING

from ..geometry.plan import bounding_box
from .walls import Swing

if TYPE_CHECKING:
    from .floor import Keepout, Layout

__all__ = ["PAIR", "hang_doors", "leaves"]

PAIR = "both"  # the hinge of a pair of doors: a leaf on each side

_SIDES = {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}


def hang_doors(layout: Layout, swings: Mapping[str, tuple[str, str]]) -> None:
    """Say which way doors of the layout's floor swing.

    Parameters
    ----------
    layout
        The layout. The doors among its floor's keepouts are changed in place.
    swings
        For each door, by name, the side of the opening its hinge is on and the way it opens, each
        ``"north"``, ``"south"``, ``"east"`` or ``"west"``. ``"both"`` for the hinge is a pair of
        doors.

    Raises
    ------
    LayoutError
        A door that isn't on the floor, or a swing its opening can't have. Nothing is changed.
    """
    from .floor import LayoutError

    keepouts = layout.floor.keepouts
    doors = [k.name for k in keepouts if k.kind == "door"]
    for name in swings:
        if name not in doors:
            known = ", ".join(doors) or "none"
            raise LayoutError(f"There is no door “{name}” on the floor; its doors are {known}.")
    hung = [
        replace(k, hinge=swings[k.name][0], opens=swings[k.name][1])
        if k.kind == "door" and k.name in swings
        else k
        for k in keepouts
    ]
    for k in hung:
        leaves(k)  # refuses a swing the opening can't have
    keepouts[:] = hung


def leaves(door: Keepout) -> tuple[Swing, ...]:
    """Each leaf of a door in plan, open at 90 degrees: two for a pair, and none for a door whose
    swing isn't known.

    Parameters
    ----------
    door
        The door, as a keepout.

    Returns
    -------
    tuple of Swing
        Where each leaf hangs, and its free edge shut and open.

    Raises
    ------
    LayoutError
        Its hinge or the way it opens doesn't suit the wall it is in.
    """
    from .floor import LayoutError

    if not door.hinge and not door.opens:
        return ()
    x0, y0, x1, y1 = bounding_box(door.outline)
    upright = y1 - y0 > x1 - x0  # in a wall that runs north and south
    beside, through = ("north", "south"), ("west", "east")
    if not upright:
        beside, through = through, beside
    if door.hinge not in (*beside, PAIR) or door.opens not in through:
        raise LayoutError(
            f"Door {door.name} is hinged {beside[0]}, {beside[1]} or both, and opens "
            f"{through[0]} or {through[1]}; not “{door.hinge}” and “{door.opens}”."
        )
    a, b = (y0, y1) if upright else (x0, x1)
    face = {"west": x0, "east": x1, "north": y0, "south": y1}[door.opens]
    way = sum(_SIDES[door.opens])

    def at(along: float, across: float) -> tuple[float, float]:
        point = (across, along) if upright else (along, across)
        return (float(point[0]), float(point[1]))

    def leaf(hinge: float, closed: float) -> Swing:
        return Swing(at(hinge, face), at(closed, face), at(hinge, face + way * abs(closed - hinge)))

    if door.hinge == PAIR:
        return (leaf(a, (a + b) / 2), leaf(b, (a + b) / 2))
    return (leaf(a, b) if door.hinge == beside[0] else leaf(b, a),)
