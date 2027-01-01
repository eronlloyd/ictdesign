"""One sheet of a hall that opens in phases: a plan for each, side by side at one scale (#994).

``phase_sheet`` draws what ``planning.floor.phases`` worked out. On each plan the cabinets that are
live, those going in now and the places still empty are told apart by their shade, their outline and
a word on each pod, so the sheet reads in black and white too. The trays laid in the phase are drawn
heavier than those that are there already, the way in for the phase's cabinets is a dashed line from
its door, and a door that opens later is crossed out. The numbers of the phase are under its plan.
``ictutils hall-plan`` writes it as ``layout-1-phases.svg``. The guide
[Open a hall in phases](https://www.ictdesign.dev/howto/open-a-hall-in-phases/) uses it.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.phases import HallBuildout, HallPhase
>>> from ictdesign.planning.floor.search import search
>>> hall = replace(example(), buildout=HallBuildout((HallPhase((1, 2, 3)), HallPhase(rest=True))))
>>> best = finish(hall, search(**hall.request(), target_value=8).designs)[0]
>>> phase_sheet(best.buildout).title
'Hall 1: phased buildout'
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from ...draw import (
    Component,
    Dim,
    Drawing,
    Group,
    Layer,
    Line,
    Polygon,
    Polyline,
    Rect,
    Text,
    Transform,
    Use,
    text_width,
    wrap,
)
from ...draw.sheets import SheetError, fit_scale
from ...geometry.plan import bounding_box
from ...precision import fmt
from ...spaces.floor import Layout, floor_plan
from ...spaces.keys import rack_name
from .rules import RuleError

if TYPE_CHECKING:
    from .phases import Buildout, PhaseEnd

__all__ = ["numbered", "phase_sheet", "said"]

# in landscape, the smallest first
PAPERS = {"A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
# plans smaller than 1:250 go on larger paper, up to A1, and those smaller than 1:500 on any
_ENOUGH = ((250, ("A3", "A2", "A1")), (500, tuple(PAPERS)), (math.inf, tuple(PAPERS)))
_EDGE, _TOP, _UNDER, _GAP = 14.0, 33.0, 21.0, 10.0
_HEAD, _LINE, _TEXT = 9.0, 4.1, 2.8  # over a plan; from one line under it to the next; their size
_INK, _MUTED, _BAD, _WAY = "#1b1f24", "#5b6470", "#b42318", "#7c3aed"
_LIVE, _NOW = "#c3c9d2", "#1f4e9e"


def numbered(what: str, numbers: Iterable[int]) -> str:
    """Numbers in words, runs of them together.

    >>> numbered("pod", [4]), numbered("pod", [1, 2, 3, 6])
    ('pod 4', 'pods 1 to 3 and 6')

    Parameters
    ----------
    what
        What they number, one of them.
    numbers
        The numbers.

    Returns
    -------
    str
        The words; ``no pods`` when there are none.
    """
    runs: list[list[int]] = []
    for n in sorted(numbers):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    if not runs:
        return f"no {what}s"
    parts = []
    for a, b in runs:
        parts += [str(a)] if a == b else [str(a), str(b)] if b == a + 1 else [f"{a} to {b}"]
    many = len(parts) > 1 or " " in parts[0]
    words = parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"
    return f"{what}{'s' if many else ''} {words}"


def said(end: PhaseEnd) -> list[str]:
    """How a hall stands at the end of a phase, in lines.

    Parameters
    ----------
    end
        One of ``Buildout.ends``.

    Returns
    -------
    list[str]
        What goes in, what is in then, the fullest tray, the power and the way in.
    """
    out = [f"Going in: {numbered('pod', end.new_pods)}, {_many(end.new_cabinets, 'cabinet')}, "
           f"{_many(end.new_cables, 'cable')}, {_many(len(end.trays), 'tray')}.",
           f"In place then: {numbered('pod', end.pods)}, {_many(end.cabinets, 'cabinet')}, "
           f"{_many(end.cables, 'cable')}."]  # fmt: skip
    handlers = tuple(g for g in end.gear if g.startswith("Air handler "))
    doors = tuple(g for g in end.gear if g.endswith(" rear door"))
    more = [f"{len(x):,} {one if len(x) == 1 else many}" for x, one, many in (
                (end.services, "service over its rows", "services over its rows"),
                (tuple(g for g in end.gear if g not in {*handlers, *doors}),
                 "cooling unit or power rack", "cooling units and power racks"),
                (handlers, "air handler", "air handlers"),
                (doors, "rear door", "rear doors"))
            if x]  # fmt: skip
    if more:
        out.append(
            f"Also going in: {' and '.join([', '.join(more[:-1]), more[-1]][len(more) < 2 :])}."
        )
    if f := end.fullest:
        limit = "" if f.limit_pct is None else f", {fmt(f.limit_pct, 'limit_pct')} allowed"
        out.append(f"Fullest tray: {f.pathway}, tray tier {f.tier}, "
                   f"{fmt(f.fill_pct, 'fill_pct', places=1)} full{limit}.")  # fmt: skip
    if p := end.power:
        less = f" ({_many(len(p.unknown), 'cabinet')} not counted)" if p.unknown else ""
        rear = (f"{fmt(p.door_kw, 'door_kw', commas=True, places=0)} to the rear doors, "
                if p.door_kw else "")  # fmt: skip
        out.append(f"Cabinets draw {fmt(p.it_kw, 'it_kw', commas=True, places=0)}{less}: "
                   f"{fmt(p.liquid_kw, 'liquid_kw', commas=True, places=0)} to the coolant, {rear}"
                   f"{fmt(p.air_kw, 'air_kw', commas=True, places=0)} to the air.")  # fmt: skip
    if end.loads:
        checks = end.loads.checks
        ok = f"{sum(c.ok for c in checks)} of {len(checks)} load checks pass"
        average = fmt(end.loads.average_kn_m2, "average_kn_m2", places=1)
        out.append(f"Floor load {average} kN/m² on average; {ok}.")
    for w in end.ways:
        if w.route:
            past = f" Its ways in pass live {numbered('pod', w.pods)}." if w.pods else ""
            out.append(f"{w.load}: {fmt(w.route.length_m, 'length_m', places=1)} at most from "
                       f"{w.route.door}.{past}")  # fmt: skip
    return out


def _many(n: int, one: str) -> str:
    return f"{n:,} {one if n == 1 else one + 's'}"


def phase_sheet(found: Buildout) -> Drawing:
    """A plan of the hall at the end of each phase, all at one scale, on one sheet.

    Parameters
    ----------
    found
        The phases, from ``phases.buildout``.

    Returns
    -------
    Drawing
        The sheet in landscape, in mm at full size: A3, or larger when the plans would be smaller
        than 1:250.

    Raises
    ------
    RuleError
        So many phases don't fit on an A0 sheet.
    """
    from ...refsheets.layout import notice

    ends, layout = found.ends, found.made.layout
    x0, y0, x1, y1 = layout.floor.bounds
    wide, high = x1 - x0, y1 - y0
    words = [[(s, _INK) for s in said(e)] + [(f"Problem: {_bare(p.message)}", _BAD)
                                             for p in e.problems] for e in ends]  # fmt: skip
    fits = {k: got for k, size in PAPERS.items() if (got := _arranged(words, wide, high, size))}
    paper = next((k for least, papers in _ENOUGH for k in papers
                  if k in fits and fits[k][0] <= least), None)  # fmt: skip
    if paper is None:
        raise RuleError(f"buildout: {len(ends)} phases don't fit on one sheet.")
    size, (scale, cols, cell, lines) = PAPERS[paper], fits[paper]
    d = Drawing(view=(0, 0, *size), units="mm",
                title=f"{found.hall.name}: phased buildout",
                desc=f"The hall at the end of each of its {len(ends)} phases.")  # fmt: skip
    for name, label in (("room", "Room"), ("cabinets", "Cabinets"), ("trays", "Trays"),
                        ("ways", "Way in"), ("words", "Words")):  # fmt: skip
        d.layers[name] = Layer(label=label)
    d.add(Rect(0, 0, *size, fill="#ffffff", stroke="#ffffff"))
    _text(d, _EDGE, 10, "Phased buildout", 3.2, _MUTED)
    d.add(Line(_EDGE, 12.5, size[0] - _EDGE, 12.5, stroke=_INK, width=0.3))
    _text(d, _EDGE, 20, found.hall.name, 7.2)
    planned = found.hall.planned()
    lead = (f"Plans at 1:{scale:g} on {paper}. "
            "Each cable keeps its way and its tray tier from the start.")  # fmt: skip
    if planned:
        lead += f" Fills are those of the scenario {planned.name}."
    _text(d, _EDGE, 28, lead, 3.4, _MUTED)
    room_ = Component("room", tuple(_room(layout)))
    tall = high / scale + _HEAD + max(len(x) for x in lines) * _LINE + 7
    for n, end in enumerate(ends):
        left = _EDGE + (n % cols) * (cell + _GAP)
        top = _TOP + (n // cols) * (tall + 4)
        title = " · ".join(s for s in (f"Phase {end.number}", end.name, end.date) if s)
        _text(d, left, top + 4, title, 4.4)
        at = Transform(1 / scale, 0, 0, 1 / scale, left - x0 / scale, top + _HEAD - y0 / scale)
        d.add(Group((Use(room_, at),), layer="room"))
        _plan(d, found, end, at)
        y = top + _HEAD + high / scale + 6
        for says, ink in lines[n]:
            _text(d, left, y, says, _TEXT, ink)
            y += _LINE
    _key(d, size)
    _text(d, _EDGE, size[1] - 7, notice(), 2.8, _MUTED)
    return d


Lines = list[list[tuple[str, str]]]  # under each plan, with their color


def _arranged(words: Lines, wide: float, high: float,
              size: tuple[int, int]) -> tuple[float, int, float, Lines] | None:  # fmt: skip
    """The plans on one size of paper, in the number of columns that makes them the largest: their
    scale, the columns, how wide one is and the lines under each plan. None when they don't fit."""
    best = None
    for cols in range(1, len(words) + 1):
        rows = math.ceil(len(words) / cols)
        cell = (size[0] - 2 * _EDGE - (cols - 1) * _GAP) / cols
        lines = [[(line, ink) for s, ink in w for line in wrap(s, _TEXT, cell)] for w in words]
        under = max(len(x) for x in lines) * _LINE + 7
        room = (size[1] - _UNDER - _TOP - (rows - 1) * 4) / rows - _HEAD - under
        try:
            scale = fit_scale(wide, high, cell, max(room, 1)).ratio
        except SheetError:
            continue
        if best is None or scale < best[0]:
            best = scale, cols, cell, lines
    return best


def _bare(message: str) -> str:
    """A problem without the phase it names first, as its plan has that over it."""
    says = message.partition(": ")[2]
    return says[0].upper() + says[1:]


def _text(d: Drawing, x: float, y: float, says: str, size: float, color: str = _INK,
          anchor: str = "start", halo: str | None = None) -> None:  # fmt: skip
    d.add(Text(x, y, says, size, color=color, anchor=anchor, halo=halo, layer="words"))


def _room(layout: Layout) -> list[Any]:
    """The empty room's walls, doors and columns, without words: a floor plan's are too small."""
    x0, y0, x1, y1 = layout.floor.bounds
    edge = 1500  # walls and the swings of their doors

    def kept(items: Iterable[Any]) -> list[Any]:
        out = []
        for it in items:
            if isinstance(it, Text | Dim) or getattr(it, "style", "").endswith("-tag"):
                continue
            if isinstance(it, Group):
                it = replace(it, items=tuple(kept(it.items)))
                if not it.items:
                    continue
            b = Drawing(items=[it]).bounds()
            if b and (b[0] < x0 - edge or b[1] < y0 - edge or b[2] > x1 + edge or b[3] > y1 + edge):
                continue
            out.append(it)
        return out

    drawn = floor_plan(Layout(layout.floor), clearances=False, problems=False, title="")
    return [_styled(drawn, it) for it in kept(drawn.items)]


def _styled(d: Drawing, it: Any) -> Any:
    """A shape with its look written on it, as the sheet doesn't have the plan's styles."""
    if isinstance(it, Group):
        return replace(it, layer="", items=tuple(_styled(d, x) for x in it.items))
    given: dict[str, Any] = {}
    if hasattr(it, "style"):
        s = d.style(it)
        given = {"style": "", "layer": "0"}
        for name in ("fill", "stroke", "width"):
            if hasattr(it, name) and getattr(it, name) is None:
                given[name] = getattr(s, name, None)
    return replace(it, **given)


def _plan(d: Drawing, found: Buildout, end: PhaseEnd, at: Transform) -> None:
    """What stands on one plan."""
    layout, n = found.made.layout, end.number

    def box(b: Sequence[float]) -> tuple[float, float, float, float]:
        (x0, y0), (x1, y1) = at.apply(b[0], b[1]), at.apply(b[2], b[3])
        return x0, y0, x1 - x0, y1 - y0

    for r in layout.racks:
        when = found.of_cabinet.get(r.rack.name, 1)
        state = "live" if when < n else "going in now" if when == n else "still empty"
        look: dict[str, Any] = {"fill": "#ffffff", "stroke": "#8a929d", "width": 0.1, "dash": True}
        if when <= n:
            look = {"fill": _LIVE if when < n else _NOW, "stroke": _INK, "width": 0.1}
        d.add(Rect(*box(r.box_mm), layer="cabinets", title=f"{rack_name(layout, r)}: {state}",
                   **look))  # fmt: skip
    for g in found.made.served.gear if found.made.served else ():
        when = found.of_gear[g.name]
        state = "live" if when < n else "going in now" if when == n else "still empty"
        look = {"fill": "#ffffff", "stroke": "#8a929d", "width": 0.1, "dash": True}
        if when <= n:
            look = {"fill": _LIVE if when < n else _NOW, "stroke": _INK, "width": 0.1}
        d.add(Rect(*box(g.box_mm), layer="cabinets", title=f"{g.name}: {state}", **look))
    for w in layout.pathways:
        if (laid := found.of_tray.get(w.name, n + 1)) > n:
            continue
        points = tuple(at.apply(*p) for p in w.points)
        width, word = (0.6, "laid now") if laid == n else (0.2, "there already")
        d.add(Polyline(points, stroke="#ffffff", width=width + 0.4, layer="trays"),
              Polyline(points, stroke=_INK, width=width, layer="trays",
                       title=f"{w.name}: {word}"))  # fmt: skip
    for k in found.partitions(n):
        x, y, w_, h = box(bounding_box(k.outline))
        w_, h = max(w_, 0.5), max(h, 0.5)
        d.add(Rect(x, y, w_, h, fill=_BAD, stroke=_BAD, width=0.1, layer="room", title=k.name))
        _text(d, x + w_ + 1, y + h / 2, k.name, 2.2, _BAD, halo="#ffffff")
    for way in end.ways:
        if way.route:
            points = tuple(at.apply(*p) for p in way.route.points)
            said_ = f"Way in for {way.load}"
            d.add(Polyline(points, stroke="#ffffff", width=1.1, layer="ways"),
                  Polyline(points, stroke=_WAY, width=0.45, dash=True, layer="ways",
                           title=said_), _head(points[-2], points[-1]))  # fmt: skip
    plan = found.made.design.plan
    areas = {f"Pod {p.number}": found.of_pod[p.number] for p in plan.pods}
    areas |= {f"MDA {m.letter}": found.of_mda[m.letter] for m in plan.mdas}
    for s in layout.spaces:
        if s.name not in areas:
            continue
        when = areas[s.name]
        x, y, w_, h = box(bounding_box(s.outline))
        word = "live" if when < n else "now" if when == n else "empty"
        says, size = f"{s.name}: {word}", 2.6
        size = min(size, size * (w_ - 1) / text_width(says, size))
        # beside the corridor in the pod's middle, where its trays and the way in run
        x, y, half = x + w_ * 0.25, y + h / 2, text_width(says, size) / 2 + 0.6
        d.add(Rect(x - half, y - size * 0.7, 2 * half, size * 1.4, fill="#ffffff", stroke=_INK,
                   width=0.1, layer="words"))  # fmt: skip
        _text(d, x, y, says, size, anchor="middle")
    _doors(d, found, end, at)


def _doors(d: Drawing, found: Buildout, end: PhaseEnd, at: Transform) -> None:
    """Each door's name beside it, and a cross on one that opens later."""
    x0, y0, x1, y1 = found.made.layout.floor.bounds
    for k in found.made.layout.floor.keepouts:
        if k.kind != "door":
            continue
        a, b, c, e = bounding_box(k.outline)
        x, y = at.apply((a + c) / 2, (b + e) / 2)
        later = found.of_door.get(k.name, 1)
        says = k.name if later <= end.number else f"{k.name}: opens in phase {later}"
        if later > end.number:
            for s in (1, -1):
                d.add(Line(x - 1.2, y - 1.2 * s, x + 1.2, y + 1.2 * s, stroke=_BAD, width=0.4,
                           layer="room", title=says))  # fmt: skip
        ink = _INK if later <= end.number else _BAD
        near = min((x - at.apply(x0, y0)[0], "start"), (at.apply(x1, y1)[0] - x, "end"))
        beside = near[0] < 3
        anchor = near[1] if beside else "middle"
        x += 2.2 * (anchor == "start") - 2.2 * (anchor == "end")
        up = 1 if y - at.apply(x0, y0)[1] < at.apply(x1, y1)[1] - y else -1
        _text(d, x, y + 2.6 * (-up if beside else up), says, 2.2, ink, anchor, "#ffffff")


def _head(a: tuple[float, float], b: tuple[float, float]) -> Polygon:
    """The arrowhead at the end of a way."""
    far = math.dist(a, b) or 1.0
    ux, uy = (b[0] - a[0]) / far, (b[1] - a[1]) / far
    back = b[0] - 2.2 * ux, b[1] - 2.2 * uy
    return Polygon((b, (back[0] - 0.9 * uy, back[1] + 0.9 * ux),
                    (back[0] + 0.9 * uy, back[1] - 0.9 * ux)),
                   fill=_WAY, stroke="#ffffff", width=0.1, layer="ways")  # fmt: skip


def _key(d: Drawing, size: tuple[int, int]) -> None:
    """What the shades and lines mean, along the foot of the sheet."""
    x, y = _EDGE, size[1] - _UNDER + 6
    for says, look in (
        ("Live", {"fill": _LIVE, "stroke": _INK}),
        ("Going in now", {"fill": _NOW, "stroke": _INK}),
        ("Still empty", {"fill": "#ffffff", "stroke": "#8a929d", "dash": True}),
    ):
        d.add(Rect(x, y - 1.6, 5, 3.2, width=0.2, layer="words", **look))
        _text(d, x + 7, y, says, 3.0)
        x += 13 + text_width(says, 3.0)
    for says, stroke, width, dash in (
        ("Tray laid now", _INK, 0.6, False),
        ("Tray there already", _INK, 0.2, False),
        ("Longest way in", _WAY, 0.45, True),
    ):
        d.add(Line(x, y, x + 9, y, layer="words", stroke=stroke, width=width, dash=dash))
        _text(d, x + 11, y, says, 3.0)
        x += 17 + text_width(says, 3.0)
    for s in (1, -1):
        d.add(Line(x, y - 1.2 * s, x + 2.4, y + 1.2 * s, stroke=_BAD, width=0.4, layer="words"))
    _text(d, x + 4.5, y, "Door that opens later", 3.0)
    x = size[0] - _EDGE - 3
    d.add(Polygon(((x, y - 4), (x + 1.6, y + 1), (x - 1.6, y + 1)), fill=_INK, stroke=_INK,
                  width=0.1, layer="words"))  # fmt: skip
    _text(d, x, y + 3.4, "N", 3.0, anchor="middle")
