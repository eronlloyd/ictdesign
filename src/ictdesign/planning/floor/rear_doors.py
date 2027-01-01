"""Rear-door coolers behind the cabinets of a planned hall (#937).

A rear door is a heat exchanger that stands or hangs behind a cabinet. The air that leaves the
cabinet goes through it and gives its heat to the building's chilled water, so that less of it, or
none, is left to the room. The coolant that goes to the cabinet's cold plates isn't part of it: a
door has a water loop of its own (``planning.floor.coolant_loops``).

It takes floor behind the cabinets. ``behind_mm`` is how much, its depth and the gap to the
cabinet, and the search keeps that much behind every row (``rows.Spacing.behind_mm``), so that an
aisle is as wide between two doors as the rules ask it to be between two cabinets:

>>> door = rear_door_of(600, 2300)
>>> door.size_mm(), door.max_weight_kg, behind_mm()
((600, 2300, 331.91), 150, 427)

``stand_doors`` puts one behind every cabinet whose load has one (``RackLoad.rear_door_kw``).
``planning.floor.hall_services.serve`` calls it for ``rear_door`` of ``[power]``, and the guide
[Cool a planned hall with rear doors](https://www.ictdesign.dev/howto/rear-doors-and-coolant-loops/)
shows the result.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from ...precision import EPS, fmt
from ...spaces.cooling import rear_door
from ...spaces.hall import HallError
from ...spaces.rack_equipment import Equipment, equipment
from ...spaces.racks import rack_height
from ..power_cooling import Gear

if TYPE_CHECKING:
    from ...geometry.plan import Box
    from ...spaces.floor import Layout, PlacedRack
    from ..power_cooling import RackLoad

__all__ = ["KIND", "WEIGHT_SOURCE", "behind_mm", "rear_door_of", "stand_doors"]

KIND = "rear-door"  # of the door in rack_equipment.toml, and of the floor it takes
_MOST_KG = 150  # the stand-in, until the door is chosen
WEIGHT_SOURCE = ("Stand-in: the most a rear door and its spacer may weigh in OCP Open Rack V3 Meta "
                 "ORV3 Rack Specification, Rev 1.3, 12.11; take it from the maker's data "
                 "sheet")  # fmt: skip


def _sizes(size_mm: tuple[float, float] | None) -> tuple[float, float]:
    """The depth of a door and the gap in front of it."""
    if size_mm is None:
        known = rear_door()
        return known.depth_mm, known.gap_mm
    if size_mm[0] <= 0 or size_mm[1] < 0:
        raise HallError("rear_door_mm is a depth over 0 and a gap of 0 or more.")
    return size_mm


def behind_mm(size_mm: tuple[float, float] | None = None) -> int:
    """The floor a row with rear doors takes behind its cabinets, up to a whole millimeter.

    Parameters
    ----------
    size_mm
        The depth of a door and the gap to its cabinet; the library's by default.

    Returns
    -------
    int
        The two together.

    Raises
    ------
    HallError
        The depth isn't more than 0, or the gap is below 0.
    """
    return math.ceil(sum(_sizes(size_mm)) - EPS)


def rear_door_of(width_mm: float, height_mm: float, size_mm: tuple[float, float] | None = None,
                 weight_kg: float | None = None) -> Equipment:  # fmt: skip
    """The rear door for a cabinet: as wide and as high as that, so that all its air goes through.

    Parameters
    ----------
    width_mm, height_mm
        The cabinet's.
    size_mm
        The depth of the door and the gap to its cabinet; the library's by default.
    weight_kg
        What it weighs with its water. Left out, it has a stand-in, as ``max_weight_kg``.

    Returns
    -------
    Equipment
        The door.

    Raises
    ------
    HallError
        ``size_mm`` can't be.
    """
    deep, _ = _sizes(size_mm)
    item = equipment("rear-door-hx")
    wide, high = (fmt(v, "size_mm", False, places=0) for v in (width_mm, height_mm))
    return replace(item, slug=f"rear-door-{wide}x{high}",
                   name=f"Rear-door cooler for a cabinet {wide} mm wide", width_mm=width_mm,
                   height_mm=height_mm, depth_mm=deep,
                   source="The hall's file" if size_mm else item.source,
                   **({"weight_kg": weight_kg} if weight_kg else
                      {"max_weight_kg": _MOST_KG}))  # fmt: skip


def stand_doors(layout: Layout, load_of: Callable[[PlacedRack], RackLoad | None],
                size_mm: tuple[float, float] | None = None, weight_kg: float | None = None
                ) -> tuple[Gear, ...]:  # fmt: skip
    """A rear door behind every cabinet that has one.

    Parameters
    ----------
    layout
        The layout with its cabinets.
    load_of
        What a cabinet draws. It has a door when its ``rear_door_kw`` is over 0.
    size_mm, weight_kg
        As ``rear_door_of`` takes them.

    Returns
    -------
    tuple[Gear, ...]
        The doors, in the order of the cabinets, each named after its own.
    """
    _, gap = _sizes(size_mm)
    made: dict[tuple[float, float], Equipment] = {}
    out = []
    for p in layout.racks:
        load = load_of(p)
        if not load or not load.rear_door_kw:
            continue
        size = p.size_mm[0], rack_height(p.rack.rack_type).mm
        item = made.get(size) or made.setdefault(size, rear_door_of(*size, size_mm, weight_kg))
        out.append(Gear(f"{p.rack.name} rear door", item, p.space.name if p.space else "",
                        p.group.name if p.group else "", 0,
                        _behind(p, item.size_mm()[2], gap), 0.0))  # fmt: skip
    return tuple(out)


def _behind(p: PlacedRack, deep: float, gap: float) -> Box:
    """The floor of a door behind a cabinet."""
    x0, y0, x1, y1 = p.box_mm
    near, far = gap, gap + deep
    if p.facing == "south":  # y grows to the south, so its back is at the low side
        return (x0, y0 - far, x1, y0 - near)
    if p.facing == "north":
        return (x0, y1 + near, x1, y1 + far)
    if p.facing == "east":
        return (x0 - far, y0, x0 - near, y1)
    return (x1 + near, y0, x1 + far, y1)
