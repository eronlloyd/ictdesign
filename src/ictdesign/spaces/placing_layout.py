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

The building's floor tiles come along with their names, so a rack can be lined up with ``tile AC
west`` in the plan as in the building.

A wall of the room that is one of the layout's rated ``barriers`` (``ifc.fire`` reads them from
the model) is flagged with its rating.

A plan is a rectangle with north up, so a room of another shape, or one that stands at an angle,
is refused.

``to_layout`` goes back: the racks, panels and boxes you placed stand in the layout, where sheets,
IFC and routing find them. The building's own elements are not touched:

>>> from ictdesign.spaces.placing import add
>>> plan = add(start.plan, "rack R1, generic-2-post-45u, facing south",
...            ["left 6 in from C2 right", "rear 24 in from north wall"])
>>> handed = to_layout(plan, start, site)
>>> [(p.rack.name, p.x_mm, p.y_mm, p.space.name) for p in handed.layout.racks]
[('R1', 6552.4, 2609.6, 'TR 1.01')]

Change the plan and hand it over again, with the layout it gave: what stands there already is moved
and keeps its devices, and what the plan no longer has is taken out.

``next_issue`` carries the plan to a newer issue of the building. What was placed from a column
follows it, and ``comparison`` says what moved and what no longer fits:

>>> newer = Layout(Floor("Level 1", rect(0, 0, 12000, 9000), keepouts=[
...     Keepout("C2", rect(6000, 2000, 400, 400), "column"),
...     Keepout("C3", rect(6800, 2900, 400, 400), "column"),
...     Keepout("D101", rect(8900, 5000, 914.4, 150), "door")]), [room])
>>> issue = next_issue(plan, start, newer)
>>> [c.message for c in issue.comparison.changes if c.kind == "added"]
['C3 is added: left 800 mm from west wall and rear 900 mm from north wall.']
>>> [p.message for p in issue.comparison.new]
['C3 overlaps R1.']
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import ceil

from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, polygon_area
from .floor import Grid, Keepout, Layout, PlacedRack, Space
from .placing import (
    _LEAST_TILE_MM,
    EPS_MM,
    MAX_ITEMS,
    NEC,
    Comparison,
    Door,
    Item,
    PlanError,
    RoomPlan,
    Statement,
    Tiles,
    _clearance,
    _free_name,
    _shift,
    _valid,
    _zones,
    compare,
    fmt,
    lock,
    positions,
    rate,
    remove,
    unlock,
)
from .placing import (
    _named as _renamed_to,
)
from .racks import Rack, rack_type

__all__ = ["RoomIssue", "RoomPlaced", "RoomStart", "from_layout", "next_issue", "to_layout"]

_OURS = "room-plan:"  # starts the source_id of what came from a room plan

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
    is ``left_out`` of the plan, and what was assumed and is ``to_verify``. ``space`` is the
    space's name in the layout, and ``source_ids`` the id of each item and door that has one, by its
    name in the plan."""

    plan: RoomPlan
    origin_mm: Point
    source_id: str = ""
    left_out: tuple[str, ...] = ()
    to_verify: tuple[str, ...] = ()
    space: str = field(default="", kw_only=True)
    source_ids: tuple[tuple[str, str], ...] = field(default=(), kw_only=True)


@dataclass(frozen=True, slots=True)
class RoomPlaced:
    """A ``layout`` with a room plan's racks, panels and boxes in it: the names that are ``new``
    there, those it ``kept`` from the last time and put where the plan has them now, those
    ``taken_out`` because the plan no longer has them, what of the plan is ``left_out``, and what
    was assumed and is ``to_verify``."""

    layout: Layout
    new: tuple[str, ...] = ()
    kept: tuple[str, ...] = ()
    taken_out: tuple[str, ...] = ()
    left_out: tuple[str, ...] = ()
    to_verify: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RoomIssue:
    """A room plan carried to a newer issue of its building: the room as it is now (``start``), the
    ``plan`` in it, and the ``comparison`` with the plan as it was, whose ``new`` problems are what
    no longer fits. ``notes`` say what the comparison can't, such as a room that is elsewhere."""

    start: RoomStart
    plan: RoomPlan
    comparison: Comparison
    notes: tuple[str, ...] = ()

    @property
    def fits(self) -> bool:
        """Whether the newer issue brings no new problem."""
        return not self.comparison.new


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
    ids: list[tuple[str, str]] = []
    planned = [p.rack.name for p in layout.racks
               if p.source_id.startswith(_OURS) and boxes_overlap(p.box_mm, box)]  # fmt: skip
    for k in layout.floor.keepouts:
        if k.source_id.startswith(_OURS):
            if k.kind != "working-space" and boxes_overlap(bounding_box(k.outline), box):
                planned.append(k.name)
            continue
        b = bounding_box(k.outline)
        said = f"{k.name} ({k.kind})"
        if k.kind == "door":
            door = _door(k, b, box)
            if door is not None:
                door = replace(door, name=_named(k.name, names))
                doors.append(door)
                ids.append((door.name, k.source_id))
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
        ids.append((name, k.source_id))
        why[name] = f"it is a {k.kind} in the building's model"
    if len(items) > MAX_ITEMS:
        raise PlanError(f"{room.name} has {len(items)} things on its floor, and a room plan holds "
                        f"up to {MAX_ITEMS}.")  # fmt: skip
    if planned:
        left_out.append(f"Placed from a room plan already: {', '.join(planned)}. Go on with that "
                        "plan to change them.")  # fmt: skip
    others = [p for p in layout.racks if not p.source_id.startswith(_OURS)]
    if racks := [p.rack.name for p in others if boxes_overlap(p.box_mm, box)]:
        left_out.append(f"Racks that stand in the room already: {', '.join(racks)}.")
    tiles, missing = _tiles(layout, box)
    left_out += missing
    plan = RoomPlan(_named(room.name, set()), width, depth, tuple(doors), tuple(items),
                    tiles=tiles)  # fmt: skip
    for name, reason in why.items():
        plan = lock(plan, name, reason)
    for wall, (hours, name, along, whole) in _ratings(layout, box).items():
        plan = rate(plan, wall, hours, f"{_line(name)} in the building's model")
        if along < whole - _WALL_MM:
            to_verify.append(f"The {wall} wall is flagged {hours:g} h, but {name} is only "
                             f"{fmt(along)} of its {fmt(whole)}.")  # fmt: skip
    return RoomStart(replace(plan, revision=1), (box[0], box[1]), room.source_id,
                     tuple(left_out), tuple(to_verify), space=room.name,
                     source_ids=tuple((n, i) for n, i in ids if i))  # fmt: skip


def _tiles(layout: Layout, box: Box) -> tuple[Tiles | None, list[str]]:
    """The building's floor tiles as the room has them, with the names they have in the building,
    from the first whole one; or why it has none."""
    grid = layout.floor.tiles
    if grid is None:
        return None, []
    if type(grid) is not Grid:  # a hall's tiles, named by their row and a number across
        return None, [f"{grid.name} are not named by column and row, such as AC05."]
    i, j = (max(ceil((box[k] - grid.origin_mm[k] - EPS_MM) / pitch), least) for k, pitch, least in (
        (0, grid.pitch_mm, -grid.first), (1, grid.py, 0)))  # fmt: skip
    x, y = (_mm(grid.origin_mm[k] + n * pitch - box[k]) for k, n, pitch in (
        (0, i, grid.pitch_mm), (1, j, grid.py)))  # fmt: skip
    if x > box[2] - box[0] or y > box[3] - box[1]:
        return None, [f"{grid.name}: no tile of them starts in the room."]
    if j > 998 or min(grid.pitch_mm, grid.py) < _LEAST_TILE_MM:
        return None, [f"{grid.name} can't be a room plan's tiles."]
    return Tiles(_mm(grid.pitch_mm), _mm(grid.py), grid.tile_name(i, j), x, y), []


def to_layout(plan: RoomPlan, start: RoomStart, layout: Layout, *,
              racks: Iterable[Rack | PlacedRack] = (),
              heights_mm: Mapping[str, float] | None = None) -> RoomPlaced:  # fmt: skip
    """Put what was placed in a room plan back in the layout that the room came from.

    A rack is a ``PlacedRack`` in the room's space. A panel is an ``electrical`` keepout, with its
    NEC working space as another, and any other box an ``equipment`` keepout. Rules, guides, locks
    and reasons stay with the plan.

    Parameters
    ----------
    plan
        The room plan.
    start
        What it was started from, which says where the room is and what in it is the building's.
    layout
        The layout to put it in: the one the room came from, or the one this gave the last time.
        It is not changed.
    racks
        The racks as they are fitted out, matched to the plan's by name. A ``PlacedRack`` gives its
        group, role, status, tenant and tags too. A rack that isn't given is the one placed the last
        time, or an empty one of its type.
    heights_mm
        The heights of panels and boxes, by name. A plan has none, and one not given reaches the
        ceiling.

    Returns
    -------
    RoomPlaced
        The layout, and what became of each thing in the plan.

    Raises
    ------
    PlanError
        The layout doesn't have the room where the plan has it, or a rack given is of another
        type than the plan's.
    """
    out = layout.copy()
    space = _space(out, start.source_id or start.space)
    here = from_layout(layout, start.source_id or start.space)
    size, was = ((p.width_mm, p.depth_mm) for p in (here.plan, start.plan))
    if any(abs(a - b) > 1.0 for a, b in zip((*here.origin_mm, *size), (*start.origin_mm, *was),
                                            strict=True)):  # fmt: skip
        raise PlanError(f"{space.name} is not where the plan has it, or not the same size. Take "
                        "the plan to this layout with next_issue first.")  # fmt: skip
    boxes, (ox, oy) = positions(plan), start.origin_mm
    given = {(r.rack if isinstance(r, PlacedRack) else r).name: r for r in racks}
    heights = dict(heights_mm or {})
    theirs = {i.name for i in start.plan.items}
    left_out = _not_ours(plan, start, boxes)
    to_verify: list[str] = []
    tag = f"{_OURS}{start.source_id or start.space}/"
    had = {p.source_id: p for p in out.racks if p.source_id.startswith(tag)}
    things = [k for k in out.floor.keepouts if k.source_id.startswith(tag)]
    before = {p.rack.name for p in had.values()} | {
        k.name for k in things if k.kind != "working-space"}  # fmt: skip
    placed: dict[str, PlacedRack] = {}
    keepouts: list[Keepout] = []
    for it in plan.items:
        if it.name in theirs:
            continue
        x0, y0, x1, y1 = boxes[it.name]
        key = tag + it.name
        if it.kind == "rack":
            placed[key] = _rack(it, given.get(it.name) or had.get(key), _mm(x0 + ox), _mm(y0 + oy),
                                space, key)  # fmt: skip
            continue
        if it.name not in heights:
            to_verify.append(f"{it.name} has no height in the plan and is taken to reach the "
                             "ceiling.")  # fmt: skip
        keepouts.append(Keepout(it.name, _outline((x0, y0, x1, y1), ox, oy),
                                "electrical" if it.kind == "panel" else "equipment", 0.0,
                                heights.get(it.name), key))  # fmt: skip
        need = _clearance(it)
        if need.slug.startswith(NEC):
            keepouts += [Keepout(f"{it.name} working space", _outline(zone, ox, oy),
                                 "working-space", 0.0, need.height_mm or None,
                                 f"{key}/working-space")
                         for _, zone in _zones(it, boxes[it.name])]  # fmt: skip
        elif it.clearance:
            left_out.append(f"{it.name}'s clearance, {it.clearance}, is checked in the plan only.")
    unused = [n for n in given if n not in {i.name for i in plan.items if i.kind == "rack"}]
    left_out += [f"{n} is not a rack in the plan." for n in unused if n]
    # A rack keeps its place in the list, which an unnamed one is known by.
    out.racks[:] = [placed.pop(p.source_id) if p.source_id in placed else p for p in out.racks
                    if p.source_id in placed or p.source_id not in had]  # fmt: skip
    out.racks += placed.values()
    out.floor.keepouts[:] = [k for k in out.floor.keepouts if not k.source_id.startswith(tag)]
    out.floor.keepouts += keepouts
    ours = [i.name for i in plan.items if i.name not in theirs]
    return RoomPlaced(out, tuple(n for n in ours if n not in before),
                      tuple(n for n in ours if n in before), tuple(sorted(before.difference(ours))),
                      tuple(left_out), tuple(to_verify))  # fmt: skip


def next_issue(plan: RoomPlan, start: RoomStart, layout: Layout, *, space: str = "") -> RoomIssue:
    """Carry a room plan to a newer issue of its building, and say what it does to the plan.

    The room's size, doors, columns and wall ratings are the newer issue's. What you placed keeps
    its statements: from a wall or a column that moved, it moves along. What was placed from
    something the architect took out stays where it was, placed from the walls. A door's swing and
    hinge that you corrected stay corrected.

    Parameters
    ----------
    plan
        The room plan.
    start
        What it was started from, in the last issue.
    layout
        The newer issue, such as ``ifc.site.site_from_ifc`` gives.
    space
        The room's name there, when neither its id nor its name is the same any more.

    Returns
    -------
    RoomIssue
        The plan in the room as it is now, and what changed. Its ``start`` is the one to go on
        from, with ``to_layout`` and with the issue after it.

    Raises
    ------
    PlanError
        The newer issue has no such room, its room can't be a room plan (``from_layout``), or a
        guide or a tile something is placed from would be outside it.
    """
    known = {s.source_id for s in layout.spaces if s.source_id}
    new = from_layout(layout, space or (
        start.source_id if start.source_id in known else start.space))  # fmt: skip
    theirs = {i.name for i in start.plan.items}
    mine = {i.name for i in plan.items if i.name not in theirs} | {g.name for g in plan.guides}
    # Something the architect added may have a name that is taken here.
    taken = mine | {i.name for i in new.plan.items} | {d.name for d in new.plan.doors}
    names = {}
    for n in [i.name for i in new.plan.items] + [d.name for d in new.plan.doors]:
        if n in mine:
            names[n] = _free_name(f"{n}-1", taken)
            taken.add(names[n])
    new = replace(new, plan=_renamed_to(new.plan, names),
                  source_ids=tuple((names.get(n, n), i) for n, i in new.source_ids))  # fmt: skip

    there = {i: n for n, i in new.source_ids}
    now = {i.name for i in new.plan.items} | {d.name for d in new.plan.doors}
    ids = dict(start.source_ids)
    called = {}  # the building's things, by what the plan calls them, to what they are called now
    for n in [*theirs, *(d.name for d in start.plan.doors)]:
        if (new_name := there.get(ids.get(n, ""))) is not None:
            called[n] = new_name
    found = set(called.values())
    called |= {n: n for n in [*theirs, *(d.name for d in start.plan.doors)]
               if n not in called and n in now and n not in found}  # fmt: skip

    after = plan
    for i in plan.items:
        if i.name in theirs and i.name not in called:
            if any(k.name == i.name for k in after.locks):
                after = unlock(after, i.name)
            after = remove(after, i.name)
    after = _renamed_to(after, called)
    ours = {called.get(n, n) for n in theirs}
    corrected = {called.get(d.name, d.name): d for d in plan.doors if d not in start.plan.doors}
    rated = {f.wall for f in new.plan.fire_ratings}
    after = _valid(replace(
        after, name=new.plan.name if plan.name == start.plan.name else plan.name,
        width_mm=new.plan.width_mm, depth_mm=new.plan.depth_mm,
        doors=tuple(_hung(d, corrected.get(d.name)) for d in new.plan.doors),
        items=(*new.plan.items, *(i for i in after.items if i.name not in ours)),
        locks=(*new.plan.locks, *(k for k in after.locks if k.name not in ours)),
        tiles=new.plan.tiles or plan.tiles,
        fire_ratings=(*new.plan.fire_ratings, *(
            f for f in plan.fire_ratings
            if f not in start.plan.fire_ratings and f.wall not in rated)),
        revision=plan.revision + 1))  # fmt: skip
    notes = []
    dx, dy = (b - a for a, b in zip(start.origin_mm, new.origin_mm, strict=True))
    if by := _shift(dx if abs(dx) > 1.0 else 0.0, dy if abs(dy) > 1.0 else 0.0):
        notes.append(f"The room's northwest corner is {by} of where it was in the building, "
                     "and the plan goes with it.")  # fmt: skip
    notes += [f"{names[n]} is {n} in the building's model. The plan has a {n} of its own."
              for n in names]  # fmt: skip
    return RoomIssue(new, after, compare(plan, after), tuple(notes))


def _hung(door: Door, corrected: Door | None) -> Door:
    """A door of the newer issue, swinging as someone said the last one does."""
    if corrected is None or corrected.wall != door.wall:
        return door
    return replace(door, swing=corrected.swing, hinge=corrected.hinge)


def _not_ours(plan: RoomPlan, start: RoomStart, boxes: dict[str, Box]) -> list[str]:
    """What the plan changed of the building, which a layout of our own can't."""
    out = []
    was = positions(start.plan)
    for i in start.plan.items:
        if i.name not in boxes:
            out.append(f"{i.name} is taken out of the plan. It is the building's, so it stays.")
        elif any(abs(a - b) > 1.0 for a, b in zip(was[i.name], boxes[i.name], strict=True)):
            out.append(f"{i.name} is elsewhere in the plan. It is the building's, so it stays "
                       "where it was.")  # fmt: skip
    if plan.doors != start.plan.doors:
        out.append("The plan's doors are different. They are the building's, so they stay as they "
                   "were.")  # fmt: skip
    if plan.tiles != start.plan.tiles:
        out.append("The plan's floor tiles are different. The layout keeps the ones it has.")
    if (plan.width_mm, plan.depth_mm) != (start.plan.width_mm, start.plan.depth_mm):
        out.append("The plan's room is another size. Its walls are the building's, so they stay.")
    return out


def _rack(it: Item, known: Rack | PlacedRack | None, x: float, y: float, space: Space,
          key: str) -> PlacedRack:  # fmt: skip
    """A rack of the plan as it stands in the layout, fitted out as ``known``."""
    rack = known.rack if isinstance(known, PlacedRack) else known
    if rack is None:
        rack = Rack(rack_type(it.rack_type), name=it.name)
    elif rack.rack_type.slug != it.rack_type:
        kind = rack.rack_type.slug or rack.rack_type.model
        raise PlanError(f"{it.name} is a {it.rack_type} in the plan, and the rack given or placed "
                        f"before is a {kind}. Give a rack of the plan's type.")  # fmt: skip
    need = _clearance(it) if it.clearance else None
    if isinstance(known, PlacedRack):
        return replace(known, x_mm=x, y_mm=y, facing=it.facing, space=space, clearance=need,
                       source_id=key)  # fmt: skip
    return PlacedRack(rack, x, y, it.facing, space=space, clearance=need, source_id=key)


def _outline(b: Box, ox: float, oy: float) -> tuple[Point, ...]:
    x0, y0, x1, y1 = _mm(b[0] + ox), _mm(b[1] + oy), _mm(b[2] + ox), _mm(b[3] + oy)
    return (x0, y0), (x1, y0), (x1, y1), (x0, y1)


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
