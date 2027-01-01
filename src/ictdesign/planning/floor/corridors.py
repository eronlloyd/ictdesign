"""The corridors of a laid-out hall, each of one kind, and cabinets out of line with their tray.

An aisle runs along the rows; a corridor runs across them, or round them. Where one lies says what
kind it is:

* a **main** corridor lies between two rows and has a backbone tray over it, or under its floor;
* a **side** corridor lies between two rows with no backbone tray;
* a **middle** corridor is a side corridor with a door at one of its ends, clear from wall to
  wall: it is a way out through the middle of the hall, so nothing may stand in it;
* a **perimeter** corridor lies between the rows and a wall.

``corridors`` finds them from where the racks, trays and doors stand, so it works on any layout.
``add_corridors`` names them on a plan, and a rule file can limit their width by kind
(``planning.floor.rules``, measure ``corridor_mm``).

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> best = search(**example().request(), target_value=4).designs[0]
>>> for c in corridors(best.layout)[:3]:
...     print(c.name, c.kind, round(c.width_mm))
Corridor 1 main 1830
Corridor 2 main 1830
Side corridor 1 side 1830
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
from typing import TYPE_CHECKING

from ...draw import Drawing, Layer, Text, text_width
from ...geometry.plan import Box, bounding_box, boxes_overlap, grow_box
from ...precision import at_least, fmt, within
from ...problems import Problem

if TYPE_CHECKING:
    from ...spaces.floor import Layout, PlacedRack

__all__ = ["KINDS", "Corridor", "add_corridors", "check_fronts", "corridors"]

KINDS = ("main", "side", "middle", "perimeter")
_LEAST_MM = 300.0  # a gap narrower than this is no way to walk
_IN_LINE_MM = 1.0
_TEXT_MM = 180.0  # the names on a plan
_TAG_MM = 1200.0  # the room for a door's own tag
_ROW_MM = 1500.0  # and for a row's name


@dataclass(frozen=True, slots=True)
class Corridor:
    """A corridor: its ``name``, its ``kind``, one of ``KINDS``, its ``width_mm`` at the narrowest
    and where it lies, ``box_mm``."""

    name: str
    kind: str
    width_mm: float
    box_mm: Box


def _groups(layout: Layout) -> Iterator[tuple[int, list[PlacedRack]]]:
    """The racks whose rows run along x, as 0, and those whose rows run along y, as 1."""
    for k, facing in enumerate((("north", "south"), ("east", "west"))):
        if there := [p for p in layout.racks if p.facing in facing]:
            yield k, there


def _gaps(racks: list[PlacedRack], k: int) -> Iterator[tuple[float, float]]:
    """The gaps between rows that run clear across every line of them."""
    end, before = None, ""
    for p in sorted(racks, key=lambda p: (p.box_mm[k], p.box_mm[k + 2])):
        name = p.group.name if p.group else ""
        if end is not None and p.box_mm[k] - end >= _LEAST_MM and (not name or name != before):
            yield end, p.box_mm[k]
        if end is None or p.box_mm[k + 2] > end:
            end, before = p.box_mm[k + 2], name


def _beside(racks: list[PlacedRack], k: int, at: float) -> tuple[float, float] | None:
    """The gap between the nearest racks either side of a place along the rows, over them all."""
    left = [p.box_mm[k + 2] for p in racks if p.box_mm[k + 2] <= at]
    right = [p.box_mm[k] for p in racks if p.box_mm[k] >= at]
    return (max(left), min(right)) if left and right else None


def corridors(layout: Layout) -> list[Corridor]:
    """Every corridor of a layout.

    Parameters
    ----------
    layout
        The layout, with its trays and doors.

    Returns
    -------
    list[Corridor]
        The main ones first, named as their backbone trays are, then the others by kind, each from
        the west or the north on.
    """
    room = layout.floor.bounds
    doors = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "door"]
    out: list[Corridor] = []
    for k, racks in _groups(layout):

        def box(a: float, b: float, k: int = k) -> Box:
            return (a, room[1], b, room[3]) if k == 0 else (room[0], a, room[2], b)

        main: dict[tuple[float, float], str] = {}
        for w in layout.pathways:
            number = re.match(r"(Corridor \d+) .*backbone tray", w.name)
            (x0, y0), (x1, y1) = w.points[0][:2], w.points[-1][:2]
            along, at = (abs(y1 - y0) > abs(x1 - x0), x0) if k == 0 else (
                abs(x1 - x0) > abs(y1 - y0), y0)  # fmt: skip
            if number and along and (gap := _beside(racks, k, at)):
                main.setdefault(gap, number[1])
        out += [Corridor(name, "main", b - a, box(a, b)) for (a, b), name in main.items()]
        others = [g for g in _gaps(racks, k)
                  if not any(g[0] < b and g[1] > a for a, b in main)]  # fmt: skip
        for a, b in others:
            ends = [d for d in doors if d[k] < b and d[k + 2] > a
                    and (d[1 - k] <= room[1 - k] + 1 or d[3 - k] >= room[3 - k] - 1)]  # fmt: skip
            out.append(Corridor("", "middle" if ends else "side", b - a, box(a, b)))
    if layout.racks:
        every = [p.box_mm for p in layout.racks]
        x0, y0 = min(b[0] for b in every), min(b[1] for b in every)
        x1, y1 = max(b[2] for b in every), max(b[3] for b in every)
        for side, strip in (("West", (room[0], room[1], x0, room[3])),
                            ("North", (room[0], room[1], room[2], y0)),
                            ("East", (x1, room[1], room[2], room[3])),
                            ("South", (room[0], y1, room[2], room[3]))):  # fmt: skip
            wide = strip[2] - strip[0] if side in ("West", "East") else strip[3] - strip[1]
            if wide >= _LEAST_MM:
                out.append(Corridor(f"{side} perimeter corridor", "perimeter", wide, strip))
    out.sort(key=lambda c: (KINDS.index(c.kind), c.kind != "perimeter" and c.box_mm))
    seen: Counter[str] = Counter()
    named = []
    for c in out:
        seen[c.kind] += 1
        named.append(c if c.name else
                     Corridor(f"{c.kind.capitalize()} corridor {seen[c.kind]}", c.kind,
                              c.width_mm, c.box_mm))  # fmt: skip
    return named


def add_corridors(d: Drawing, layout: Layout) -> Drawing:
    """Name each corridor on a plan, on a layer of its own.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it. The names are added to it.
    layout
        The layout it shows.

    Returns
    -------
    Drawing
        The same plan.
    """
    d.layers["corridors"] = Layer(label="Corridors")
    taken = [grow_box(bounding_box(k.outline), _TAG_MM) for k in layout.floor.keepouts
             if k.kind == "door"]  # fmt: skip
    for p in layout.racks:  # a row's name stands at its end
        a, b, c, e = p.box_mm
        flat = p.facing in ("north", "south")
        taken.append((a - _ROW_MM * flat, b - _ROW_MM * (not flat),
                      c + _ROW_MM * flat, e + _ROW_MM * (not flat)))  # fmt: skip
    for way in corridors(layout):
        x0, y0, x1, y1 = way.box_mm
        up = y1 - y0 > x1 - x0
        says = way.name if way.kind != "main" else f"{way.name} (main)"
        half = text_width(says, _TEXT_MM) / 2 + 150
        places = []
        for n in range(8, 69, 4):  # near the south or the west end, off all the other names
            x, y = (((x0 + x1) / 2, y1 - (y1 - y0) * n / 100) if up
                    else (x0 + (x1 - x0) * (n + 22) / 100, (y0 + y1) / 2))  # fmt: skip
            at = (x - 150, y - half, x + 150, y + half) if up else (
                x - half, y - 150, x + half, y + 150)  # fmt: skip
            places.append((sum(boxes_overlap(at, b) for b in taken), n, x, y))
        _, _, x, y = min(places)
        d.add(
            Text(x, y, says, _TEXT_MM, rotate=-90 if up else 0, color="#5b5b57", layer="corridors")
        )
    return d


def check_fronts(layout: Layout) -> list[Problem]:
    """The cabinets whose front isn't in line with the edge of their row's tray, as the others of
    the row have it. Cables leave a tray at its front edge and go straight down, so a cabinet set
    forward, set back or turned round has them in its way or out of reach.

    Parameters
    ----------
    layout
        The layout. A row's tray has the row's name, such as ``Row 1 tray`` over ``Row 1``.

    Returns
    -------
    list[Problem]
        A warning for each cabinet out of line, with how far.
    """
    rows: dict[str, list[PlacedRack]] = {}
    for p in layout.racks:
        if p.group:
            rows.setdefault(p.group.name, []).append(p)
    out = []
    for name, racks in rows.items():
        tray = next((w for w in layout.pathways if fnmatchcase(w.name, f"{name} tray*")), None)
        if tray is None or not tray.width_mm:
            continue
        facing = Counter(p.facing for p in racks).most_common(1)[0][0]
        k = 1 if facing in ("north", "south") else 0
        sign = -1 if facing in ("north", "west") else 1
        edge = tray.points[0][k] + sign * tray.width_mm / 2

        def off(p: PlacedRack, edge: float = edge, k: int = k, sign: int = sign) -> float:
            front = p.box_mm[k + 2] if sign > 0 else p.box_mm[k]
            return round((front - edge) * sign, 1)

        usual = Counter(off(p) for p in racks if p.facing == facing).most_common(1)[0][0]
        if not at_least(usual, 0, _IN_LINE_MM):
            usual = 0.0  # a whole row set back under its tray is out of line with its edge
        for p in racks:
            if p.facing != facing:
                out.append(Problem("front-line", f"{p.rack.name} faces {p.facing}, and the rest of "
                                   f"{name} faces {facing}: its front isn't under the front edge "
                                   f"of {tray.name}.", (p.rack.name, tray.name),
                                   "warning"))  # fmt: skip
            elif not within(abs(by := off(p) - usual), _IN_LINE_MM):
                way = "forward of" if by > 0 else "behind"
                out.append(Problem("front-line", f"{p.rack.name} in {name} stands "
                                   f"{fmt(abs(by), 'off_mm', unit=True, commas=True, places=0)} "
                                   f"{way} its place by the front edge of {tray.name}: move it "
                                   "there, so that its cables go straight down its front.",
                                   (p.rack.name, tray.name), "warning"))  # fmt: skip
    return out
