"""One room of a floor as a layout of its own: what ``Layout.crop`` keeps.

A model of a whole building holds many rooms, and a data hall is planned one at a time.
``crop_layout`` takes the building's ``Layout`` (from ``ifc.site``, or drawn here) and one of its
spaces, and gives a new ``Layout`` whose floor is that room. Everything stays where it is in the
building, so layouts of two halls line up when they are drawn or exported together.

Kept are the room and the spaces inside it, and what touches it:

* columns, shafts, equipment and everything overhead that reach into the room;
* the walls around it (within ``WALL_GAP_MM`` of it, since a room is often drawn a little
  short of its walls);
* the doors in those walls: along an edge of the room, no more than ``DOOR_GAP_MM`` (a thick
  wall) outside it. A door between two rooms belongs to both;
* the racks that stand in it, and the pathways that run into it, whole.

Each is found by its bounding box. The building's layout is not changed, and the new one shares
no racks, spaces or lists with it.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> halls = [Space("computer-room", f"Hall {n + 1}", rect(n * 9200, 0, 9000, 6000)) for n in (0, 1)]
>>> between = Keepout("D3", rect(9000, 2000, 200, 1200), "door")
>>> column = Keepout("C1", rect(3000, 3000, 400, 400), "column")
>>> building = Layout(Floor("Level 1", rect(0, 0, 18200, 6000), [between, column]), halls)
>>> [k.name for k in building.crop("Hall 1").floor.keepouts]
['D3', 'C1']
>>> hall = building.crop("Hall 2")
>>> hall.floor.bounds, [k.name for k in hall.floor.keepouts]
((9200, 0, 18200, 6000), ['D3'])
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import fields, replace
from itertools import pairwise

from ..geometry.plan import (
    Box,
    Point,
    bounding_box,
    box_inside,
    clip_to_box,
    grow_box,
    inside,
    polygon_area,
)
from .building_joints import clip_joints
from .floor import Keepout, Layout, LayoutError, PlacedRack, Space

__all__ = ["DOOR_GAP_MM", "WALL_GAP_MM", "crop_layout"]

WALL_GAP_MM = 50.0
"""How far outside a room a wall may start and still be its wall."""
DOOR_GAP_MM = 300.0
"""How far outside a room a door may stand and still be in its wall: a door is often set toward
the far face."""

_KEPT = ("floor", "spaces", "racks", "pathways", "name", "perforated")
_SETTINGS = ("power_separation_mm", "heights", "profile", "basis", "turned_deg")
_ORIGIN = ("building", "mirrored_from")


def _reaches(room: Sequence[Point], box: Box) -> bool:
    """Whether a box covers any of the room, not only touches its edge."""
    part = clip_to_box(room, box)
    return len(part) > 2 and polygon_area(part) > 1.0  # mm2


def _in_wall(room: Sequence[Point], box: Box) -> bool:
    """Whether a door's box lies along an edge of the room, within a wall's thickness of it."""
    corners = [(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    for (x0, y0), (x1, y1) in pairwise((*room, room[0])):
        n = math.hypot(x1 - x0, y1 - y0)
        if not n:
            continue
        ux, uy = (x1 - x0) / n, (y1 - y0) / n
        along = [(x - x0) * ux + (y - y0) * uy for x, y in corners]
        off = [(y - y0) * ux - (x - x0) * uy for x, y in corners]
        a, b = min(along), max(along)
        if b - a <= max(off) - min(off):
            continue  # it stands across this edge: a door in another wall
        gap = max(min(off), -max(off), 0.0)
        if gap <= DOOR_GAP_MM and min(b, n) - max(a, 0.0) >= (b - a) / 2:
            return True
    return False


def _touches(room: Sequence[Point], k: Keepout) -> bool:
    box = bounding_box(k.outline)
    if k.kind == "wall":
        return _reaches(room, grow_box(box, WALL_GAP_MM))
    return _reaches(room, box) or (k.kind == "door" and _in_wall(room, box))


def _find(layout: Layout, name: str) -> Space:
    found = [s for s in layout.spaces if name in (s.name, s.source_id)]
    if len(found) == 1:
        return found[0]
    if found:
        ids = ", ".join(s.source_id or "no source_id" for s in found)
        raise LayoutError(f"{len(found)} spaces are named “{name}”. Pass the Space itself, or "
                          f"its source_id: {ids}.")  # fmt: skip
    names = ", ".join(sorted({s.name for s in layout.spaces}))
    raise LayoutError(f"No space is named “{name}”. " + (
        f"The layout has {names}." if names else
        "The layout has no spaces: pass the room's outline instead."))  # fmt: skip


def crop_layout(layout: Layout, space: str | Space | Sequence[Point], *,
                name: str = "") -> Layout:  # fmt: skip
    """One room of a layout as a layout of its own: see the module's description.

    Parameters
    ----------
    layout
        The floor of the building.
    space
        The room: a space's name or ``source_id``, the ``Space`` itself, or an outline in plan
        coordinates where the model has no spaces.
    name
        The new layout's name; the room's own when empty.

    Returns
    -------
    Layout
        The room, in the building's coordinates.

    Raises
    ------
    LayoutError
        No space has that name or several do, the outline has fewer than three points, or the
        layout holds what a crop can't divide (outlets, devices, containment and so on).
    """
    held = [f.name for f in fields(layout)
            if f.name not in _KEPT + _SETTINGS + _ORIGIN and getattr(layout, f.name)]  # fmt: skip
    if held:
        raise LayoutError(f"A crop keeps the room, its racks and its pathways, but this layout "
                          f"also holds {', '.join(held)}. Crop the building before they are "
                          "added.")  # fmt: skip
    room = _find(layout, space) if isinstance(space, str) else space
    if isinstance(room, Space):
        outline, title, ceiling = room.outline, room.name, layout.ceiling(room)
    else:
        outline, title, ceiling = tuple(room), name or "Room", layout.floor.ceiling_mm
        if len(outline) < 3:
            raise LayoutError("A room's outline needs at least three points.")
    kept = [s for s in layout.spaces if s is room or (
        s.outline and box_inside(bounding_box(s.outline), outline))]  # fmt: skip
    copies = {id(s): replace(s) for s in kept}
    for s in copies.values():
        s.parent = copies.get(id(s.parent))
        s.served_by = copies.get(id(s.served_by), s.served_by)

    def stands(p: PlacedRack) -> bool:
        x0, y0, x1, y1 = p.box_mm
        return inside(((x0 + x1) / 2, (y0 + y1) / 2), outline)

    keepouts = [k for k in layout.floor.keepouts if _touches(outline, k)]
    floor = replace(layout.floor, name=title, outline=outline, keepouts=keepouts,
                    ceiling_mm=ceiling, joints=clip_joints(layout.floor.joints, outline)
                    )  # fmt: skip
    building = layout.building
    if building and isinstance(room, Space):
        building = replace(building, room=room.name, room_id=room.source_id.removeprefix("ifc:"))
    return Layout(
        floor,
        list(copies.values()),
        [replace(p, space=copies.get(id(p.space))) for p in layout.racks if stands(p)],
        [w for w in layout.pathways if any(_reaches(outline, b) for b in w.boxes())],
        name=name or title,
        perforated=[p for p in layout.perforated if inside(p, outline)],
        building=building,
        **{k: getattr(layout, k) for k in _SETTINGS},
    )
