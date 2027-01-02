"""Two more pages of the density report (``routing.density_report``) for a hall whose study names
its pods (``TrayRecords.pods``): the whole cable plant at a glance, without a plan to read.

* ``seating_pages(case)``: every rack as one square, set out as on the floor, with the number of
  cables that land in it; over each pod, its cables, how many of them leave it, and the fill at its
  door.
* ``backbone_pages(case)``: the trays from each start rack as a subway map. The line is as wide as
  the cables in it and takes the color of the share of the limit in use; each stop is a pod, or the
  racks, that take their cables there. A tray with branches of its own is a line of its own.

>>> from ictdesign.routing.tray_records import example, run
>>> case = run(example())
>>> [p.d.title for p in (*seating_pages(case), *backbone_pages(case))]
['The hall as a seating chart', 'The trays from MDA as a subway map']
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from statistics import median
from typing import TYPE_CHECKING

from ..draw import Circle, text_width, truncate
from ..precision import EPS, fmt
from ..spaces.keys import rack_key, rack_name
from .branch_views import STATUS_COLORS
from .density_pods import _doors, _pct
from .density_report import (
    _FOOT,
    _INK,
    _MARGIN,
    _MUTED,
    _WIDTH,
    OVER_COLOR,
    SHARE_COLORS,
    _listed,
    _many,
    _Page,
    share_color,
    share_words,
)

if TYPE_CHECKING:
    from .branches import Branch, Branches, Exit
    from .tray_records import TrayCase

__all__ = ["backbone_pages", "seating_pages"]

_SHADES = ("#dbe9f9", "#9ec5f4", "#5598e7", "#1c5cab")  # few cables to many
_START = "#d6336c"  # the frame of a rack the cables are followed from
_SEAT_W, _SEAT_H = (10.5, 24.0), (8.0, 14.0)  # a square's least and most, in mm on the page
_LABEL = 6.0  # the room over a row for its pods' names
_APART, _AISLE = 1.5, 0.45  # racks this many widths apart have a gap this wide between squares
_STOPS = 8  # stops to a strip of the map
_STRIP = 78.0  # from one strip to the next
_STUB = 19.0  # a branch on the map, whatever its length in the hall
_LINE = (1.2, 9.0)  # the map's thinnest line and its widest


# --- the seating chart ------------------------------------------------------------


@dataclass(frozen=True)
class _Seat:
    """A rack: its ``key``, ``name`` and ``pod``, the ``cables`` that land in it, and where it
    sits, in squares."""

    key: str
    name: str
    pod: str
    cables: int
    u: float
    v: float


def _spread(at: Sequence[float], size: Sequence[float]) -> dict[float, float]:
    """Where each of these centers goes, in squares: racks side by side are one square apart, and
    an aisle is a narrow gap. Racks that don't overlap on the floor don't on the page."""
    least, usual = min(size), median(size)
    out: dict[float, float] = {}
    here = 0.0
    was: float | None = None
    for c in sorted(set(at)):
        if was is not None:
            here += min((c - was) / least, 1.0) + (_AISLE if c - was > _APART * usual else 0.0)
        out[c] = here
        was = c
    return out


def _seats(case: TrayCase) -> list[_Seat]:
    study = case.study
    landed: Counter[str] = Counter()
    for x in study.loads:
        r = study.routes[x.route]
        landed[r.a] += x.quantity
        landed[r.b] += x.quantity
    pod_of = {n: pod for pod, names in case.pods.items() for n in names}
    racks = study.layout.racks
    boxes = [r.box_mm for r in racks]
    mid = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in boxes]
    us = _spread([m[0] for m in mid], [b[2] - b[0] for b in boxes])
    vs = _spread([m[1] for m in mid], [b[3] - b[1] for b in boxes])
    out = []
    for rack, (u, v) in zip(racks, mid, strict=True):
        name, key = rack_name(study.layout, rack), rack_key(study.layout, rack)
        out.append(_Seat(key, name, pod_of.get(name, ""), landed[key], us[u], vs[v]))
    return out


def _cut(at: Iterable[float], room: float,
         pods: Iterable[tuple[float, float]] = ()) -> list[tuple[float, float]]:  # fmt: skip
    """These places in squares cut into pages with ``room`` squares each: the first and the last
    place on each. A page ends where it parts the fewest ``pods`` (the first and last place of
    each), if that leaves it at least half full."""
    places, spans = sorted(set(at)), list(pods)
    out: list[tuple[float, float]] = []
    while places:
        fit = [c for c in places if c + 1 - places[0] <= room + EPS]
        last = fit[-1]
        if len(fit) < len(places):
            half = [c for c in fit if c + 1 - places[0] >= room / 2] or fit
            last = min(half, key=lambda c: (sum(lo <= c < hi for lo, hi in spans), -c))
        out.append((places[0], last))
        places = [c for c in places if c > last]
    return out


def _steps(counts: Sequence[int]) -> tuple[int, ...]:
    """Round figures that cut the counts into four shades at most: where each next one starts."""
    most = max(counts, default=0)
    if most < 1:
        return ()
    nice = (m * 10**k for k in itertools.count() for m in (1, 2, 5))
    step = next(n for n in nice if n * len(_SHADES) > most)
    return tuple(step * i for i in range(1, len(_SHADES)) if step * i <= most)


def _shade(n: int, steps: tuple[int, ...]) -> str:
    return _SHADES[sum(n >= s for s in steps)]


def seating_pages(case: TrayCase) -> list[_Page]:
    """The seating chart, on more than one page where the squares would be too small to read.

    Parameters
    ----------
    case
        The study, run.

    Returns
    -------
    list
        The pages, none where the study names no pods.
    """
    seats = _seats(case) if case.pods else []
    if not seats:
        return []
    starts = set(case.starts)
    steps = _steps([s.cables for s in seats if s.name not in starts])
    said = _pod_words(case)
    pods = [[s for s in seats if s.pod == pod] for pod in {s.pod for s in seats if s.pod}]
    wide = [(min(s.u for s in row), max(s.u for s in row)) for row in pods]
    deep = [(min(s.v for s in row), max(s.v for s in row)) for row in pods]
    parts = [(u, v) for v in _cut((s.v for s in seats), 11.0, deep)
             for u in _cut((s.u for s in seats), _WIDTH / _SEAT_W[0], wide)]  # fmt: skip
    shown = [[s for s in seats if u[0] <= s.u <= u[1] and v[0] <= s.v <= v[1]] for u, v in parts]
    shown = [part for part in shown if any(s.cables or s.name in starts for s in part)]
    out = len(seats) - sum(map(len, shown))
    pages = []
    for i, part in enumerate(shown):
        says = ("Every rack is one square, set out as on the floor, with the number of cables that "
                "land in it.")  # fmt: skip
        if len(shown) > 1:
            says += f" Part {i + 1} of {len(shown)}."
        p = _Page("The hall as a seating chart" + (", continued" if i else ""), says,
                  case.records.name)  # fmt: skip
        y = _sit(p, part, starts, steps, said)
        if out:
            p.text(_MARGIN, y, f"{_many(out, 'rack')} on parts of the floor where no cable lands "
                   f"{'is' if out == 1 else 'are'} left out.", 2.7, _MUTED)  # fmt: skip
        pages.append(p)
    return pages


def _pod_words(case: TrayCase) -> dict[str, tuple[str, str, str]]:
    """What is said of each pod: its cables, its fill, and the color of that."""
    study = case.study
    keys = {rack_name(study.layout, r): rack_key(study.layout, r) for r in study.layout.racks}
    doors = {pod: d for d in _doors(case) for pod in d.pods}
    out = {}
    for pod, names in case.pods.items():
        mine = {keys[n] for n in names}
        every = away = 0
        for x in study.loads:
            r = study.routes[x.route]
            ends = (r.a in mine) + (r.b in mine)
            every += x.quantity if ends else 0
            away += x.quantity if ends == 1 else 0
        says = _many(every, "cable")
        if 0 < away < every:
            says += f", {away:,} to other racks"
        fill, color = "", _MUTED
        if pod in doors:
            f = doors[pod].tray.fill
            fill = f"{_pct(f.fill_pct)} fill" + (" OVER" if f.status == "over" else "")
            color = STATUS_COLORS[f.status]
        out[pod] = (says, fill, color)
    return out


def _sit(p: _Page, seats: list[_Seat], starts: set[str], steps: tuple[int, ...],
         said: dict[str, tuple[str, str, str]]) -> float:  # fmt: skip
    u0, v0 = min(s.u for s in seats), min(s.v for s in seats)
    wide, deep = max(s.u for s in seats) - u0 + 1, max(s.v for s in seats) - v0 + 1
    tops: dict[str, float] = {}  # the row each pod's name goes over
    for s in seats:
        if s.pod:
            tops[s.pod] = min(tops.get(s.pod, s.v), s.v)
    named = sorted(set(tops.values()))
    top = p.y + 1.0
    w = min(_WIDTH / wide, _SEAT_W[1])
    h = min((_FOOT - 20.0 - top - _LABEL * len(named)) / deep, _SEAT_H[1])

    def at(s: _Seat) -> tuple[float, float]:
        over = sum(v <= s.v for v in named)
        return _MARGIN + (s.u - u0) * w, top + (s.v - v0) * h + _LABEL * over

    short = False
    for s in seats:
        x, y = at(s)
        short |= _seat(p, s, x + 0.4, y + 0.4, w - 0.8, h - 0.8, s.name in starts, steps)
    for v in named:
        here = sorted((min(at(s)[0] for s in seats if s.pod == pod and s.v == v), pod)
                      for pod, row in tops.items() if row == v)  # fmt: skip
        y = top + (v - v0) * h + _LABEL * (named.index(v) + 1) - 1.4
        for (x, pod), after in itertools.zip_longest(here, here[1:]):
            _pod_line(p, x + 0.4, y, (after[0] if after else _MARGIN + _WIDTH) - x - 2.0, pod,
                      *said[pod])  # fmt: skip
    return _seat_key(p, seats, steps, starts, top + deep * h + _LABEL * len(named) + 5.0,
                     short)  # fmt: skip


def _pod_line(p: _Page, x: float, y: float, room: float, pod: str, says: str, fill: str,
              color: str) -> None:  # fmt: skip
    """A pod's name, then as much of what is said of it as there is room for: its fill first."""
    name = truncate(pod, 3.4, room)
    p.text(x, y, name, 3.4)
    x, room = x + text_width(name, 3.4) + 2.5, room - text_width(name, 3.4) - 2.5
    for what, c in ((fill, color), (says, _MUTED)):
        if what and text_width(what, 2.6) <= room:
            p.text(x, y, what, 2.6, c)
            x, room = x + text_width(what, 2.6) + 2.5, room - text_width(what, 2.6) - 2.5


def _seat(p: _Page, s: _Seat, x: float, y: float, w: float, h: float, start: bool,
          steps: tuple[int, ...]) -> bool:  # fmt: skip
    """One rack's square. Returns whether its name was cut short."""
    said = _MUTED
    title = f"{s.name}{f' in {s.pod}' if s.pod else ''}: {_many(s.cables, 'cable')}"
    if start:
        p.box(x + 0.3, y + 0.3, w - 0.6, h - 0.6, "#ffffff", stroke=_START, width=0.7, title=title)
    elif s.cables:
        fill = _shade(s.cables, steps)
        p.box(x, y, w, h, fill, title=title)
        said = "#ffffff" if fill == _SHADES[-1] else _INK
    else:
        p.box(x + 0.15, y + 0.15, w - 0.3, h - 0.3, "#ffffff", stroke="#b8bec4", width=0.25,
              dash=(1.0, 0.8), title=title)  # fmt: skip
    said = _INK if start else said
    mid, size = x + w / 2, min(max(h / 3.7, 2.5), 3.4)
    name, small = _fits(s.name, size, w - 1.0)
    p.text(mid, y + h / 2 - 0.2 * size, name, small, said, "middle")
    p.text(mid, y + h / 2 + 1.08 * size, f"{s.cables:,}" if s.cables else "none", size, said,
           "middle")  # fmt: skip
    return name != s.name


def _fits(name: str, size: float, room: float) -> tuple[str, float]:
    """A rack's name and its text size: the whole name, or as many of its last parts as fit, which
    tell it from its neighbors."""
    parts = name.split("-")
    for i in range(len(parts)):
        for s in (size, 2.5):
            if text_width(end := "-".join(parts[i:]), s) <= room:
                return end, s
    end = parts[-1]
    while end and text_width("…" + end, 2.5) > room:
        end = end[1:]
    return "…" + end, 2.5


def _seat_key(p: _Page, seats: list[_Seat], steps: tuple[int, ...], starts: set[str],
              y: float, short: bool) -> float:  # fmt: skip
    """The key, and whether names were cut ``short``. Returns where the next line goes."""
    x = _MARGIN
    says = "Cables that land in a rack:"
    p.text(x, y, says, 2.7, _MUTED)
    x += text_width(says, 2.7) + 4.0
    lows = (1, *steps)
    for i, low in enumerate(lows):
        high = lows[i + 1] - 1 if i + 1 < len(lows) else None
        if high is None:
            label = f"{low:,} or more"
        else:
            label = f"{low:,} to {high:,}" if high > low else f"{low:,}"
        p.box(x, y - 2.5, 3.4, 3.0, _SHADES[i])
        p.text(x + 4.6, y, label, 2.7)
        x += text_width(label, 2.7) + 10.0
    if any(s.name in starts for s in seats):
        p.box(x + 0.3, y - 2.3, 3.0, 2.7, "#ffffff", stroke=_START, width=0.7)
        p.text(x + 4.6, y, "where the report follows the cables from", 2.7)
    says = ("The fill beside a pod’s name is that of the tray over it, where it is fullest. A "
            "cable between two racks is counted in both.")  # fmt: skip
    if short:
        says += " A long name is cut to its last part."
    return p.block(_MARGIN, y + 5.0, says, 2.7, _WIDTH, _MUTED)


# --- the subway map ------------------------------------------------------------


@dataclass(frozen=True)
class _Ride:
    """A piece of a line: the tray it is, the ``cables`` from the start in it, the ``share`` of
    its limit in use where that is most, and whether it is ``over``."""

    pathway: str
    cables: int
    share: float
    over: bool
    width_mm: float


@dataclass(frozen=True)
class _Stub:
    """What leaves a line at a stop: who it goes ``to``, the ``ride`` there, whether it goes
    ``up`` the page, and the ``line`` it is where it has branches of its own."""

    to: str
    ride: _Ride
    up: bool
    line: int = 0


@dataclass(frozen=True)
class _Stop:
    """A stop, ``at_mm`` from the start: the ``ride`` to it, the ``stubs`` that leave there, and
    the racks that take their cables straight from the line (``drops``)."""

    at_mm: float
    ride: _Ride
    stubs: tuple[_Stub, ...] = ()
    drops: tuple[str, ...] = ()
    dropped: int = 0


@dataclass
class _Line:
    number: int
    start: str
    cables: int
    at_mm: float
    stubs: tuple[_Stub, ...] = ()  # those that leave at its first station
    stops: list[_Stop] = field(default_factory=list)


class _Map:
    """The lines from one start rack."""

    def __init__(self, case: TrayCase, start: str):
        self.tree: Branches = case.study.branches(start)
        study = case.study
        keys = {rack_name(study.layout, r): rack_key(study.layout, r) for r in study.layout.racks}
        self.pod_of = {keys[n]: pod for pod, names in case.pods.items() for n in names}
        self.pods = tuple(case.pods)
        self.lines: list[_Line] = []
        roots = [b for b in self.tree.branches if b.parent is None]
        if roots:
            first = max(roots, key=lambda b: (b.count, -b.number))
            others = [b for b in roots if b is not first]
            line = self._new(start, sum(b.count for b in roots), 0.0)
            line.stubs = self._stubs(others, first)
            self._follow(line, first)

    def _new(self, start: str, cables: int, at_mm: float) -> _Line:
        line = _Line(len(self.lines) + 1, start, cables, at_mm)
        self.lines.append(line)
        return line

    def _under(self, b: Branch) -> list[Branch]:
        """A branch and every one that leaves it, or leaves one of those."""
        out = [b]
        for x in b.exits:
            if x.branch is not None:
                out += self._under(self.tree.branch(x.branch))
        return out

    def _named(self, racks: Iterable[str]) -> str:
        """Who these racks are: their pods, or the racks that are in none."""
        racks = list(dict.fromkeys(racks))
        mine = {self.pod_of.get(r, "") for r in racks}
        if "" not in mine:
            return _listed([n for n in self.pods if n in mine]) if len(mine) < 3 else (
                f"{len(mine)} pods")  # fmt: skip
        if len(racks) < 3:
            return _listed([self.tree.name(r) for r in racks])
        return f"{self.tree.name(racks[0])} and {len(racks) - 1} more"

    def _stubs(self, branches: list[Branch], main: Branch) -> tuple[_Stub, ...]:
        """The branches that leave a line where it runs on as ``main``, one each way where it can
        be, and a line of its own for each that branches again."""
        out: list[_Stub] = []
        for b in branches:
            every = self._under(b)
            up = _left(main.heading, b.heading)
            if any(s.up == up for s in out) and not any(s.up != up for s in out):
                up = not up
            drops = [x.to for n in every for x in n.exits if x.branch is None]
            rides = [_ride(n, n.start_mm, n.end_mm) for n in every]
            worst = max(rides, key=lambda r: (r.over, r.share))
            ride = replace(worst, cables=b.count)
            number = 0
            if sum(any(x.branch is None for x in n.exits) for n in every) > 1:
                line = self._new(b.pathway, b.count, b.start_mm)
                number = line.number
                self._follow(line, b)
            out.append(_Stub(self._named(drops), ride, up, number))
        return tuple(out)

    def _follow(self, line: _Line, b: Branch) -> None:
        """Lay the line along ``b`` to its end, then on along the largest tray that goes on."""
        here = b.start_mm
        ends = [x for x in b.exits if x.branch is not None and x.at_mm == b.end_mm]
        on = max(ends, key=lambda x: (x.count, -(x.branch or 0)), default=None)
        for at_mm, leaving in itertools.groupby(b.exits, key=lambda x: x.at_mm):
            group: list[Exit] = list(leaving)
            drops = tuple(x.to for x in group if x.branch is None)
            dropped = sum(x.count for x in group if x.branch is None)
            off = [self.tree.branch(x.branch) for x in group
                   if x.branch is not None and x is not on]  # fmt: skip
            was = line.stops[-1] if line.stops else None
            if was and not off and was.drops and not was.stubs and was.ride.pathway == b.pathway:
                ride = _worse(was.ride, _ride(b, here, at_mm))
                line.stops[-1] = replace(was, ride=ride, drops=was.drops + drops,
                                         dropped=was.dropped + dropped)  # fmt: skip
            else:
                stop = _Stop(at_mm, _ride(b, here, at_mm), (), drops, dropped)
                line.stops.append(stop)
                i = len(line.stops) - 1
                line.stops[i] = replace(stop, stubs=self._stubs(off, b))
            here = at_mm
        if on is not None and on.branch is not None:
            self._follow(line, self.tree.branch(on.branch))

    def called(self, stop: _Stop) -> str:
        return self._named(stop.drops)


def _ride(b: Branch, a_mm: float, b_mm: float) -> _Ride:
    """A branch from ``a_mm`` to ``b_mm`` from the start."""
    steps = [s for s in b.steps if s.end_mm > a_mm and s.start_mm < b_mm] or [b.steps[0]]
    worst = max((_step_share(t.fill_pct, t.limit_pct, t.status) for s in steps for t in s.tiers),
                default=(False, 0.0))  # fmt: skip
    return _Ride(b.pathway, steps[0].count, worst[1], worst[0], b.width_mm)


def _step_share(fill_pct: float, limit_pct: float, status: str) -> tuple[bool, float]:
    share = 100 * fill_pct / limit_pct if limit_pct else (math.inf if fill_pct else 0.0)
    return status == "over", share


def _worse(one: _Ride, two: _Ride) -> _Ride:
    top = max(one, two, key=lambda r: (r.over, r.share))
    return replace(one, share=top.share, over=top.over)


_WAYS = ("north", "east", "south", "west")


def _left(main: str, off: str) -> bool:
    """Whether one heading turns left from the other, which is up the page for a line drawn from
    left to right."""
    if main not in _WAYS or off not in _WAYS:
        return True
    return (_WAYS.index(off) - _WAYS.index(main)) % 4 != 1


def backbone_pages(case: TrayCase) -> list[_Page]:
    """The subway map from each start rack, two strips to a page.

    Parameters
    ----------
    case
        The study, run.

    Returns
    -------
    list
        The pages, none where the study names no pods.
    """
    pages: list[_Page] = []
    for start in case.starts if case.pods else ():
        m = _Map(case, start)
        strips = [(line, i) for line in m.lines for i in range(0, len(line.stops), _STOPS)]
        for k in range(0, len(strips), 2):
            p = _Page(f"The trays from {start} as a subway map" + (", continued" if k else ""),
                      f"{_many(m.lines[0].cables, 'cable')} "
                      f"{'leaves' if m.lines[0].cables == 1 else 'leave'} {start}. Each stop is "
                      "where a pod takes its share.", case.records.name)  # fmt: skip
            here = strips[k : k + 2]
            y = p.y + _STRIP / 2
            for line, i in here:
                _strip(p, m, line, i, y)
                y += _STRIP
            _map_key(p, m, y - _STRIP / 2 + 4.0)
            pages.append(p)
    return pages


def _wide(cables: int, most: int) -> float:
    return max(_LINE[1] * cables / most, _LINE[0])


def _strip(p: _Page, m: _Map, line: _Line, i: int, y: float) -> None:
    """A line, or as many of its stops as a strip holds from the ``i``th on."""
    most = m.lines[0].cables
    stops = line.stops[i : i + _STOPS]
    x0 = _MARGIN + 28.0
    pitch = min((_WIDTH - 28.0 - 14.0) / len(stops), 90.0)
    xs = [x0 + pitch * (k + 1) for k in range(len(stops))]
    a = x0
    for s, x in zip(stops, xs, strict=True):
        high = _wide(s.ride.cables, most)
        p.box(a, y - high / 2, x - a, high, share_color(s.ride.share, s.ride.over),
              title=f"{s.ride.pathway}: {_many(s.ride.cables, 'cable')}")  # fmt: skip
        a = x
    if i + _STOPS < len(line.stops):
        p.text(a + 3.0, y + 1.0, "goes on", 2.5, _MUTED)
    if not i:
        for stub in line.stubs:
            _stub(p, stub, x0, y, pitch, most)
    a = x0
    for s, x in zip(stops, xs, strict=True):
        for stub in s.stubs:
            _stub(p, stub, x, y, pitch, most)
        _said(p, s.ride, (a + x) / 2, y + _wide(s.ride.cables, most) / 2 + 4.2, x - a)
        a = x
    for s, x in zip(stops, xs, strict=True):
        p.d.add(Circle(x, y, 1.9, fill="#ffffff", stroke=_INK, width=0.6))
        if s.drops:
            free = not any(stub.up for stub in s.stubs)
            _name_stop(p, m.called(s), _many(s.dropped, "cable"), x, y, free, pitch)
    p.d.add(Circle(x0, y, 3.0, fill="#ffffff", stroke=_INK, width=0.9))
    first = line.start if line.number == 1 else f"Line {line.number}"
    p.text(x0 - 5.0, y + (0.0 if i or line.number > 1 else 1.2), truncate(first, 3.6, 23.0), 3.6,
           _INK, "end")  # fmt: skip
    under = "continued" if i else (line.start if line.number > 1 else "")
    if under:
        p.text(x0 - 5.0, y + 4.0, truncate(under, 2.5, 23.0), 2.5, _MUTED, "end")


def _said(p: _Page, r: _Ride, x: float, y: float, room: float) -> None:
    """The figures under a piece of a line."""
    room -= 2.0
    share = share_words(r.share) + (" OVER" if r.over else "")
    p.text(x, y, truncate(share, 3.1, room), 3.1, OVER_COLOR if r.over else _INK, "middle")
    p.text(x, y + 3.6, truncate(_many(r.cables, "cable"), 2.5, room), 2.5, _MUTED, "middle")
    p.text(x, y + 7.0, truncate(r.pathway, 2.5, room), 2.5, _MUTED, "middle")


def _stub(p: _Page, s: _Stub, x: float, y: float, pitch: float, most: int) -> None:
    w, way = _wide(s.ride.cables, most), -1 if s.up else 1
    end = y + way * _STUB
    p.box(x - w / 2, min(y, end), w, _STUB, share_color(s.ride.share, s.ride.over),
          title=f"{s.to}: {_many(s.ride.cables, 'cable')}")  # fmt: skip
    p.d.add(Circle(x, end, 1.9, fill="#ffffff", stroke=_INK, width=0.6))
    name = f"Line {s.line}: {s.to}" if s.line else s.to
    share = share_words(s.ride.share) + (" OVER" if s.ride.over else "")
    rows = ((name, 3.1, _INK), (_many(s.ride.cables, "cable"), 2.5, _MUTED),
            (f"{share} in {s.ride.pathway}", 2.5,
             OVER_COLOR if s.ride.over else _MUTED))  # fmt: skip
    at = end - 11.2 if s.up else end + 5.4
    for words, size, color in rows:
        p.text(x, at, truncate(words, size, pitch - 2.0), size, color, "middle")
        at += 3.7


def _name_stop(p: _Page, name: str, cables: str, x: float, y: float, free: bool,
               pitch: float) -> None:  # fmt: skip
    """The racks that take their cables straight from the line, over their stop."""
    if free:
        p.text(x, y - 10.2, truncate(name, 3.1, pitch - 2.0), 3.1, _INK, "middle")
        p.text(x, y - 6.6, truncate(cables, 2.5, pitch - 2.0), 2.5, _MUTED, "middle")
    else:  # a branch goes up there
        p.text(x + 7.0, y - 10.2, truncate(name, 2.7, pitch - 10.0), 2.7)
        p.text(x + 7.0, y - 6.6, truncate(cables, 2.5, pitch - 10.0), 2.5, _MUTED)


def _map_key(p: _Page, m: _Map, y: float) -> None:
    rides = [s.ride for line in m.lines for s in line.stops]
    rides += [b.ride for line in m.lines for b in line.stubs]
    rides += [b.ride for line in m.lines for s in line.stops for b in s.stubs]
    worst = max(rides, key=lambda r: (r.over, r.share))
    says = f"The tightest spot on the way is {worst.pathway}, at {share_words(worst.share)} of its "
    says += "limit."
    if worst.over:
        fits = [r for r in rides if r.cables == worst.cables and not r.over
                and r.width_mm > worst.width_mm + EPS]  # fmt: skip
        if fits:
            r = fits[0]
            says += (f" {r.pathway} is {fmt(r.width_mm, 'width_mm')} wide, so the same "
                     f"{_many(r.cables, 'cable')} fit there.")  # fmt: skip
    y = p.block(_MARGIN, y, says, 3.1, _WIDTH, OVER_COLOR if worst.over else _INK) + 0.8
    x = _MARGIN
    low = 0.0
    for most, color in SHARE_COLORS:
        label = f"{low:g} to {most:g}%"
        p.box(x, y - 2.5, 3.4, 3.0, color)
        p.text(x + 4.6, y, label, 2.7)
        x += text_width(label, 2.7) + 9.0
        low = most
    p.box(x, y - 2.5, 3.4, 3.0, OVER_COLOR)
    p.text(x + 4.6, y, "over the limit", 2.7)
    p.block(_MARGIN, y + 4.6, "Colors and percentages are the share of the tray’s limit in use, "
            "where it is fullest, other cables in it included. A line is as wide as the number of "
            "cables from the start in it. Distances are not to scale.", 2.7, _WIDTH,
            _MUTED)  # fmt: skip
