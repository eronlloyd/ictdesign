"""Which telecommunications room serves which rooms of a floor, and whether its cables reach.

``serve`` gives each work area the telecommunications room (or enclosure) with the shortest way
to it and writes it in the room's ``served_by``. ``check`` then finds the rooms past the longest
permanent link, floors with no telecommunications room, and rooms that don't stand over one on
the floor below. ``suggest`` ranks the rooms where one more would help most.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> tr = Space("telecommunications-room", "TR-2", rect(0, 0, 4000, 3000))
>>> near = Space("work-area", "Office", rect(4000, 0, 26000, 20000))
>>> far = Space("work-area", "Studio", rect(60000, 0, 20000, 20000))
>>> store = Space("other", "Store", rect(56000, 0, 4000, 3000), use="storage")
>>> floor = Layout(Floor("Level 2", rect(0, 0, 80000, 20000)), [tr, near, far, store])
>>> [(r.room, r.source, r.length_m, r.ok) for r in serve(floor)]
[('Office', 'TR-2', 55.8, True), ('Studio', 'TR-2', 105.8, False)]
>>> [p.message for p in check(floor)]
['Studio is up to 105.8 m from TR-2; a permanent link is at most 90 m.']
>>> [(s.room, s.brings) for s in suggest(floor)]
[('Store', ('Studio',))]

**What a length is.** An estimate for choosing rooms, before any outlet or tray is placed: from
the middle of the telecommunications room to the farthest corner of the room it serves, square to
the building, inside the floor's outline and around its stairs, elevators and shafts, with the
whole height to the ceiling at both ends and the slack of ``horizontal.link_rules``. It crosses
walls. A cable that keeps to the corridors can run longer, so treat a room near the limit as one to
route: ``horizontal.links`` measures each link once its outlets are placed.

The telecommunications room's own size, for the area it now serves, is checked by
``spaces.sizing.check``. Apartments and other rooms that aren't work areas are left out: a dwelling
is cabled from its own distribution device, which ``cabling.tenants`` connects.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Iterable
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..draw import Drawing, Polyline, Style, Text, text_width
from ..draw.sheets import Column, Table
from ..geometry.plan import Point, bounding_box, boxes_overlap, inside
from ..problems import Problem as BaseProblem
from ..routing.core import Found, search
from ..schedules import csv_text
from ..spaces.uses import use_of
from .horizontal import LinkRules, link_rules

if TYPE_CHECKING:
    from ..spaces.floor import Layout, Space

__all__ = ["Run", "Suggestion", "Problem", "runs", "serve", "check", "suggest", "plan",
           "SCHEDULE_HEADER", "schedule", "schedule_csv", "schedule_table"]  # fmt: skip

_SOURCES = ("telecommunications-room", "telecommunications-enclosure")
_BELOW = ("telecommunications-room", "equipment-room", "entrance-room", "meet-me-room")
_STEP_MM = 2000  # between the search's lines where an outline is not square to the building


@dataclass(frozen=True, slots=True)
class Run:
    """The longest cable a room could need: the ``room``, the ``source`` that serves it (empty
    when none does), the ``points`` of the way on the plan, its estimated ``length_m`` (None when
    there is no way) and the most it may be (``limit_m``)."""

    room: str
    source: str
    points: tuple[Point, ...]
    length_m: float | None
    limit_m: float

    @property
    def ok(self) -> bool:
        """Whether a room has a source, and its cables reach."""
        return self.length_m is not None and self.length_m <= self.limit_m


@dataclass(frozen=True, slots=True)
class Suggestion:
    """A ``room`` that could become a telecommunications room, the rooms out of reach today that
    it ``brings`` within reach, and the longest of their runs."""

    room: str
    brings: tuple[str, ...]
    longest_m: float


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A floor its telecommunications rooms don't serve: its ``kind`` (``reach``, ``none``,
    ``stack``), a ``message`` and the names of the rooms (``refs``)."""


class _Plan:
    """The ways across a floor, square to the building: the lines through every corner of its
    outline, its rooms and what cables go around, in whole millimeters. The shortest square way
    always follows them; of the ways that are as short, the one that is most in corridors, then the
    one with the fewest turns. ``through`` adds lines through other points, to measure to them."""

    def __init__(self, layout: Layout, closed: Iterable[tuple[Point, ...]] = (),
                 through: Iterable[Point] = ()):  # fmt: skip
        floor = layout.floor
        self.outline = floor.outline
        self.around = [s.outline for s in layout.spaces if _is(s, "stair")]
        self.around += [k.outline for k in floor.keepouts if k.kind == "shaft" and k.on_floor]
        self.around += closed
        outlines = [self.outline, *self.around, *(s.outline for s in layout.spaces)]
        self.corridors = [s.outline for s in layout.spaces if _is(s, "corridor")]
        points = [p for o in outlines for p in o] + [_middle(s) for s in layout.spaces]
        points += through
        xs, ys = {round(p[0]) for p in points}, {round(p[1]) for p in points}
        if not all(_square(o) for o in outlines):
            x0, y0, x1, y1 = bounding_box(self.outline)
            xs |= set(range(round(x0), round(x1), _STEP_MM))
            ys |= set(range(round(y0), round(y1), _STEP_MM))
        self.xs, self.ys = sorted(xs), sorted(ys)
        self._steps: dict[tuple[int, int, int], tuple[int, int] | None] = {}

    def node(self, p: Point) -> tuple[int, int]:
        return bisect_left(self.xs, round(p[0])), bisect_left(self.ys, round(p[1]))

    def at(self, n: tuple[int, int]) -> Point:
        return self.xs[n[0]], self.ys[n[1]]

    def _free(self, p: Point) -> bool:
        return inside(p, self.outline) and not any(inside(p, o) for o in self.around)

    def _step(self, i: int, j: int, down: int) -> tuple[int, int] | None:
        """How long the step from line crossing (i, j) to the next one right, or down, is, and how
        much of it is outside a corridor. None where it is closed on both sides: with one side
        open, a way may follow a wall."""
        key = (i, j, down)
        if key not in self._steps:
            if down:
                long = self.ys[j + 1] - self.ys[j]
                x, y = float(self.xs[i]), self.ys[j] + long / 2
                sides = ((x - 1, y), (x + 1, y))
            else:
                long = self.xs[i + 1] - self.xs[i]
                x, y = self.xs[i] + long / 2, float(self.ys[j])
                sides = ((x, y - 1), (x, y + 1))
            in_corridor = any(inside((x, y), o) for o in self.corridors)
            self._steps[key] = (
                (long, 0 if in_corridor else long) if any(self._free(p) for p in sides) else None
            )
        return self._steps[key]

    def ways(self, start: Point) -> _Ways:
        """The best way from ``start`` to every crossing it can reach."""

        def steps(state, label):
            (i, j), heading = state
            for ni, nj, ei, ej, down in ((i + 1, j, i, j, 0), (i - 1, j, i - 1, j, 0),
                                         (i, j + 1, i, j, 1), (i, j - 1, i, j - 1, 1)):  # fmt: skip
                if not (0 <= ni < len(self.xs) and 0 <= nj < len(self.ys)):
                    continue
                step = self._step(ei, ej, down)
                if step is not None:
                    turn = heading is not None and heading != down
                    far = (label[0] + step[0], label[1] + step[1], label[2] + turn)
                    yield ((ni, nj), down), far, None

        return _Ways(self, search([((self.node(start), None), (0, 0, 0))], steps))


class _Ways:
    """The best ways a search ``found`` over a plan, by where each ends."""

    def __init__(self, ground: _Plan, found: Found):
        self.ground, self.found = ground, found
        self.best: dict = {}
        for (n, heading), label in found.labels.items():
            if n not in self.best or label < self.best[n][0]:
                self.best[n] = (label, (n, heading))

    def far_mm(self, p: Point) -> int | None:
        """How far it is to ``p``; None when there is no way."""
        end = self.best.get(self.ground.node(p))
        return end[0][0] if end else None

    def points(self, p: Point) -> tuple[Point, ...]:
        """The way to ``p``: where it starts, turns and ends."""
        _, end = self.best[self.ground.node(p)]
        return _corners([self.ground.at(n) for n, _ in self.found.path(end)])


def _is(space: Space, use: str) -> bool:
    found = use_of(space)
    return found is not None and found.slug == use


def _square(outline: Iterable[Point]) -> bool:
    pts = list(outline)
    return all(a[0] == b[0] or a[1] == b[1] for a, b in pairwise([*pts, pts[0]]))


def _middle(space: Space) -> Point:
    x0, y0, x1, y1 = bounding_box(space.outline)
    return (x0 + x1) / 2, (y0 + y1) / 2


def _corners(points: list[Point]) -> tuple[Point, ...]:
    """A way without the points it goes straight through."""
    out: list[Point] = []
    for p in points:
        if len(out) > 1 and (out[-2][0] == out[-1][0] == p[0] or out[-2][1] == out[-1][1] == p[1]):
            out[-1] = p
        else:
            out.append(p)
    return tuple(out)


def _run(layout: Layout, ways: _Ways, source: Space, room: Space, lr: LinkRules) -> Run:
    """The way to the farthest corner of ``room``, of the ``ways`` from ``source``."""
    corners = {p: far for p in room.outline if (far := ways.far_mm(p)) is not None}
    if len(corners) < len(set(room.outline)):
        return Run(room.name, source.name, (), None, lr.max_permanent_link_m)
    end = max(corners, key=lambda p: corners[p])
    up = sum(s.ceiling_mm if s.ceiling_mm is not None else layout.floor.ceiling_mm
             for s in (source, room))  # fmt: skip
    length = (corners[end] + up) / 1000 + lr.slack_room_m + lr.slack_outlet_m
    return Run(room.name, source.name, ways.points(end), round(length, 1),
               lr.max_permanent_link_m)  # fmt: skip


def _measured(layout: Layout, rules: str, nearest: bool) -> list[tuple[Space, Space | None, Run]]:
    lr = link_rules(rules)
    ground = _Plan(layout)
    ways: dict[int, _Ways] = {}
    out = []
    for room in layout.spaces:
        if room.kind != "work-area":
            continue
        sources = [room.served_by] if room.served_by is not None else (
            [s for s in layout.spaces if s.kind in _SOURCES] if nearest else [])  # fmt: skip
        best: tuple[Space | None, Run] = (
            None,
            Run(room.name, "", (), None, lr.max_permanent_link_m),
        )
        for s in sources:
            if not any(s is x for x in layout.spaces):  # on another floor
                best = (s, replace(best[1], source=s.name))
                continue
            if id(s) not in ways:
                ways[id(s)] = ground.ways(_middle(s))
            run = _run(layout, ways[id(s)], s, room, lr)
            if best[1].length_m is None or (run.length_m or 1e9) < best[1].length_m:
                best = (s, run)
        out.append((room, *best))
    return out


def runs(layout: Layout, *, rules: str = "commercial") -> tuple[Run, ...]:
    """The longest cable each work area could need from the room that serves it now.

    Parameters
    ----------
    layout
        The floor layout, its work areas' ``served_by`` set.
    rules
        The ``link_rules`` row whose slack and longest link apply.

    Returns
    -------
    tuple[Run, ...]
        A run for each work area, in the layout's order.
    """
    return tuple(run for *_, run in _measured(layout, rules, nearest=False))


def serve(layout: Layout, *, rules: str = "commercial", again: bool = False) -> tuple[Run, ...]:
    """Give each work area the telecommunications room or enclosure on its floor with the shortest
    way to it, in its ``served_by``. A work area that has one already keeps it.

    Parameters
    ----------
    layout
        The floor layout; its spaces are changed.
    rules
        The ``link_rules`` row whose slack and longest link apply.
    again
        Whether to choose again for the work areas that have one.

    Returns
    -------
    tuple[Run, ...]
        A run for each work area, in the layout's order.
    """
    if again:
        for s in layout.spaces:
            if s.kind == "work-area":
                s.served_by = None
    measured = _measured(layout, rules, nearest=True)
    for room, source, _ in measured:
        room.served_by = source
    return tuple(run for *_, run in measured)


def _floors(layouts: Layout | Iterable[Layout]) -> list[Layout]:
    from ..spaces.floor import Layout

    return [layouts] if isinstance(layouts, Layout) else list(layouts)


def check(layouts: Layout | Iterable[Layout], *, rules: str = "commercial") -> list[Problem]:
    """What keeps the telecommunications rooms from serving a floor, or a building.

    * ``none``: a floor with work areas and no telecommunications room, or a work area nothing
      serves;
    * ``reach``: a room past the longest permanent link, or with no way to it;
    * ``stack`` (a warning): a telecommunications room that stands over no telecommunications,
      equipment or entrance room of the floor below, so its riser has to run sideways.

    Parameters
    ----------
    layouts
        A floor layout, or the floors of a building in one coordinate system, as
        ``ifc.building_from_ifc`` reads them.
    rules
        The ``link_rules`` row whose slack and longest link apply.

    Returns
    -------
    list[Problem]
        The problems found, floor by floor.
    """
    floors = _floors(layouts)
    source = link_rules(rules).source
    out: list[Problem] = []
    for lay in floors:
        on = f"{lay.floor.name}: " if len(floors) > 1 else ""
        found = runs(lay, rules=rules)
        if found and not any(s.kind in _SOURCES for s in lay.spaces):
            out.append(Problem("none", f"{lay.floor.name} has {len(found)} work area"
                               f"{'s' * (len(found) != 1)} and no telecommunications room.",
                               tuple(r.room for r in found)))  # fmt: skip
            continue
        for r in found:
            if r.ok:
                continue
            refs = tuple(n for n in (r.room, r.source) if n)
            if not r.source:
                out.append(Problem("none", f"{on}{r.room} has no telecommunications room; "
                                   "serve() finds the nearest.", refs))  # fmt: skip
            elif r.length_m is None:
                out.append(Problem("reach", f"{on}No way on the plan from {r.source} to {r.room}.",
                                   refs))  # fmt: skip
            else:
                out.append(Problem("reach", f"{on}{r.room} is up to {r.length_m:g} m from "
                                   f"{r.source}; a permanent link is at most {r.limit_m:g} m.",
                                   refs, source=source))  # fmt: skip
    return out + _stacking(floors)


def _stacking(floors: list[Layout]) -> list[Problem]:
    out = []
    levels = sorted(
        (f for f in floors if f.floor.level is not None), key=lambda f: f.floor.level or 0
    )
    for below, here in pairwise(levels):
        under = [s for s in below.spaces if s.kind in _BELOW]
        for s in here.spaces:
            if s.kind != "telecommunications-room" or not under:
                continue
            box = bounding_box(s.outline)
            if not any(boxes_overlap(box, bounding_box(u.outline)) for u in under):
                names = " or ".join(u.name for u in under)
                out.append(Problem("stack", f"{here.floor.name}: {s.name} does not stand over "
                                   f"{names} on {below.floor.name}.", (s.name,),
                                   "warning"))  # fmt: skip
    return out


def suggest(layout: Layout, *, rules: str = "commercial") -> tuple[Suggestion, ...]:
    """Where one more telecommunications room would help most: the support and service rooms that
    are no tenant's, from which a cable reaches rooms that are out of reach today.

    Parameters
    ----------
    layout
        The floor layout.
    rules
        The ``link_rules`` row whose slack and longest link apply.

    Returns
    -------
    tuple[Suggestion, ...]
        The rooms, the one that brings the most within reach first, then the one with the
        shortest runs. Empty when every room is within reach, or no such room would help.
    """
    lr = link_rules(rules)
    measured = _measured(layout, rules, nearest=True)
    out_of_reach = [room for room, _, run in measured if not run.ok]
    if not out_of_reach:
        return ()
    ground = _Plan(layout)
    found = []
    for s in layout.spaces:
        use = use_of(s)
        if s.tenant or use is None or use.group not in ("support", "services"):
            continue
        ways = ground.ways(_middle(s))
        reached = [r for r in (_run(layout, ways, s, room, lr) for room in out_of_reach)
                   if r.ok and r.length_m is not None]  # fmt: skip
        if reached:
            found.append(Suggestion(s.name, tuple(r.room for r in reached),
                                    max(r.length_m or 0.0 for r in reached)))  # fmt: skip
    return tuple(sorted(found, key=lambda f: (-len(f.brings), f.longest_m, f.room)))


def plan(layout: Layout, *, rules: str = "commercial", **options: Any) -> Drawing:
    """The floor plan with the longest cable each work area could need, in red where it is past
    the longest permanent link.

    Parameters
    ----------
    layout
        The floor layout, its work areas' ``served_by`` set.
    rules
        The ``link_rules`` row whose slack and longest link apply.
    options
        What ``spaces.floor_plan.floor_plan`` takes; the rooms are colored by use unless
        ``spaces_by`` says otherwise.

    Returns
    -------
    Drawing
        The plan at full size, in millimeters.
    """
    from ..spaces.floor_plan import floor_plan

    d = floor_plan(layout, **{"spaces_by": "use", "grouped": False, **options})
    x0, _, x1, _ = bounding_box(layout.floor.outline)
    wide = x1 - x0
    text = min(1000.0, max(300.0, wide / 120))
    d.styles |= {
        "run": Style(layer="cabling/runs", stroke="#127a55", width=wide / 1000),
        "run-long": Style(layer="cabling/runs", stroke="#b42318", width=wide / 1000),
        "run-label": Style(layer="cabling/runs/labels", color="#127a55"),
        "run-long-label": Style(layer="cabling/runs/labels", color="#b42318"),
    }
    names = [i for i in d.items if isinstance(i, Text)]  # stay over the runs
    d.items = [i for i in d.items if not isinstance(i, Text)]
    drawn = [r for r in runs(layout, rules=rules) if r.points]
    for r in sorted(drawn, key=lambda r: r.ok):  # where they share a way, the ones that reach show
        d.add(Polyline(r.points, style="run" if r.ok else "run-long",
                       title=f"{r.source} to {r.room}: {r.length_m:g} m"))  # fmt: skip
    d.items += [replace(i, halo="#ffffff") for i in names]
    rooms = {s.name: bounding_box(s.outline) for s in layout.spaces}
    for r in drawn:
        x, y = r.points[-1]
        x0, y0, x1, y1 = rooms[r.room]
        said = f"{r.length_m:g} m"
        size = min(text, text * (x1 - x0 - 200) / text_width(said, text))
        west, north = x - x0 < x1 - x, y - y0 < y1 - y  # the label stays inside the room's corner
        d.add(Text(x + 100 if west else x - 100, y + size * 0.8 if north else y - size * 0.8, said,
                   size, anchor="start" if west else "end", halo="#ffffff",
                   style="run-label" if r.ok else "run-long-label"))  # fmt: skip
    return d


SCHEDULE_HEADER = ("Floor", "Room", "Served from", "Longest run (m)", "Limit (m)", "Status")


def schedule(layouts: Layout | Iterable[Layout], *, rules: str = "commercial") -> list[tuple]:
    """A row for each work area, with the columns of ``SCHEDULE_HEADER``.

    Parameters
    ----------
    layouts
        A floor layout, or the floors of a building.
    rules
        The ``link_rules`` row whose slack and longest link apply.

    Returns
    -------
    list[tuple]
        The rows.
    """
    return [(lay.floor.name, r.room, r.source or "none",
             "" if r.length_m is None else f"{r.length_m:.1f}", f"{r.limit_m:g}",
             "ok" if r.ok else "out of reach" if r.source else "not served")
            for lay in _floors(layouts) for r in runs(lay, rules=rules)]  # fmt: skip


def schedule_csv(layouts: Layout | Iterable[Layout], *, rules: str = "commercial") -> str:
    """The rows of ``schedule`` as CSV text, under a header row.

    Parameters
    ----------
    layouts
        A floor layout, or the floors of a building.
    rules
        The ``link_rules`` row whose slack and longest link apply.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    from ..spaces.keys import space_key

    floors = _floors(layouts)
    ids = [space_key(next(s for s in lay.spaces if s.name == r.room))
           for lay in floors for r in runs(lay, rules=rules)]  # fmt: skip
    return csv_text(SCHEDULE_HEADER, schedule(floors, rules=rules), ids)


def schedule_table(layouts: Layout | Iterable[Layout], *, rules: str = "commercial",
                   text_mm: float = 2.0, title: str = "Rooms served") -> Table:  # fmt: skip
    """The rows of ``schedule`` as a table to place on a sheet.

    Parameters
    ----------
    layouts
        A floor layout, or the floors of a building.
    rules
        The ``link_rules`` row whose slack and longest link apply.
    text_mm
        The text height on paper.
    title
        The table's title.

    Returns
    -------
    Table
        The schedule.
    """
    cols = [Column("Floor", 24), Column("Room", 32), Column("Served from", 24),
            Column("Longest run (m)", 26, "end"), Column("Limit (m)", 18, "end"),
            Column("Status", 22)]  # fmt: skip
    note = "Estimated square to the building, before outlets and trays are placed."
    return Table(title, cols, schedule(layouts, rules=rules), text_mm, notes=[note])
