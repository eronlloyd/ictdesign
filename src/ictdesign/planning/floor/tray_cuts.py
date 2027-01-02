"""A hall template's trays in cross-section, where the density of their cords changes (#761).

``route(hall)`` lays the cords of a dealt hall in its trays (``routing.demand.plan``), and
``tray_cuts(hall, routed)`` cuts the trays at the stretches that tell most about them: the
backbone where it is fullest and where it is emptiest, and the network row and the fullest compute
row, each where it is fullest, where it has dropped to half of that, and where its last cords are.
A stretch is the tray between two places where cords join or leave it, so its cords are the same
all along, and a cut is at its middle.

Each ``TrayCut`` has the cords there by lane, as ``HallTemplate`` splits the tray:

* **Lane 1** carries the cluster (compute fabric) cords, which are routed one by one.
* **Lane 2** carries the others. A dealt hall doesn't have them, so they are **estimated** from
  the reference architecture's cables per megawatt (``planning.trays.fiber_scaling``): front-end
  cords in proportion to the cluster cords of the same stretch and, in a compute row, the Cat6
  out-of-band cords of a switch in the row. Storage and power cables are left out.

Fill is the cords' area over the lane's width times the tray's depth, with nothing added for slack
or for how loosely cable lies. ``draw_cuts`` draws the cuts side by side at one scale with the cords
packed as tight as they go, so a pile is the least depth they could take. ``cut_table`` lists them,
and ``cut_marks`` marks them on a plan of the hall.

>>> from ictdesign.planning.floor import HallTemplate, deal
>>> hall = deal(HallTemplate(), "dgx-gb300", 16)
>>> cuts = tray_cuts(hall, route(hall))
>>> for c in cuts:
...     print(c.letter, c.pathway, c.why, c.cluster, c.frontend, c.oob, round(c.fill_pct))
A Backbone 3 the backbone at its fullest 4608 1676 0 38
B Backbone 2 the backbone at its emptiest 2304 838 0 19
C Row 3E the network row at its fullest 3456 1257 0 36
D Row 3E the network row at half of that 2304 838 0 24
E Row 3E the network row at its last cords 1152 419 0 12
F Row 1E a compute row at its fullest 1080 393 202 21
G Row 1E a compute row at half of that 576 210 108 11
H Row 1E a compute row at its last cords 72 26 14 1
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...precision import fmt
from ..trays import cord, fiber_scaling

if TYPE_CHECKING:
    from ...draw import Drawing
    from ...draw.marks import Reference
    from ...draw.sheets import Table
    from ...routing.demand import Plan
    from . import DealtHall

__all__ = ["TrayCut", "cut_marks", "cut_table", "draw_cuts", "route", "tray_cuts"]

LEAST_MM = 100.0  # a shorter stretch is a joint's, and nothing to cut


@dataclass(frozen=True, slots=True)
class TrayCut:
    """One cut: its ``letter``, the ``pathway`` it is through and ``why`` there, the plan point
    ``at`` and the way the tray runs (``along``), the tray's size, its two lanes' widths, and the
    cords in them: ``cluster`` in lane 1, and ``frontend`` and ``oob``, both estimated, in lane 2,
    with the outside diameters of a fiber cord and a Cat6 one."""

    letter: str
    pathway: str
    why: str
    at: tuple[float, float]
    along: tuple[float, float]
    width_mm: float
    depth_mm: float
    lanes_mm: tuple[float, float]
    cluster: int
    frontend: int
    oob: int
    fiber_od_mm: float
    cat6_od_mm: float

    @property
    def areas_mm2(self) -> tuple[float, float]:
        """The cords' area in each lane."""
        fiber, cat6 = (math.pi / 4 * od**2 for od in (self.fiber_od_mm, self.cat6_od_mm))
        return self.cluster * fiber, self.frontend * fiber + self.oob * cat6

    @property
    def lane_fills_pct(self) -> tuple[float, float]:
        """Each lane's fill, 0 for a lane with no width."""
        one, two = (100 * a / (w * self.depth_mm) if w else 0.0
                    for a, w in zip(self.areas_mm2, self.lanes_mm, strict=True))  # fmt: skip
        return one, two

    @property
    def fill_pct(self) -> float:
        """The whole tray's fill."""
        return 100 * sum(self.areas_mm2) / (self.width_mm * self.depth_mm)


def route(hall: DealtHall) -> Plan:
    """The cluster cords of a dealt hall laid in its trays, with the template's slack and up to its
    fill limit.

    Parameters
    ----------
    hall
        The hall, as ``planning.floor.deal`` fills it.

    Returns
    -------
    Plan
        The routed bundles. ``unplaced`` lists the cords that the trays have no room for.
    """
    from ...routing import build
    from ...routing.demand import demand, plan

    t = hall.template
    return plan(build(hall.layout), hall.layout, demand(hall.topology, racks=hall.racks),
                slack_mm=round(t.slack_mm), fill_limit_pct=t.fill_limit_pct, iterations=0,
                splits=0)  # fmt: skip


@dataclass(frozen=True, slots=True)
class _Stretch:
    pathway: str
    cords: int
    at: tuple[float, float]
    along: tuple[float, float]


def _stretches(routed: Plan) -> list[_Stretch]:
    """The straight stretches of tray that cords run along, with how many."""
    found: dict[tuple[str, str, str], int] = defaultdict(int)
    edges = {}
    for p in routed.assignment.placed:
        for e in p.route.edges if p.route is not None else ():
            if e.key.startswith("pathway:") and e.length_mm >= LEAST_MM:
                found[e.key, e.a, e.b] += p.request.cable.count
                edges[e.key, e.a, e.b] = e
    out = []
    for k, cords in sorted(found.items()):
        (x0, y0, *_), (x1, y1, *_) = edges[k].points[0], edges[k].points[-1]
        flat = abs(x1 - x0) >= abs(y1 - y0)
        out.append(_Stretch(edges[k].pathway, cords, ((x0 + x1) / 2, (y0 + y1) / 2),
                            (1.0, 0.0) if flat else (0.0, 1.0)))  # fmt: skip
    return out


def _picked(hall: DealtHall, stretches: list[_Stretch]) -> list[tuple[_Stretch, str]]:
    """The stretches to cut, each with why."""
    row = f"Row {hall.template.network_row + 1}"
    spine = [s for s in stretches if s.pathway[:-1] == row]
    other = [s for s in stretches if s.pathway.startswith("Row") and s.pathway[:-1] != row]
    back = [s for s in stretches if s.pathway.startswith("Backbone")]
    picks = []
    for found, what in ((back, "the backbone"), (spine, "the network row"),
                        (other, "a compute row")):  # fmt: skip
        if not found:
            continue
        top = max(found, key=lambda s: s.cords)
        picks.append((top, f"{what} at its fullest"))
        if found is back:
            least, why = min(back, key=lambda s: s.cords), "at its emptiest"
        else:
            found = [s for s in found if s.pathway == top.pathway]
            half = min(found, key=lambda s: abs(s.cords - top.cords / 2))
            if half.cords < top.cords:
                picks.append((half, f"{what} at half of that"))
            least, why = min(found, key=lambda s: s.cords), "at its last cords"
        if least.cords < picks[-1][0].cords:
            picks.append((least, f"{what} {why}"))
    return picks


def tray_cuts(hall: DealtHall, routed: Plan) -> list[TrayCut]:
    """Where to cut a dealt hall's trays to see their density change, and what is in them there.

    Parameters
    ----------
    hall
        The hall, as ``planning.floor.deal`` fills it.
    routed
        Its cords, as ``route`` lays them.

    Returns
    -------
    list[TrayCut]
        Up to eight cuts, lettered in order: the backbone's, the network row's, then those of the
        fullest compute row. A place is left out where the cords are as many as at the one before.
    """
    from . import lane_share

    t, per_mw = hall.template, fiber_scaling(hall.ra, sus=hall.sus)
    fiber, cat6 = cord(per_mw.cord).od_mm, cord("cat6-oob").od_mm
    ways = {w.name: w for w in hall.layout.pathways}
    network = f"Row {t.network_row + 1}"
    out = []
    for n, (s, why) in enumerate(_picked(hall, _stretches(routed))):
        w = ways[s.pathway]
        in_row = s.pathway.startswith("Row") and s.pathway[:-1] != network
        lanes = t.lanes_mm(round(w.width_mm / 25.4), lane_share(hall.ra, oob=in_row))
        front = round(s.cords * per_mw.frontend_cables_per_mw / per_mw.cables_per_mw)
        oob = round(s.cords * per_mw.oob_cables_per_mw / per_mw.cables_per_mw) if in_row else 0
        out.append(TrayCut("ABCDEFGH"[n], s.pathway, why, s.at, s.along, w.width_mm, w.depth_mm,
                           lanes, s.cords, front, oob, fiber, cat6))  # fmt: skip
    return out


def cut_table(cuts: Sequence[TrayCut]) -> Table:
    """The cuts as a schedule for a sheet: where each is, its cords and its fill by lane.

    Parameters
    ----------
    cuts
        The cuts (``tray_cuts``).

    Returns
    -------
    Table
        A row for each.
    """
    from ...draw.sheets import Column, Table

    return Table("Tray sections", [
        Column("Section", 16), Column("Tray", 26), Column("Where", 56),
        Column("Lane 1 cords", 24, "end"), Column("Lane 1", 16, "end", "%"),
        Column("Lane 2 cords (est.)", 34, "end"), Column("Lane 2", 16, "end", "%"),
        Column("Tray", 14, "end", "%")],
        [(c.letter, c.pathway, c.why, f"{c.cluster:,}", f"{c.lane_fills_pct[0]:.0f}",
          f"{c.frontend + c.oob:,}", f"{c.lane_fills_pct[1]:.0f}", f"{c.fill_pct:.0f}")
         for c in cuts])  # fmt: skip


def cut_marks(cuts: Sequence[TrayCut], *, half_mm: float = 900.0) -> tuple[Reference, ...]:
    """Section marks for a plan of the hall, each across its tray at the cut, for a
    ``draw.sheets.View``'s ``marks``. Each refers to the view whose ``ref`` is ``tray-`` and the
    cut's letter.

    Parameters
    ----------
    cuts
        The cuts (``tray_cuts``).
    half_mm
        How far the mark reaches to each side of the tray's center line.

    Returns
    -------
    tuple[Reference, ...]
        A mark for each.
    """
    from ...draw.marks import Reference

    out = []
    for c in cuts:
        (x, y), (ax, ay) = c.at, c.along
        out.append(Reference("section", f"tray-{c.letter}", at=(x + ay * half_mm, y - ax * half_mm),
                             to=(x - ay * half_mm, y + ax * half_mm),
                             title=f"Section {c.letter}: {c.why}"))  # fmt: skip
    return tuple(out)


_COLORS = {"cluster": "#1f6fb2", "frontend": "#2e9d5b", "oob": "#8a5a2b", "over": "#c0392b"}


def _packed(x0: float, width: float, kinds: Sequence[tuple[int, float, str]],
            ) -> tuple[list[tuple[float, float, float, str]], float]:  # fmt: skip
    """Cords packed in hexagonal rows from the tray's floor (y = 0) up, each kind (how many, how
    thick, its style) over the last, as (x, y, radius, style), and the top of the pile."""
    out: list[tuple[float, float, float, str]] = []
    top = 0.0
    for count, od, style in kinds:
        r, y, n = od / 2, top - od / 2, 0
        while count > 0:
            odd = n % 2
            here = min(count, max(1, int((width - odd * r) // od)))
            out += [(x0 + odd * r + r + k * od, y, r, style) for k in range(here)]
            count, n, top = count - here, n + 1, y - r
            y -= od * math.sqrt(3) / 2
    return out, top


def draw_cuts(cuts: Sequence[TrayCut], *, columns: int = 2, title: str = "") -> Drawing:
    """The cuts side by side, in millimeters, all at one scale: each tray with its lanes, a line at
    a quarter and at half of its depth, and every cord, packed as tight as they go. Cords piled
    over the tray's sides are red.

    Parameters
    ----------
    cuts
        The cuts (``tray_cuts``).
    columns
        How many go in a row.
    title
        The drawing's title.

    Returns
    -------
    Drawing
        The drawing.

    Raises
    ------
    ValueError
        There are no cuts, or ``columns`` is under 1.
    """
    from ...draw import Circle, Drawing, Line, Style, Text
    from . import HallError

    if not cuts or columns < 1:
        raise HallError("Give at least one cut, and at least one column.")
    d = Drawing(title=title or "Tray sections")
    ink = "#1d2430"
    d.styles.update({k: Style(fill=c, stroke="none", layer="section/cords")
                     for k, c in _COLORS.items()})  # fmt: skip
    d.styles.update({
        "tray": Style(stroke=ink, width=4.0, layer="section/tray"),
        "lane": Style(stroke=ink, width=2.0, dash=True, layer="section/tray"),
        "depth": Style(stroke="#5b6470", width=1.0, dash=True, layer="section/fill"),
        "note": Style(color=ink, layer="section/labels"),
        "one": Style(color=_COLORS["cluster"], layer="section/labels"),
        "two": Style(color="#1f7a43", layer="section/labels"),
        "small": Style(color="#5b6470", layer="section/labels"),
    })  # fmt: skip
    across = max(max(c.width_mm for c in cuts) + 140, 640.0)
    y = 0.0
    for start in range(0, len(cuts), columns):
        row = []
        for c in cuts[start : start + columns]:
            left, top1 = _packed(0.0, c.lanes_mm[0], [(c.cluster, c.fiber_od_mm, "cluster")])
            right, top2 = _packed(c.lanes_mm[0], c.lanes_mm[1], [
                (c.oob, c.cat6_od_mm, "oob"), (c.frontend, c.fiber_od_mm, "frontend")])  # fmt: skip
            row.append((c, left + right, min(top1, top2)))
        y += max(max(c.depth_mm, -top) for c, _, top in row) + 60  # the floor of this row's trays
        for n, (c, cords, top) in enumerate(row):
            x, w, deep = n * across, c.width_mm, c.depth_mm
            d.add(*(Circle(x + cx, y + cy, r, style="over" if cy - r < -deep else style)
                    for cx, cy, r, style in cords))  # fmt: skip
            d.add(Line(x, y - deep, x, y, style="tray"), Line(x, y, x + w, y, style="tray"),
                  Line(x + w, y, x + w, y - deep, style="tray"))  # fmt: skip
            if c.lanes_mm[1]:
                split = x + c.lanes_mm[0]
                d.add(Line(split, y, split, y - deep, style="lane"))
            for pct in (25, 50):
                at = y - deep * pct / 100
                d.add(Line(x, at, x + w, at, style="depth"))
                d.add(
                    Text(x + w + 6, at, f"{pct} % of the depth", 9, anchor="start", style="small")
                )
            name = f"{c.letter}: {c.pathway}, {c.why}"
            d.add(Text(x, y - max(deep, -top) - 20, name, 14, anchor="start", style="note"))
            one, two, all_ = (fmt(f, "pct", places=0) for f in (*c.lane_fills_pct, c.fill_pct))
            wide = [fmt(mm, "mm", places=0) for mm in c.lanes_mm]
            lines = [(f"Lane 1, {wide[0]}: {c.cluster:,} cluster cords of "
                      f"{fmt(c.fiber_od_mm, 'mm')}, {one} full", "one")]  # fmt: skip
            if c.lanes_mm[1]:
                cat6 = f" and {c.oob:,} Cat6" if c.oob else ""
                lines.append((f"Lane 2, {wide[1]}: about {c.frontend:,} front-end cords{cat6}, "
                              f"{two} full", "two"))  # fmt: skip
            lines.append((f"Tray {w / 25.4:.0f} x {deep / 25.4:.0f} in, {all_} full", "small"))
            for k, (line, style) in enumerate(lines):
                d.add(Text(x, y + 20 + 18 * k, line, 12, anchor="start", style=style))
        y += 90
    return d.fit(margin=20)
