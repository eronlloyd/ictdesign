"""Drawings, tables and sheets of modules: the module type once, and the hall with its copies.

``module_plan`` draws a module type on its own: its racks, keepouts, spaces and pathways at
full size in its outline, with its interfaces on the boundary. ``stamped_plan`` draws a floor
with the copies flattened onto it, each copy's outline and label over its racks, and the
links between copies. ``interface_table``, ``rollup_table`` and ``bom_table`` are the
schedules that go with them, as ``draw.sheets.Table``s (``csv()`` writes each as CSV), and
``rollup_record`` is a roll-up as plain data for JSON.

``module_sheet`` puts a module type on one sheet for review and submittal: the plan, an
elevation of each row, the interface schedule, the roll-up and the bill of materials.
``stamped_sheet`` puts the hall on one: the stamped plan, the roll-up of every copy, and the
problems ``check`` finds as sheet notes.

>>> from ictdesign.draw.sheets import Project, SheetSet
>>> from ictdesign.modules import Interface, Module, Supply, grid, row
>>> from ictdesign.spaces.capacity import RackProfile
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> ai = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, weight_kg=1400, depth_mm=1070)
>>> pod = Module("pod", "Pod", (
...     *row([Rack(cab, name=f"A{i}") for i in range(1, 6)], (0, 600), facing="north",
...          group="A", profile=ai),
...     *row([Rack(cab, name=f"B{i}") for i in range(1, 6)], (0, 2870), facing="south",
...          group="B", profile=ai),
... ), size_mm=(3000, 4540), supplies=(
...     Supply("power_kw", 400, "A"), Supply("power_kw", 400, "B"),
...     Supply("liquid_cooling_kw", 300), Supply("air_cooling_kw", 100)),
...     interfaces=(Interface("PWR-A", "power", (0, 300), power_kw=400, path="A"),
...                 Interface("TCS", "liquid", (3000, 2270), power_kw=300)))
>>> ss = SheetSet(Project("Example hall"), [], "ARCH D")
>>> sheet = module_sheet(ss, pod, "T-501")
>>> [v.title for v in sheet.views]
['Pod: plan', 'Pod: row A, front', 'Pod: row B, front']
>>> [t.title for t, _, _ in sheet.tables]
['Interfaces', 'Roll-up', 'Bill of materials']
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 9080)))
>>> copies = grid(pod, 2, 2, names="POD-{n}")
>>> plan = stamped_sheet(ss, hall, copies, "T-101")
>>> plan.title, plan.tables[0][0].rows[-1][:4]
('Hall: stamped plan', ('Total', '40', '54.48', '1,600'))
"""

from __future__ import annotations

import copy as _copy
from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from ..draw import INK, Circle, Dim, Drawing, Group, Line, Meta, Polygon, Text
from ..draw.sheets import NOTES_MM, Column, Sheet, SheetSet, Table, View
from ..draw.text import text_width
from ..parts.assembly import BOM_HEADER, Occurrence
from ..spaces.floor import Floor, Layout, floor_plan, rect
from .checks import check
from .interfaces import Link, placed
from .rollup import Rollup, rollup
from .stamps import FACINGS, Module, ModuleError, flatten, footprint, name_of, stamp

if TYPE_CHECKING:
    from ..spaces.capacity import Basis

__all__ = ["KIND_COLORS", "module_layout", "module_plan", "stamped_plan", "interface_table",
           "rollup_table", "rollup_record", "bom_table", "module_sheet",
           "stamped_sheet"]  # fmt: skip

# Interface marks by kind: services in the colors their trades draw them in.
KIND_COLORS = {"power": "#b3261e", "liquid": "#1f5fa8", "air": "#2f8f83", "network": "#6a3fa0",
               "structure": "#52514e", "controls": "#a86a00", "life-safety": "#d0451b"}  # fmt: skip
_OUTLINE = "#1f5fa8"
_LAYER = "spaces/modules"


def _rows(module: Module) -> list[str]:
    """The rack lineups of a module, as its members name them, in order."""
    from .rollup import _racks

    return list(dict.fromkeys(r.group for r in _racks(module) if r.group))


def module_layout(module: Module, name: str | None = None) -> Layout:
    """One copy of ``module`` alone, at the origin, flattened into a ``Layout`` whose floor is
    the module's outline: what its plan and row elevations are drawn from.

    Parameters
    ----------
    module
        The module, with its ``size_mm``.
    name
        The copy's name; the module's slug by default.

    Returns
    -------
    Layout
        The layout.

    Raises
    ------
    ModuleError
        The module has no ``size_mm``.
    """
    if module.size_mm is None:
        raise ModuleError(f"{module.slug}: give size_mm to draw it.")
    w, d = module.size_mm
    layout = Layout(Floor(module.name, rect(0, 0, w, d)))
    flatten(layout, [stamp(module, name or module.slug)])
    return layout


def _interfaces(d: Drawing, copy: Occurrence, size: float) -> None:
    module = copy.type
    assert isinstance(module, Module)
    for i, p in zip(module.interfaces, placed(copy), strict=True):
        color = KIND_COLORS.get(i.kind, INK)
        meta = Meta(
            id=p.name, kind="interface", data=(("service", i.kind), ("direction", i.direction))
        )
        d.add(Circle(p.x_mm, p.y_mm, size * 0.6, fill=color if i.direction == "out" else "#fff",
                     stroke=color, width=size * 0.15, layer=f"{_LAYER}/interfaces",
                     title=f"{p.name} ({i.kind}, {i.direction})", meta=meta))  # fmt: skip
        dx, dy = FACINGS.get(p.side, (1, -1))  # outward, off the members inside
        anchor = "end" if dx < 0 else "start" if dx > 0 else "middle"
        d.add(Text(p.x_mm + dx * size, p.y_mm + (dy * 1.4 if dy else 2.2) * size, i.name,
                   size, color=color, anchor=anchor,
                   layer=f"{_LAYER}/interfaces/labels"))  # fmt: skip


def _outline(d: Drawing, copy: Occurrence, size: float) -> None:
    module = copy.type
    assert isinstance(module, Module)
    pts = footprint(copy)
    name = name_of(copy)
    d.add(Polygon(pts, stroke=_OUTLINE, width=size * 0.12, dash=True, layer=_LAYER,
                  title=f"{name}: {module.name}", meta=Meta(id=f"module:{name}")))  # fmt: skip
    x0, y0 = pts[0]
    d.add(Text(x0 + size * 0.5, y0 + size * 1.2, f"{name} · {module.slug}", size,
               color=_OUTLINE, anchor="start", layer=f"{_LAYER}/labels"))  # fmt: skip


def _size(module: object) -> float:
    """The text height a module's marks take, in mm: a thirtieth of its narrow side."""
    if not isinstance(module, Module) or module.size_mm is None:
        return 60.0
    return max(min(module.size_mm) / 30, 60.0)


def module_plan(module: Module, *, interfaces: bool = True, title: str | None = None,
                color_by: str = "group") -> Drawing:  # fmt: skip
    """The plan of a module type at full size: its members in its outline (``floor_plan`` of
    ``module_layout``), and its interfaces on the boundary, a filled mark for one it
    supplies (``out``) and an open one for one it takes (``in``), in ``KIND_COLORS``.

    Parameters
    ----------
    module
        The module, with its ``size_mm``.
    interfaces
        Whether to draw the interfaces.
    title
        The title; ``"<name>: plan"`` by default.
    color_by
        How ``floor_plan`` colors the racks: ``group``, ``role`` or ``status``.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    layout = module_layout(module)
    d = floor_plan(
        layout, color_by, grouped=False, title=title or f"{module.name}: plan", clearances=False
    )
    if interfaces and module.interfaces:
        _interfaces(d, stamp(module, module.slug), _size(module))
    d.fit()
    return d


def stamped_plan(layout: Layout, copies: Iterable[Occurrence], *, links: Sequence[Link] = (),
                 interfaces: bool = True, title: str | None = None,
                 color_by: str = "group") -> Drawing:  # fmt: skip
    """The plan of a floor with copies of modules on it: the copies flattened onto a copy of
    ``layout`` (which is left as it is, so give it without them) and drawn by ``floor_plan``,
    each copy's outline dashed and labeled with its name and module, its interfaces, and each
    ``Link`` as a line from source to load.

    Parameters
    ----------
    layout
        The floor, without the copies.
    copies
        The copies (``stamp``, ``array``, ``grid``).
    links
        Links between the copies' interfaces.
    interfaces
        Whether to draw the interfaces.
    title
        The title; ``"<floor>: stamped plan"`` by default.
    color_by
        How ``floor_plan`` colors the racks.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    copies = list(copies)
    lo = _copy.deepcopy(layout)
    flatten(lo, copies)
    d = floor_plan(lo, color_by, grouped=False, title=title or f"{layout.floor.name}: stamped plan")
    size = max([_size(c.type) for c in copies] or [60.0])
    at = {}
    labels = len(d.items)
    for c in copies:
        _outline(d, c, size)
        at.update({p.name: p for p in placed(c)})
        if interfaces and c.type.interfaces:  # type: ignore[union-attr]
            _interfaces(d, c, size)
    for link in links:
        a, b = at.get(link.source), at.get(link.load)
        if a is None or b is None:
            continue  # check_links reports it
        d.add(Line(a.x_mm, a.y_mm, b.x_mm, b.y_mm, stroke=KIND_COLORS.get(a.kind, INK),
                   width=size * 0.1, dash=True, layer=f"{_LAYER}/links",
                   title=f"{link.source} → {link.load}"))  # fmt: skip
    _declutter(d, labels, [p.box_mm for p in lo.racks])
    d.fit()
    return d


_ROW_LABELS = ("row-label", "cold-aisle-label", "hot-aisle-label")


def _text_box(t: Text) -> tuple[float, float, float, float]:
    w = text_width(t.text, t.size, face=t.face)
    x0 = {"start": t.x, "middle": t.x - w / 2, "end": t.x - w}[t.anchor]
    return (x0, t.y - t.size * 0.6, x0 + w, t.y + t.size * 0.6)


def _declutter(d: Drawing, start: int, racks: list) -> None:
    """Drop the floor plan's row and aisle labels and aisle dimensions (the items before
    ``start``) that copies touching side by side push onto a neighbor's racks or onto a copy's
    own label: the copy labels and the legend name them already."""
    copy_labels = [_text_box(t) for t in d.items[start:]
                   if isinstance(t, Text) and t.layer == f"{_LAYER}/labels"]  # fmt: skip

    def hits(box, boxes) -> bool:
        return any(box[0] < b[2] and b[0] < box[2] and box[1] < b[3] and b[1] < box[3]
                   for b in boxes)  # fmt: skip

    keep = []
    for i, item in enumerate(d.items):
        if i < start and isinstance(item, Text) and item.style in _ROW_LABELS:
            box = _text_box(item)
            if hits(box, copy_labels) or (item.style == "row-label" and hits(box, racks)):
                continue
        if (
            i < start
            and isinstance(item, Dim)
            and item.vertical
            and item.layer == "spaces/dimensions"
            and item.x1 == item.x2
        ):
            y0, y1 = sorted((item.y1, item.y2))
            if hits((item.x1 - 300.0, y0, item.x1 + 50.0, y1), copy_labels + racks):
                continue
        keep.append(item)
    d.items[:] = keep


def interface_table(module: Module, title: str = "Interfaces") -> Table:
    """The interface schedule of a module type: each interface's name, kind, direction, where
    it is on the outline, and its ratings in one cell."""
    cols = [Column("Interface", 22), Column("Kind", 18), Column("Dir.", 10),
            Column("At", 24, unit="mm"), Column("Ratings", 70)]  # fmt: skip
    rows = []
    for i in module.interfaces:
        ratings = []
        for key, unit in (("power_kw", "kW"), ("voltage_v", "V"), ("flow_l_min", "L/min"),
                          ("pressure_kpa", "kPa"), ("airflow_m3_s", "m³/s"), ("ports", "ports"),
                          ("gbps", "Gb/s"), ("load_kn_m2", "kN/m²"),
                          ("weight_kg", "kg")):  # fmt: skip
            v = getattr(i, key)
            if v is not None:
                ratings.append(f"{v:,g} {unit}")
        ratings += [str(v) for v in (i.system, i.path and f"path {i.path}", i.water_class,
                                     i.media, i.protocol) if v]  # fmt: skip
        if i.tolerance_pct:
            ratings.append(f"±{i.tolerance_pct:g} %")
        rows.append((i.name, i.kind, i.direction, f"{i.at[0]:,g}, {i.at[1]:,g}",
                     ", ".join(ratings) + ("" if i.required else " (optional)")))  # fmt: skip
    return Table(title, cols, rows)


def rollup_table(r: Rollup, title: str = "Roll-up") -> Table:
    """A roll-up as a schedule: a row for each copy and the total, as ``rollup_rows``."""
    from .rollup import ROLLUP_HEADER, rollup_rows

    widths = (24, 12, 16, 16, 16, 18, 20, 14, 12)
    units = ("", "", "m²", "kW", "kW", "kW", "kg", "", "")
    cols = [
        Column(h.removesuffix(f" {u}") if u else h, w, "start" if n == 0 else "end", u)
        for n, (h, w, u) in enumerate(zip(ROLLUP_HEADER, widths, units, strict=True))
    ]
    rows = [tuple(_cell(v) for v in row) for row in rollup_rows(r)]
    return Table(title, cols, rows)


def _cell(v) -> str:
    if isinstance(v, bool) or v is None:
        return "" if v is None else str(v)
    if isinstance(v, int | float):
        return f"{v:,.2f}".rstrip("0").rstrip(".") if v % 1 else f"{v:,.0f}"
    return str(v)


def rollup_record(r: Rollup) -> dict:
    """A roll-up as plain data (``json.dumps`` writes it): the totals, each copy with its
    balances, and the problems as their kind and message."""
    return {
        "racks": r.racks, "area_m2": r.area_m2, "it_kw": r.it_kw, "air_kw": r.air_kw,
        "liquid_kw": r.liquid_kw, "weight_kg": r.weight_kg, "fibers": r.fibers,
        "facility_kw": r.facility_kw, "ups_modules": r.ups_modules,
        "cdu_modules": r.cdu_modules, "passes": r.passes,
        "copies": [{
            "name": c.name, "module": c.module, "racks": c.racks, "area_m2": c.area_m2,
            "it_kw": c.it_kw, "air_kw": c.air_kw, "liquid_kw": c.liquid_kw,
            "weight_kg": c.weight_kg, "fibers": c.fibers, "feeds": c.feeds,
            "balances": [{"service": b.service, "path": b.path, "demand": b.demand_value,
                          "supply": b.supply_value, "margin": b.margin, "ok": b.ok}
                         for b in c.balances],
            "problems": [{"kind": p.kind, "message": p.message} for p in c.problems],
        } for c in r.copies],
        "problems": [{"kind": p.kind, "message": p.message} for p in r.problems],
        "bom": [dict(zip(("quantity", "unit", "part", "name", "level"), b, strict=True))
                for b in r.bom],
    }  # fmt: skip


def bom_table(r: Rollup, title: str = "Bill of materials") -> Table:
    """The bill of materials of a roll-up's copies as a schedule (``BOM_HEADER``)."""
    widths = (16, 12, 44, 60, 20)
    cols = [
        Column(h, w, "end" if n == 0 else "start")
        for n, (h, w) in enumerate(zip(BOM_HEADER, widths, strict=True))
    ]
    return Table(title, cols, [tuple(_cell(v) for v in b) for b in r.bom])


def _stack(tables: Sequence[Table], x: float, y: float, gap: float = 8.0):
    out = []
    for t in tables:
        out.append((t, x, y))
        y += t.height() + gap
    return out


def _every_fifth_unit(items: Iterable) -> list:
    """A row's shapes with the rack units numbered 1, 5, 10 and so on: at a size to read, a
    number at every unit would lie over the next."""
    out: list = []
    for it in items:
        if isinstance(it, Group):
            it = replace(it, items=tuple(_every_fifth_unit(it.items)))
        elif (isinstance(it, Text) and it.style == "unit-label" and it.text.isdigit()
                and int(it.text) != 1 and int(it.text) % 5):  # fmt: skip
            continue
        out.append(it)
    return out


def module_sheet(sheets: SheetSet, module: Module, number: str, *, title: str | None = None,
                 basis: Basis | None = None, elevations: bool = True) -> Sheet:  # fmt: skip
    """A module type on one sheet, to review and submit once: its plan, an elevation of each
    of its rows (``spaces.hall.row_elevation``, front faces), and the interface schedule,
    roll-up and bill of materials down the right.

    Parameters
    ----------
    sheets
        The set the sheet goes in, for its paper and drawing area.
    module
        The module, with its ``size_mm``.
    number
        The sheet number (``T-501``).
    title
        The sheet title; ``"<name>: module type"`` by default.
    basis
        The design basis for the roll-up.
    elevations
        Whether to draw the row elevations.

    Returns
    -------
    Sheet
        The sheet.
    """
    from ..spaces.hall import row_elevation

    x, y, w, h = sheets.area
    tables = [interface_table(module), rollup_table(rollup(module, basis=basis)),
              bom_table(rollup(module, basis=basis))]  # fmt: skip
    right = max(t.width for t in tables)
    room = (x, y, w - right - 12, h)
    rows = _rows(module) if elevations else []
    top, *rest = sheets.split(room, 1, rows=2) if rows else [room]
    views = [View(module_plan(module), top, "fit", f"{module.name}: plan", "1",
                  min_text_mm=1.8)]  # fmt: skip
    if rows:
        layout = module_layout(module)
        boxes = sheets.split(rest[0], len(rows))
        for n, (g, box) in enumerate(zip(rows, boxes, strict=True), 2):
            slug = next(p.group.slug for p in layout.racks
                        if p.group and p.group.name == f"{module.slug} {g}")  # fmt: skip
            d = row_elevation(layout, slug, title=f"{module.name}: row {g}")
            d.items = _every_fifth_unit(d.items)
            views.append(View(d, box, "fit", f"{module.name}: row {g}, front", str(n),
                              min_text_mm=1.8))  # fmt: skip
    return Sheet(number, title or f"{module.name}: module type", views,
                 tables=_stack(tables, x + w - right, y))  # fmt: skip


def stamped_sheet(sheets: SheetSet, layout: Layout, copies: Iterable[Occurrence], number: str,
                  *, title: str | None = None, basis: Basis | None = None,
                  links: Sequence[Link] = ()) -> Sheet:  # fmt: skip
    """A floor with its copies on one sheet: the stamped plan, the roll-up of every copy
    beside it, and what ``check`` finds (overlaps, copies off the floor, airflow, supply
    shortfalls, links) as sheet notes.

    Parameters
    ----------
    sheets
        The set the sheet goes in.
    layout
        The floor, without the copies.
    copies
        The copies.
    number
        The sheet number.
    title
        The sheet title; ``"<floor>: stamped plan"`` by default.
    basis
        The building's design basis, for the roll-up and the checks.
    links
        Links between the copies' interfaces.

    Returns
    -------
    Sheet
        The sheet.
    """
    copies = list(copies)
    x, y, w, h = sheets.area
    w -= NOTES_MM + 10  # the sheet notes column, where the checks go
    table = rollup_table(rollup(copies, basis=basis))
    room = (x, y, w - table.width - 12, h)
    plan = stamped_plan(layout, copies, links=links)
    found = check(copies, layout=layout, basis=basis, links=list(links) or None)
    name = title or f"{layout.floor.name}: stamped plan"
    return Sheet(number, name, [View(plan, room, "fit", name, "1", min_text_mm=1.8)],
                 notes=[f"{p.severity.capitalize()}: {p.message}" for p in found],
                 notes_title="Module checks",
                 tables=[(table, x + w - table.width, y)])  # fmt: skip
