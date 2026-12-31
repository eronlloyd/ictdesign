"""What a room's columns are in the way of, in a layout however it was made (#980, #994).

The search keeps cabinets, trays and aisles clear of every column (``planning.floor.rows``). A
layout that was drawn by hand, or read from a building model, was never searched.
``check_columns`` looks at what is there, with no need for named rows:

* a cabinet that stands on a column (``cabinet``);
* a tray, busway or pipe that runs into one, over the floor or under it (``pathway``);
* an aisle with too little room left beside one (``aisle``): the wider of the two sides counts.

Each finding has the column, the thing and a distance. ``ictutils hall-check --columns`` prints
them. The guide [Fit rows around columns](https://www.ictdesign.dev/howto/rows-around-columns/)
uses it.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> column = Keepout("C1", rect(2100, 2400, 400, 400), "column")
>>> room = Layout(Floor("Hall", rect(0, 0, 9000, 9000), [column]))
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> _ = room.place(Rack(cabinet, name="GPU-01"), 2000, 1500)
>>> [str(hit) for hit in check_columns(room)]
['GPU-01 stands 170 mm into column C1.']
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Literal

from ...geometry.plan import Box, bounding_box, boxes_overlap
from ...precision import COINCIDENT_MM, fmt
from ...spaces.keys import rack_name
from .overhead import RUNS, over_floor
from .rows import Spacing

if TYPE_CHECKING:
    from ...spaces.floor import Layout, PlacedRack
    from .rules import RuleSet

__all__ = ["ColumnHit", "check_columns"]

BESIDE_MM = Spacing((1, 1), (1, 1), (1, 1)).beside_column_mm  # what the search keeps by default
_SAME_ROW_MM = 1500.0  # cabinets in line with less than this between them stand in one row


@dataclass(frozen=True, slots=True)
class ColumnHit:
    """What a ``column`` is in the way of: ``what`` it is, its ``kind``, and how far the two are
    into each other (``distance_mm``). For an aisle that is the room left beside the column, and
    ``keep_mm`` the room it should have."""

    column: str
    what: str
    kind: Literal["cabinet", "pathway", "aisle"]
    distance_mm: float
    keep_mm: float = 0.0

    def __str__(self) -> str:
        far = fmt(self.distance_mm, "length_mm", unit=True, commas=True, places=0)
        if self.kind == "cabinet":
            return f"{self.what} stands {far} into {self.column}."
        if self.kind == "pathway":
            return f"{self.what} runs {far} into {self.column}."
        keep = fmt(self.keep_mm, "length_mm", unit=True, commas=True, places=0)
        return f"{self.what} has {far} beside {self.column}: keep {keep}."


@dataclass(frozen=True, slots=True)
class _Row:
    """Cabinets in one line: how far it reaches along (``a`` to ``b``) and across."""

    name: str
    a: float
    b: float
    near: float
    far: float


def check_columns(layout: Layout, *, beside_column_mm: float | None = None,
                  rules: RuleSet | None = None) -> list[ColumnHit]:  # fmt: skip
    """Every cabinet on a column, everything that runs into one, and every aisle that is too narrow
    beside one.

    Parameters
    ----------
    layout
        The layout. Its columns are the ``keepouts`` of its floor of that kind.
    beside_column_mm
        The least clear way beside a column in an aisle. By default the rules' ``beside-column``,
        and without rules what the search keeps by default.
    rules
        The hall's rules.

    Returns
    -------
    list[ColumnHit]
        The findings: cabinets, then pathways, then aisles.
    """
    if beside_column_mm is None:
        beside_column_mm = Spacing.of(rules).beside_column_mm if rules else BESIDE_MM
    columns = {k.name if k.name.casefold().startswith("column") else f"column {k.name}":
               bounding_box(k.outline) for k in layout.floor.keepouts
               if k.kind == "column"}  # fmt: skip
    out = [ColumnHit(c, rack_name(layout, p), "cabinet", _into(p.box_mm, at))
           for p in layout.racks for c, at in columns.items()
           if boxes_overlap(p.box_mm, at)]  # fmt: skip
    deepest: dict[tuple[str, str], float] = {}
    for o in over_floor(layout) if layout.pathways or layout.service_runs else ():
        for c, at in columns.items():
            if o.kind in RUNS and boxes_overlap(o.box_mm, at):
                deepest[o.name, c] = max(deepest.get((o.name, c), 0.0), _into(o.box_mm, at))
    out += [ColumnHit(c, run, "pathway", d) for (run, c), d in deepest.items()]
    for across, facings in ((1, ("north", "south")), (0, ("east", "west"))):
        rows = _rows(layout, [p for p in layout.racks if p.facing in facings], across)
        for c, at in columns.items():
            out += _aisle(c, at, rows, across, beside_column_mm)
    return out


def _into(a: Box, b: Box) -> float:
    """How far one box is into another: the shorter way out."""
    return min(min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1]))


def _rows(layout: Layout, racks: Iterable[PlacedRack], across: int) -> list[_Row]:
    """The cabinets by the lines they stand in: the same front, and close to the next."""
    along = 1 - across
    lines: dict[tuple[str, int], list[PlacedRack]] = {}
    for p in racks:
        line = (p.facing, round(p.front_edge[0][across]))
        lines.setdefault(line, []).append(p)
    out = []
    for some in lines.values():
        some.sort(key=lambda p: p.box_mm[along])
        row = [some[0]]
        after: list[PlacedRack | None] = [*some[1:], None]
        for n in after:
            if n and n.box_mm[along] - row[-1].box_mm[along + 2] < _SAME_ROW_MM:
                row.append(n)
                continue
            boxes = [r.box_mm for r in row]
            named = {r.group.name if r.group else "" for r in row}
            name = named.pop() if len(named) == 1 else ""
            out.append(_Row(name or f"the row of {rack_name(layout, row[0])}",
                            boxes[0][along], boxes[-1][along + 2],
                            min(b[across] for b in boxes),
                            max(b[across + 2] for b in boxes)))  # fmt: skip
            if n:
                row = [n]
    return out


def _aisle(column: str, at: Box, rows: Iterable[_Row], across: int,
           keep_mm: float) -> list[ColumnHit]:  # fmt: skip
    """The aisles a column stands in with too little room beside it: between the row before it and
    the next one, for any part of the column that is out of both."""
    a, b, near, far = at[1 - across], at[3 - across], at[across], at[across + 2]
    here = sorted((r for r in rows if r.a < b and a < r.b), key=lambda r: r.near)
    out = []
    for one, other in pairwise(here):
        if near >= other.near or far <= one.far or other.near <= one.far:
            continue
        left = max(near - one.far, other.near - far, 0.0)
        if left < keep_mm - COINCIDENT_MM:
            what = f"The aisle between {one.name} and {other.name}"
            out.append(ColumnHit(column, what, "aisle", left, keep_mm))
    return out
