"""The medium-voltage sources of a planned hall: where they stand, and how a plan shows them.

A hall whose DC-fed cabinets take 800 V DC needs no power racks in its rows (#980). Solid state
transformers feed it from the utility's medium voltage (``power.ocp.mv_feed`` says how many), and
they are built to stand outdoors. ``stand_outside`` puts them in a line along the outside of one
wall, with clear working space round each and every door's way out kept open, and starts another
line where the wall is full. What is there already isn't known to the planner: a yard, a road or
another room. So the wall is yours to name, or to check when the planner chose it.

>>> from ictdesign.power.ocp import mv_feed, mv_source
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> hall = Layout(Floor("Hall", rect(0, 0, 20000, 12000)))
>>> feed = mv_feed(mv_source("sst-34.5kv"), {"Pod 1": 3840, "Pod 2": 3840}, rating_mw=5)
>>> found = stand_outside(hall, feed, clear_mm=1829)
>>> found.wall, [(u.name, u.box_mm) for u in found.units][0]
('north', ('SST-1', (0, -4267.4, 6096, -1829.0)))
>>> [u.name for u in found.units]
['SST-1', 'SST-2', 'SST-R1']

``planning.floor.hall_services.serve`` uses it for ``[power]``'s ``mv_source``. The guide
[Feed a hall at medium voltage](https://www.ictdesign.dev/howto/feed-a-hall-at-medium-voltage/) goes
with it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from ...draw import Drawing, Layer, Rect, Text, text_width
from ...geometry.plan import Box, Point, bounding_box
from ...power.ocp import MvFeed
from ...precision import EPS
from ...problems import Problem
from ...spaces.floor import Layout
from . import HallError

if TYPE_CHECKING:
    from ...spaces.capacity import Parameter

__all__ = ["WALLS", "MvSources", "MvUnit", "add_sources", "single_line", "stand_outside"]

WALLS = ("north", "south", "east", "west")
COLOR = "#8a5a00"
_LAYER = "mv-sources"
_BESIDE_DOOR_MM = 300.0  # kept clear beside a door's way out


@dataclass(frozen=True, slots=True)
class MvUnit:
    """One source: its ``name`` on the single line, its footprint in the building, and whether it is
    a ``spare``."""

    name: str
    box_mm: Box
    spare: bool = False


@dataclass(frozen=True, slots=True)
class MvSources:
    """A hall's medium-voltage sources: the ``feed`` they give, the ``wall`` they stand outside, the
    working space kept round each (``clear_mm``) and the ``units`` that found a place."""

    feed: MvFeed
    wall: str
    clear_mm: float
    units: tuple[MvUnit, ...]

    def problem(self) -> Problem | None:
        """What is wrong when the doors in the wall leave no place for the sources."""
        if len(self.units) >= self.feed.count:
            return None
        return Problem("mv-place", f"The doors in the {self.wall} wall leave no room outside it "
                       f"for the hall's {self.feed.count} medium-voltage sources: name "
                       "another wall as mv_wall.", source=self.feed.source.source)  # fmt: skip


def _faces(outline: Sequence[Point], at: Point) -> str:
    """The side of the building that the wall nearest to a point faces, for a room of any shape."""
    n = len(outline)
    area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(outline, (*outline[1:], outline[0]),
                                                         strict=True))  # fmt: skip
    best, side = math.inf, WALLS[0]
    for i in range(n):
        (ax, ay), (bx, by) = outline[i], outline[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        if not (long := math.hypot(dx, dy)):
            continue
        along = min(max(((at[0] - ax) * dx + (at[1] - ay) * dy) / long**2, 0.0), 1.0)
        far = math.hypot(at[0] - ax - along * dx, at[1] - ay - along * dy)
        if far < best - EPS:
            out_x, out_y = (dy, -dx) if area > 0 else (-dy, dx)
            best = far
            if abs(out_y) >= abs(out_x):
                side = "south" if out_y > 0 else "north"
            else:
                side = "east" if out_x > 0 else "west"
    return side


def _door_spans(layout: Layout, wall: str) -> list[tuple[float, float]]:
    """The stretches of a side of the hall that its doors take, a slanted wall's too."""
    k = 0 if wall in ("north", "south") else 1
    out = []
    for o in layout.floor.keepouts:
        b = bounding_box(o.outline)
        if o.kind == "door" and wall == _faces(
                layout.floor.outline, ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)):  # fmt: skip
            out.append((b[k], b[k + 2]))
    return sorted(out)


def _best_wall(layout: Layout) -> str:
    """The wall with the fewest doors, and the longest of those."""
    x0, y0, x1, y1 = layout.floor.bounds
    long = {"north": x1 - x0, "south": x1 - x0, "east": y1 - y0, "west": y1 - y0}
    return min(WALLS, key=lambda w: (len(_door_spans(layout, w)), -long[w], WALLS.index(w)))


def stand_outside(layout: Layout, feed: MvFeed, *, wall: str = "", clear_mm: float) -> MvSources:
    """Stand a hall's medium-voltage sources along the outside of a wall.

    Parameters
    ----------
    layout
        The layout, with the doors of its room.
    feed
        The sources, from ``power.ocp.mv_feed``.
    wall
        ``north``, ``south``, ``east`` or ``west``, as the plan is drawn. Left out, the wall with
        the fewest doors, and the longest of those.
    clear_mm
        The working space between a source and the wall, and between two sources.

    Returns
    -------
    MvSources
        The sources in place, the spare ones last.

    Raises
    ------
    HallError
        There is no such wall, or the working space is below 0.
    """
    if wall and wall not in WALLS:
        raise HallError(f"{wall!r} is not a wall: use one of {', '.join(WALLS)}.")
    if clear_mm < 0:
        raise HallError("the working space round a source is 0 mm or more.")
    wall = wall or _best_wall(layout)
    x0, y0, x1, y1 = layout.floor.bounds
    along = wall in ("north", "south")
    lo, hi = (x0, x1) if along else (y0, y1)
    face, way = {"north": (y0, -1), "south": (y1, 1), "west": (x0, -1), "east": (x1, 1)}[wall]
    wide, deep = feed.source.length_mm, feed.source.depth_mm
    doors = [(a - _BESIDE_DOOR_MM, b + _BESIDE_DOOR_MM) for a, b in _door_spans(layout, wall)]
    spots: list[float] = []  # the places in one line, clear of the doors' ways out
    at = lo
    while at + wide <= hi + EPS or (not spots and not doors and at == lo):
        if past := [b for a, b in doors if a < at + wide - EPS and b > at + EPS]:
            at = max(past)
            continue
        spots.append(at)
        at += wide + clear_mm
    names = [(b.name, False) for b in feed.blocks]
    names += [(f"SST-R{i}", True) for i in range(1, feed.spare + 1)]
    units = []
    for n, (name, spare) in enumerate(names if spots else ()):
        line, place = divmod(n, len(spots))
        near = face + way * (clear_mm + line * (deep + clear_mm))
        c, d = sorted((round(near, 1), round(near + way * deep, 1)))
        a, b = spots[place], spots[place] + wide
        units.append(MvUnit(name, (a, c, b, d) if along else (c, a, d, b), spare))
    return MvSources(feed, wall, clear_mm, tuple(units))


def add_sources(d: Drawing, found: MvSources) -> Drawing:
    """Draw a hall's medium-voltage sources on its floor plan, outside the wall, by name.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it.
    found
        The sources, from ``stand_outside``.

    Returns
    -------
    Drawing
        The plan, framed to show them.
    """
    if not found.units:
        return d
    d.layers.setdefault(_LAYER, Layer(label="Medium-voltage sources"))
    for u in found.units:
        x0, y0, x1, y1 = u.box_mm
        size = min(0.8 * max(x1 - x0, y1 - y0) * 100 / text_width(u.name, 100), 900.0)
        says = f"{found.feed.rating_mw:g} MW{', spare' if u.spare else ''}"
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill="#ffffff" if u.spare else COLOR, stroke=COLOR,
                   width=40, layer=_LAYER, title=f"{u.name}: {found.feed.source.name}, {says}"),
              Text((x0 + x1) / 2, (y0 + y1) / 2, u.name, size,
                   color=COLOR if u.spare else "#ffffff", layer=_LAYER,
                   rotate=90.0 if y1 - y0 > x1 - x0 else 0.0))  # fmt: skip
    return d.fit(300)


def single_line(found: MvSources, assumptions: Mapping[str, Parameter], name: str = "Hall"
                ) -> Drawing:  # fmt: skip
    """A hall's sources as a single line (``schematic.models.from_mv_feed``), with what nobody has
    confirmed yet listed under it.

    Parameters
    ----------
    found
        The sources.
    assumptions
        What the hall's power assumes, from ``PowerCooling.assumptions``.
    name
        The hall's name.

    Returns
    -------
    Drawing
        The single line.
    """
    from ...schematic.models import from_mv_feed

    left = [assumptions[k] for k in ("mv_rating_mw", "mv_spare", "mv_efficiency_pct", "mv_direct")
            if k in assumptions and assumptions[k].status != "confirmed"]  # fmt: skip
    notes = tuple(a.note[0].upper() + a.note[1:] for a in left)
    return from_mv_feed(replace(found.feed, assumed=notes), name).drawing()
