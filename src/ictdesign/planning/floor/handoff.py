"""The sheets that go with a planned hall to each person who has to agree to it (#980, #994).

``handoff_pages`` draws them from the best layout, A3 in landscape:

* **Terms**: the words the plan uses, such as corridor, row and pod, each defined and marked once
  on this hall's plan. A word the hall has no use for isn't there.
* **Limits**: every rule with its value, its basis, its source and who must agree to change it,
  beside what the layout measures.
* **Architect**: the room, its columns, its doors with their use, size and swing, and the clear
  heights.
* **Structural engineer**: the floor, foot, wheel and hung loads, every type of load on the
  building, and a blank for each rating nobody has given.
* **Mechanical and electrical engineers**: the load, heat and coolant of each pod, what the hall
  takes from its feed, and the cooling units with what each has to connect to.
* A sheet for anyone else who has values to confirm.

Each sheet has the values its reader is asked to confirm (``planning.floor.assumptions``), with room
for a name and a date. What comes back goes into the hall's file: a value under ``[[confirmed]]``, a
rating in the field the sheet names. ``ictutils hall-plan --handoff`` writes the set as one PDF. The
guide [Hand a hall plan over](https://www.ictdesign.dev/howto/hand-a-hall-plan-over/) uses it.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> best = finish(hall, search(**hall.request(), target_value=4).designs[:1])[0]
>>> [t.name for t in terms(best)][:6]
['circulation', 'pathway', 'aisle', 'cold aisle', 'hot aisle', 'corridor']
>>> pages = handoff_pages(hall, best)
>>> pages[2].title
'Hall 1: for the architect'
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ...conventions import glossary
from ...data import by_slug
from ...draw import Circle, Dim, Drawing, Group, Layer, Line, Polygon, Rect, Text, text_width, wrap
from ...draw.sheets import Column, Table, fold
from ...draw.transform import Transform
from ...geometry.plan import bounding_box
from ...pathways.pipe_fittings import valve_for
from ...precision import fmt
from ...spaces.building_joints import sure_joints
from ...spaces.containment import closures
from ...spaces.floor import floor_plan
from ..power_cooling import add_heat
from ..structural_loads import add_loads, load_types
from .areas import RESERVED
from .assumptions import PEOPLE, HallValue, Register, assumptions, structural
from .coolant_loops import coolant_loops
from .corridors import corridors
from .doors import CHECK_IN, EMERGENCY, EQUIPMENT, door_ways
from .overhead import Clear, clear_heights
from .rules import CODE_WINS, FIXED, Limit, RuleSet, Setting

if TYPE_CHECKING:
    from ...spaces.floor import Layout
    from ...spaces.rack_equipment import Equipment
    from ..structural_loads import HallLoads
    from .hall_file import HallFile
    from .hall_results import Finished
    from .hall_services import Served

__all__ = ["HallTerm", "LimitRow", "handoff_pages", "handoff_pdf", "limit_rows", "terms"]

Point = tuple[float, float]
Box = tuple[float, float, float, float]

PAGE_MM = (420.0, 297.0)  # A3, landscape
_EDGE, _TOP, _FOOT, _GAP = 12.0, 34.0, 281.0, 6.0
_DIMS_MM = 7.0  # the room's size, beside its plan
_LEAST_MM = 1.6  # the smallest text of a plan that is kept
_WIDE_MM = 128.0  # every table's width: three stand side by side on a sheet
_PLAN_MM = 2 * _WIDE_MM + _GAP
_TEXT_MM = 2.2
_INK, _MUTED, _MARK = "#1a1a19", "#5f6b7a", "#b42318"
_BLANK = "to be given: ________"


# --- the words -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HallTerm:
    """A word a hall's plan uses: its ``name``, what it ``means`` and is ``not``, and ``at``, a
    place in the building where the plan has one."""

    name: str
    means: str
    not_: str
    at: Point


def _middle(b: Box, along: float = 0.5) -> Point:
    """A place in a box, some way along its longer side."""
    x0, y0, x1, y1 = b
    if x1 - x0 >= y1 - y0:
        return x0 + along * (x1 - x0), (y0 + y1) / 2
    return (x0 + x1) / 2, y0 + along * (y1 - y0)


def _corridors(made: Finished) -> list[Box]:
    """The corridors between the rows, in the building."""
    rows = made.design.plan.rows
    room = rows.room
    out = []
    boxes = [p.box_mm for p in made.layout.racks]
    whole = (min(b[0] for b in boxes), min(b[1] for b in boxes),
             max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip
    for a, b in pairwise(rows.rows):
        x0, y0, x1, y1 = room.in_building((a.x_mm + rows.long_mm(a), 0, b.x_mm, 1))
        if x1 - x0 > y1 - y0:  # the rows run along x
            out.append((x0, whole[1], x1, whole[3]))
        else:
            out.append((whole[0], y0, whole[2], y1))
    return out


def _places(made: Finished) -> dict[str, Point]:
    """Where a layout has each thing its glossary names, by the term's slug."""
    layout, out = made.layout, {}
    racks = {p.rack.name: p for p in layout.racks}
    aisles = layout.aisles()
    if aisles:
        out["aisle"] = _middle(aisles[0][4], 0.12)
    for kind in ("cold", "hot"):
        if some := [box for _, _, k, _, box in aisles if k == kind]:
            longest = max(some, key=lambda b: max(b[2] - b[0], b[3] - b[1]))
            out[f"{kind}-aisle"] = _middle(longest, 0.6)
    if ways := _corridors(made):
        out["corridor"] = _middle(ways[0], 0.9)
        out["circulation"] = _middle(ways[0], 0.5)
    every = corridors(layout)
    for kind, along in (("main", 0.06), ("side", 0.06), ("middle", 0.06), ("perimeter", 0.3)):
        if at := [c.box_mm for c in every if c.kind == kind]:
            out[f"{kind}-corridor"] = _middle(at[-1], along)
    groups: dict[str, list[Box]] = {}
    for p in layout.racks:
        if p.group:
            groups.setdefault(p.group.name, []).append(p.box_mm)
    if groups:
        out["row"] = _middle(_around(list(groups.values())[-1]), 0.5)
    pods = [s for s in layout.spaces if s.name.startswith("Pod ")]
    unit = [racks[c.name].box_mm for c in made.design.plan.cabinets()
            if (c.pod, c.su) == (1, 1) and c.name in racks]  # fmt: skip
    if unit:
        out["scalable-unit"] = _middle(_around(unit), 0.5)
    if pods:
        x0, y0, x1, y1 = _around([p.box_mm for p in layout.racks if p.space is pods[-1]
                                  or (p.space and p.space.name == pods[-1].name)]
                                 or [bounding_box(pods[-1].outline)])  # fmt: skip
        out["pod"] = (x0 + 0.85 * (x1 - x0), (y0 + y1) / 2)
        if made.design.plan.racks.mixed:
            out["block"] = (x0 + 0.15 * (x1 - x0), (y0 + y1) / 2)
    if mdas := [s for s in layout.spaces if s.name.startswith("MDA ")]:
        out["mda"] = _middle(bounding_box(mdas[0].outline), 0.25)
    trays = [w for w in layout.pathways if w.service != "power" and w.kind == "overhead"]
    for slug, word, along in (("row-tray", "Row * tray", 0.8),
                              ("backbone-tray", "*backbone tray*", 0.35),
                              ("cross-tray", "Cross tray *", 0.5),
                              ("row-crossing", "* row crossing *", 0.5)):  # fmt: skip
        if found := [w for w in trays if fnmatchcase(w.name, word)]:
            out[slug] = _on(found[len(found) // 2].points, along)
    if trays:
        out["pathway"] = _on(trays[0].points, 0.2)
    if stacked := [w for w in trays if len(w.tray_tiers()) > 1]:
        out["tray-tier"] = _on(stacked[0].points, 0.6)
    if power := [w for w in layout.pathways if w.product.startswith("busway:")]:
        out["busway"] = _on(power[len(power) // 2].points, 0.4)
    row_of = made.served.row_of if made.served else {}
    if pipes := [
        r for r in layout.service_runs if r.kind.startswith("coolant") and r.name in row_of
    ]:
        out["coolant-pipe"] = _on(pipes[-1].points, 0.2)
    if made.served and made.served.mains:
        first = made.served.mains[0].name
        out["coolant-main"] = _on(next(r.points for r in layout.service_runs if r.name == first),
                                  0.5)  # fmt: skip
    if valves := [f for f in layout.service_fittings if f.kind == "valve"]:
        out["shutoff-valve"] = _middle(valves[0].box_mm)
    if boxes := layout.tap_boxes:
        out["tap-box"] = _middle(boxes[len(boxes) // 2].box_mm)
    for g in made.served.gear if made.served else ():
        slug = {"cdu": "cooling-unit"}.get(g.item.kind, g.item.kind)
        out.setdefault(slug, _middle(g.box_mm))
    if closed := closures(layout):
        out["closed-aisle"] = _middle(closed[-1].box_mm, 0.7)
    for k in layout.floor.keepouts:
        if k.kind == RESERVED:
            out.setdefault("reserved-area", _middle(bounding_box(k.outline), 0.05))
        for use, slug, along in ((CHECK_IN, "check-in-door", 0.1),
                                 (EMERGENCY, "emergency-exit", 0.1),
                                 (EQUIPMENT, "equipment-door", 0.9)):  # fmt: skip
            if k.kind == "door" and use in k.uses:
                out.setdefault(slug, _middle(bounding_box(k.outline), along))
    if layout.racking:
        out["racking"] = layout.racking[0].posts[0]
    if joints := sure_joints(layout):
        out["expansion-joint"] = _on(joints[0].points, 0.5)
    if made.raised:
        x0, _, _, y1 = layout.floor.bounds
        out["raised-floor"] = (x0 + 900.0, y1 - 900.0)
    return out


def _on(points: Sequence[Point], along: float) -> Point:
    (x0, y0), (x1, y1) = points[0][:2], points[-1][:2]
    return x0 + along * (x1 - x0), y0 + along * (y1 - y0)


def _around(boxes: Sequence[Box]) -> Box:
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def terms(made: Finished) -> list[HallTerm]:
    """The words a layout needs, each where the plan has one.

    Parameters
    ----------
    made
        The best design, as ``hall_results.finish`` made it.

    Returns
    -------
    list[HallTerm]
        Those of ``data/glossary.toml`` that name something in this layout, in the order of the
        circulation, the cabinets, the trays, the services and the doors.
    """
    at = _places(made)
    known = {t.slug: t for t in glossary()}
    order = ("circulation", "pathway", "aisle", "cold-aisle", "hot-aisle", "closed-aisle",
             "corridor", "main-corridor", "side-corridor", "middle-corridor",
             "perimeter-corridor", "row", "scalable-unit", "pod", "block", "mda", "row-tray",
             "backbone-tray", "cross-tray", "row-crossing", "tray-tier", "busway", "tap-box",
             "coolant-pipe", "coolant-main", "shutoff-valve", "cooling-unit", "power-rack",
             "air-handler", "rear-door", "racking", "raised-floor", "reserved-area",
             "expansion-joint", "check-in-door", "emergency-exit", "equipment-door")  # fmt: skip
    return [HallTerm(known[s].term, known[s].means, known[s].not_.split(" Never ")[0], at[s])
            for s in order if s in at]  # fmt: skip


# --- the limits ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LimitRow:
    """A rule beside what the best layout measures: its ``value`` and ``measured`` in words, whether
    it is ``met``, its ``basis``, its ``source`` and who must agree to change it (``ask``).
    ``recommended`` is the value recommended, in words, and ``short`` how far the layout is from it,
    both empty where there is nothing to say."""

    rule: str
    name: str
    value: str
    basis: str
    source: str
    ask: str
    measured: str
    met: bool
    recommended: str = ""
    short: str = ""


def _with(value: float | tuple[float, ...], unit: str) -> str:
    if isinstance(value, tuple):
        return f"{', '.join(f'{v:,g}' for v in value)} {unit}".strip()
    return f"{value:,.6g} {unit}".strip()


def _sizes(made: Finished) -> dict[str, list[float]]:
    """What the layout has of each size a setting limits."""
    rows = made.design.plan.rows
    across = [w for _, _, _, w, _ in made.layout.aisles()]
    corridors = [float(b.x_mm - a.x_mm - rows.long_mm(a)) for a, b in pairwise(rows.rows)]
    long = [float(r.cabinets) for r in rows.rows]
    off = [w.off_mm for w in door_ways(made.layout) if w.off_mm is not None]
    return {"aisle-min": across, "aisle-max": across, "corridor-min": corridors,
            "corridor-max": corridors, "row-min": long, "row-max": long,
            "door-off-middle": off}  # fmt: skip


def widths(made: Finished) -> dict[str, list[float]]:
    """The widths a layout uses: of its aisles, in front of and behind the cabinets, and of the
    corridors between its rows, each width once and the narrowest first.

    Parameters
    ----------
    made
        The layout, as ``hall_results.finish`` made it.

    Returns
    -------
    dict[str, list[float]]
        ``aisles_mm`` and ``corridors_mm``.
    """
    sizes = _sizes(made)
    return {"aisles_mm": sorted({round(v, 1) for v in sizes["aisle-min"]}),
            "corridors_mm": sorted({round(v, 1) for v in sizes["corridor-min"]})}  # fmt: skip


def limit_rows(rules: RuleSet, made: Finished) -> list[LimitRow]:
    """Every rule beside what a layout measures. A limit's number and verdict are the search's own.

    Parameters
    ----------
    rules
        The rules it was judged by.
    made
        The best design, as ``hall_results.finish`` made it.

    Returns
    -------
    list[LimitRow]
        The settings, then the limits, in the order of the rule file.
    """
    out, sizes = [], _sizes(made)

    def row(r: Setting | Limit, value: str, measured: str, met: bool, short: str = "") -> None:
        source = "; ".join(x for x in (r.source, r.tied_to and f"tied to {r.tied_to}") if x)
        out.append(LimitRow(r.id, r.name, value, r.basis, source or r.why,
                            "nobody: it is fixed" if r.ask == FIXED else r.ask, measured, met,
                            "" if r.recommended_value is None
                            else _with(r.recommended_value, rules.unit(r.id)), short))  # fmt: skip

    for s in rules.settings:
        got = sizes.get(s.id)
        if not got or isinstance(s.value, tuple):
            row(s, _with(s.value, s.unit), "kept by the search", True)
            continue
        least = s.id.endswith("-min")
        v = min(got) if least else max(got)
        met = v >= s.value - 1 if least else v <= s.value + 1
        row(s, _with(s.value, s.unit), _with(v, s.unit), met, short_of(s, v) if met else "")
    for x in rules.limits:
        kept, unit, got_ = rules.value(x.id), rules.unit(x.id), made.design.limits[x.id]
        side = "at least" if x.at_most is None else "at most"
        met = x.met(got_)
        row(x, f"{side} {_with(kept, unit)}", _with(round(got_, 2), unit), met,
            x.short(got_) if met else "")  # fmt: skip
    return out


def short_of(s: Setting, value: float) -> str:
    """How far the least or the most that a layout has of a size is from the one recommended, in
    words; nothing where it is as good, or none is recommended."""
    least, r = s.id.endswith("-min"), s.recommended_value
    if r is None or (value >= r - 1 if least else value <= r + 1):
        return ""
    return (f"{s.name} is {_with(value, s.unit)}: within the limit, and "
            f"{_with(abs(value - r), s.unit)} {'short of' if least else 'over'} the "
            f"{_with(r, s.unit)} recommended.")  # fmt: skip


def advice(rules: RuleSet, made: Finished) -> list[str]:
    """How far a layout is from each recommended value that it is short of.

    Parameters
    ----------
    rules
        The rules it was judged by.
    made
        The best design, as ``hall_results.finish`` made it.

    Returns
    -------
    list[str]
        A sentence for each.
    """
    if not any(x.recommended_value is not None for x in rules.settings) and not any(
        x.recommended_value is not None for x in rules.limits
    ):
        return []
    return [r.short for r in limit_rows(rules, made) if r.short]


# --- a sheet -------------------------------------------------------------------------------------


@dataclass
class _Sheet:
    """What one reader gets: its ``title``, a ``lead`` under it, the ``plan`` on its left, if any,
    and the ``tables`` that go beside it, under it and on over as many pages as they take.
    ``marks`` are numbered places on the plan of ``layout``, and ``keys`` what its colors mean."""

    title: str
    lead: str
    plan: Drawing | None = None
    tables: list[Table] = field(default_factory=list)
    marks: Sequence[Point] = ()
    layout: Layout | None = None
    keys: Sequence[tuple[str, str]] = ()


def _table(title: str, columns: Sequence[tuple[str, float] | tuple[str, float, str]],
           rows: Sequence[tuple[str, ...]], *notes: str) -> Table:  # fmt: skip
    """A table as wide as the others; the widths are shares."""
    total = sum(c[1] for c in columns)
    every = [Column(c[0], _WIDE_MM * c[1] / total, "end" if len(c) > 2 else "start")
             for c in columns]  # fmt: skip
    rows = [tuple(_broken(cell, c.width_mm - 2.0) for cell, c in zip(row, every, strict=True))
            for row in rows]  # fmt: skip
    return Table(title, every, rows, _TEXT_MM, list(notes))


def _broken(cell: str, width: float) -> str:
    """A cell whose long words, such as a part's or a field's name, break where they can to stay
    in their column."""
    out = []
    for word in cell.split():
        while text_width(word, _TEXT_MM) > width:
            fits = max((n for n in range(1, len(word)) if text_width(word[:n], _TEXT_MM) <= width),
                       default=1)  # fmt: skip
            stop = max((n for n in range(1, fits + 1) if word[n - 1] in "-_./"), default=fits)
            out.append(word[:stop])
            word = word[stop:]
        out.append(word)
    return " ".join(out)


def _first(t: Table, room: float) -> tuple[Table | None, Table | None]:
    """As much of a table as fits, and the rest."""
    if t.height() <= room:
        return t, None
    top = t.split(room)[0]
    kept = len(top.rows) - (len(top.rows) == len(t.rows))  # its notes had no room
    if kept < 2 or replace(t, rows=t.rows[:kept], notes=[]).height() > room:
        return None, t
    title = t.title if t.title.endswith("(continued)") else f"{t.title} (continued)"
    return (replace(t, rows=t.rows[:kept], notes=[]),
            replace(t, title=title, rows=t.rows[kept:]))  # fmt: skip


def _readable(items: Iterable[Any]) -> list[Any]:
    """The shapes without the words too small to read on paper."""
    out = []
    for i in items:
        if isinstance(i, Group):
            i = replace(i, items=tuple(_readable(i.items)))
        if not isinstance(i, Text) or i.size >= _LEAST_MM:
            out.append(i)
    return out


class _Over:
    """What is written over a plan on paper: the names and sizes, large enough to read there, the
    key of its colors and the numbered marks. It is drawn on ``d``, in mm on the paper."""

    def __init__(self, d: Drawing):
        self.d = d
        self.names: list[Box] = []  # where the plan's names stand

    def draw(self, sheet: _Sheet, t: Transform, left: float, bottom: float) -> float:
        """All of it for the plan that ``t`` puts on the paper, which ends at ``bottom``, with the
        key from ``left``; returns where it ends."""
        layout = sheet.layout
        assert layout is not None
        self.d.layers["names"] = Layer(label="Names and sizes")
        x0, y0, x1, y1 = (*t.apply(*layout.floor.bounds[:2]), *t.apply(*layout.floor.bounds[2:]))
        self._names(layout, t)
        self._sizes(layout, (x0, y0, x1, y1), max(bottom, y1) + _DIMS_MM / 2)
        end = self._keys(sheet.keys, left, max(bottom, y1) + _DIMS_MM)
        self._marks([t.apply(*p) for p in sheet.marks], (x0, y0, x1, y1))
        return end

    def _tag(self, x: float, y: float, says: str, size: float, turn: float = 0.0) -> None:
        """A name on a white field, about its middle."""
        half, deep = text_width(says, size) / 2 + 0.4, size * 0.7
        w, h = (deep, half) if turn else (half, deep)
        self.names.append((x - w, y - h, x + w, y + h))
        self.d.add(Rect(x - w, y - h, 2 * w, 2 * h, fill="#ffffff", stroke="none", rx=0.4,
                        layer="names"),
                   Text(x, y, says, size, color=_INK, rotate=turn, layer="names"))  # fmt: skip

    def _names(self, layout: Layout, t: Transform) -> None:
        """The names of the rows, each beside its row and outside its pod, the columns and the
        doors."""
        rows: dict[str, list[Any]] = {}
        for p in layout.racks:
            if p.group:
                rows.setdefault(p.group.name, []).append(p)
        off = 1.8 * 0.7 + 0.5
        for name, there in rows.items():
            x0, y0, x1, y1 = _around([p.box_mm for p in there])
            (a, b), (c, d) = t.apply(x0, y0), t.apply(x1, y1)
            half = text_width(name, 1.8) / 2 + 0.4
            pod = there[0].space
            px, py = t.apply(*_middle(bounding_box(pod.outline))) if pod else (c, d)
            if there[0].facing in ("north", "south"):  # so it runs from west to east
                y = d + off if (b + d) / 2 > py + 0.5 else b - off
                self._tag(a + half, y, name, 1.8)
            else:
                self._tag(c + off if (a + c) / 2 > px + 0.5 else a - off, b + half, name, 1.8, 90.0)
        x0, y0, x1, y1 = (*t.apply(*layout.floor.bounds[:2]), *t.apply(*layout.floor.bounds[2:]))
        for k in layout.floor.keepouts:
            a, b, c, d = bounding_box(k.outline)
            x, y = t.apply((a + c) / 2, (b + d) / 2)
            half = text_width(k.name, 1.8) / 2 + 1
            if k.kind == "column":
                self._tag(x, t.apply(a, b)[1] - 1.6, k.name, 1.8)
            elif k.kind == RESERVED:
                self._tag(x, y, k.name, 1.8)
            elif k.kind == "door" and d - b > c - a:
                self._tag(min(max(x, x0 + 5 + half), x1 - 5 - half), y, k.name, 1.8)
            elif k.kind == "door":
                self._tag(x, min(max(y, y0 + 5), y1 - 5), k.name, 1.8)

    def _sizes(self, layout: Layout, room: Box, y: float) -> None:
        """The room's two sizes along its south side, at ``y``, and its east side, and which
        way is north."""
        x0, y0, x1, y1 = room
        a, b, c, d = layout.floor.bounds
        at = _DIMS_MM / 2
        wide, deep = _mm(c - a), _mm(d - b)
        self.d.add(Line(x0 + 12, y, x1, y, stroke=_MUTED, width=0.2, layer="names"),
                   Line(x1 + at, y0, x1 + at, y1, stroke=_MUTED, width=0.2, layer="names"),
                   Line(x1, y - 1, x1, y + 1, stroke=_MUTED, width=0.2, layer="names"),
                   Line(x0, y - 1, x0, y + 1, stroke=_MUTED, width=0.2, layer="names"),
                   *(Line(x1 + at - 1, v, x1 + at + 1, v, stroke=_MUTED, width=0.2, layer="names")
                     for v in (y0, y1)))  # fmt: skip
        self._tag((x0 + x1) / 2, y, wide, 2.2)
        self._tag(x1 + at, (y0 + y1) / 2, deep, 2.2, 90.0)
        arrow = ((x0 + 1.5, y + 1.8), (x0 + 3.5, y + 1.8), (x0 + 2.5, y - 2))
        self.d.add(Polygon(arrow,
                           fill=_INK, stroke="none", layer="names"),
                   Text(x0 + 4.7, y, "North", 2.0, color=_MUTED, anchor="start",
                        layer="names"))  # fmt: skip

    def _keys(self, keys: Sequence[tuple[str, str]], x: float, y: float) -> float:
        """What the cabinets' colors mean, in one line; returns where it ends."""
        for color, says in keys:
            self.d.add(Rect(x, y + 1, 3.6, 2.4, fill=color, stroke=_INK, width=0.13),
                       Text(x + 4.8, y + 2.2, says, 2.2, color=_INK, anchor="start"))  # fmt: skip
            x += 10 + text_width(says, 2.2)
        return y + (5 if keys else 0)

    def _marks(self, at: Sequence[Point], room: Box) -> None:
        """Numbered marks, each on its place or as near as it is clear of the names and of the
        others, with a line to it."""
        r = 2.5
        put: list[Point] = []
        ring = [(0.0, 0.0), *((x * k, y * k) for k in (1.0, 1.8, 2.6)
                              for x, y in ((0, -6), (6, 0), (0, 6), (-6, 0), (5, -5), (5, 5),
                                           (-5, 5), (-5, -5)))]  # fmt: skip
        for x, y in at:
            spots = [(x + dx, y + dy) for dx, dy in ring
                     if room[0] + r <= x + dx <= room[2] - r
                     and room[1] + r <= y + dy <= room[3] - r]  # fmt: skip
            spots = [
                p
                for p in spots
                if not any(
                    a - r < p[0] < c + r and b - r < p[1] < d + r for a, b, c, d in self.names
                )
            ] or spots
            free = [p for p in spots if all((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 > (2.3 * r) ** 2
                                            for q in put)]  # fmt: skip
            put.append((free or spots or [(x, y)])[0])
        self.d.layers["marks"] = Layer(label="Numbers of the terms")
        for (x, y), (px, py) in zip(at, put, strict=True):
            if (x, y) != (px, py):
                self.d.add(Line(px, py, x, y, stroke=_MARK, width=0.3, layer="marks"),
                           Circle(x, y, 0.6, fill=_MARK, stroke=_MARK, layer="marks"))  # fmt: skip
        for n, (px, py) in enumerate(put, 1):
            self.d.add(Circle(px, py, r, fill="#ffffff", stroke=_MARK, width=0.4, layer="marks"),
                       Text(px, py, str(n), 2.8, color=_MARK, layer="marks"))  # fmt: skip


class _Page(_Over):
    def __init__(self, sheet: _Sheet, more: bool):
        w, h = PAGE_MM
        super().__init__(Drawing(view=(0, 0, w, h), units="mm",
                         title=f"{sheet.title}, continued" if more else sheet.title,
                         desc=sheet.lead))  # fmt: skip
        self.d.add(Rect(0, 0, w, h, fill="#ffffff", stroke="#ffffff"))
        self.text(_EDGE, 9, "Hand-off sheet of a planned data hall", 3.0, _MUTED)
        self.d.add(Line(_EDGE, 11.5, w - _EDGE, 11.5, stroke=_INK, width=0.3))
        size = min(6.6, (w - 2 * _EDGE) / max(text_width(self.d.title, 1.0), 1.0))
        self.text(_EDGE, 19, self.d.title, size)
        for n, line in enumerate(wrap(sheet.lead, 3.2, w - 2 * _EDGE)[:2]):
            self.text(_EDGE, 26 + n * 4.6, line, 3.2, _MUTED)

    def text(self, x: float, y: float, text: str, size: float, color: str = _INK,
             anchor: str = "start") -> None:  # fmt: skip
        self.d.add(Text(x, y, text, size, color=color, anchor=anchor))

    def plan(self, sheet: _Sheet) -> float:
        """The plan at the left, with its room's size and names large enough to read on paper;
        returns where it ends."""
        plan = sheet.plan
        assert plan is not None
        plan.fit(0)
        assert plan.view is not None
        vx, vy, vw, vh = plan.view
        s = min((_PLAN_MM - _DIMS_MM) / vw, (_FOOT - _TOP - 2 * _DIMS_MM) / vh)
        t = Transform(s, 0, 0, s, _EDGE - vx * s, _TOP - vy * s)
        self.d.layers |= {k: v for k, v in plan.layers.items() if k not in self.d.layers}
        self.d.add(*_readable(fold(plan, t, self.d.styles)))
        return self.draw(sheet, t, _EDGE, _TOP + vh * s)


def _laid(sheet: _Sheet) -> list[_Page]:
    """A sheet on as many pages as its tables take."""
    pages = [_Page(sheet, False)]
    thirds = [_EDGE + n * (_WIDE_MM + _GAP) for n in range(3)]
    places = [(x, _TOP) for x in thirds]
    if sheet.plan:
        under = pages[0].plan(sheet) + _GAP
        places = [(thirds[2], _TOP), (thirds[0], under), (thirds[1], under)]
    for n, there in enumerate(_placed(sheet.tables, places, [(x, _TOP) for x in thirds], _FOOT)):
        if n:
            pages.append(_Page(sheet, True))
        for table, x, y in there:
            pages[-1].d.add(*table.draw(x, y))
    return pages


def _placed(tables: Iterable[Table], first: Sequence[Point], more: Sequence[Point], foot: float
            ) -> list[list[tuple[Table, float, float]]]:  # fmt: skip
    """Tables put under each other from the places ``first`` on one page and ``more`` on every page
    after it, down to ``foot``: each page's tables and where they go."""
    pages: list[list[tuple[Table, float, float]]] = [[]]
    places, todo = list(first), list(tables)
    while todo:
        if not places:
            pages.append([])
            places = list(more)
        x, y = places[0]
        now, rest = _first(todo[0], foot - y)
        if now is None and (x, y) == more[0]:  # a row no page is tall enough for
            now, rest = todo[0], None
        if now is None:
            places.pop(0)
            continue
        pages[-1].append((now, x, y))
        if rest is None:
            todo.pop(0)
            places[0] = (x, y + now.height() + _GAP)
        else:
            todo[0] = rest
            places.pop(0)
    return pages


# --- what each reader gets -----------------------------------------------------------------------


def _asked(values: Iterable[HallValue]) -> list[Table]:
    """The values a reader confirms, with room for their name, and those already confirmed."""
    values = list(values)
    open_ = [v for v in values if v.open]
    done = [v for v in values if not v.open]
    out = []
    if open_:
        said = [f"{v.said} (was {v.was_said} when {v.by} confirmed it, {v.on})" if v.was_said
                else v.said for v in open_]  # fmt: skip
        out.append(_table("Assumed: please confirm or correct",
                          (("Value", 32), ("Assumed", 19), ("What rests on it", 26),
                           ("Name in the file", 36), ("Confirmed by, date", 15)),
                          [(v.name, s, v.used, v.what, "")
                           for v, s in zip(open_, said, strict=True)],
                          "Each goes into the hall's file with who confirmed it and when. The CSV "
                          "file says where each comes from."))  # fmt: skip
    if done:
        out.append(_table("Confirmed", (("Value", 40), ("Is", 24), ("By", 24), ("On", 16)),
                          [(v.name, v.said, v.by, v.on) for v in done]))  # fmt: skip
    return out


def _count(values: Iterable[HallValue]) -> str:
    n = sum(v.open for v in values)
    return "No value here is assumed." if not n else (
        "1 value here is assumed." if n == 1 else f"{n} values here are assumed.")  # fmt: skip


def _bare(layout: Layout) -> Layout:
    """The room, the cabinets and the doors, with nothing overhead."""
    return replace(layout, pathways=[], service_runs=[], connections=[], pathway_items=[],
                   tap_boxes=[], service_fittings=[])  # fmt: skip


def _plan(layout: Layout) -> Drawing:
    """A layout's plan without its title, sizes and legend, which a sheet writes larger."""
    return _plain(floor_plan(layout, clearances=False, problems=False))


def _plain(d: Drawing) -> Drawing:
    def goes(i: Any) -> bool:
        style = d.styles.get(getattr(i, "style", "") or "")
        layer = i.layer if i.layer != "0" else (style.layer if style else "") or ""
        if isinstance(i, Dim) or layer == "notes" or layer.endswith("dimensions"):
            return True
        if isinstance(i, Text):  # the sheet has its own names, but for the column lines' letters
            return not layer.startswith("grid")
        return isinstance(i, Rect) and i.style.endswith("-tag")

    def kept(items: Iterable[Any]) -> list[Any]:
        return [replace(i, items=tuple(kept(i.items))) if isinstance(i, Group) else i
                for i in items if not goes(i)]  # fmt: skip

    d.items = kept(d.items)
    return d


def _colors(made: Finished) -> list[tuple[str, str]]:
    """What the plan's legend says of the cabinets' colors, and that of the units on the floor."""
    d = floor_plan(_bare(made.layout), clearances=False, problems=False)
    out = []
    for a, b in pairwise(d.items):
        if isinstance(a, Rect) and a.style.startswith("rack-") and isinstance(b, Text):
            color = d.styles[a.style].fill
            if a.layer == "notes" and color:
                out.append((color, b.text))
    kinds = {g.item.kind for g in made.served.gear} if made.served else set()
    cooling = {"cdu", "air-handler"} & kinds
    cools = {"cdu": "Cooling unit", "air-handler": "Air handler"}
    both = "Cooling unit or air handler"
    for some, style, says in ((cooling, "keepout-equipment", both if len(cooling) > 1 else
                               cools[min(cooling)] if cooling else ""),
                              (kinds & {"rear-door"}, "keepout-rear-door", "Rear door"),
                              (kinds & {"power-rack"}, "keepout", "Power rack")):  # fmt: skip
        if some and (color := d.styles[style].fill):
            out.append((color, says))
    return out


def _mm(v: float | None) -> str:
    return _BLANK if v is None else fmt(v, "size_mm", commas=True, places=0)


def _one_row(made: Finished) -> Layout:
    """The layout with its trays, and of the services only those over the rows a term points at, so
    that the plan stays clear."""
    layout = made.layout
    row_of = made.served.row_of if made.served else {}
    power = [w.name for w in layout.pathways if w.product.startswith("busway:")]
    bus = power[len(power) // 2] if power else ""
    pipes = [
        r.name for r in layout.service_runs if r.kind.startswith("coolant") and r.name in row_of
    ]
    rows = {row_of.get(bus, ""), row_of.get(pipes[-1], "") if pipes else ""}
    return replace(layout, connections=[], pathway_items=[],
                   pathways=[w for w in layout.pathways
                             if w.service != "power" or row_of.get(w.name) == row_of.get(bus)],
                   tap_boxes=[b for b in layout.tap_boxes if row_of.get(b.run) in rows],
                   service_fittings=[f for f in layout.service_fittings if made.served and
                                     {f.run, f.main} & {m.name for m in made.served.mains
                                                        if m.pod == made.served.mains[0].pod}],
                   service_runs=[r for r in layout.service_runs if row_of.get(r.name) in rows or
                                 (made.served and r.name in {m.name for m in made.served.mains
                                                             if m.pod == made.served.mains[0].pod})]
                   )  # fmt: skip


def _terms(hall: str, made: Finished) -> _Sheet:
    every = terms(made)
    rows = [(str(n), t.name,
             f"{t.means} Not: {t.not_[:1].lower()}{t.not_[1:]}" if t.not_ else t.means)
            for n, t in enumerate(every, 1)]  # fmt: skip
    shown = _one_row(made)
    return _Sheet(f"{hall}: what the words mean",
                  "One meaning for each word on these sheets, with its place on this plan. A word "
                  "this hall doesn't use is not here.",
                  _plan(shown),
                  [_table("Terms", (("No.", 7), ("Term", 24), ("Means", 97)), rows)],
                  [t.at for t in every], shown, _colors(made))  # fmt: skip


def _limits(hall: str, rules: RuleSet, made: Finished, every: Register) -> _Sheet:
    rows = limit_rows(rules, made)
    broken = [r for r in rows if not r.met]
    said = "The layout keeps every one." if not broken else f"It breaks {len(broken)}."
    mine = [v for v in every.values if v.what.startswith("rules.")]
    tables = [_table("Rules, and what this layout measures",
                     (("Rule", 22), ("Value", 17), ("Layout", 15), ("Kept", 8), ("Basis", 13),
                      ("Source", 34), ("Who agrees to a change", 19)),
                     rows=[(r.name, r.value + (f" (recommended {r.recommended})"
                                               if r.recommended else ""),
                            r.measured, ("yes, short of recommended" if r.short else "yes")
                            if r.met else "NO", r.basis, r.source, r.ask)
                           for r in rows])]  # fmt: skip
    goals = [(g.name, f"the {g.want}",
              f"{made.design.goals[g.id]:,.4g} {rules.unit(g.id)}".strip())
             for g in rules.goals]  # fmt: skip
    tables.append(
        _table(
            "What makes one layout better than another",
            (("Goal, the first decides", 60), ("Wanted", 30), ("This layout", 38, "end")),
            goals,
        )
    )
    return _Sheet(f"{hall}: the limits it is planned to",
                  f"Every rule the plan keeps, and who has to agree before one changes. {said} "
                  f"{_count(mine)} {CODE_WINS[0].upper()}{CODE_WINS[1:]}",
                  _plan(_bare(made.layout)), tables, layout=made.layout,
                  keys=_colors(made))  # fmt: skip


def _swing(hall: HallFile, door: str) -> str:
    uses = hall.doors.door if hall.doors else ()
    mine = [u for u in uses if u.name == door] or [u for u in uses if fnmatchcase(door, u.name)]
    return next((u.swing for u in mine if u.swing), _BLANK)


def _way_in(made: Finished) -> list[Table]:
    """The way equipment takes from the dock, a table for each load."""
    from .way_sheet import tables

    if not made.ways:
        return []
    return [_table(title, (("Place", 40), ("Floor", 16), ("Needs", 30), ("Allows", 38),
                           ("Passes", 18)), rows)
            for title, rows in tables(made.ways)]  # fmt: skip


def _architect(hall: HallFile, made: Finished, asked: Sequence[HallValue]) -> _Sheet:
    layout = made.layout
    floor = layout.floor
    x0, y0, x1, y1 = floor.bounds
    columns = [k for k in floor.keepouts if k.kind == "column"]
    clear = clear_heights(layout)
    room = [("West to east", _mm(x1 - x0)), ("North to south", _mm(y1 - y0)),
            ("Floor area", f"{fmt(floor.area_m2, 'area_m2', False, commas=True, places=1)} m²"),
            ("Clear height to the ceiling", _mm(floor.ceiling_mm)),
            ("Columns", f"{len(columns):,}"),
            ("Raised floor", _mm(made.raised.floor.height_mm) if made.raised else "none"),
            ("Cabinets", f"{len(layout.racks):,}")]  # fmt: skip
    ways = {w.door: w for w in door_ways(layout)}
    doors = []
    for k in floor.keepouts:
        if k.kind != "door":
            continue
        w = ways[k.name]
        high = "height " + _BLANK if k.z_max_mm is None else _mm(k.z_max_mm)
        doors.append((k.name, " and ".join(k.uses) or _BLANK, k.access or _BLANK,
                      f"{fmt(w.width_mm, 'w_mm', False, True, places=0)} × {high}",
                      _swing(hall, k.name), f"{w.wall} wall, onto {w.name or w.onto}"))  # fmt: skip
    where = []
    for k in columns:
        a, b, c, d = bounding_box(k.outline)
        where.append((k.name, _mm((a + c) / 2 - x0), _mm((b + d) / 2 - y0),
                      f"{fmt(c - a, 'w_mm', False, True, places=0)} × {_mm(d - b)}"))  # fmt: skip
    over = [(("Over cabinets, " + c.place) if c.kind == "row" else c.place, _mm(c.from_mm),
             _mm(c.low_mm), c.lowest, _mm(c.clear_mm)) for c in _least(clear)]  # fmt: skip
    tables = [_table("Room", (("What", 70), ("Is", 58, "end")), room),
              _table("Doors", (("Door", 17), ("Use", 20), ("Access", 18), ("Width × height", 25),
                               ("Swing", 20), ("Where", 28)), doors,
                     "The plan keeps no floor for a door's swing: give it here, and in the hall's "
                     "file under [[doors.door]]."),
              _table("Least clear height of each kind", (
                  ("Over", 38), ("From", 18, "end"), ("To", 18, "end"), ("The lowest thing", 34),
                  ("Clear", 20, "end")), over,
                  "From the floor, or for a row from the top of its cabinets."),
              *_way_in(made), *_asked(asked)]  # fmt: skip
    if where:
        tables.append(
            _table(
                "Columns, from the room's northwest corner to their middle",
                (("Column", 32), ("East", 30, "end"), ("South", 30, "end"), ("Size", 36, "end")),
                where,
            )
        )
    return _Sheet(f"{hall.name}: for the architect",
                  "The room as the plan has it. Please check it against your drawings, and fill in "
                  f"what is blank. {_count(asked)}",
                  _plan(_bare(layout)), tables, layout=layout,
                  keys=_colors(made))  # fmt: skip


def _least(clear: Iterable[Clear]) -> list[Clear]:
    """The place with the least height of each kind."""
    out: dict[str, Clear] = {}
    for c in sorted(clear, key=lambda c: c.clear_mm):
        out.setdefault(c.kind, c)
    return list(out.values())


_RATINGS = (("distributed_kn_m2", "Spread evenly over the floor", "kN/m²", "room"),
            ("concentrated_kn", "On one foot or post", "kN", "structure"),
            ("rolling_kn", "On one wheel", "kN", "room"),
            ("hanging_kn_m2", "Hung from the structure above", "kN/m²", "structure"))  # fmt: skip


def _building_joints(hall: HallFile, made: Finished) -> list[Table]:
    """The building's expansion joints, and everything that goes over one."""
    from .hall_results import crossed

    layout = made.layout
    if not (sure := sure_joints(layout)):
        return []
    x0, y0, *_ = layout.floor.bounds
    own = [(j.name, " to ".join(f"{fmt((x - x0) / 1000, 'x_m', False)}, "
                                f"{fmt((y - y0) / 1000, 'y_m', False)}"
                                for x, y in (j.points[0], j.points[-1])),
            _mm(j.wide_mm) + (" *" if "width_mm" in j.assumed else ""),
            _mm(j.movement_mm) + (" *" if "moves_mm" in j.assumed else ""),
            f"{j.cover_kn:g} kN" if j.cover_kn else _BLANK, j.found or "the layout")
           for j in sure]  # fmt: skip
    each: dict[tuple[str, str, str, bool], list[str]] = {}
    for c in crossed(hall, made):
        each.setdefault((c.joint, c.label, c.needs, not c.wrong), []).append(c.name)
    over = [(joint, f"{label}: {_together(names)}", f"{len(names):,}", needs,
             "yes" if ok else "NO") for (joint, label, needs, ok), names in each.items()
            ]  # fmt: skip
    return [_table("Expansion joints of the building", (
                ("Joint", 18), ("From, to: east, south (m)", 40), ("Width", 14, "end"),
                ("Moves", 14, "end"), ("Cover, one wheel", 18), ("Found from", 24)), own,
                *(["* assumed until you give it."] if any(j.assumed for j in sure) else [])),
            _table("What goes over the joints", (
                ("Joint", 16), ("What", 42), ("How many", 12, "end"), ("Needs there", 48),
                ("OK", 10)), over)]  # fmt: skip


def _together(names: Sequence[str]) -> str:
    """The first few of some names, and how many more there are."""
    more = f" and {len(names) - 3} more" if len(names) > 3 else ""
    return ", ".join(names[:3]) + more


def _steel(made: Finished) -> list[Table]:
    """The racking's own checks, and what they leave out."""
    fit = made.racking
    if fit is None:
        return []
    worst: dict[str, tuple[str, str, str]] = {}
    for c in (c for r in fit.results for c in r.checks):
        used = c.value / c.limit
        if c.kind not in worst or used > float(worst[c.kind][2]):
            worst[c.kind] = f"{c.value:g} {c.unit}", f"{c.limit:g}", f"{used:.4f}"
    rows = [
        (_STEEL[k], a, b, fmt(float(u) * 100, "used_pct", places=0))
        for k, (a, b, u) in worst.items()
    ]
    sideways = max((p.sideways_kg for p in fit.posts), default=0.0)
    down, aside = (fmt(kg, "mass_kg", commas=True, places=0) for kg in (fit.heaviest_kg, sideways))
    return [_table("Racking", (("The hardest worked", 56), ("Is", 28, "end"), ("Limit", 24, "end"),
                               ("Used", 20, "end")), rows,
                   f"One post puts {down} down and {aside} sideways at most, under a "
                   "push of 2 % of the load.",
                   f"Not checked: {'; '.join(fit.unchecked)}.")]  # fmt: skip


_STEEL = {"bending": "Bending of a beam", "sag": "Sag of a beam", "post": "A post",
          "sway": "Sideways movement", "joint": "Moment of a beam on its post"}  # fmt: skip


def _structural(hall: HallFile, made: Finished, loads: HallLoads,
                asked: Sequence[HallValue]) -> _Sheet:  # fmt: skip
    checks = [(f"{c.name}, {c.of}", f"{c.load_value:g} {c.unit}",
               f"{c.rating_value:g}{' *' if c.assumed else ''}", f"{c.used_pct:g} %",
               "yes" if c.ok else "NO") for c in loads.checks]  # fmt: skip
    ratings = []
    for name, says, unit, table in _RATINGS:
        v = getattr(hall.room if table == "room" else hall.structure, name, None)
        agreed = next((c for c in hall.confirmed if c.what == f"{table}.{name}"), None)
        said = f"{v:g} {unit}" if v is not None else _BLANK
        if v is None and agreed:
            said = f"{agreed.value} {unit}, {agreed.by}"
        ratings.append((says, said, f"{table}.{name}"))
    given = hall.structure.loads if hall.structure else {}
    kinds = [(t.name, t.here, t.supplier, t.value or _BLANK) for t in load_types(given)]
    gear = {g.name: g.item.name for g in made.served.gear} if made.served else {}
    heavy = Counter((round(r.weight_kg), r.foot_kn, gear.get(r.name, "Cabinet"))
                    for r in loads.racks)  # fmt: skip
    stands = [(what, f"{n:,}", fmt(kg, "mass_kg", commas=True, places=0), f"{foot:g} kN")
              for (kg, foot, what), n in sorted(heavy.items(), reverse=True)]  # fmt: skip
    airs = bool(made.served and made.served.air)
    what_stands = ("Cabinets and the units on the floor" if airs else
                   "Cabinets, cooling units and power racks")  # fmt: skip
    tables = [_table("Loads and ratings", (("Load", 52), ("Is", 22, "end"),
                                           ("Rating", 20, "end"), ("Used", 18, "end"),
                                           ("Within", 16)), checks,
                     *(["* nobody has given this rating yet: it is assumed."]
                       if any(c.assumed for c in loads.checks) else [])),
              _table("Ratings", (("What it carries", 48), ("Rating", 42),
                                 ("Name in the file", 38)), ratings),
              _table(what_stands, (
                  ("What", 52), ("How many", 20, "end"), ("Each, full", 25, "end"),
                  ("On one of its feet", 31, "end")), stands),
              *_steel(made), *_building_joints(hall, made),
              *_asked(asked),
              _table("Loads on the building, by type", (
                  ("Type", 22), ("In a data hall", 52), ("Who gives it", 24), ("Value", 30)),
                  kinds)]  # fmt: skip
    return _Sheet(f"{hall.name}: for the structural engineer",
                  "What the plan puts on the floor and hangs from the structure above. Please give "
                  f"the ratings and loads that are blank. {_count(asked)}",
                  add_loads(_plan(_bare(made.layout)), replace(loads, checks=(), assumptions={})),
                  tables, layout=made.layout)  # fmt: skip


def _services(hall: HallFile, made: Finished, asked: Sequence[HallValue]) -> _Sheet:
    title = f"{hall.name}: for the mechanical and electrical engineers"
    found = made.served
    kinds = Counter(c.kind for c in made.design.plan.cabinets())
    if not (found and found.power):
        rows = [(k, f"{n:,}", _BLANK, _BLANK) for k, n in kinds.items()]
        return _Sheet(title, "The hall's file has no [power], so loads, cooling units and busways "
                      "are not worked out yet. Please give each kind of cabinet its load. "
                      + _count(asked), _plan(_bare(made.layout)),
                      [_table("Cabinets", (("Kind", 20), ("How many", 16, "end"),
                                           ("Load of each", 44), ("Share to the coolant", 44)),
                              rows), *_asked(asked)], layout=made.layout,
                      keys=_colors(made))  # fmt: skip
    p = found.power

    def kw(v: float) -> str:
        return fmt(v, "load_kw", commas=True, places=0)

    def lpm(v: float) -> str:
        return f"{fmt(v, 'flow_lpm', False, commas=True, places=0)} L/min" if v else "none"

    def units_(have: int, need: int) -> str:
        return f"{have}, {need} needed" if have or need else "none"

    pods = [(x.name, f"{x.racks}", kw(x.heat_kw), kw(x.liquid_kw), kw(x.air_kw),
             lpm(x.flow_lpm),
             units_(x.cdus, x.cdus_needed), kw(x.feed_kw)) for x in p.pods]  # fmt: skip
    pods.append(("Hall", f"{sum(x.racks for x in p.pods):,}", kw(p.heat_kw),
                 kw(sum(x.liquid_kw for x in p.pods)), kw(sum(x.air_kw for x in p.pods)),
                 lpm(sum(x.flow_lpm for x in p.pods)),
                 units_(sum(x.cdus for x in p.pods), sum(x.cdus_needed for x in p.pods)),
                 kw(p.feed_kw)))  # fmt: skip
    over: dict[str, list[str]] = {}
    for name, row in found.row_of.items():
        over.setdefault(row, []).append(name.removeprefix(f"{row} "))
    units = [(g.name, g.row, kw(g.input_kw),
              ", ".join(_alike(over.get(g.row, []))) or "nothing yet")
             for g in sorted(p.gear, key=lambda g: _natural(g.name))]  # fmt: skip
    joins = [(g.name, *x) for g in {x.item.slug: x.item for x in p.gear}.values()
             for x in _joins(g)]  # fmt: skip
    flows = {f.row: f for f in found.flows()}
    rows_ = [(r.name, kw(r.load_kw), f"{r.paths * r.busways_per_path}", kw(r.feed_kw),
              f"{r.used_pct:g} %", lpm(flows[r.name].flow_lpm) if r.name in flows else "no pipe")
             for r in sorted(p.rows, key=lambda r: _natural(r.name))]  # fmt: skip
    feed = [("The hall takes from its feed", f"{kw(p.feed_kw)}"),
            *([("Of it, the air handlers" if p.air_handlers_kw else "And the air handlers",
                kw(p.air_handlers_kw) if p.air_handlers_kw else _BLANK)] if found.air else []),
            ("The feed the building gives", _BLANK if p.services.hall_feed_kw is None
             else f"{kw(p.services.hall_feed_kw)}"),
            ("The most one pod takes", f"{kw(max(x.feed_kw for x in p.pods))}"),
            ("The feed of a pod", _BLANK if p.services.pod_feed_kw is None
             else f"{kw(p.services.pod_feed_kw)}")]  # fmt: skip
    tables = [_table("Load, heat and coolant of each pod", (
                  ("Pod", 13), ("Cabinets", 14, "end"), ("Load", 15, "end"),
                  ("To coolant", 16, "end"), ("To air", 15, "end"),
                  ("Coolant", 20, "end"), ("Cooling units", 19, "end"),
                  ("From the feed", 16, "end")), pods),
              _table("The feed", (("What", 74), ("Is", 54, "end")), feed)]  # fmt: skip
    if joins:
        tables.append(
            _table(
                "What each unit has to connect to",
                (("Unit", 34), ("Connection", 30), ("What it is for", 64)),
                joins,
            )
        )
    tables += _mains_taps_air(found, made.layout, made.design.plan.rows.spacing.behind_mm)
    if units:
        tables.append(
            _table(
                "Where each unit stands",
                (("Unit", 30), ("Row", 14), ("Draws", 16, "end"), ("Over its row", 68)),
                units,
            )
        )
    if rows_:
        tables.append(
            _table(
                "Each row",
                (
                    ("Row", 22),
                    ("Load", 20, "end"),
                    ("Busways", 20, "end"),
                    ("They carry", 24, "end"),
                    ("Used", 18, "end"),
                    ("Coolant", 24, "end"),
                ),
                rows_,
                f"With {p.services.spare_paths} of {p.services.paths} power paths lost.",
            )
        )
    return _Sheet(title, "What the cabinets draw, all of it heat, and what carries it away. Please "
                  f"check the loads, the feed and the cooling units. {_count(asked)}",
                  _heat(made), [*tables, *_asked(asked)], layout=made.layout)  # fmt: skip


def _mains_taps_air(found: Served, layout: Layout, behind_mm: float = 0.0) -> list[Table]:
    """The coolant mains, the tap boxes, the loops, the rear doors and the air handlers, for their
    engineers to size."""
    out = []

    def lpm(v: float) -> str:
        return fmt(v, "flow_lpm", False, commas=True, places=0)

    if found.mains:
        pipes = by_slug("row_services", "pipe")
        alike: dict[tuple[str, ...], list[str]] = {}
        long = {r.name: math.dist(*r.points) / 1000 for r in layout.service_runs}
        for m in found.mains:
            kind = m.kind.removeprefix("coolant-")
            key = m.pod, kind, pipes[m.size]["name"], lpm(m.flow_lpm), lpm(m.nominal_lpm)
            alike.setdefault(key, []).append(m.name)
        out.append(
            _table(
                "Coolant mains",
                (
                    ("Pod", 13),
                    ("Way", 13),
                    ("Size", 47),
                    ("Length", 17, "end"),
                    ("Flow, L/min", 19, "end"),
                    ("Meant for, L/min", 19, "end"),
                ),
                [
                    (
                        pod,
                        way,
                        size,
                        fmt(sum(long[n] for n in names), "length_m", places=1),
                        flow,
                        most,
                    )
                    for (pod, way, size, flow, most), names in alike.items()
                ],
                "Each is as large as the whole pod's flow needs. Joints and bends aren't counted.",
            )
        )
        valves = Counter(f.size for f in layout.service_fittings if f.kind == "valve")
        sized = [(k, valve_for(k), n) for k, n in sorted(valves.items())]
        out.append(_table("Shutoff valves at the mains", (
            ("Valve", 56), ("How many", 18, "end"), ("Along the pipe", 18, "end"),
            ("Across it", 18, "end"), ("Each", 18, "end")),
            [(v.name, f"{n:,}", fmt(v.length_mm, "length_mm", places=0),
              fmt(v.across_mm, "width_mm", places=0), fmt(v.weight_kg, "mass_kg", places=0))
             for _, v, n in sized],
            "One where each row's pipe joins a main, with a riser up to it."))  # fmt: skip
    if boxes := Counter(b.size for b in layout.tap_boxes):
        sizes = by_slug("busway", "tap_box")
        out.append(_table("Tap boxes on the busways", (
            ("Size", 56), ("How many", 18, "end"), ("Length", 18, "end"), ("Each", 18, "end"),
            ("Rated", 18, "end")),
            [(sizes[k]["name"], f"{n:,}", fmt(sizes[k]["length_mm"], "length_mm", places=0),
              fmt(sizes[k]["weight_kg"], "mass_kg", places=1), f"{sizes[k]['amperage_a']:g} A")
             for k, n in sorted(boxes.items())],
            "One for each circuit to a cabinet."))  # fmt: skip
    if loops := coolant_loops(found):
        what = {"coolant": "Cabinets' coolant", "unit": "Water to cooling units",
                "door": "Water to rear doors"}  # fmt: skip
        out.append(_table("Each pod's coolant and water", (
            ("Pod", 13), ("Loop", 40), ("Heat", 19, "end"), ("Flow, L/min", 20, "end"),
            ("Warmer back", 18, "end"), ("One pipe", 18, "end")),
            [(x.pod, what[x.kind], fmt(x.heat_kw, "heat_kw", commas=True, places=0),
              lpm(x.flow_lpm), f"{x.rise_c:g} °C", x.size or "too much") for x in loops],
            f"How warm the building's water comes in is {_BLANK}. The heat of the units' own pumps "
            "isn't counted."))  # fmt: skip
    if found.doors:
        item = found.doors[0].item
        size = " x ".join(fmt(v, "size_mm", unit=False, commas=True, places=0)
                          for v in item.size_mm())  # fmt: skip
        kg = item.weight_kg or item.max_weight_kg
        out.append(_table("Rear doors", (("What", 74), ("Is", 54, "end")), [
            ("Doors", f"{len(found.doors):,}"),
            ("Each, width x height x depth", f"{size} mm"),
            ("Floor kept behind every row's cabinets", _mm(behind_mm)),
            ("Each, in service", _BLANK if kg is None
             else fmt(kg, "mass_kg", commas=True, places=0)),
            ("Most heat one takes", fmt(max(x.door_kw for x in found.loads), "heat_kw")),
            ("Its water, supply and return", _BLANK)]))  # fmt: skip
    if a := found.air:
        size = " x ".join(fmt(v, "size_mm", unit=False, commas=True, places=0)
                          for v in a.item.size_mm())  # fmt: skip
        kg = a.item.weight_kg or a.item.max_weight_kg
        rows_ = [("Heat left to the room's air", fmt(a.heat_kw, "heat_kw", commas=True, places=0)),
                 ("One takes", fmt(a.each_kw, "heat_kw", commas=True, places=0)),
                 ("Needed, and spare", f"{a.needed} and {a.spare}"),
                 ("With a place along the walls", f"{len(a.units)}"),
                 ("Each, width x height x depth", f"{size} mm"),
                 ("Each, in service", _BLANK if kg is None
                  else fmt(kg, "mass_kg", commas=True, places=0)),
                 ("Its water, supply and return", _BLANK),
                 ("Power of its fans, which the feed leaves out", _BLANK)]  # fmt: skip
        out.append(_table("Air handlers", (("What", 74), ("Is", 54, "end")), rows_))
    if mv := found.sources:
        out.append(_table("Medium-voltage sources", (
            ("Source", 18), ("Feeds", 60), ("Load", 20, "end"), ("Used", 14, "end"),
            (f"At {mv.feed.source.input_kv:g} kV", 16, "end")),
            [(b.name, ", ".join(b.loads_kw), fmt(b.load_kw, "load_kw", commas=True, places=0),
              f"{b.used_pct:g} %", f"{b.input_a:g} A") for b in mv.feed.blocks]
            + [(f"SST-R{i}", "spare", "", "", "") for i in range(1, mv.feed.spare + 1)],
            f"Each gives up to {mv.feed.rating_mw:g} MW of 800 V DC and stands outside the "
            f"{mv.wall} wall. What is there isn't in the plan: please check it."))  # fmt: skip
    return out


def _heat(made: Finished) -> Drawing:
    """The plan shaded by heat, with the units on the floor and without what is over the rows."""
    assert made.served is not None
    assert made.served.power is not None
    p = replace(made.served.power, layout=_bare(made.layout), assumptions={},
                gear=made.served.gear)  # fmt: skip
    return add_heat(_plan(p.layout), p)


def _natural(name: str) -> tuple[tuple[int, int, str], ...]:
    """A sort key that puts row 2 before row 10."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p)
                 for p in re.findall(r"\d+|\D+", name))  # fmt: skip


def _alike(names: Sequence[str]) -> list[str]:
    """Busways A1 to D1 as one."""
    ways = [n for n in names if n.startswith("busway ")]
    rest = [n for n in names if n not in ways]
    return [*rest, f"{len(ways)} busways"] if len(ways) > 1 else [*rest, *ways]


def _joins(item: Equipment) -> list[tuple[str, str]]:
    """What has to reach a unit, from its record."""
    out = []
    if item.cooling_w:
        flow = (
            ""
            if item.flow_lpm is None
            else (f", {fmt(item.flow_lpm, 'flow_lpm', False, commas=True, places=0)} L/min")
        )
        most = fmt(item.cooling_w / 1000, "heat_kw", commas=True, places=0)
        out += [
            ("Coolant supply and return", f"The cabinets' loop: up to {most}{flow}"),
            ("Building water supply and return", f"Its temperature and flow are {_BLANK}"),
        ]
    for s in item.power:
        volts = f"{s.nominal_min_v:g} to {s.nominal_max_v:g} V" if s.nominal_min_v else ""
        fuse = f", {s.protection_a:g} A protection" if s.protection_a else ""
        way = "Power in" if s.direction == "in" else "Power out"
        what = " ".join(x for x in (s.phase, s.supply.upper(), volts) if x)
        out.append((f"{way}, {s.quantity} feed{'' if s.quantity == 1 else 's'}", f"{what}{fuse}"))
    return out


def handoff_pages(hall: HallFile, made: Finished, rules: RuleSet | None = None,
                  every: Register | None = None) -> list[Drawing]:  # fmt: skip
    """The sheets, A3 in landscape, in mm at full size.

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        The best design, as ``hall_results.finish`` made it.
    rules
        The rules, when they were read already.
    every
        Its ``assumptions.assumptions``, when they were listed already.

    Returns
    -------
    list[Drawing]
        The terms, the limits, the architect's, the structural engineer's and the mechanical and
        electrical engineers' sheet, then one for everybody else who has values to confirm. Each
        goes on over as many pages as it needs.

    Raises
    ------
    RuleError
        Something confirmed isn't a value the plan uses.
    """
    from ...refsheets.layout import notice

    pages = [p for s in reader_sheets(hall, made, rules, every) for p in _laid(s)]
    for i, page in enumerate(pages, 1):
        page.text(_EDGE, PAGE_MM[1] - 7, notice(), 2.8, _MUTED)
        page.text(PAGE_MM[0] - _EDGE, PAGE_MM[1] - 7, f"{hall.name}, page {i} of {len(pages)}",
                  2.8, _MUTED, "end")  # fmt: skip
    return [p.d for p in pages]


def reader_sheets(hall: HallFile, made: Finished, rules: RuleSet | None = None,
                  every: Register | None = None) -> list[_Sheet]:  # fmt: skip
    """What goes on the sheets, before they are laid out on paper: ``handoff_pages`` puts it on A3,
    and ``planning.floor.hall_set`` on the sheets of the hall's set."""
    rules = rules or hall.ruleset()
    loads = structural(hall, made)
    every = every or assumptions(hall, made, rules, loads)
    asked = every.by_person()
    own = [PEOPLE[k] for k in ("architectural", "structural", "mechanical", "electrical")]

    def of(*who: str) -> list[HallValue]:
        return [v for w in who for v in asked.get(w, ())]

    sheets = [_terms(hall.name, made), _limits(hall.name, rules, made, every),
              _architect(hall, made, of(own[0])), _structural(hall, made, loads, of(own[1])),
              _services(hall, made, of(*own[2:]))]  # fmt: skip
    sheets += [_Sheet(f"{hall.name}: for the {who}",
                      f"What the plan assumes and the {who} can confirm. {_count(values)}",
                      tables=_asked(values))
               for who, values in asked.items() if who not in own]  # fmt: skip
    return sheets


def handoff_pdf(hall: HallFile, made: Finished, rules: RuleSet | None = None,
                every: Register | None = None) -> bytes:  # fmt: skip
    """The sheets as one PDF, the same bytes for the same hall.

    Parameters
    ----------
    hall
        The hall it was found for.
    made
        The best design, as ``hall_results.finish`` made it.
    rules
        The rules, when they were read already.
    every
        Its ``assumptions.assumptions``, when they were listed already.

    Returns
    -------
    bytes
        The PDF file's bytes.
    """
    from ...draw.pdf import pdf_pages
    from ...refsheets.layout import notice

    return pdf_pages(handoff_pages(hall, made, rules, every), f"{hall.name}: hand-off sheets",
                     invariant=True, outline=True, subject=notice())  # fmt: skip
