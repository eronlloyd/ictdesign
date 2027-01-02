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

A room of any shape comes with its corners and numbered walls, as long as two of its walls are
square to each other. One that stands at an angle to the building is turned until they run up and
across the plan, by no more than 45 degrees, so its north wall is the one that faces nearest to
north. ``turned_deg`` says how far, and ``in_building`` gives a place in the plan as the building
has it:

>>> wing = Space("telecommunications-room", "TR 2", ((3000, 1000), (6464.102, 3000),
...                                                   (4964.102, 5598.076), (1500, 3598.076)))
>>> angled = from_layout(Layout(Floor("Level 1", rect(0, 0, 9000, 7000)), [wing]), "TR 2")
>>> print(to_text(angled.plan))
room TR-2, 4000 mm x 3000 mm
>>> angled.turned_deg, angled.in_building((4000, 0))
(-30.0, (6464.102, 3000.0))

``to_layout`` gives the building's floor turned as far, for a rack in a layout faces one of four
ways. ``ifc.beside`` writes it at the angle it has in the building.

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
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import ceil, hypot

from ..geometry.plan import (
    Box,
    Point,
    bounding_box,
    boxes_overlap,
    polygon_area,
    polygons_overlap,
    rect,
    signed_area,
)
from ..lines import next_name
from .floor import Grid, Keepout, Layout, LayoutError, Pathway, PlacedRack, Space
from .floor_turn import SQUARE_MM, square_turn, turned, turned_point
from .placing import (
    _LEAST_TILE_MM,
    _WALL,
    COMPASS,
    EPS_MM,
    MAX_ITEMS,
    NEC,
    Comparison,
    Door,
    Guide,
    Item,
    PlanError,
    RoomPlan,
    Rule,
    Statement,
    Tiles,
    _cap,
    _clearance,
    _from_wall,
    _from_walls,
    _guide_at,
    _runs,
    _shift,
    _square,
    _the_wall,
    _to_walls,
    _valid,
    _wall_name,
    _wall_read,
    _wall_said,
    _walls,
    _walls_named,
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
from .walls import Wall

__all__ = ["RoomIssue", "RoomPlaced", "RoomStart", "from_layout", "next_issue", "to_layout"]

_OURS = "room-plan:"  # starts the source_id of what came from a room plan

# How far outside the room's face a door's shape may start: the thickness of a heavy wall.
_WALL_MM = 400.0
# A door drawn open is as deep as it is wide, and a little more with its frame. One deeper than
# that for its width is in a wall that meets this one.
_DEEPEST = 1.5
_SAME_DEG = 0.01  # a room turned less than this between two issues is where it was
_SAME_WAY = 0.99  # walls that face the same way, within about 8 degrees


@dataclass(frozen=True, slots=True)
class RoomStart:
    """A room ``plan`` made from a space, the room's northwest corner in its layout
    (``origin_mm``), the space's id in the model it came from (``source_id``), what of the room
    is ``left_out`` of the plan, and what was assumed and is ``to_verify``. ``space`` is the
    space's name in the layout, and ``source_ids`` the id of each item and door that has one, by its
    name in the plan. For a room at an angle to its building, ``turned_deg`` is how far the building
    is turned to make it square, clockwise, and ``origin_mm`` is the corner once it is."""

    plan: RoomPlan
    origin_mm: Point
    source_id: str = ""
    left_out: tuple[str, ...] = ()
    to_verify: tuple[str, ...] = ()
    space: str = field(default="", kw_only=True)
    source_ids: tuple[tuple[str, str], ...] = field(default=(), kw_only=True)
    turned_deg: float = field(default=0.0, kw_only=True)

    def in_building(self, p: Point) -> Point:
        """Where a place in the plan is in the building, as its model has it.

        Parameters
        ----------
        p
            The place, in mm from the room's northwest corner: right, then down the plan.

        Returns
        -------
        Point
            The place in the building's own coordinates, in mm.
        """
        x, y = p[0] + self.origin_mm[0], p[1] + self.origin_mm[1]
        return turned_point((x, y), -self.turned_deg) if self.turned_deg else (x, y)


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
        When there is no such space or more than one, or no two of its walls are square to each
        other.
    """
    return _start(layout, space, 0.0)


def _start(layout: Layout, space: str, near_deg: float) -> RoomStart:
    """``from_layout``, with the building turned as near as can be to ``near_deg``, for a room
    whose plan is turned that far already."""
    room = _space(layout, space)
    by = square_turn(room.outline, near_deg - layout.turned_deg)
    if by is None:
        raise PlanError(f"{room.name} has no two walls square to each other, and a room plan "
                        "measures from such walls. Plan it as a layout instead.")  # fmt: skip
    racks = [p for p in layout.racks if _in(p.box_mm, room)]
    crossing = [w for w in layout.pathways if any(_in(b, room) for b in w.boxes())]
    grid = layout.floor.tiles
    if by:
        nth = next(n for n, s in enumerate(layout.spaces) if s is room)
        layout, _ = turned(_building(layout), by)
        room = layout.spaces[nth]
    room = replace(room, outline=_squared(room.outline))
    slack = SQUARE_MM if layout.turned_deg else EPS_MM
    box = bounding_box(room.outline)
    width, depth = _mm(box[2] - box[0]), _mm(box[3] - box[1])
    corners = () if _is_box(room.outline) else _corners(room.outline, box)
    bare = RoomPlan(_named(room.name, set()), width, depth, outline=corners)
    names: set[str] = set()
    doors: list[Door] = []
    items: list[Item] = []
    why: dict[str, str] = {}
    left_out: list[str] = []
    to_verify: list[str] = []
    ids: list[tuple[str, str]] = []
    planned = [p.rack.name for p in racks if p.source_id.startswith(_OURS)]
    for k in layout.floor.keepouts:
        if k.source_id.startswith(_OURS):
            if k.kind != "working-space" and _in(bounding_box(k.outline), room):
                planned.append(k.name)
            continue
        b = bounding_box(k.outline)
        said = f"{k.name} ({k.kind})"
        if k.kind == "door":
            door = _door(k, bare, box)
            if door is not None:
                door = replace(door, name=_named(k.name, names))
                doors.append(door)
                ids.append((door.name, k.source_id))
                to_verify.append(f"{door.name} is taken to swing in, with its hinges on the "
                                 f"{door.hinge} side.")  # fmt: skip
            elif _in(b, room):
                left_out.append(f"{said} is not in one of the room's walls.")
            continue
        cut = (max(b[0], box[0]), max(b[1], box[1]), min(b[2], box[2]), min(b[3], box[3]))
        if min(cut[2] - cut[0], cut[3] - cut[1]) <= EPS_MM or not _in(cut, room):
            continue
        if not k.on_floor:
            left_out.append(
                f"{said} is {k.z_min_mm:.0f} mm above the floor."
                if k.z_min_mm > 0
                else f"{said} is below the floor."
            )
            continue
        if k.kind == "wall" and not _is_box(k.outline, slack):
            # The box around an L or a ring of walls would fill the room.
            left_out.append(f"{said} is not one straight wall square to the room.")
            continue
        name = _named(k.name, names)
        if len(k.outline) == 4 and not _is_box(k.outline, slack):
            to_verify.append(f"{name} stands at an angle to the room, and is taken as the box "
                             "around it.")  # fmt: skip
        items.append(_item(name, cut, box, bare))
        ids.append((name, k.source_id))
        why[name] = f"it is a {k.kind} in the building's model"
    if len(items) > MAX_ITEMS:
        raise PlanError(f"{room.name} has {len(items)} things on its floor, and a room plan holds "
                        f"up to {MAX_ITEMS}.")  # fmt: skip
    planned += [w.name for w in crossing if w.source_id.startswith(_OURS)]
    if planned:
        left_out.append(f"Placed from a room plan already: {', '.join(planned)}. Go on with that "
                        "plan to change them.")  # fmt: skip
    if others := [p.rack.name for p in racks if not p.source_id.startswith(_OURS)]:
        left_out.append(f"Racks that stand in the room already: {', '.join(others)}.")
    if runs := [w.name for w in crossing if not w.source_id.startswith(_OURS)]:
        left_out.append(f"Pathways that cross the room already: {', '.join(runs)}.")
    tiles, missing = _tiles(layout, box)
    left_out += missing
    if by and grid is not None:
        left_out.append(f"{grid.name} stand at an angle to the room.")
    plan = replace(bare, doors=tuple(doors), items=tuple(items), tiles=tiles)
    for name, reason in why.items():
        plan = lock(plan, name, reason)
    for wall, (hours, name, along, whole) in _ratings(layout, bare, box).items():
        plan = rate(plan, wall, hours, f"{_line(name)} in the building's model")
        if along < whole - _WALL_MM:
            to_verify.append(f"{_cap(_the_wall(wall))} is flagged {hours:g} h, but {name} is only "
                             f"{fmt(along)} of its {fmt(whole)}.")  # fmt: skip
    if off := layout.turned_deg:
        plan = _settled(plan)
        side = "east" if off < 0 else "west"
        to_verify.insert(0, f"The plan's north is {abs(off):g} degrees {side} of the building's.")
    return RoomStart(replace(plan, revision=1), (box[0], box[1]), room.source_id,
                     tuple(left_out), tuple(to_verify), space=room.name,
                     source_ids=tuple((n, i) for n, i in ids if i),
                     turned_deg=layout.turned_deg)  # fmt: skip


def _settled(plan: RoomPlan) -> RoomPlan:
    """The plan to 0.1 mm, as a model is read: turning its places leaves 900.04 mm of 900, and a
    column that stands against a wall a hair off it."""

    def r(v: float) -> float:
        return round(v, 1)

    def off(v: float) -> float:
        return r(v) if v > SQUARE_MM else 0.0

    return replace(
        plan, width_mm=r(plan.width_mm), depth_mm=r(plan.depth_mm),
        outline=tuple((r(x), r(y)) for x, y in plan.outline),
        doors=tuple(replace(d, width_mm=r(d.width_mm), offset_mm=off(d.offset_mm))
                    for d in plan.doors),
        items=tuple(replace(i, width_mm=r(i.width_mm), depth_mm=r(i.depth_mm),
                            at=tuple(replace(s, distance_mm=off(s.distance_mm or 0.0))
                                     for s in i.at))
                    for i in plan.items))  # fmt: skip


def _building(layout: Layout) -> Layout:
    """Only what a room plan reads of a layout that is at an angle to the room."""
    return Layout(layout.floor, layout.spaces, barriers=layout.barriers,
                  turned_deg=layout.turned_deg)  # fmt: skip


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

    A rack is a ``PlacedRack`` in the room's space, and a tray a ``Pathway`` over it. A panel is an
    ``electrical`` keepout, with its NEC working space as another, and any other box an
    ``equipment`` keepout. Rules, guides, locks and reasons stay with the plan.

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
    here = _start(layout, start.source_id or start.space, start.turned_deg)
    stays: tuple[str, ...] = ()
    if by := here.turned_deg - layout.turned_deg:
        try:
            layout, stays = turned(layout, by)
        except LayoutError as e:
            raise PlanError(f"{here.space} stands at an angle to the building. {e}") from None
    out = layout.copy()
    space = _space(out, start.source_id or start.space)
    size, was = ((p.width_mm, p.depth_mm) for p in (here.plan, start.plan))
    same = len(here.plan.outline) == len(start.plan.outline) and all(
        abs(a - b) <= 1.0 for p, q in zip(here.plan.outline, start.plan.outline, strict=True)
        for a, b in zip(p, q, strict=True))  # fmt: skip
    same = same and all(abs(a - b) <= 1.0 for a, b in zip(
        (*here.origin_mm, *size), (*start.origin_mm, *was), strict=True))  # fmt: skip
    same = same and abs(here.turned_deg - start.turned_deg) <= _SAME_DEG
    if not same:
        raise PlanError(f"{space.name} is not where the plan has it, or not the same shape. Take "
                        "the plan to this layout with next_issue first.")  # fmt: skip
    boxes, (ox, oy) = positions(plan), start.origin_mm
    given = {(r.rack if isinstance(r, PlacedRack) else r).name: r for r in racks}
    heights = dict(heights_mm or {})
    theirs = {i.name for i in start.plan.items}
    left_out = [*stays, *_not_ours(plan, start, boxes)]
    to_verify: list[str] = []
    tag = f"{_OURS}{start.source_id or start.space}/"
    had = {p.source_id: p for p in out.racks if p.source_id.startswith(tag)}
    things = [k for k in out.floor.keepouts if k.source_id.startswith(tag)]
    runs = {w.source_id: w for w in out.pathways if w.source_id.startswith(tag)}
    before = {p.rack.name for p in had.values()} | {w.name for w in runs.values()} | {
        k.name for k in things if k.kind != "working-space"}  # fmt: skip
    placed: dict[str, PlacedRack] = {}
    keepouts: list[Keepout] = []
    trays: dict[str, Pathway] = {}
    for it in plan.items:
        if it.name in theirs:
            continue
        x0, y0, x1, y1 = boxes[it.name]
        key = tag + it.name
        if it.kind == "rack":
            placed[key] = _rack(it, given.get(it.name) or had.get(key), _mm(x0 + ox), _mm(y0 + oy),
                                space, key)  # fmt: skip
            continue
        if it.is_tray:
            trays[key] = _pathway(it, boxes[it.name], start.origin_mm, runs.get(key), key)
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
    out.pathways[:] = [w for w in out.pathways if w.source_id not in runs]
    out.pathways += trays.values()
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
    same = start.source_id if start.source_id in known else start.space
    new = _start(layout, space or same, start.turned_deg)
    theirs = {i.name for i in start.plan.items}
    mine = {i.name for i in plan.items if i.name not in theirs} | {g.name for g in plan.guides}
    # Something the architect added may have a name that is taken here.
    taken = mine | {i.name for i in new.plan.items} | {d.name for d in new.plan.doors}
    names = {}
    for n in [i.name for i in new.plan.items] + [d.name for d in new.plan.doors]:
        if n in mine:
            names[n] = next_name(f"{n}-1", taken)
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
    walls_now = _same_walls(plan, new.plan)
    after = _on_walls(after, new.plan, walls_now)
    ours = {called.get(n, n) for n in theirs}
    corrected = {called.get(d.name, d.name): replace(d, wall=walls_now.get(d.wall, ""))
                 for d in plan.doors if d not in start.plan.doors}  # fmt: skip
    rated = {f.wall for f in new.plan.fire_ratings}
    after = _valid(replace(
        after, name=new.plan.name if plan.name == start.plan.name else plan.name,
        width_mm=new.plan.width_mm, depth_mm=new.plan.depth_mm, outline=new.plan.outline,
        doors=tuple(_hung(d, corrected.get(d.name)) for d in new.plan.doors),
        items=(*new.plan.items, *(i for i in after.items if i.name not in ours)),
        locks=(*new.plan.locks, *(k for k in after.locks if k.name not in ours)),
        tiles=new.plan.tiles or plan.tiles,
        fire_ratings=(*new.plan.fire_ratings, *(
            replace(f, wall=walls_now[f.wall]) for f in plan.fire_ratings
            if f not in start.plan.fire_ratings
            and walls_now.get(f.wall, "") not in {"", *rated})),
        revision=plan.revision + 1))  # fmt: skip
    notes = []
    if abs(turn := start.turned_deg - new.turned_deg) > _SAME_DEG:
        notes.append(f"The room is turned {abs(turn):.3g} degrees "
                     f"{'clockwise' if turn > 0 else 'counterclockwise'} in the building, and the "
                     "plan goes with it.")  # fmt: skip
    dx, dy = (b - a for a, b in zip(start.in_building((0, 0)), new.in_building((0, 0)),
                                    strict=True))  # fmt: skip
    if by := _shift(dx if abs(dx) > 1.0 else 0.0, dy if abs(dy) > 1.0 else 0.0):
        notes.append(f"The room's northwest corner is {by} of where it was in the building, "
                     "and the plan goes with it.")  # fmt: skip
    notes += [f"{names[n]} is {n} in the building's model. The plan has a {n} of its own."
              for n in names]  # fmt: skip
    said = [s for i in plan.items if i.name not in theirs for s in i.at]
    said += [g.at for g in plan.guides] + [r.statement for r in plan.rules]
    gone = [w for s in said if _WALL.match(s.to) and (w := _wall_read(s.to)) not in walls_now]
    notes += [f"{_cap(_the_wall(w))} is gone. What was placed from it stays where it was, and a "
              "rule to keep a distance from it is dropped."
              for w in dict.fromkeys(gone)]  # fmt: skip
    return RoomIssue(new, after, compare(plan, after), tuple(notes))


def _same_walls(was: RoomPlan, now: RoomPlan) -> dict[str, str]:
    """What each wall is called in the newer issue, where it is still there: the nearest that faces
    the same way, and no other wall is nearer to. A corner more or less gives the walls after it
    other numbers."""
    pairs = []
    for w in _walls(was):
        for a in _walls(now):
            if sum(i * k for i, k in zip(a.outward, w.outward, strict=True)) > _SAME_WAY:
                off = (a.start[k] + a.end[k] - w.start[k] - w.end[k] for k in (0, 1))
                pairs.append((hypot(*off), w.number, a.number, w, a))
    out: dict[str, str] = {}
    taken = set()
    for _, _, number, w, a in sorted(pairs, key=lambda p: p[:3]):
        if w.name not in out and number not in taken:
            taken.add(number)
            out[w.name] = out[_called(was, w)] = _called(now, a)
    return out


def _on_walls(plan: RoomPlan, room: RoomPlan, called: dict[str, str]) -> RoomPlan:
    """The plan with its walls named as they are in ``room``. What is placed from a wall that is
    gone is placed from another, where it was."""
    if not plan.outline and not room.outline:
        return plan
    boxes = positions(plan)

    def named(s: Statement) -> Statement | None:
        if not (name := _wall_read(s.to)):
            return s
        if name in COMPASS:
            try:
                _walls_named(room, name)
            except PlanError:
                pass
            else:
                return s  # the north wall is the north wall, however many parts it has
        now = called.get(name)
        if now is None or _square(_walls_named(room, now)[0]) is None:
            return None
        return replace(s, to=_wall_said(now))

    def guide(g: Guide) -> Guide:
        return replace(g, at=named(g.at) or replace(
            _from_wall(room, *_guide_at(plan, boxes, g.name)), reason=g.at.reason))  # fmt: skip

    def item(i: Item) -> Item:
        return replace(i, at=tuple(
            named(s) or replace(_from_walls(room, i, boxes[i.name], s), reason=s.reason)
            for s in i.at))  # fmt: skip

    def rules(rows: tuple[Rule, ...]) -> tuple[Rule, ...]:
        return tuple(replace(r, statement=s) for r in rows if (s := named(r.statement)))

    return replace(plan, items=tuple(map(item, plan.items)), guides=tuple(map(guide, plan.guides)),
                   rules=rules(plan.rules), dropped=rules(plan.dropped))  # fmt: skip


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
    if (plan.width_mm, plan.depth_mm, plan.outline) != (
            start.plan.width_mm, start.plan.depth_mm, start.plan.outline):  # fmt: skip
        out.append(
            "The plan's room is another shape or size. Its walls are the building's, so they stay."
        )
    return out


def _pathway(it: Item, box: Box, origin: Point, known: Pathway | None, key: str) -> Pathway:
    """A tray of the plan as a pathway of the layout, from its rear end to its front. What the
    plan doesn't say of one that was placed before, such as its product, stays."""
    x0, y0, x1, y1 = (_mm(v + origin[k % 2]) for k, v in enumerate(box))
    mx, my = _mm((x0 + x1) / 2), _mm((y0 + y1) / 2)
    ends = ((x0, my), (x1, my)) if it.facing in ("east", "west") else ((mx, y0), (mx, y1))
    points = ends if it.facing in ("east", "south") else ends[::-1]
    run = known or Pathway(it.name, points, source_id=key)
    if run.carrier != it.carrier:
        run = replace(run, product="")
    return replace(run, points=points, width_mm=_mm(it.width_mm), carrier=it.carrier,
                   elevation_mm=_mm(it.elevation_mm))  # fmt: skip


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


def _beside(wall: Wall, points: Iterable[Point], room: Box) -> tuple[Box, float]:
    """Where points of the layout are as seen from a wall: from and to along it, from and to
    out of the room, as a box (along, out, along, out); and the wall's length."""
    (x0, y0), (x1, y1) = wall.start, wall.end
    long = hypot(x1 - x0, y1 - y0)
    ux, uy = (x1 - x0) / long, (y1 - y0) / long
    nx, ny = wall.outward
    off = [(x - room[0] - x0, y - room[1] - y0) for x, y in points]
    return bounding_box([(x * ux + y * uy, x * nx + y * ny) for x, y in off]), long


def _called(plan: RoomPlan, wall: Wall) -> str:
    """A wall's name as a door or a rating has it."""
    return _wall_name(plan, wall).removesuffix(" wall")


def _ratings(layout: Layout, plan: RoomPlan,
             room: Box) -> dict[str, tuple[float, str, float, float]]:  # fmt: skip
    """Each wall of the room that has a rated barrier along it: the longest rating there, the
    barrier's name, how much of the wall it is along, and the wall's length."""
    out: dict[str, tuple[float, str, float, float]] = {}
    for b in layout.barriers:
        if b.kind != "wall":
            continue
        for ends in pairwise(b.points):
            for wall in _walls(plan):
                (t0, off0, t1, off1), long = _beside(wall, ends, room)
                along = min(t1, long) - max(t0, 0.0)
                if (-SQUARE_MM <= off0 and off1 <= _WALL_MM and along > min(_WALL_MM, long / 2)
                        and off1 - off0 <= 1.0):  # fmt: skip
                    new = (float(b.rating_h), b.name, along, long)
                    name = _called(plan, wall)
                    out[name] = max(out.get(name, new), new, key=lambda r: (r[0], r[2]))
    return out


def _line(text: str) -> str:
    """On one line, and without what would start a comment in a plan's text."""
    return " ".join(text.replace("#", " ").split())


def _mm(v: float) -> float:
    """Without the noise of a model's units and rotations."""
    return round(v, 3)


def _squared(outline: Sequence[Point]) -> tuple[Point, ...]:
    """A room's corners with the walls that are square but for a model's rounding made so."""

    def lined_up(values: Iterable[float]) -> dict[float, float]:
        out: dict[float, float] = {}
        at = None
        for v in sorted(set(values)):
            at = v if at is None or v - at > SQUARE_MM else at
            out[v] = at
        return out

    xs, ys = (lined_up(p[axis] for p in outline) for axis in (0, 1))
    return tuple((xs[x], ys[y]) for x, y in outline)


def _is_box(outline: tuple[Point, ...], slack: float = EPS_MM) -> bool:
    x0, y0, x1, y1 = bounding_box(outline)
    whole = (x1 - x0) * (y1 - y0)
    # As if a sliver of ``slack`` along every side were missing.
    return whole - abs(polygon_area(outline)) <= slack * 2 * (x1 - x0 + y1 - y0)


def _named(name: str, taken: set[str]) -> str:
    """A name a plan can hold, and that nothing else in it has."""
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-._")[:36] or "Unnamed"
    out, n = base, 2
    while out in taken:
        out, n = f"{base}-{n}", n + 1
    taken.add(out)
    return out


def _door(k: Keepout, plan: RoomPlan, room: Box) -> Door | None:
    """The door, in the wall of the room it is in."""
    found = []
    for wall in _walls(plan):
        (t0, off0, t1, off1), long = _beside(wall, k.outline, room)
        width = t1 - t0
        # One that starts inside the room is in a partition, not in this wall.
        along = min(t1, long) - max(t0, 0.0)
        if off0 <= _WALL_MM + EPS_MM and off1 >= -EPS_MM and along > width / 2 and (
                off1 - off0 <= width * _DEEPEST):  # fmt: skip
            found.append((abs(off0 + off1) / 2, _called(plan, wall), t0, width, wall, long))
    if not found:
        return None
    _, name, t0, width, wall, long = min(found, key=lambda f: f[:2])
    run = _runs(wall)
    flip = wall.start[run] > wall.end[run]  # from its west or north end
    low, high = (long - t0 - width, t0) if flip else (t0, long - t0 - width)
    low, high = _mm(low), _mm(high)
    corner = (("west", "east"), ("north", "south"))[run][0 if low <= high else 1]
    return Door(k.name, name, _mm(width), max(0.0, min(low, high)), corner, "in", corner)


def _in(b: Box, room: Space) -> bool:
    """Whether any of a box is in a room, by more than a line."""
    return boxes_overlap(b, bounding_box(room.outline)) and polygons_overlap(
        rect(b[0], b[1], b[2] - b[0], b[3] - b[1]), room.outline)  # fmt: skip


def _corners(outline: Sequence[Point], box: Box) -> tuple[Point, ...]:
    """A room's corners from its northwest one, without those in the middle of a straight wall."""
    pts = [(_mm(x - box[0]), _mm(y - box[1])) for x, y in outline]
    out: list[Point] = []
    for n, p in enumerate(pts):
        (ax, ay), (bx, by) = out[-1] if out else pts[n - 1], pts[(n + 1) % len(pts)]
        long = hypot(bx - ax, by - ay)
        off = abs((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)) / long if long else 0.0
        if off > EPS_MM:
            out.append(p)
    if polygon_area(out) and signed_area(out) < 0:
        out.reverse()  # clockwise on the plan, as people go round a room
    first = min(range(len(out)), key=lambda n: (out[n][0] + out[n][1], out[n][0]))
    return (*out[first:], *out[:first])


def _item(name: str, b: Box, room: Box, plan: RoomPlan) -> Item:
    """What stands at ``b`` as a box, each way from the nearer wall."""
    x, y = _mm(b[0] - room[0]), _mm(b[1] - room[1])
    w, d = _mm(b[2] - b[0]), _mm(b[3] - b[1])
    it = Item(name, "box", "", w, d, "south")
    at = (_to_walls(plan, it, (x, y, x + w, y + d), axis) for axis in (0, 1))
    return replace(it, at=tuple(replace(s, distance_mm=_mm(s.distance_mm or 0.0)) for s in at))
