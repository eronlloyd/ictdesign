"""A planned hall as one drawing set to issue (#1288, #980): numbered sheets with a title block, a
revision and standard scales.

``hall_sheets`` puts the best layout on a ``draw.sheets.SheetSet``:

* **T-000 and T-001**: the cover and the sheet index;
* **T-101 and on**: the hall plan, the overhead pathways, with the fill of each tray
  tier on a PDF layer of its own if there are several, then a plan of the cameras, the wireless
  and the lights, if the hall's file asks for them, and then two plans with tables beside them:
  each area with its size, the way its rows run and its cabinets face, and, if the file has
  ``[doors]``, the longest walks out and from check-in (``planning.floor.floor_sheets``);
* **T-301**: the section through what is overhead;
* **T-501 and on**: the doors' hardware, the way in from the dock and the phases, if it has them;
* **T-601 and on**: schedules of the cabinets, the trays and the cables;
* **T-701 and on**: the hand-off sheets, for each person who has to agree to the plan
  (``planning.floor.handoff``): the loads are on the structural engineer's, and the power and
  cooling on the mechanical and electrical engineers'.

What the title blocks say comes from ``[sheets]`` in the hall's file, and the revisions from
``[[sheets.revision]]``. ``SheetSet.check`` says what is wrong with the set before it is issued.
``ictutils hall-plan --sheets`` writes it as one PDF. The guide
[Hand a hall plan over](https://www.ictdesign.dev/howto/hand-a-hall-plan-over/#issue-the-hall-as-a-drawing-set)
uses it.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> best = finish(hall, search(**hall.request(), target_value=4).designs[:1])[0]
>>> hall_set = hall_sheets(hall, best)
>>> [f"{s.number} {s.title}" for s in hall_set.sheets][:3]
['T-101 Hall plan', 'T-102 Overhead pathways', 'T-103 Areas and orientation']
>>> hall_set.check()
[]
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import replace
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ...draw import Dim, Drawing, Group, Rect, Text, text_width, wrap
from ...draw.drawing import text_box
from ...draw.sheets import NOTES_MM, Column, Project, Sheet, SheetError, SheetSet, Table, View, flow
from ...geometry.plan import Box, bounding_box, boxes_overlap
from ...precision import fmt
from ...refsheets.layout import notice
from .floor_sheets import area_sheet, walk_sheet
from .handoff import _GAP, _WIDE_MM, _natural, _Over, _placed, _Sheet, reader_sheets
from .rules import RuleError

if TYPE_CHECKING:
    from ...spaces.floor import PlacedRack, Space
    from .assumptions import Register
    from .hall_file import HallFile
    from .hall_results import Finished
    from .rules import RuleSet

__all__ = ["hall_sheets"]

_TEXT_MM = 2.2  # the tables
_LEAD_MM = 2.8  # what a hand-off sheet says over its tables
_LEAST_MM = 1.8  # the least a plan's text prints at
_DOT = " · "  # between the parts of a pathway's tag
_ROWS = frozenset({"row-label"})
_NAMES = frozenset({"rack-label"})  # the styles of a floor plan's cabinet names
_AISLES = frozenset({"cold-aisle-label", "hot-aisle-label"})
_SPACES = frozenset({"space-label", "note", "keepout-label"})
_TAGS = frozenset({"pathway-tag", "pathway-label"})  # and of its pathways' tags


def hall_sheets(hall: HallFile, made: Finished, rules: RuleSet | None = None,
                every: Register | None = None) -> SheetSet:  # fmt: skip
    """The hall's drawing set.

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
    SheetSet
        The set: ``pages()`` draws it, ``pdf()`` writes it and ``check()`` says what is wrong.

    Raises
    ------
    RuleError
        ``[sheets]`` names a paper there is none of, or one too small for the tables.
    """
    said = hall.sheets
    project = Project(said.project or hall.name, said.number, said.client, said.address, said.firm,
                      said.firm_address, said.issue, said.date, said.drawn, said.checked,
                      said.approved, stamps=(), notice=said.notice or None)  # fmt: skip
    try:
        out = SheetSet(project, [], said.paper, list(said.revision))
        floor = [s for s in (area_sheet(hall, made), walk_sheet(hall, made)) if s]
        for first, title, drawing, to_scale in _drawings(hall, made):
            while first > 101 and floor:  # after the other plans, whose numbers stay as they were
                _reader(out, floor.pop(0), hall.name, 101)
            out.sheets.append(_drawn(out, _next(out, first), title, drawing, to_scale, made))
        for n, placed in enumerate(flow(_schedules(hall, made), out.area, gap=8.0)):
            out.sheets.append(Sheet(_next(out, 601), _more("Schedules", n), tables=placed))
        for sheet in reader_sheets(hall, made, rules, every):
            _reader(out, sheet, hall.name)
    except SheetError as e:
        raise RuleError(f"sheets.paper: {e}") from None
    return out


def _next(out: SheetSet, first: int) -> str:
    """The next free number of the hundred ``first`` is in."""
    used = sum(s.number.startswith(f"T-{first // 100}") for s in out.sheets)
    return f"T-{first + used}"


def _more(title: str, n: int) -> str:
    return f"{title} (continued)" if n else title


def _drawings(hall: HallFile, made: Finished) -> Iterable[tuple[int, str, Drawing, bool]]:
    """Each drawing of the layout with its first number and its title, and whether it is drawn at
    full size, to print at a scale."""
    from .door_sheet import door_sheet
    from .hall_results import _bare, device_plans, plan, without_devices
    from .overhead import overhead_section
    from .phase_sheet import phase_sheet
    from .pod_cables import add_tray_tiers
    from .way_sheet import way_sheet

    # what has a plan of its own is left off the hall plan, which would be too full to read
    yield 101, "Hall plan", _without(plan(hall, made.design, without_devices(made)), _TAGS), True
    if any(w.kind == "overhead" for w in made.layout.pathways):  # a row's tray has its name
        d = _clear(_bare(made), _NAMES | _ROWS)
        yield 101, "Overhead pathways", add_tray_tiers(d, made.design.cabling), True
    names = {"cameras": "Camera plan", "wireless": "Wireless plan", "lights": "Lighting plan"}
    for name, d in device_plans(made).items():
        yield 101, names[name], _clear(d, _TAGS), True
    floor = made.raised.floor if made.raised else None
    yield 301, "Overhead section", overhead_section(made.layout, floor=floor), True
    if made.secured:
        yield 501, "Door hardware", door_sheet(made.secured, hall.name), False
    if made.ways:
        yield 501, "Way in from the dock", _swap(way_sheet(made.ways, hall.name), _unsigned), False
    if made.buildout:
        yield (
            501,
            "Phases",
            _swap(_swap(phase_sheet(made.buildout), _at_no_scale), _unsigned),
            False,
        )


def _unsigned(shape: Any) -> Any:
    """A shape, without it when it is the notice: each sheet of the set has one of its own."""
    return None if isinstance(shape, Text) and shape.text == notice() else shape


def _swap(d: Drawing, new: Callable[[Any], Any]) -> Drawing:
    """The drawing with each shape as ``new`` gives it, or without it when that is None."""

    def each(items: Iterable[Any]) -> list[Any]:
        found = (replace(i, items=tuple(each(i.items))) if isinstance(i, Group) else new(i)
                 for i in items)  # fmt: skip
        return [i for i in found if i is not None]

    d.items = each(d.items)
    return d


def _without(d: Drawing, styles: frozenset[str]) -> Drawing:
    """The drawing without the shapes of these styles."""
    return _swap(d, lambda i: None if getattr(i, "style", "") in styles else i)


def _at_no_scale(i: Any) -> Any:
    """A text without the scale its drawing has on a page of its own."""
    if isinstance(i, Text) and i.text.startswith("Plans at 1:"):
        return replace(i, text=i.text.partition(". ")[2])
    return i


def _clear(d: Drawing, styles: frozenset[str]) -> Drawing:
    """The plan without the shapes of these styles, and without the aisles' widths, which the hall
    plan gives: what this plan is about lies in the aisles and over the rows."""
    _without(d, styles | _AISLES)
    return _swap(d, lambda i: None if isinstance(i, Dim) and not i.offset else i)


def _printable(d: Drawing, scale: float, made: Finished) -> None:
    """Fits the plan's small text to the size it prints at, 1:``scale``.

    The cabinets' names go when the longest is longer than its cabinet: the schedule of cabinets
    gives each row's. The name of a space
    or of a place kept free goes where a cabinet or another text covers it."""
    least = _LEAST_MM * scale
    items = [i for i, _, _ in d.walk()]
    racks = [i for i in items if isinstance(i, Rect) and i.style.startswith("rack")]
    names = [i for i in items if isinstance(i, Text) and i.style in _NAMES]
    if names and racks:
        room = min(max(b.w, b.h) for b in racks)
        if max(text_width(i.text, max(i.size, least)) for i in names) > room:
            _without(d, _NAMES)
    tags = _grown(items, least, made)
    over = [(b.x, b.y, b.x + b.w, b.y + b.h)
            for b in (*racks, *tags.values()) if isinstance(b, Rect)]  # fmt: skip
    told = [_text_box(i, least) for i in items if isinstance(i, Text) and i.text
             and i.style not in _SPACES | _NAMES | _TAGS]  # fmt: skip
    over += told
    # a space's area goes where the name over it, larger than drawn, covers it
    named = [_text_box(i, least) for i in items if isinstance(i, Text) and i.style == "space-label"]

    def new(i: Any) -> Any:
        if isinstance(i, Text) and i.style in _SPACES:
            box = _text_box(i, least)
            if any(boxes_overlap(box, b) for b in (over + named if i.style == "note" else over)):
                return None
        if isinstance(i, Dim) and not i.offset:  # an aisle's width, which its label says too
            box = _dim_box(i, max(d.font, least))
            if any(boxes_overlap(box, b) for b in told):
                return None
        return tags.get(id(i), i)

    _swap(d, new)


def _grown(items: list[Any], least: float, made: Finished) -> dict[int, Any]:
    """The pathways' tags with text of the size ``least``, by the ``id`` of the shape each is in
    place of: over every pathway, at the place nearest its own along the pathway (or along one of
    those that share it) that is clear of the others. None is for a shape that goes, since another
    tag speaks for its pathway too."""
    runs = {w.name: bounding_box([c for x0, y0, x1, y1 in w.boxes()
                                  for c in ((x0, y0), (x1, y1))])
            for w in made.layout.pathways}  # fmt: skip
    out: dict[int, Any] = {}
    taken: list[Box] = []
    for group in _tag_groups(items):
        out |= {id(i): None for pair in group for i in pair}
        box, text = group[len(group) // 2]
        run, says = runs[text.text.partition(_DOT)[0]], _tag_text([t.text for _, t in group])
        size = max(text.size, least)
        long, deep = text_width(says, size) + size, 1.7 * size
        k = 1 if text.rotate else 0  # along x, or along y
        boxes = []
        for other, _ in sorted(group, key=lambda pair: abs(pair[0].y - box.y + pair[0].x - box.x)):
            mid = (other.x + other.w / 2, other.y + other.h / 2)
            lo, hi = run[k] + long / 2, run[k + 2] - long / 2
            at = max(min(mid[k], hi), lo) if hi > lo else mid[k]
            places = [at] + [v for n in range(1, 200) for v in (at + n * size, at - n * size)
                             if lo <= v <= hi]  # fmt: skip
            boxes += [_tag_box(mid, v, long, deep, k) for v in places]
        clear = (b for b in boxes if not any(boxes_overlap(b, t) for t in taken))
        x0, y0, x1, y1 = there = next(clear, boxes[0])
        taken.append(there)
        x, y = ((x0 + x1) / 2, y1 - size / 2) if k else (x0 + size / 2, (y0 + y1) / 2)
        out[id(box)] = replace(box, x=x0, y=y0, w=x1 - x0, h=y1 - y0, layer="labels")
        out[id(text)] = replace(text, x=x, y=y, size=size, text=says, layer="labels")
    return out


def _tag_groups(items: list[Any]) -> Iterable[list[tuple[Rect, Text]]]:
    """Each pathway's tag, a box and its text, with the busways over one row of one size and height
    together."""
    out: dict[tuple[str, str], list[tuple[Rect, Text]]] = {}
    for box, text in pairwise(items):
        if isinstance(box, Rect) and isinstance(text, Text) and box.style == "pathway-tag":
            name, _, rest = text.text.partition(_DOT)
            row, bus, _ = name.rpartition(" busway ")
            out.setdefault((row if bus else name, rest), []).append((box, text))
    return out.values()


def _tag_text(says: list[str]) -> str:
    """One text for a group of tags: ``Row 1 busways A1 to D1``, and what they all say after it."""
    if len(says) == 1:
        return says[0]
    first, _, rest = says[0].partition(_DOT)
    last = says[-1].partition(_DOT)[0].rpartition(" ")[2]
    return f"{first.replace(' busway ', ' busways ')} to {last}{_DOT}{rest}"


def _text_box(text: Text, least: float) -> Box:
    """The box of a text that prints no smaller than ``least``."""
    return bounding_box(text_box(text if text.size >= least else replace(text, size=least)))


def _dim_box(dim: Dim, size: float) -> Box:
    """The box round the middle of a dimension that holds its text, on either side of its line."""
    x, y, half = (dim.x1 + dim.x2) / 2, (dim.y1 + dim.y2) / 2, text_width(dim.text, size) / 2
    w, h = (1.5 * size, half) if dim.vertical else (half, 1.5 * size)
    return x - w, y - h, x + w, y + h


def _tag_box(mid: tuple[float, float], at: float, long: float, deep: float, k: int) -> Box:
    """A tag's box, ``long`` along x (``k`` 0) or y (1), with its middle ``at`` there."""
    x, y = (mid[0], at) if k else (at, mid[1])
    w, h = (deep, long) if k else (long, deep)
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def _drawn(out: SheetSet, number: str, title: str, d: Drawing, to_scale: bool,
           made: Finished) -> Sheet:  # fmt: skip
    """A drawing on a sheet of its own, beside its legend when it has one."""
    x, y, w, h = out.area
    if "legend" in d.page_parts:
        w -= NOTES_MM + _GAP
    view = View(d, (x, y, w, h), "fit" if to_scale else "NTS", title, "1", min_text_mm=_LEAST_MM)
    if to_scale:
        _printable(d, view.resolved(out.system).ratio, made)
    return Sheet(number, title, [view])


def _reader(out: SheetSet, sheet: _Sheet, hall: str, first_number: int = 701) -> None:
    """One reader's sheets: the plan on the left, what it is about and its tables on the right, and
    the tables that are left on the sheets after it."""
    x, y, w, h = out.area
    title = sheet.title.removeprefix(f"{hall}: ")
    title = title[:1].upper() + title[1:]
    wide = max(int((w + _GAP) // (_WIDE_MM + _GAP)), 1)  # tables side by side
    least = 2 * _WIDE_MM + _GAP if sheet.plan else _WIDE_MM  # the plan no narrower than the tables
    if least > w:
        across, there = (fmt(v, "width_mm", unit=False) for v in (least, w))
        raise SheetError(f"{sheet.title!r} needs {across} mm across; there is {there} mm.")
    left = x + w - _WIDE_MM if sheet.plan else x
    lead = wrap(sheet.lead, _LEAD_MM, _WIDE_MM)
    items: list[Any] = [Text(left, y + (n + 0.7) * _LEAD_MM * 1.4, line, _LEAD_MM, anchor="start")
                   for n, line in enumerate(lead)]  # fmt: skip
    under = y + len(lead) * _LEAD_MM * 1.4 + _GAP
    columns = [(x + n * (_WIDE_MM + _GAP), y) for n in range(wide)]
    first = [(left, under)]
    views = []
    if plan := sheet.plan:
        plan.fit(0)
        assert plan.view is not None
        _, _, vw, vh = plan.view
        plan.fit(0.04 * max(vw, vh))  # the names, sizes and key go round it
        view = View(plan, (x, y, w - _WIDE_MM - _GAP, h), "fit", title, "1",
                    min_text_mm=_LEAST_MM)  # fmt: skip
        t, _, _ = view.transform(out.system)
        assert sheet.layout is not None
        x0, _, _, y1 = sheet.layout.floor.bounds
        over = _Over(Drawing())
        over.draw(sheet, t, *t.apply(x0, y1))
        items += over.d.items
        views = [view]
    else:
        first += [(a, y) for a, _ in columns[1:]]
    for n, placed in enumerate(_placed(sheet.tables, first, columns, y + h)):
        made = Sheet(_next(out, first_number), _more(title, n), tables=placed)
        if not n:
            made.views, made.items = views, items
        out.sheets.append(made)


def _in(space: Space | None) -> str:
    """The pod or MDA a cabinet is in, and the kind of block that pod is."""
    if space is None:
        return ""
    return f"{space.name}, {space.block}" if space.block else space.name


def _schedules(hall: HallFile, made: Finished) -> list[Table]:
    """The cabinets by row, the trays by how full they get and the cables by assembly."""
    from .block_totals import block_table, block_totals
    from .hall_results import bill, loads_of

    rows: dict[tuple[str, str, str], list[PlacedRack]] = {}
    for p in made.layout.racks:
        key = (p.group.name if p.group else "", _in(p.space),
               p.rack.rack_type.model)  # fmt: skip
        rows.setdefault(key, []).append(p)
    named: list[tuple[str, ...]] = []
    for key, racks in rows.items():
        ends = sorted(racks, key=lambda p: p.box_mm[:2])
        first, last = (made.layout.label(p) for p in (ends[0], ends[-1]))
        named.append((*key, first, last, f"{len(racks):,}"))
    named.sort(key=lambda row: _natural(row[0]))
    cabinets = Table("Cabinets, left to right on the plan", [
        Column("Row", 18), Column("In", 32 if hall.block else 20), Column("Cabinet", 52),
        Column("First", 30), Column("Last", 30), Column("Number", 18, "end"),
    ], named, _TEXT_MM)  # fmt: skip

    def said(v: float | None, name: str) -> str:
        return "" if v is None else fmt(v, name, unit=False)

    trays = Table("Tray fill, at the fullest place", [
        Column("Tray", 56), Column("Tray tier", 18, "end"), Column("Cables", 18, "end"),
        Column("Fill", 16, "end", "%"), Column("Limit", 16, "end", "%"),
        Column("Depth", 18, "end", "mm"),
    ], [(f.pathway, f"{f.tier}", f"{f.cables:,}", said(f.fill_pct, "fill_pct"),
         said(f.limit_pct, "limit_pct"), said(f.depth_mm, "depth_mm")) for f in
        sorted(made.design.cabling.fills(), key=lambda f: (_natural(f.pathway), f.tier))],
        _TEXT_MM)  # fmt: skip
    out = [cabinets, trays]
    if hall.block:
        totals = block_totals(made.design.plan, made.served, loads_of(hall, made))
        out.insert(0, replace(block_table(totals), size=_TEXT_MM))
    if hall.cables():
        lines = [(b.fabric, b.assembly, said(b.stock_m, "stock_m"), said(b.shortest_run_m, "run_m"),
                  said(b.longest_run_m, "run_m"), f"{b.quantity:,}")
                 for b in bill(hall, made.design).summary()]  # fmt: skip
        columns = [Column("Fabric", 28), Column("Assembly", 48),
                   Column("Stock length", 24, "end", "m"), Column("Shortest run", 24, "end", "m"),
                   Column("Longest run", 24, "end", "m"), Column("Number", 20, "end")]  # fmt: skip
        used = [n for n in range(len(columns)) if any(row[n] for row in lines)]
        out.append(Table("Cables", [columns[n] for n in used],
                         [tuple(row[n] for n in used) for row in lines], _TEXT_MM))  # fmt: skip
    return out
