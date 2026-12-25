"""A room plan started from a room that is already drawn: one space of a ``Layout``, such as the
site ``ifc.site`` reads from an architect's model.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> from ictdesign.spaces.placing import place, to_text
>>> room = Space("telecommunications-room", "TR 1.01", rect(6000, 2000, 4000, 3000))
>>> site = Layout(Floor("Level 1", rect(0, 0, 12000, 9000), keepouts=[
...     Keepout("C2", rect(6000, 2000, 400, 400), "column"),
...     Keepout("D101", rect(8900, 5000, 914.4, 150), "door"),
...     Keepout("Duct 4", rect(6000, 3000, 4000, 500), "duct", 2600)]), [room])
>>> start = from_layout(site, "TR 1.01")
>>> print(to_text(start.plan))
room TR-1.01, 4000 mm x 3000 mm
door D101, south wall, 36 in, 185.6 mm from east wall, swings in, hinge east
box C2, 400 mm x 400 mm, facing south
  left 0 in from west wall
  rear 0 in from north wall
lock C2, because it is a column in the building's model

The columns and whatever else stands on the floor are boxes, locked, so racks are placed around
them. ``left_out`` says what the plan doesn't show, and ``to_verify`` what was assumed:

>>> start.left_out
('Duct 4 (duct) is 2600 mm above the floor.',)
>>> start.to_verify
('D101 is taken to swing in, with its hinges on the east side.',)

``origin_mm`` is the room's northwest corner in the layout, so a place in the plan is one in the
building too:

>>> start.origin_mm
(6000, 2000)

A wall of the room that is one of the layout's rated ``barriers`` (``ifc.fire`` reads them from
the model) is flagged with its rating.

A plan is a rectangle with north up, so a room of another shape, or one that stands at an angle,
is refused.
"""

import re
from dataclasses import dataclass, replace
from itertools import pairwise

from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, polygon_area
from .floor import Keepout, Layout, Space
from .placing import (
    EPS_MM,
    MAX_ITEMS,
    Door,
    Item,
    PlanError,
    RoomPlan,
    Statement,
    fmt,
    lock,
    rate,
)

__all__ = ["RoomStart", "from_layout"]

# How far outside the room's face a door's shape may start: the thickness of a heavy wall.
_WALL_MM = 400.0
# A door drawn open is as deep as it is wide, and a little more with its frame. One deeper than
# that for its width is in a wall that meets this one.
_DEEPEST = 1.5
_SIDES = (("west", 0, 0), ("east", 0, 2), ("north", 1, 1), ("south", 1, 3))


@dataclass(frozen=True, slots=True)
class RoomStart:
    """A room ``plan`` made from a space, the room's northwest corner in its layout
    (``origin_mm``), the space's id in the model it came from (``source_id``), what of the room
    is ``left_out`` of the plan, and what was assumed and is ``to_verify``."""

    plan: RoomPlan
    origin_mm: Point
    source_id: str = ""
    left_out: tuple[str, ...] = ()
    to_verify: tuple[str, ...] = ()


def from_layout(layout: Layout, space: str) -> RoomStart:
    """Start a room plan from one of a layout's spaces.

    Parameters
    ----------
    layout
        The layout, such as ``ifc.site.site_layout`` gives.
    space
        The space's name, or its ``source_id`` where a name is used twice.

    Returns
    -------
    RoomStart
        The plan, and where it is in the layout.

    Raises
    ------
    PlanError
        When there is no such space or more than one, or it isn't a rectangle square to the
        layout.
    """
    room = _space(layout, space)
    box = bounding_box(room.outline)
    if not _is_box(room.outline):
        raise PlanError(f"{room.name} is not a rectangle square to the building, and a room plan "
                        "is. Plan it as a layout instead.")  # fmt: skip
    width, depth = _mm(box[2] - box[0]), _mm(box[3] - box[1])
    names: set[str] = set()
    doors: list[Door] = []
    items: list[Item] = []
    why: dict[str, str] = {}
    left_out: list[str] = []
    to_verify: list[str] = []
    for k in layout.floor.keepouts:
        b = bounding_box(k.outline)
        said = f"{k.name} ({k.kind})"
        if k.kind == "door":
            door = _door(k, b, box)
            if door is not None:
                door = replace(door, name=_named(k.name, names))
                doors.append(door)
                to_verify.append(f"{door.name} is taken to swing in, with its hinges on the "
                                 f"{door.hinge} side.")  # fmt: skip
            elif boxes_overlap(b, box):
                left_out.append(f"{said} is not in one of the room's four walls.")
            continue
        cut = (max(b[0], box[0]), max(b[1], box[1]), min(b[2], box[2]), min(b[3], box[3]))
        if min(cut[2] - cut[0], cut[3] - cut[1]) <= EPS_MM:
            continue
        if not k.on_floor:
            left_out.append(
                f"{said} is {k.z_min_mm:.0f} mm above the floor."
                if k.z_min_mm > 0
                else f"{said} is below the floor."
            )
            continue
        if k.kind == "wall" and not _is_box(k.outline):
            # The box around an L or a ring of walls would fill the room.
            left_out.append(f"{said} is not one straight wall square to the room.")
            continue
        name = _named(k.name, names)
        items.append(_item(name, cut, box, width, depth))
        why[name] = f"it is a {k.kind} in the building's model"
    if len(items) > MAX_ITEMS:
        raise PlanError(f"{room.name} has {len(items)} things on its floor, and a room plan holds "
                        f"up to {MAX_ITEMS}.")  # fmt: skip
    if racks := [r.rack.name for r in layout.racks if boxes_overlap(r.box_mm, box)]:
        left_out.append(f"Racks that stand in the room already: {', '.join(racks)}.")
    plan = RoomPlan(_named(room.name, set()), width, depth, tuple(doors), tuple(items))
    for name, reason in why.items():
        plan = lock(plan, name, reason)
    for wall, (hours, name, along, whole) in _ratings(layout, box).items():
        plan = rate(plan, wall, hours, f"{_line(name)} in the building's model")
        if along < whole - _WALL_MM:
            to_verify.append(f"The {wall} wall is flagged {hours:g} h, but {name} is only "
                             f"{fmt(along)} of its {fmt(whole)}.")  # fmt: skip
    return RoomStart(replace(plan, revision=1), (box[0], box[1]), room.source_id,
                     tuple(left_out), tuple(to_verify))  # fmt: skip


def _space(layout: Layout, name: str) -> Space:
    found = [s for s in layout.spaces if name and name in (s.name, s.source_id)]
    if len(found) == 1:
        return found[0]
    if found:
        ids = ", ".join(s.source_id or "one without an id" for s in found)
        raise PlanError(f"There are {len(found)} spaces named “{name}”. Give the id of one: {ids}.")
    names = ", ".join(s.name for s in layout.spaces) or "none"
    raise PlanError(f"There is no space “{name}” in the layout; it has {names}.")


def _ratings(layout: Layout, room: Box) -> dict[str, tuple[float, str, float, float]]:
    """Each wall of the room that has a rated barrier along it: the longest rating there, the
    barrier's name, how much of the wall it is along, and the wall's length."""
    out: dict[str, tuple[float, str, float, float]] = {}
    for b in layout.barriers:
        if b.kind != "wall":
            continue
        for p, q in pairwise(b.points):
            for wall, axis, at in _SIDES:
                run = 1 - axis
                off = [v[axis] - room[at] for v in (p, q)]
                off = [-v for v in off] if at < 2 else off  # outward
                along = min(max(p[run], q[run]), room[run + 2]) - max(
                    min(p[run], q[run]), room[run]
                )
                if (-EPS_MM <= min(off) and max(off) <= _WALL_MM and along > _WALL_MM
                        and abs(off[0] - off[1]) <= 1.0):  # fmt: skip
                    new = (float(b.rating_h), b.name, along, room[run + 2] - room[run])
                    out[wall] = max(out.get(wall, new), new, key=lambda r: (r[0], r[2]))
    return out


def _line(text: str) -> str:
    """On one line, and without what would start a comment in a plan's text."""
    return " ".join(text.replace("#", " ").split())


def _mm(v: float) -> float:
    """Without the noise of a model's units and rotations."""
    return round(v, 3)


def _is_box(outline: tuple[Point, ...]) -> bool:
    x0, y0, x1, y1 = bounding_box(outline)
    whole = (x1 - x0) * (y1 - y0)
    # As if a sliver of EPS_MM along every side were missing.
    return whole - abs(polygon_area(outline)) <= EPS_MM * 2 * (x1 - x0 + y1 - y0)


def _named(name: str, taken: set[str]) -> str:
    """A name a plan can hold, and that nothing else in it has."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-._")[:36] or "Unnamed"
    out, n = base, 2
    while out in taken:
        out, n = f"{base}-{n}", n + 1
    taken.add(out)
    return out


def _door(k: Keepout, b: Box, room: Box) -> Door | None:
    """The door, in the wall of the room it is in."""
    found = []
    for wall, axis, at in _SIDES:
        along = 1 - axis
        inside = min(b[along + 2], room[along + 2]) - max(b[along], room[along])
        width = b[along + 2] - b[along]
        away = abs((b[axis] + b[axis + 2]) / 2 - room[at])
        gap = max(b[axis] - room[at], room[at] - b[axis + 2])
        # One that starts inside the room is in a partition, not in this wall.
        inner = b[axis] - room[at] if at < 2 else room[at] - b[axis + 2]
        through = b[axis + 2] - b[axis]
        if gap <= _WALL_MM + EPS_MM and inner <= EPS_MM and inside > width / 2 and (
                through <= width * _DEEPEST):  # fmt: skip
            found.append((away, wall, along, width))
    if not found:
        return None
    _, wall, along, width = min(found)
    low, high = b[along] - room[along], room[along + 2] - b[along + 2]
    corner = (("west", "east"), ("north", "south"))[along][0 if low <= high else 1]
    return Door(k.name, wall, _mm(width), _mm(max(0.0, min(low, high))), corner, "in", corner)


def _item(name: str, b: Box, room: Box, width: float, depth: float) -> Item:
    """What stands at ``b`` as a box, each way from the nearer wall."""
    x, y = _mm(b[0] - room[0]), _mm(b[1] - room[1])
    w, d = _mm(b[2] - b[0]), _mm(b[3] - b[1])
    right, below = _mm(width - x - w), _mm(depth - y - d)
    return Item(name, "box", "", w, d, "south", "", (
        Statement("left", "west wall", "", x) if x <= right
        else Statement("right", "east wall", "", right),
        Statement("rear", "north wall", "", y) if y <= below
        else Statement("front", "south wall", "", below)))  # fmt: skip
