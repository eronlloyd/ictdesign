"""Layouts that know their building: listed by hall, and checked when a newer model arrives (#994).

``ifc.site.site_from_ifc`` writes on a layout which building file and room it was planned in
(``Layout.building``), and the layout keeps it when it is saved. So one building can have a layout
for each hall and several options for the same hall. Two things follow:

* ``saved_layouts`` lists the layouts in a folder by building and hall, with the pods and the
  fullest tray of each;
* ``recheck`` takes a layout and a newer model of its building. It finds the same room, lists what
  the architect changed there, and says what no longer fits: a cabinet on a new column or outside a
  wall, something overhead that now runs into the building, a post or a reserved area in the way, a
  door that opens onto a row. Only what is new counts: a layout isn't blamed for what was so before.

The building's file is only read. The layout that ``recheck`` gives stands in the newer model's
room, and went with it when the whole model was moved.

``recheck_in`` does the same with a room that was read already, or drawn here:

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> def room(*columns):
...     hall = Space("computer-room", "Hall 1", rect(0, 0, 9000, 6000), source_id="ifc:hall-1")
...     every = [Keepout(n, rect(x, 2000, 400, 400), "column", source_id=f"ifc:{n}")
...              for n, x in columns]
...     return Layout(Floor("Hall 1", rect(0, 0, 9000, 6000), every), [hall])
>>> planned = room(("C1", 7000))
>>> _ = planned.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="GPU-01"), 2000, 1800)
>>> again = recheck_in(planned, room(("C1", 7000), ("C2", 2100)))
>>> [c.message for c in again.changes], [p.message for p in again.problems]
(['Column C2 is added.'], ['GPU-01 stands on column C2.'])
"""

from __future__ import annotations

import csv
import hashlib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from ...geometry.plan import Box, Point, bounding_box, box_inside, boxes_overlap
from ...precision import fmt, within
from ...problems import Problem
from ...serialize import SerializationError, loads
from ...spaces import reissue
from ...spaces.building_joints import BuildingJoint
from ...spaces.floor import BuildingRoom, Keepout, Layout, Space
from ...spaces.floor_move import moved
from ...spaces.hall import top_mm
from ...spaces.keys import rack_name
from ...spaces.reissue import FloorChange, compare
from ..reference import PlanningError
from .doors import door_ways
from .hall_joints import _beside, check_building_joints
from .overhead import Over, check_overhead, over_floor
from .walks import _stands

__all__ = ["INDEX", "Recheck", "SavedLayout", "recheck", "recheck_in", "saved_layouts",
           "write_index"]  # fmt: skip

INDEX = "layouts.csv"
"""The file beside saved layouts that says how full their trays are, which a layout itself doesn't:
its cables are in the hall's file."""
_HEADER = ("Layout", "Pods", "Fullest tray (%)", "SHA-256")
_FROM_IFC = "ifc:"


# --- a folder of layouts ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SavedLayout:
    """A ``layout`` and the ``path`` of its file, its number of ``pods``, and the fill of its
    fullest tray, None when nothing says it."""

    path: Path
    layout: Layout
    pods: int
    fullest_pct: float | None = None

    @property
    def building(self) -> BuildingRoom | None:
        """The model and room it was planned in; None for a made-up room."""
        return self.layout.building


def saved_layouts(folder: str | Path) -> list[SavedLayout]:
    """The layouts saved in a folder and the folders in it, by building, story and room.

    Parameters
    ----------
    folder
        The folder. Files that aren't layouts are left out.

    Returns
    -------
    list[SavedLayout]
        The layouts; those of made-up rooms last.

    Raises
    ------
    PlanningError
        There is no such folder, or a layout in it can't be read.
    """
    top = Path(folder)
    if not top.is_dir():
        raise PlanningError(f"there is no folder {top}.")
    out, fills = [], {}
    for path in sorted(top.rglob("*.json")):
        text = path.read_text(encoding="utf-8", errors="replace")
        if '"ictdesign.layout"' not in text[:200]:
            continue
        try:
            layout = loads(text)
        except (SerializationError, ValueError) as e:
            raise PlanningError(f"{path} can't be read: {e}") from None
        if path.parent not in fills:
            fills[path.parent] = _index(path.parent)
        pods = sum(s.kind == "eda" and "Pod " in s.name for s in layout.spaces)
        out.append(SavedLayout(path, layout, pods, fills[path.parent].get(_sha256(path))))

    def order(s: SavedLayout) -> tuple[bool, str, str, str, str, str]:
        at = s.building
        where = (at.file, at.story, at.room) if at else ("", "", "")
        return at is None, *where, s.layout.name, str(s.path)

    return sorted(out, key=order)


def write_index(folder: str | Path, fills: Iterable[tuple[Path, int, float | None]]) -> Path:
    """The ``layouts.csv`` of a folder: how many pods each saved layout has and how full its
    fullest tray is. Each row has the layout's fingerprint, so a layout that was changed since
    isn't given the fill of the one it was.

    Parameters
    ----------
    folder
        The folder the layouts are in.
    fills
        Each layout's file, its pods and the fill of its fullest tray, None when it has no cables.

    Returns
    -------
    Path
        The file.
    """
    path = Path(folder) / INDEX
    with path.open("w", encoding="utf-8", newline="") as file:
        table = csv.writer(file, lineterminator="\n")
        table.writerow(_HEADER)
        for f, pods, pct in fills:
            fill = "" if pct is None else fmt(pct, "fill_pct", False, places=2)
            table.writerow((f.name, pods, fill, _sha256(f)))
    return path


def _index(folder: Path) -> dict[str, float]:
    """The fill of each layout by its fingerprint, from the folder's ``layouts.csv``."""
    path = folder / INDEX
    if not path.is_file():
        return {}
    with path.open(encoding="utf-8", newline="") as file:
        rows = csv.DictReader(file)
        if tuple(rows.fieldnames or ()) != _HEADER:
            return {}
        return {r[_HEADER[3]]: float(r[_HEADER[2]]) for r in rows if r[_HEADER[2]]}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- a newer model ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Recheck:
    """A layout against a newer model of its building: the ``layout`` in the newer model's room,
    whether the file is ``newer`` than the one it was planned in, what was ``changes`` in the room,
    how far all of it was ``moved_mm`` (east, then south), what no longer fits (``problems``), and
    ``notes`` on what a person should look at."""

    layout: Layout
    newer: bool
    changes: tuple[FloorChange, ...] = ()
    moved_mm: Point = (0.0, 0.0)
    problems: tuple[Problem, ...] = ()
    notes: tuple[str, ...] = ()

    @property
    def fits(self) -> bool:
        """Whether nothing that fitted before is in the way now."""
        return not self.problems

    def __str__(self) -> str:
        if not self.newer:
            return "This is the file it was planned in."
        lines = [c.message for c in self.changes] or ["Nothing in the room changed."]
        if self.fits:
            lines.append("The layout still fits.")
        else:
            lines += ["The layout no longer fits:", *(f"- {p.message}" for p in self.problems)]
        return "\n".join(["The building's file is newer.", *lines,
                          *(f"Note: {n}" for n in self.notes)])  # fmt: skip


def recheck(layout: Layout, building: str | Path) -> Recheck:
    """Whether a layout still fits its building's newer model.

    Parameters
    ----------
    layout
        The layout, planned in a room that ``site_from_ifc`` read. It is left as it is.
    building
        The newer IFC file. It is only read, never written.

    Returns
    -------
    Recheck
        What changed and what no longer fits.

    Raises
    ------
    IfcReadError
        The layout wasn't planned in a building model, the file can't be read, or it no longer has
        the room. The message lists the rooms there are.
    """
    at = layout.building
    if at and at.sha256 and Path(building).is_file() and _sha256(Path(building)) == at.sha256:
        return Recheck(layout, newer=False)
    from ...ifc.site import read_again

    return recheck_in(layout, read_again(building, layout))


def recheck_in(layout: Layout, room: Layout) -> Recheck:
    """Whether a layout still fits its room as it is now.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    room
        The empty room as the newer model has it, such as ``ifc.site.read_again`` gives.

    Returns
    -------
    Recheck
        What changed and what no longer fits. What was read from the model is told from what was
        planned by its id (``source_id``).
    """
    was = _empty(layout)
    by = _way(was, room)
    changes = tuple(compare(was, room))
    new = _in(moved(layout, by) if any(by) else layout, room)
    if not changes:
        return Recheck(new, newer=True)
    before = {p.message for p in _wrong(layout)}
    problems = tuple(p for p in _wrong(new) if p.message not in before)
    return Recheck(new, True, changes, by, problems, tuple(_notes(changes, new)))


def _read(source_id: str) -> bool:
    return source_id.startswith(_FROM_IFC)


def _empty(layout: Layout) -> Layout:
    """What a layout has of its building, without what was planned in it."""
    kept = [k for k in layout.floor.keepouts if _read(k.source_id)]
    return Layout(replace(layout.floor, keepouts=kept),
                  [replace(s, parent=None, served_by=None) for s in layout.spaces
                   if _read(s.source_id)], name=layout.name)  # fmt: skip


def _way(was: Layout, room: Layout) -> Point:
    """How far the whole room went, as ``reissue.compare`` finds it."""
    return reissue._common(reissue._match(reissue._parts(was, ()), reissue._parts(room, ()))[0])


def _joints(was: Layout, room: Layout) -> tuple[BuildingJoint, ...]:
    """The expansion joints of a newer model with what was said of them before, and those given
    without a model."""
    before = {j.source_id: j for j in was.floor.joints if _read(j.source_id)}

    def said(j: BuildingJoint) -> BuildingJoint:
        old = before.get(j.source_id)
        if old is None:
            return j
        return replace(j, status=old.status, moves_mm=old.moves_mm,
                       cover_kn=old.cover_kn, splice_takes_mm=old.splice_takes_mm,
                       width_mm=old.width_mm if j.width_mm is None else j.width_mm)  # fmt: skip

    ours = [j for j in was.floor.joints if not _read(j.source_id)]
    new = [said(j) for j in room.floor.joints]
    return (*(j for j in new if j.status != "likely"
              or not any(_beside(j, o) for o in ours)), *ours)  # fmt: skip


def _in(layout: Layout, room: Layout) -> Layout:
    """A layout with the building around it as a newer model has it: its own racks, trays, areas
    and door uses and swings, with the newer walls, columns, doors, ceiling and rooms."""
    doors = {k.source_id: k for k in layout.floor.keepouts
             if k.kind == "door" and (k.uses or k.hinge)}  # fmt: skip
    named = {k.name: k for k in doors.values()}

    def used(k: Keepout) -> Keepout:
        as_it_was = doors.get(k.source_id) or named.get(k.name)
        if k.kind != "door" or as_it_was is None:
            return k
        swing = as_it_was if as_it_was.hinge else k  # the newer model may say what nobody gave
        return replace(k, uses=as_it_was.uses, access=as_it_was.access,
                       hinge=swing.hinge, opens=swing.opens)  # fmt: skip

    ours = [k for k in layout.floor.keepouts if not _read(k.source_id)]
    floor = replace(layout.floor, outline=room.floor.outline, ceiling_mm=room.floor.ceiling_mm,
                    elevation_mm=room.floor.elevation_mm, joints=_joints(layout, room),
                    keepouts=[*(used(k) for k in room.floor.keepouts), *ours])  # fmt: skip
    # A room of the building stands in for the one it was, and what was planned in that is in it.
    there = {s.source_id: s for s in room.spaces}
    by_name = {s.name: s for s in room.spaces}
    now: dict[int, Space | None] = {}
    for s in layout.spaces:
        if _read(s.source_id):
            now[id(s)] = there.get(s.source_id) or by_name.get(s.name)
        else:
            now[id(s)] = replace(s)

    def new(s: Space | None) -> Space | None:
        return None if s is None else now.get(id(s), s)

    planned = [mine for s in layout.spaces
               if not _read(s.source_id) and (mine := now[id(s)]) is not None]  # fmt: skip
    for mine in planned:
        mine.parent, mine.served_by = new(mine.parent), new(mine.served_by)
    return replace(
        layout,
        floor=floor,
        spaces=[*room.spaces, *planned],
        racks=[replace(p, space=new(p.space)) for p in layout.racks],
        pathways=[*(w for w in room.pathways if _read(w.source_id)),
                  *(w for w in layout.pathways if not _read(w.source_id))],
        zones=[replace(z, parent=new(z.parent)) for z in layout.zones],
        building=room.building or layout.building,
    )  # fmt: skip


# --- what no longer fits ----------------------------------------------------------------------


def _called(k: Keepout) -> str:
    kind = k.kind.replace("-", " ")
    return k.name if k.name.casefold().startswith(kind) else f"{kind} {k.name}"


def _wrong(layout: Layout) -> Iterator[Problem]:
    """What of a layout and its building are in each other's way."""
    floor = layout.floor
    building = [(k, box) for k in floor.keepouts if k.on_floor and _read(k.source_id)
                for box in _stands(k)]  # fmt: skip

    def blocked(name: str, box: Box, does: str, refs: tuple[int | str, ...]) -> Iterator[Problem]:
        out = not box_inside(box, floor.outline)
        if out:
            yield Problem("floor", f"{name} is not wholly inside the walls.", refs)
        met = [_called(k) for k, at in building
               if boxes_overlap(box, at) and not (out and k.kind == "wall")]  # fmt: skip
        for what in dict.fromkeys(met):
            yield Problem("keepout", f"{name} {does} {what}.", refs)

    for n, p in enumerate(layout.racks):
        name = rack_name(layout, p)
        if p.space and p.space.block:
            name += f" of {p.space.name}, {p.space.block},"
        yield from blocked(name, p.box_mm, "stands on", (n,))
        if not within(top := top_mm(p), floor.ceiling_mm):
            yield Problem("ceiling", f"{name} is {fmt(top, 'top_mm', commas=True)} high, over the "
                          f"ceiling at {fmt(floor.ceiling_mm, 'top_mm', commas=True)}.",
                          (n,))  # fmt: skip
    for k in floor.keepouts:
        if k.on_floor and not _read(k.source_id):
            yield from blocked(k.name, bounding_box(k.outline), "is in the way of", (k.name,))
    if floor.joints:
        yield from check_building_joints(layout)
    over = over_floor(layout)
    yield from _outside(layout, over)
    yield from (p for p in check_overhead(layout, over) if p.is_error)
    under = {(o.name, _called(k)): None for o in over if o.high_mm <= 0
             for k, at in building
             if k.kind == "column" and boxes_overlap(o.box_mm, at)}  # fmt: skip
    for run, what in under:  # a column stands on the slab, under a raised floor
        yield Problem("underfloor-column", f"{run} runs into {what} under the floor.", (run,))
    ways = door_ways(layout)
    rows = {rack_name(layout, p): f" of {p.group.name}" for p in layout.racks if p.group}
    for w in ways:
        if w.onto in ("aisle", "cabinets"):
            what = (f"the aisle between {w.name}" if w.onto == "aisle"
                    else f"cabinet {w.name}{rows.get(w.name, '')}")  # fmt: skip
            yield Problem("door", f"Door {w.door} opens onto {what}.", (w.door,))


def _outside(layout: Layout, over: Iterable[Over]) -> Iterator[Problem]:
    """What hangs outside the walls or over the ceiling, once each."""
    ours = {k.name for k in layout.floor.keepouts}
    out: dict[str, Problem] = {}
    for o in over:
        if o.name in ours:
            continue
        if not box_inside(o.box_mm, layout.floor.outline):
            out.setdefault(o.name, Problem("floor", f"{o.name} is not wholly inside the walls.",
                                           (o.name,)))  # fmt: skip
    yield from out.values()


def _notes(changes: Iterable[FloorChange], layout: Layout) -> Iterator[str]:
    """What a person should look at: a column that now stands in an aisle leaves less of it, and how
    much an aisle needs is in the hall's rules, not in its layout."""
    aisles = [(a, b, box) for a, b, _, _, box in layout.aisles()]
    names = {p.group.slug: p.group.name for p in layout.racks if p.group}
    for c in changes:
        if c.part != "column" or c.kind == "removed" or not c.after:
            continue
        at = bounding_box(c.after)
        for a, b, box in aisles:
            if boxes_overlap(at, box):
                facing = next(p.facing for p in layout.racks if p.group and p.group.slug == a)
                across = 1 if facing in ("north", "south") else 0
                told = c.name if c.name.casefold().startswith("column") else f"Column {c.name}"
                left = max(at[across] - box[across], box[across + 2] - at[across + 2], 0.0)
                yield (f"{told} stands in the aisle between {names[a]} and {names[b]} and "
                       f"leaves {fmt(left, 'left_mm', commas=True, places=0)} beside it. Check "
                       "that against the hall's rules.")  # fmt: skip
