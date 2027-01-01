"""Analysis before placing racks: the rows a rack type fits in (``capacity``), packing rows
into a space (``pack``), and the aisles and cold-aisle tiles of a layout.

The names are re-exported from ``spaces.floor``.
"""

import math
from dataclasses import dataclass, replace

from ..geometry.plan import Box, Point, bounding_box, boxes_overlap
from ..precision import COINCIDENT_MM
from .clearances import Clearance
from .floor import FACINGS, Layout, LayoutError, PlacedRack, Space
from .rack_views import frame
from .racks import Rack


def _aisles(layout: Layout) -> list[tuple[str, str, str, float, Box]]:
    """The aisles between rows facing north and south, as ``Layout.aisles`` gives them. Rear-door
    coolers behind the cabinets make one narrower."""
    rows: dict[str, list[PlacedRack]] = {}
    alone = []  # racks in no such row, which can still stand in an aisle
    for p in layout.racks:
        if p.group and p.facing in ("north", "south"):
            rows.setdefault(p.group.slug, []).append(p)
        else:
            alone.append(p.box_mm)
    boxes = {a: [p.box_mm for p in row] for a, row in rows.items()}
    round_ = {a: _bounds(some) for a, some in boxes.items()}
    doors = [bounding_box(k.outline) for k in layout.floor.keepouts if k.kind == "rear-door"]
    kinds = {("south", "north"): "cold", ("north", "south"): "hot"}

    def clear(aisle: Box) -> bool:
        return not any(boxes_overlap(b, aisle) for b in alone) and not any(
            boxes_overlap(b, aisle) for a, some in boxes.items() if boxes_overlap(round_[a], aisle)
            for b in some)  # fmt: skip

    out = []
    for a, ra in rows.items():
        for b, rb in rows.items():
            kind = kinds.get((ra[0].facing, rb[0].facing))
            if not kind:
                continue
            ya, yb = round_[a][3], round_[b][1]
            x0, x1 = max(round_[a][0], round_[b][0]), min(round_[a][2], round_[b][2])
            if yb <= ya or x1 <= x0:
                continue
            if clear((x0, ya, x1, yb)):
                wide = yb - ya
                if doors and kind == "hot":
                    ya, yb = _between(doors, (x0, ya, x1, yb))
                    wide = math.floor(yb - ya + COINCIDENT_MM) if yb - ya < wide else wide
                out.append((a, b, kind, wide, (x0, ya, x1, yb)))
    return out


def _between(doors: list[Box], aisle: Box) -> tuple[float, float]:
    """What the rear doors on either side leave of an aisle, across it."""
    x0, lo, x1, hi = aisle
    middle = (lo + hi) / 2
    for a, b, c, d in doors:
        if a < x1 and c > x0 and b < aisle[3] and d > aisle[1]:
            lo, hi = (max(lo, d), hi) if b + d < 2 * middle else (lo, min(hi, b))
    return lo, max(lo, hi)


def _bounds(boxes: list[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def _perforations(layout: Layout, per_rack: int) -> list[Point]:
    """The tiles in front of each rack in the cold aisles between rows facing north and
    south, ``per_rack`` rows deep."""
    g = layout.floor.tiles
    found: list[Point] = []
    if g is None:
        return found
    for _, _, kind, _, box in _aisles(layout):
        if kind != "cold":
            continue
        for p in layout.racks:
            if p.facing not in ("north", "south") or p.box_mm[2] <= box[0] or p.box_mm[0] >= box[2]:
                continue
            front_y = p.box_mm[3] if p.facing == "south" else p.box_mm[1]
            if not (box[1] - 1 <= front_y <= box[3] + 1):
                continue
            step = g.py if p.facing == "south" else -g.py
            x = p.box_mm[0] + 1
            while x < p.box_mm[2] - 1:
                for k in range(per_rack):
                    pt = (g.snap(x - g.pitch_mm / 2, 0) + g.pitch_mm / 2,
                          front_y + step * (k + 0.5))  # fmt: skip
                    if box[1] <= pt[1] <= box[3] and pt not in found:
                        found.append(pt)
                x += g.pitch_mm
    return found


@dataclass(frozen=True, slots=True)
class Candidate:
    """A row a rack type fits in: its front edge at ``y_mm`` (facing ``facing``), from
    ``x0_mm`` to ``x1_mm``, holding ``count`` racks ``width_mm`` × ``depth_mm``. A row facing
    east or west runs north to south (``axis`` ``"y"``): its front is at x = ``y_mm`` and it
    spans y ``x0_mm`` to ``x1_mm``."""

    facing: str
    y_mm: float
    x0_mm: float
    x1_mm: float
    count: int
    width_mm: float = 600.0
    depth_mm: float = 1070.0
    axis: str = "x"

    def boxes(self) -> list[Box]:
        """The rack footprints the row holds."""
        back = self.facing in ("south", "east")
        y0 = self.y_mm - self.depth_mm if back else self.y_mm
        out = [
            (
                self.x0_mm + k * self.width_mm,
                y0,
                self.x0_mm + (k + 1) * self.width_mm,
                y0 + self.depth_mm,
            )
            for k in range(self.count)
        ]
        return out if self.axis == "x" else [(b[1], b[0], b[3], b[2]) for b in out]

    @property
    def front(self) -> tuple[Point, Point]:
        a, b = (self.x0_mm, self.y_mm), (self.x1_mm, self.y_mm)
        return (a, b) if self.axis == "x" else ((a[1], a[0]), (b[1], b[0]))


def _runs(
    layout: Layout,
    rack: Rack,
    c: Clearance,
    facing: str,
    y: float,
    step: float,
    space: Space | None = None,
) -> list[Candidate]:
    """The runs of floor a row facing ``facing`` with its front at ``y`` fits in."""
    fl = layout.floor
    f = frame(rack.rack_type)
    x0b, y0b, x1b, y1b = fl.bounds
    if facing == "south":
        band, foot = (y - f.depth_mm - c.rear_mm, y + c.front_mm), (y - f.depth_mm, y)
    else:
        band, foot = (y - c.front_mm, y + f.depth_mm + c.rear_mm), (y, y + f.depth_mm)
    if band[0] < y0b - COINCIDENT_MM or band[1] > y1b + COINCIDENT_MM:
        return []
    g = fl.tiles
    taken = [p.box_mm for p in layout.racks]
    cells = []
    x = x0b
    while x + step <= x1b + COINCIDENT_MM:
        cell = (x, band[0], x + step, band[1])
        rack_cell = (x, foot[0], x + step, foot[1])
        # the footprint and its clearances clear of the floor's edge, keepouts and racks
        ok = (fl.free(cell) and not any(boxes_overlap(cell, t) for t in taken)
              and (space is None or space.holds(rack_cell)))  # fmt: skip
        cells.append((x, ok))
        x += step
    out, run = [], None
    end = x  # the end of the last cell checked
    for x, ok in cells + [(end, False)]:
        if ok and run is None:
            run = x
        elif not ok and run is not None:
            start = run
            if g:  # the first rack on a tile edge
                start = g.snap(run, 0)
                start = start if start >= run - COINCIDENT_MM else start + g.pitch_mm
            n = int((x - start + COINCIDENT_MM) // f.width_mm)
            if n:
                out.append(
                    Candidate(facing, y, start, start + n * f.width_mm, n, f.width_mm, f.depth_mm)
                )
            run = None
    return out


_SWAP = {"north": "west", "west": "north", "south": "east", "east": "south"}


def _swap(points):
    return tuple((y, x) for x, y in points)


def _transposed(layout: Layout, spaces: dict | None = None) -> Layout:
    """The layout mirrored across the line x = y, so rows facing east or west become rows
    facing south or north: the row searches only run along x."""
    fl = layout.floor
    grids = tuple(
        replace(g, origin_mm=(g.origin_mm[1], g.origin_mm[0]), pitch_mm=g.py, pitch_y_mm=g.pitch_mm)
        for g in fl.grids
    )
    floor = replace(
        fl,
        outline=_swap(fl.outline),
        grids=grids,
        keepouts=[replace(k, outline=_swap(k.outline)) for k in fl.keepouts],
    )
    memo = spaces if spaces is not None else {}
    for sp in layout.spaces:
        memo[id(sp)] = replace(sp, outline=_swap(sp.outline))
    racks = [replace(p, x_mm=p.y_mm, y_mm=p.x_mm, facing=_SWAP[p.facing]) for p in layout.racks]
    return Layout(floor, list(memo.values()), racks)


def _swapped(space: Space | None, memo: dict) -> Space | None:
    if space is None:
        return None
    return memo.get(id(space)) or replace(space, outline=_swap(space.outline))


def _check_facing(facing: str):
    if facing not in FACINGS:
        raise LayoutError(f"Facing must be one of {', '.join(FACINGS)}.")


def capacity(
    layout: Layout,
    rack: Rack,
    *,
    clearance: Clearance | None = None,
    facing: str = "south",
    step_mm: float = 50.0,
    space: Space | None = None,
) -> list[Candidate]:
    """Every row a rack fits in with its front on a tile edge (or every ``step_mm`` without a
    tile grid), its footprint and front and rear clearance on the floor and clear of keepouts
    and racks already placed: the runs at each, and how many racks each holds, the first on a
    tile edge. With ``space``, only racks inside it. Rows facing east or west run north to
    south.

    Parameters
    ----------
    layout
        The floor layout.
    rack
        The rack to fit.
    clearance
        The clearance it keeps; none by default.
    facing
        The way the racks face.
    step_mm
        The step between tries where the floor has no tile grid.
    space
        A space to keep the racks inside.

    Returns
    -------
    list[Candidate]
        The rows found.
    """
    _check_facing(facing)
    if facing in ("east", "west"):
        memo: dict = {}
        t = _transposed(layout, memo)
        found = capacity(
            t,
            rack,
            clearance=clearance,
            facing=_SWAP[facing],
            step_mm=step_mm,
            space=_swapped(space, memo),
        )
        return [replace(c, facing=facing, axis="y") for c in found]
    fl = layout.floor
    g = fl.tiles
    pitch = g.py if g else step_mm
    y0b, y1b = fl.bounds[1], fl.bounds[3]
    y = g.snap(y0b, 1) if g else y0b
    out = []
    while y <= y1b + COINCIDENT_MM:
        out += _runs(layout, rack, clearance or Clearance(), facing, y, step_mm, space)
        y += pitch
    return out


def pack(
    layout: Layout,
    rack: Rack,
    *,
    clearance: Clearance | None = None,
    step_mm: float = 50.0,
    space: Space | None = None,
    axis: str = "x",
) -> list[Candidate]:
    """Rows packed from north to south in hot and cold aisle pairs: a row facing south, a cold
    aisle as wide as the front clearance, a row facing north, a hot aisle as wide as the rear
    clearance, and again, each row's front on a tile edge. Where a row does not fit at its
    place it moves south a tile at a time. With ``space``, only racks inside it. A first study
    of how many racks the floor (or the space) holds. ``axis`` ``"y"`` runs the rows north to
    south instead, facing west and east, packed from west to east.

    Parameters
    ----------
    layout
        The floor layout.
    rack
        The rack to pack.
    clearance
        The clearance it keeps; none by default.
    step_mm
        The step between tries where the floor has no tile grid.
    space
        A space to keep the racks inside.
    axis
        ``x`` for rows running east to west, ``y`` for north to south.

    Returns
    -------
    list[Candidate]
        The rows packed.
    """
    if axis == "y":
        memo: dict = {}
        t = _transposed(layout, memo)
        found = pack(t, rack, clearance=clearance, step_mm=step_mm, space=_swapped(space, memo))
        return [replace(c, facing=_SWAP[c.facing], axis="y") for c in found]
    if axis != "x":
        raise LayoutError("axis is x or y.")
    fl = layout.floor
    c = clearance or Clearance()
    f = frame(rack.rack_type)
    g = fl.tiles
    pitch = g.py if g else step_mm

    def up(v: float) -> float:
        if not g:
            return v
        s = g.snap(v, 1)
        return s if s >= v - COINCIDENT_MM else s + g.py

    y0b, y1b = fl.bounds[1], fl.bounds[3]
    y = up(y0b + c.rear_mm + f.depth_mm)  # first row's front, facing south
    facing = "south"
    out: list[Candidate] = []
    while y <= y1b + COINCIDENT_MM:
        runs = _runs(layout, rack, c, facing, y, step_mm, space)
        if not runs:
            y += pitch
            continue
        out += runs
        if facing == "south":  # across the cold aisle, a row facing north
            y, facing = up(y + c.front_mm), "north"
        else:  # across the hot aisle, a row facing south
            y, facing = up(y + 2 * f.depth_mm + c.rear_mm), "south"
    return out
