"""The way in from the dock to a hall, on one sheet: a plan of every floor it crosses with the
route, and a table of every place it passes (#994).

``way_sheet`` draws what ``planning.floor.way_in`` found. The route of each load is a dashed line
from the dock's door to the hall's. A bar lies across the narrowest part of each room, and every
door, turn, lift, ramp and step has a number, which the table has too, beside what the place allows
and what the load needs. A place that stops the load is red. ``said`` is the same as plain data and
``rows`` as a table. ``ictutils hall-plan`` writes the sheet as ``layout-1-way-in.svg``. The guide
[Find the way in from the dock](https://www.ictdesign.dev/howto/way-in-from-the-dock/) uses it.

>>> from ictdesign.planning.floor.building_ways import BuildingFloor
>>> from ictdesign.planning.floor.equipment import Load
>>> from ictdesign.planning.floor.way_in import HallWayIn, hall_ways
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
>>> def wall(x, y, w, d):
...     return Keepout("Wall", rect(x, y, w, d), "wall")
>>> dock = Space("other", "Dock", rect(0, 0, 6000, 5000))
>>> hall = Space("computer-room", "Hall", rect(6200, 0, 9000, 5000))
>>> walls = [wall(-200, 0, 200, 5000), wall(-200, -200, 15_600, 200),
...          wall(-200, 5000, 15_600, 200), wall(6000, 0, 200, 5000)]
>>> doors = [Keepout("D1", rect(-200, 1000, 200, 2400), "door", 0, 3000),
...          Keepout("D2", rect(6000, 2000, 200, 1500), "door", 0, 2600)]
>>> floor = Floor("Level 1", rect(-200, -200, 15_600, 5400), walls + doors)
>>> crate = Load("Crate", 1300, 1000, 2400, 1500, side_mm=100)
>>> found = hall_ways([BuildingFloor(Layout(floor, [dock, hall]))], "Hall", [crate],
...                   HallWayIn(("D1",)), [["D2"]])
>>> print(notes(found)[0])
Crate gets from D1 to D2, the door of Hall: 6.8 m.
>>> way_sheet(found, "Hall 1").title
'Hall 1: the way in'
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ...draw import (
    Circle,
    Component,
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
)
from ...draw.sheets import Column, Table
from ...geometry.plan import bounding_box
from ...precision import fmt
from ...spaces.floor import Layout
from .phase_sheet import _room, numbered
from .way_in import _much

if TYPE_CHECKING:
    from .building_ways import BuildingFloor, Check, Place
    from .way_in import BuildingWay, HallWays, WaysIn

__all__ = ["HEADER", "notes", "rows", "said", "tables", "way_sheet"]

HEADER = ("Place", "Floor", "Needs", "Allows", "Result")
COLORS = ("#7c3aed", "#0f766e", "#1c5aa3", "#a16207")
_INK, _MUTED, _BAD, _DOUBT = "#1b1f24", "#5b6470", "#b42318", "#a16207"
_WIDE, _GAP, _TEXT, _HEAD = 390.0, 10.0, 2.6, 8.0  # in mm on paper
_RING = 2.1
_WHAT = {"wheel": "one wheel", "spread": "spread load"}
_SCALES = (50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 750, 1000, 1500, 2000)


def _length(way: BuildingWay) -> str:
    return fmt(way.length_m, "length_m", places=1)


def _phases(found: HallWays, n: int) -> str:
    """The phases one of the ways is for, in words; empty for a hall that opens at once."""
    if not found.ways[n].phase:
        return ""
    return numbered("phase", found.phases[n])


def notes(found: HallWays) -> list[str]:
    """The way in of each load, and what is wrong or unknown, in sentences.

    Parameters
    ----------
    found
        The ways.

    Returns
    -------
    list[str]
        The way to use with its length, the ways that don't pass and why not, and each problem.
    """
    out = []
    for n, w in enumerate(found.ways):
        when = f", {_phases(found, n)}" if w.phase else ""
        if best := w.best:
            out.append(f"{w.load.name} gets from {best.dock} to {best.hall_door}, the door of "
                       f"{w.hall}{when}: {_length(best)}{best.through}.")  # fmt: skip
            for x in w.others:
                if not x.ok and x.length_mm < best.length_mm:
                    out.append(f"{w.load.name}: the way from {x.dock} to {x.hall_door}"
                               f"{x.through} is shorter, {_length(x)}, but "
                               f"{x.changes[0]}.")  # fmt: skip
        out += [p.message for p in w.problems]
    return list(dict.fromkeys(out))


def _check(c: Check) -> dict[str, Any]:
    return {
        "what": c.what,
        "needs": c.value,
        "allows": c.limit,
        "unit": c.unit,
        "ok": c.ok,
        **({"assumed": True} if c.assumed else {}),
        **({"by": c.by} if c.by else {}),
    }


def _way(way: BuildingWay) -> dict[str, Any]:
    return {
        "doors": list(way.doors), "lifts": list(way.lifts), "length_m": round(way.length_m, 2),
        "ok": way.ok, "changes": list(way.changes),
        "places": [{"kind": p.kind, "name": p.name, "floor": p.story, "x_mm": round(p.at[0], 1),
                    "y_mm": round(p.at[1], 1), "ok": p.ok, "checks": [_check(c) for c in p.checks],
                    **({"why": p.why} if p.why else {})} for p in way.places],
    }  # fmt: skip


def said(found: HallWays) -> list[dict[str, Any]]:
    """The ways in as plain data.

    Parameters
    ----------
    found
        The ways.

    Returns
    -------
    list[dict]
        For each load, and each phase in which its way differs: ``load``, ``hall``, ``phases`` when
        the hall opens in some, whether a way ``ok``, the ``way`` to use or the one that needs the
        fewest changes, the ``others`` with what each needs, and the ``problems``. A way has its
        ``doors`` and ``lifts``, its ``length_m``, its ``changes``, and its ``places`` with their
        ``checks``: what the load ``needs`` and what the place ``allows``.
    """
    return [{
        "load": w.load.name, "hall": w.hall,
        **({"phases": list(found.phases[n])} if w.phase else {}),
        "ok": w.best is not None,
        "way": _way(w.nearest) if w.nearest else None,
        "others": [{"doors": list(x.doors), "lifts": list(x.lifts),
                    "length_m": round(x.length_m, 2), "ok": x.ok,
                    "changes": list(x.changes)} for x in w.others],
        "more": w.more,
        "problems": [{"kind": p.kind, "severity": p.severity, "message": p.message}
                     for p in w.problems],
    } for n, w in enumerate(found.ways)]  # fmt: skip


def _title(p: Place) -> str:
    """What a place is, in words."""
    door = p.name if "door" in p.name.lower() else f"Door {p.name}"
    return {"door": door, "turn": f"Turn in {p.name}", "floor": f"Floor of {p.name}",
            "step": f"Step at {p.name}"}.get(p.kind, p.name)  # fmt: skip


def rows(way: BuildingWay) -> list[tuple[str, str, str, str, str]]:
    """Every place a way passes, as the rows of a table.

    Parameters
    ----------
    way
        The way.

    Returns
    -------
    list[tuple[str, str, str, str, str]]
        The place, its floor, what the load needs, what the place allows, and the result, under
        ``HEADER``.
    """
    return [row for _, row in _rows(way)]


def tables(found: HallWays) -> list[tuple[str, list[tuple[str, str, str, str, str]]]]:
    """The table of each load's way, for a sheet.

    Parameters
    ----------
    found
        The ways.

    Returns
    -------
    list[tuple[str, list[tuple[str, str, str, str, str]]]]
        Its title and its ``rows``.
    """
    return [(f"Way in: {s.title}", rows(s.way)) for s in _shown(found)]


def _rows(way: BuildingWay) -> list[tuple[Place, tuple[str, str, str, str, str]]]:
    """The rows with the place of each. Floors with the same ratings share one."""
    out: list[tuple[Place, tuple[str, str, str, str, str]]] = []
    floors: dict[tuple[object, ...], int] = {}
    for p in way.places:
        if p.kind == "floor":
            key = (p.story, *((c.what, c.value, c.limit, c.assumed) for c in p.checks))
            if key in floors:
                first, row = out[floors[key]]
                out[floors[key]] = first, (f"{row[0]}, {p.name}", *row[1:])
                continue
            floors[key] = len(out)
        needs, allows, result = [], [], [p.why] if p.why else []
        for c in p.checks:
            what = _WHAT.get(c.what, c.what)
            needs.append(f"{what} {_much(c.value, c.unit)}")
            by = ", ".join(x for x in (c.by, "assumed" if c.assumed else "") if x)
            allows.append(f"{what} {_much(c.limit, c.unit)}{f' ({by})' if by else ''}")
            if c.ok:
                continue
            short = f"{what} short by {_much(c.lacks, c.unit)}"
            result.append(f"to confirm: {short}" if c.assumed else f"no: {short}")
        out.append((p, (_title(p), p.story, ", ".join(needs), ", ".join(allows),
                        "; ".join(result) or "yes")))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class _Shown:
    """One route on the sheet: its way, its color and what the table over it is called."""

    found: WaysIn
    way: BuildingWay
    color: str
    title: str


def _shown(found: HallWays) -> list[_Shown]:
    out: list[_Shown] = []
    for n, w in enumerate(found.ways):
        if (way := w.nearest) is None:
            continue
        when = f", {_phases(found, n)}" if w.phase else ""
        verdict = f"{_length(way)}, {_passes(way)}" if way.ok else (
            f"no way passes; this one needs the fewest changes, {len(way.changes)}")  # fmt: skip
        out.append(
            _Shown(
                w,
                way,
                COLORS[len(out) % len(COLORS)],
                f"{w.load.name}{when}: {way.dock} to {way.hall_door}, {verdict}",
            )
        )
    return out


def _passes(way: BuildingWay) -> str:
    n = len(way.doubts)
    return f"passes, with {n} to confirm" if n else "every check passes"


def _numbers(shown: Sequence[_Shown]) -> dict[tuple[str, str, str, float, float], int]:
    """A number for every place, the same one for two loads that pass it at the same spot."""
    out: dict[tuple[str, str, str, float, float], int] = {}
    for s in shown:
        for p in s.way.places:
            if p.kind != "floor":
                out.setdefault(_key(p), len(out) + 1)
    return out


def _key(p: Place) -> tuple[str, str, str, float, float]:
    near = 1000 if p.kind in ("turn", "room") else 1  # two loads seldom turn at one point
    return p.kind, p.name, p.story, round(p.at[0] / near), round(p.at[1] / near)


def way_sheet(found: HallWays, name: str = "") -> Drawing:
    """The ways in on one sheet, in mm at full size.

    Parameters
    ----------
    found
        The ways.
    name
        The hall's name, for the title.

    Returns
    -------
    Drawing
        A plan of every floor the ways cross, all at one scale, and under them the table of each
        load, the other ways and what is wrong or assumed.
    """
    from ...refsheets.layout import notice

    title = f"{name}: the way in" if name else "The way in"
    d = Drawing(units="mm", title=title,
                desc="The route of each load from the dock to the hall's door.")  # fmt: skip
    for layer, label in (
        ("room", "Building"),
        ("names", "Rooms"),
        ("words", "Words"),
        ("ways", "Routes"),
        ("places", "Places"),
        ("tables", "Tables"),
    ):
        d.layers[layer] = Layer(label=label)
    shown = _shown(found)
    numbers = _numbers(shown)
    crossed = {f.story for s in shown for f in s.way.floors}
    floors = [f for f in found.floors if f.name in crossed]
    d.add(Text(0, 0, title, 6, anchor="start", layer="words", color=_INK))
    y = 8.0
    if floors:
        y = _plans(d, floors, shown, numbers, y)
    for s in shown:
        y = _put(d, _table(s, numbers), y)
    other = [(s.found.load.name, x.by, _length(x), "; ".join(x.changes) or "passes, but is longer")
             for s in shown for x in s.found.others]  # fmt: skip
    if other:
        y = _put(d, Table("Other ways", [Column("Load", 40), Column("By", 110),
                                         Column("Length", 20, align="end"),
                                         Column("Why not", 220)],
                          other, _TEXT), y)  # fmt: skip
    wrong = [(p.message,) for p in found.problems]
    y = _put(d, Table("To confirm or put right", [Column("What", _WIDE)], wrong or [("Nothing.",)],
                      _TEXT), y)  # fmt: skip
    d.add(Text(0, y, notice(), 2.6, color=_MUTED, anchor="start", layer="words"))
    return d.fit(6)


def _put(d: Drawing, t: Table, y: float) -> float:
    d.add(Group((Use(Component(f"table-{y:.0f}", tuple(t.draw(0, 0))),
                     Transform(1, 0, 0, 1, 0, y)),), layer="tables"))  # fmt: skip
    return y + t.height() + _GAP


def _table(s: _Shown, numbers: dict[tuple[str, str, str, float, float], int]) -> Table:
    lines = [(str(numbers.get(_key(p), "")), *row) for p, row in _rows(s.way)]
    heads = ("No.", *HEADER)
    return Table(
        s.title,
        [
            Column(h, w, align="end" if h == "No." else "start")
            for h, w in zip(heads, _COLUMNS, strict=True)
        ],
        lines,
        _TEXT,
    )


_COLUMNS = (10.0, 70.0, 40.0, 72.0, 128.0, 70.0)


def _plans(
    d: Drawing,
    floors: Sequence[BuildingFloor],
    shown: Sequence[_Shown],
    numbers: dict[tuple[str, str, str, float, float], int],
    top: float,
) -> float:
    """The floors side by side or under each other, whichever is larger. Gives where they end."""
    sizes = [f.layout.floor.bounds for f in floors]
    wide = max(b[2] - b[0] for b in sizes)
    high = max(b[3] - b[1] for b in sizes)
    cols, scale = 1, math.inf
    for n in range(1, len(floors) + 1):
        need = max(wide / ((_WIDE - (n - 1) * _GAP) / n), high / (260 / math.ceil(len(floors) / n)))
        if need < scale:
            cols, scale = n, need
    scale = next((x for x in _SCALES if x >= scale), math.ceil(scale / 1000) * 1000)
    cell = (_WIDE - (cols - 1) * _GAP) / cols
    y, tall = top, 0.0
    for n, f in enumerate(floors):
        x0, y0, _, y1 = f.layout.floor.bounds
        if n and n % cols == 0:
            y, tall = y + tall + _HEAD + _GAP, 0.0
        left, tall = (n % cols) * (cell + _GAP), max(tall, (y1 - y0) / scale)
        d.add(Text(left, y + 3, f"{f.name}, 1:{scale:g}", 4, anchor="start", layer="words",
                   color=_INK))  # fmt: skip
        at = Transform(1 / scale, 0, 0, 1 / scale, left - x0 / scale, y + _HEAD - y0 / scale)
        _floor(d, f, at, n, {s.found.hall for s in shown})
        for k, s in enumerate(shown):
            _route(d, s, f, at, 0.7 * (k - (len(shown) - 1) / 2))
        _marks(d, f, shown, numbers, at)
    end = y + _HEAD + tall + 7
    x = 0.0
    for s in shown:
        d.add(Line(x, end, x + 9, end, stroke=s.color, width=0.6, dash=True, layer="ways"))
        says = s.title.partition(":")[0]
        d.add(Text(x + 11, end, says, 3, anchor="start", layer="words", color=_INK))
        x += 17 + text_width(says, 3)
    for color, says in ((_INK, "Passes"), (_DOUBT, "To confirm"), (_BAD, "Stops the load")):
        d.add(Circle(x + 2, end, 1.6, fill="#ffffff", stroke=color, width=0.4, layer="places"))
        d.add(Text(x + 5, end, says, 3, anchor="start", layer="words", color=_INK))
        x += 11 + text_width(says, 3)
    return end + _GAP


def _floor(d: Drawing, f: BuildingFloor, at: Transform, n: int, halls: set[str]) -> None:
    """A floor with its walls, doors, rooms, lifts, ramps and stairs."""
    floor = f.layout.floor
    bare = Layout(replace(floor, keepouts=[k for k in floor.keepouts if k.on_floor]))
    d.add(Group((Use(Component(f"floor-{n}", tuple(_room(bare))), at),), layer="room"))
    for s in f.layout.spaces:
        if f.room_name(s) in halls:
            d.add(Polygon(tuple(at.apply(*p) for p in s.outline), fill="#e8eef7", stroke="none",
                          layer="room"))  # fmt: skip
    for k in f.layout.floor.keepouts:
        if k.kind == "wall":
            d.add(Polygon(tuple(at.apply(*p) for p in k.outline), fill="#6b7280", stroke="none",
                          layer="room", title=k.name))  # fmt: skip
    for k in f.layout.floor.keepouts:
        if k.kind == "door" and k.on_floor:
            x, y, w, h = _on(bounding_box(k.outline), at)
            d.add(Rect(x, y, max(w, 0.4), max(h, 0.4), fill="#ffffff", stroke=_INK, width=0.12,
                       layer="room", title=k.name))  # fmt: skip
        elif not k.on_floor and k.z_min_mm > 0:
            x, y, w, h = _on(bounding_box(k.outline), at)
            d.add(Rect(x, y, w, h, fill="none", stroke=_MUTED, width=0.15, dash=True, layer="room",
                       title=f"{k.name}, overhead"))  # fmt: skip
    for e in f.lifts:
        x, y, w, h = _on(e.box, at)
        d.add(Rect(x, y, w, h, fill="#ffffff", stroke=_INK, width=0.2, layer="room", title=e.name),
              Line(x, y, x + w, y + h, stroke=_INK, width=0.12, layer="room"),
              Line(x, y + h, x + w, y, stroke=_INK, width=0.12, layer="room"))  # fmt: skip
    for r in f.ramps:
        x, y, w, h = _on(r.box, at)
        d.add(Rect(x, y, w, h, fill="#fdf3d7", stroke=_INK, width=0.12, layer="room",
                   title=r.name))  # fmt: skip
    for box, name in f.stairs:
        x, y, w, h = _on(box, at)
        d.add(Rect(x, y, w, h, fill="#d1d5db", stroke=_INK, width=0.12, layer="room", title=name))
        steps = max(round(max(w, h) / 1.2), 2)
        for i in range(1, steps):
            a = i / steps
            line = (x + a * w, y, x + a * w, y + h) if w >= h else (x, y + a * h, x + w, y + a * h)
            d.add(Line(*line, stroke=_INK, width=0.08, layer="room"))
    for s in f.layout.spaces:
        if s.parent is not None:
            continue
        x, y, w, h = _on(bounding_box(s.outline), at)
        says, size = f.room_name(s), 2.8
        turned = h > 1.5 * w and text_width(says, size) > w - 1
        size = min(size, size * ((h if turned else w) - 1) / text_width(says, size),
                   (w if turned else h) * 0.5)  # fmt: skip
        if size < 1.2:
            continue
        # low in the room, or in a corridor at a quarter of it, out of the way of the route
        px, py = (x + w / 2, y + h - size) if h > 12 and not turned else (x + w / 2, y + h / 2)
        if turned:
            px, py = x + size * 0.8, y + h * 0.3
        elif h <= 12:
            px, py = x + w * 0.3, y + h - size * 0.75
        d.add(Text(px, py, says, size, color=_MUTED, layer="names", halo="#ffffff",
                   rotate=90.0 if turned else 0.0))  # fmt: skip


def _on(b: Sequence[float], at: Transform) -> tuple[float, float, float, float]:
    (x0, y0), (x1, y1) = at.apply(b[0], b[1]), at.apply(b[2], b[3])
    return x0, y0, x1 - x0, y1 - y0


def _route(d: Drawing, s: _Shown, f: BuildingFloor, at: Transform, off: float) -> None:
    for w in s.way.floors:
        if w.story != f.name:
            continue
        points = tuple((x + off, y + off) for x, y in (at.apply(*p) for p in w.points))
        d.add(Polyline(points, stroke="#ffffff", width=1.2, layer="ways"),
              Polyline(points, stroke=s.color, width=0.6, dash=True, layer="ways",
                       title=s.title))  # fmt: skip
        (ax, ay), (bx, by) = points[-2:]
        far = math.dist((ax, ay), (bx, by)) or 1.0
        ux, uy = (bx - ax) / far, (by - ay) / far
        cx, cy = bx - 2.4 * ux, by - 2.4 * uy
        d.add(Polygon(((bx, by), (cx - uy, cy + ux), (cx + uy, cy - ux)), fill=s.color,
                      stroke="#ffffff", width=0.1, layer="ways"))  # fmt: skip


def _marks(
    d: Drawing,
    f: BuildingFloor,
    shown: Sequence[_Shown],
    numbers: dict[tuple[str, str, str, float, float], int],
    at: Transform,
) -> None:
    """The number of every place beside it, clear of the others, and a bar over narrow places."""
    seen: dict[int, tuple[Place, str]] = {}
    for s in shown:
        for p in s.way.places:
            here = p.story == f.name or (p.kind == "lift" and f.name in p.story.split(" to "))
            if p.kind == "floor" or not here:
                continue
            color = _BAD if not p.ok else _DOUBT if p.doubtful else _INK
            n = numbers[_key(p)]
            if n not in seen or color == _BAD:
                seen[n] = p, color
    taken = _tags(d, f, at)
    lines = [at.apply(*q) for s in shown for w in s.way.floors if w.story == f.name
             for q in w.points]  # fmt: skip
    for n, (p, color) in sorted(seen.items()):
        x, y = at.apply(*p.at)
        if p.across and p.kind == "room" and p.checks[0].limit < 2 * p.checks[0].value:
            (ax, ay), (bx, by) = (at.apply(*q) for q in p.across)
            d.add(Line(ax, ay, bx, by, stroke=color, width=0.45, layer="places",
                       title=f"Narrowest part of {p.name}"))  # fmt: skip
        spots = [(x + r * math.cos(t), y + r * math.sin(t)) for r in (4.2, 7.0, 10.0)
                 for t in (k * math.pi / 4 for k in range(8))]  # fmt: skip

        def cost(spot: tuple[float, float], x: float = x, y: float = y) -> float:
            clash = sum(math.dist(spot, q) < 2 * _RING + 0.6 for q in taken)
            near = sum(_off(spot, a, b) < _RING + 0.5 for a, b in pairwise(lines))
            return 100 * clash + 10 * near + math.dist(spot, (x, y))

        cx, cy = min(spots, key=cost)
        taken.append((cx, cy))
        title = f"{n}: {_title(p)}"
        d.add(Line(x, y, cx, cy, stroke=color, width=0.15, layer="places"),
              Circle(cx, cy, _RING, fill="#ffffff", stroke=color, width=0.4, layer="places",
                     title=title),
              Text(cx, cy, str(n), 2.4 if n < 10 else 2.0, color=color, layer="places",
                   title=title))  # fmt: skip


def _tags(d: Drawing, f: BuildingFloor, at: Transform) -> list[tuple[float, float]]:
    """The name of each door beside it. Gives where they are."""
    out = []
    for k in f.layout.floor.keepouts:
        if k.kind != "door" or not k.on_floor:
            continue
        x, y, w, h = _on(bounding_box(k.outline), at)
        half = text_width(k.name, 2.0) / 2
        cx, cy = (x + w + half + 0.8, y + h + 1.4) if w < h else (x + w + half + 0.6, y - 1.4)
        d.add(Text(cx, cy, k.name, 2.0, color=_INK, layer="names", halo="#ffffff"))
        out.append((cx, cy))
    return out


def _off(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """How far a point is from a straight piece of a line."""
    long = math.dist(a, b)
    if long == 0:
        return math.dist(p, a)
    t = ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / long**2
    t = min(max(t, 0.0), 1.0)
    return math.dist(p, (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
