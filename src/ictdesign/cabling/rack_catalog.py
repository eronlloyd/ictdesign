"""One catalog of everything a rack is made of, as one PDF: the fitted racks, the empty frames,
the rack-scale parts, the cables, the transceivers and the passive parts (#519, #1041).

``rack_sheets(rack)`` draws a fitted rack's pages: its views, its cabling and its parts list.
``frame_sheet`` and ``part_sheet`` draw a frame and a part. ``master_catalog`` puts them together
with the sheets of ``cabling.catalog``, after a contents page that links to each, and
``write_catalog`` writes the PDF:

>>> pages = master_catalog()
>>> pages[0].title, pages[0].anchor
('Contents', 'contents')
>>> [p.title for p in pages if p.title.startswith("mgx-1.2-cabled")]
['mgx-1.2-cabled, views', 'mgx-1.2-cabled, cabling', 'mgx-1.2-cabled, parts']

A part's sheet names the values its document doesn't give, so what is still needed from its
maker is seen on the page. Pages are landscape, the drawings scaled to fit.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING

from ..data import rows as data_rows
from ..draw import Meta, Rect, Text
from ..draw.paginate import NOTICE
from ..draw.text import truncate, wrap
from ..spaces.device_faces import face_layout
from ..spaces.fitted_racks import fitted_racks, fitted_views
from ..spaces.module_bays import chassis_types, seated_modules
from ..spaces.rack_cabling import cabling_elevation, link_rows, uplinks
from ..spaces.rack_cooling import rack_loop
from ..spaces.rack_equipment import equipment_items, equipment_views, module_faces
from ..spaces.rack_flows import cable_flows
from ..spaces.rack_products import product_views, rack_frames, rack_parts, rack_product
from .catalog import (
    BLOCK_H,
    MARGIN,
    PAGES,
    ROW,
    TABLE_W,
    Catalog,
    _page,
    _place,
    _table,
    _title_block,
    sheets,
    standards_catalog,
)

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..spaces.fitted_racks import FittedRack
    from ..spaces.module_bays import chassis_types, seated_modules
    from ..spaces.rack_equipment import Equipment
from ..spaces.rack_products import RackFrame

__all__ = ["frame_sheet", "master_catalog", "part_sheet", "rack_sheets", "write_catalog"]

_LINE_MM = 5.0
_VALUES = (("weight_kg", "Weight", "{:g} kg"), ("shipping_kg", "Shipping weight", "{:g} kg"),
           ("max_weight_kg", "Weight, at most", "{:g} kg"),
           ("supply_w", "Output power", "{:,.0f} W"),
           ("input_w", "Input, at most", "{:,.0f} W"), ("backup_w", "Backup", "{:,.0f} W"),
           ("load_w", "Load", "{:,.0f} W"), ("cooling_w", "Heat removed", "{:,.0f} W"),
           ("flow_lpm", "Coolant flow", "{:g} L/min"))  # fmt: skip
_MISSING = {"width_mm": "width", "height_mm": "height", "depth_mm": "depth",
            "weight_kg": "weight", "supply_w": "output power", "load_w": "load",
            "backup_w": "backup power", "power_in": "input power type"}  # fmt: skip


_SHORT = {"psu": "PSU", "bbu": "BBU", "cdu": "CDU", "ac-power": "AC power",
          "hvdc-power": "HVDC power", "monitor": "Monitoring module"}  # fmt: skip


def _words(kind: str) -> str:
    return _SHORT.get(kind, kind.replace("-", " ").capitalize())


def _catalog(cat: Catalog | None) -> Catalog:
    return cat or Catalog(title="Rack catalog", notice=NOTICE)


def _note_lines(text: str, wide: float) -> tuple[list[str], float]:
    """A note's lines, and the height it takes with its heading."""
    lines = wrap(text, 2.3, wide - 4)
    return lines, ROW + 7 + 3.4 * len(lines)


def _note(d: Drawing, x: float, y: float, wide: float, heading: str, text: str) -> None:
    """A wrapped paragraph under a heading."""
    d.add(Rect(x, y, wide, ROW + 1, style="sheet-head"),
          Text(x + 2, y + (ROW + 1) / 2, heading, 3.0, anchor="start",
               style="sheet-title"))  # fmt: skip
    for i, line in enumerate(_note_lines(text, wide)[0], 1):
        d.add(Text(x + 2, y + ROW + 2 + 3.4 * i, line, 2.3, anchor="start", style="sheet-text"))


def _sheet(title: str, drawing: Drawing | list[Drawing] | None, tables: Iterable[tuple[str, list]],
           notes: Iterable[tuple[str, str]], cat: Catalog, name: str, number: str, sheet: str,
           page: str) -> Drawing:  # fmt: skip
    d, w, h = _page(title, page)
    x = w - MARGIN - TABLE_W
    y = MARGIN + 6
    for heading, table in tables:
        y = _table(d, x, y, TABLE_W, heading, table)
    # Notes go under the tables while there is room, and the rest under the drawings.
    foot = h - MARGIN - 6
    left = [(heading, note) for heading, note in notes if note]
    while left and y + (tall := _note_lines(left[0][1], TABLE_W)[1]) < h - MARGIN - BLOCK_H:
        _note(d, x, y, TABLE_W, *left.pop(0))
        y += tall
    if left:
        wide = (x - MARGIN - 4 - 4 * len(left)) / len(left)
        foot -= max(_note_lines(note, wide)[1] for _, note in left)
        for i, note in enumerate(left):
            _note(d, MARGIN + 4 + i * (wide + 4), foot + 2, wide, *note)
    drawings = drawing if isinstance(drawing, list) else [drawing] if drawing else []
    high = foot - MARGIN - 6
    first = 1.0 if len(drawings) == 1 else 0.6
    boxes = [(MARGIN + 4, high * first - 2), (MARGIN + 4 + high * first, high * (1 - first) - 2)]
    # The first is placed last: dimensions take the font of the drawing placed last.
    for part, (top, tall) in reversed(list(zip(drawings, boxes, strict=False))):
        _place(d, part, MARGIN + 4, top, x - MARGIN - 8, tall)
    _title_block(d, w, h, cat, name, number, sheet)
    return d


def _power_rows(e: Equipment) -> list[tuple[str, str]]:
    """What goes in and out, as the rows of a table: the supply, then what each input takes."""
    out: list[tuple[str, str]] = []
    for p in e.power:
        side = "Input" if p.direction == "in" else "Output"
        name = side if p.quantity == 1 else f"{p.quantity} inputs, each"
        if p.phase:
            out += [(name, f"{p.phase.capitalize()} AC"), ("Voltage", p.volts())]
        else:
            out.append((name, f"DC, {p.volts()}"))
        if p.min_v is not None and p.max_v is not None:
            share, sign = (2, "±") if p.split else (1, "")
            out.append(("Works at", f"{sign}{p.min_v / share:g} to {sign}{p.max_v / share:g} V"))
        if p.frequency_min_hz is not None:
            out.append(("Frequency", f"{p.frequency_min_hz:g} to {p.frequency_max_hz:g} Hz"))
        amps = [f"{p.current_a:g} A"] if p.current_a is not None else []
        amps += [f"{p.protection_a:g} A upstream"] if p.protection_a is not None else []
        if amps:
            out.append(("Current, protection" if len(amps) == 2 else
                        "Protection" if p.protection_a else "Current",
                        ", ".join(amps)))  # fmt: skip
        if p.power_w is not None and p.power_w not in (e.supply_w, e.backup_w, e.load_w):
            out.append(("Power, at most", f"{p.power_w:,.0f} W"))
        if p.via:
            out.append(("By", p.via))
    return out


def part_sheet(e: Equipment, catalog: Catalog | None = None, *, sheet: str = "1 of 1",
               page: str = "Letter") -> Drawing:  # fmt: skip
    """One landscape page for a rack-scale part: its views, its size and ratings, what it holds,
    its ports and connections, and the values its document doesn't give.

    Parameters
    ----------
    e
        The part.
    catalog
        The catalog, for the title block.
    sheet
        The sheet number, such as ``3 of 12``.
    page
        The paper size: ``Letter`` or ``A4``.

    Returns
    -------
    Drawing
        The sheet.
    """
    sized = None not in (e.width_mm, e.height_mm, e.depth_mm)
    rows = [("Kind", _words(e.kind))]
    if sized:
        rows.append(("Size, W × H × D", " × ".join(f"{v:g}" for v in e.size_mm()) + " mm"))
    rows += [(label, text.format(getattr(e, name))) for name, label, text in _VALUES
             if getattr(e, name) is not None]  # fmt: skip
    if e.missing():
        rows.append(("Not published", ", ".join(_MISSING[n] for n in e.missing())))
    powered = {"busbar", "ac-power", "hvdc-power"} if e.power_in else set()
    joins = [(_words(c.kind), f"{c.quantity}, {c.face}")
             for c in e.connections if c.kind not in powered | {"interconnect"}]  # fmt: skip
    copper = [c for c in e.connections if c.kind == "interconnect"]
    joins += [(f"{c.quantity} interconnect, {c.face}", f"to {c.to}, {c.pairs} pairs *")
              for c in copper]  # fmt: skip
    if copper and e.kind == "cartridge":
        pairs = sum(c.quantity * c.pairs for c in copper) // 2  # both ends are on it
        joins += [("Pairs in all", f"{pairs:,} *"), ("Power", "None: passive copper"),
                  ("* typical", "72 accelerators in the rack")]  # fmt: skip
    typical = {r["name"] for r in data_rows("rack_equipment", "port")
               if r["item"] == e.slug and "needs validation" in r["source"]}  # fmt: skip
    ports = [(f"{t.count} × {t.type}{' *' if t.name in typical else ''}",
              f"{t.names()[0]} to {t.names()[-1]}" if t.count > 1 else t.names()[0])
             for t in e.ports]  # fmt: skip
    jacks = [(f"{c.count} × {c.type.upper()}, {c.face}", c.carries) for c in e.controls]
    held = [m for m, _ in e.holds]
    jacks += [(f"{c.count} × {c.type.upper()}, {m.label}", c.carries)
              for m in held for c in m.controls]  # fmt: skip
    if any(c.type == "rj-45" for part in (e, *held) for c in part.controls):
        jacks.append(("RJ-45 here", "Looks like Ethernet: never patch to a switch"))
    if typical or (copper and ports):
        ports.append(("* typical", "not in the part's own document"))
    if e.airflow:
        rows.append(("Airflow", e.airflow.replace("-", " ").capitalize()))
    if e.holds:
        rows.append(("Holds", ", ".join(f"{n} × {m.label}" for m, n in e.holds)))
    bays = Counter(m.name for _, m in seated_modules(e))
    fitted = [(f"{n} ×", name) for name, n in bays.items()]
    tables = [("Specification", rows), ("Modules in its bays", fitted), ("Power", _power_rows(e)),
              ("Connections", joins), ("Network ports", ports),
              ("Serial and signal jacks, not Ethernet", jacks)]  # fmt: skip
    drawings = []
    if sized:
        drawings.append(equipment_views(e))
        if not e.floor_standing and e.size_mm()[1] < 200 and face_layout(e).slots:
            # too small to read in the views
            drawings.append(module_faces(e))
    return _sheet(e.slug, drawings, tables, [("What it does", e.purpose), ("Source", e.source)],
                  _catalog(catalog), e.name, e.slug, sheet, page)  # fmt: skip


def frame_sheet(f: RackFrame, catalog: Catalog | None = None, *, sheet: str = "1 of 1",
               page: str = "Letter") -> Drawing:  # fmt: skip
    """One landscape page for an empty rack frame: its front and side, its sizes and units, and the
    accessories made for it.

    Parameters
    ----------
    f
        The frame.
    catalog
        The catalog, for the title block.
    sheet
        The sheet number, such as ``3 of 12``.
    page
        The paper size: ``Letter`` or ``A4``.

    Returns
    -------
    Drawing
        The sheet.
    """
    rows = [("Size, W × H × D", f"{f.outer_width_mm:g} × {f.outer_height_mm:g} × "
             f"{f.outer_depth_mm:g} mm")]  # fmt: skip
    if f.opening_width_mm:
        rows.append(("Opening width", f"{f.opening_width_mm:g} mm"))
    rows += [("Load, at most", f"{f.load_kg:,.0f} kg")]
    rows += [(f"Units, {p.unit}", f"{p.count} of {p.unit_mm:g} mm") for p in f.pitches]
    kinds = "; ".join(p.type.name for p in rack_parts(f.slug).values())
    return _sheet(f.slug, product_views(rack_product(f.slug)),
                  [("Specification", rows)], [("Accessories", kinds), ("Source", f.source)],
                  _catalog(catalog), f.name, f.slug, sheet, page)  # fmt: skip


def _grouped(rack: FittedRack) -> list[tuple[str, str]]:
    counts: dict[str, int] = {}
    for *_, number, _, _ in link_rows(rack):
        counts[number] = counts.get(number, 0) + 1
    return [(f"× {n}", number) for number, n in counts.items()]


def rack_sheets(rack: FittedRack, catalog: Catalog | None = None, *, before: int = 0,
                total: int = 0, page: str = "Letter") -> list[Drawing]:  # fmt: skip
    """A fitted rack's landscape pages: its views with its load and what is wrong or missing, its
    cabling when it has any, and its parts list.

    Parameters
    ----------
    rack
        The rack.
    catalog
        The catalog, for the title block.
    before
        How many sheets of a larger set come before these.
    total
        How many sheets that set has; these alone by default.
    page
        The paper size: ``Letter`` or ``A4``.

    Returns
    -------
    list[Drawing]
        The sheets.
    """
    cat, f = _catalog(catalog), rack.product.frame
    amps = max(rack.busbar_current_a(), default=0.0)
    size = f"{f.outer_width_mm:g} × {f.outer_height_mm:g} × {f.outer_depth_mm:g} mm"
    rows = [("Frame", f.name), ("Size, W × H × D", size),
            ("Load", f"{rack.load_w() / 1000:,.1f} kW")]  # fmt: skip
    if amps:
        rows.append(("Busbar current", f"{amps:,.0f} A at {rack.busbar_v:g} V"))
    joins = [(_words(k), str(n)) for k, n in rack.connections().items()]
    cooling = []
    if any(c.kind == "liquid" for p in rack.placed for c in p.item.connections) and rack.load_w():
        loop = rack_loop(rack)
        cooling = [("Coolant", loop.coolant.name),
                   ("Heat to the coolant", f"{loop.liquid_kw:g} kW"),
                   ("Heat to the air", f"{loop.air_kw:g} kW"),
                   ("Flow", f"{loop.flow_lpm:g} L/min at a rise of {loop.rise_c:g} °C"),
                   ("Least rise", f"{loop.least_rise_c:g} °C, for its couplings")]  # fmt: skip
    found = " ".join(str(p) for p in rack.check())
    total = total or before + 2 + 2 * bool(rack.links)
    out = [_sheet(f"{rack.slug}, views", fitted_views(rack),
                  [("Specification", rows), ("Connections", joins),
                   ("Liquid cooling", cooling)],
                  [("Checks", found), ("Source", rack.source)], cat, rack.name, rack.slug,
                  f"{before + 1} of {total}", page)]  # fmt: skip
    if rack.links:
        ends = [("Transceivers", str(len(rack.modules))), ("Cables", str(len(rack.links))),
                ("Inside the rack", str(len(rack.links) - len(uplinks(rack))))]  # fmt: skip
        outside = Counter(k.to or "outside" for k in uplinks(rack))
        ends += [(f"To {to}", f"{n}, outside the rack") for to, n in outside.items()]
        if inner := rack.interconnect():
            ends += [("Interconnect", f"{inner['cartridges']} cartridges, at the rear"),
                     ("Their connectors", f"{inner['connectors']}, blind mate"),
                     ("Their pairs, typical", f"{inner['pairs']:,}")]  # fmt: skip
        named = [("Cabling", ends), ("Cables by part number", _grouped(rack))]
        for i, (what, drawing) in enumerate((("cable flows", cable_flows(rack)),
                                             ("cabling", cabling_elevation(rack)))):  # fmt: skip
            out.append(_sheet(f"{rack.slug}, {what}", drawing, named, [], cat,
                              f"{rack.name}: {what}", rack.slug,
                              f"{before + 2 + i} of {total}", page))  # fmt: skip
    d, w, h = _page(f"{rack.slug}, parts", page)
    bom = [(f"× {n}", f"{name}  ({slug.removeprefix('generic:')})")
           for n, _, slug, name, _ in rack.bom()]  # fmt: skip
    _wide_table(d, MARGIN + 6, MARGIN + 6, w - 2 * MARGIN - TABLE_W - 14, "Parts list", bom)
    _title_block(d, w, h, cat, f"{rack.name}: parts list", rack.slug,
                 f"{before + len(out) + 1} of {total}")  # fmt: skip
    return [*out, d]


def _wide_table(d: Drawing, x: float, y: float, w: float, title: str, rows: list) -> None:
    d.add(Text(x, y + 2, title, 4.0, anchor="start", style="sheet-title"))
    y += 10
    for count, text in rows:
        d.add(Text(x + 14, y, count, 2.8, anchor="end", style="sheet-text"),
              Text(x + 18, y, truncate(text, 2.8, w - 18), 2.8, anchor="start",
                   style="sheet-text"))  # fmt: skip
        y += _LINE_MM


def _unsized_sheet(parts: list[Equipment], cat: Catalog, sheet: str, page: str) -> Drawing:
    """One page for the parts that can't be drawn, as their documents give no size."""
    d, w, h = _page("Parts with no published size", page)
    y = MARGIN + 8
    d.add(Text(MARGIN + 6, y, "Parts with no published size", 4.0, anchor="start",
               style="sheet-title"))  # fmt: skip
    for e in parts:
        flow = f", {e.flow_lpm:g} L/min" if e.flow_lpm else ""
        d.add(Text(MARGIN + 6, y + 8, f"{e.name}{flow}  ({e.slug})", 2.8, anchor="start",
                   style="sheet-text"),
              Text(MARGIN + 6, y + 12, truncate(e.source, 2.2, w - 2 * MARGIN - 12), 2.2,
                   anchor="start", style="sheet-quiet"))  # fmt: skip
        y += 10
    _title_block(d, w, h, cat, "Parts with no published size", "", sheet)
    return d


def _contents(cat: Catalog, sections: list[tuple[str, list[tuple[str, str, int]]]],
              page: str, first: int) -> list[Drawing]:  # fmt: skip
    """The contents, two columns to a page; ``first`` is how many pages the contents take."""
    out: list[Drawing] = []
    w, h = PAGES[page]
    top, bottom = MARGIN + 24, h - MARGIN - 10
    column = (w - 2 * MARGIN - 18) / 2

    def start() -> Drawing:
        n = len(out) + 1
        d, _, _ = _page("Contents" if n == 1 else f"Contents, {n}", page)
        d.anchor = "contents" if n == 1 else f"contents-{n}"
        d.add(Text(MARGIN + 6, MARGIN + 9, cat.title, 6.0, anchor="start", style="sheet-title"),
              Text(MARGIN + 6, MARGIN + 17, " · ".join(filter(None, (cat.company, cat.date,
                   f"Revision {cat.revision}"))), 2.8, anchor="start", style="sheet-quiet"),
              Text(MARGIN + 6, h - MARGIN - 4,
                   f"Generated with ictdesign.dev. {cat.notice}", 2.2, anchor="start",
                   style="sheet-quiet"))  # fmt: skip
        out.append(d)
        return d

    d, y, side = start(), top, 0

    def room(lines: int) -> None:
        nonlocal d, y, side
        if y + lines * _LINE_MM > bottom:
            y, side = top, side + 1
            if side == 2:
                d, side = start(), 0

    for heading, rows in sections:
        room(3)
        d.add(Text(MARGIN + 6 + side * (column + 6), y, heading, 3.4, anchor="start",
                   style="sheet-title"))  # fmt: skip
        y += _LINE_MM
        for name, anchor, at in rows:
            room(1)
            x = MARGIN + 6 + side * (column + 6)
            words = truncate(name, 2.6, column - 14)
            d.add(Text(x, y, words, 2.6, anchor="start", style="sheet-text",
                       meta=Meta(href=f"#{anchor}")),
                  Text(x + column - 4, y, str(at + first), 2.6, anchor="end",
                       style="sheet-quiet"))  # fmt: skip
            y += _LINE_MM
        y += _LINE_MM
    return out


def master_catalog(cat: Catalog | None = None, *, page: str = "Letter") -> list[Drawing]:
    """Every sheet of the whole catalog: contents, fitted racks, frames, rack-scale parts, then
    the cables, transceivers and passive parts of ``cat``.

    Parameters
    ----------
    cat
        The cables, transceivers and passive parts, with the title block's words. By default
        the library's own (``cabling.catalog.standards_catalog``) and every cable the fitted
        racks use.
    page
        The paper size: ``Letter`` or ``A4``.

    Returns
    -------
    list[Drawing]
        The sheets, each with an ``anchor`` the contents page links to.
    """
    racks = list(fitted_racks().values())
    if cat is None:
        cat = standards_catalog(title="Rack and cabling catalog")
        cat.notice = NOTICE
        used = {k.assembly.part_number: k.assembly for r in racks for k in r.links}
        cat.assemblies = [*used.values(), *cat.assemblies]
    frames, parts = list(rack_frames().values()), list(equipment_items().values())
    parts += [c.equipment() for c in chassis_types().values()]
    sized = [e for e in parts if None not in (e.width_mm, e.height_mm, e.depth_mm)]
    unsized = [e for e in parts if e not in sized]
    names = {f.slug: f.name for f in frames} | {e.slug: e.name for e in parts}
    names |= {a.part_number: a.name for a in cat.assemblies}
    names |= {p.part_number: p.name for p in cat.passives}
    names |= {k.part_number: k.name for k in cat.kits}
    names |= {t.part_number: t.describe() for t in cat.transceivers}
    names |= {f"{r.slug}, {what}": f"{r.name}: {what}" for r in racks
              for what in ("views", "cable flows", "cabling", "parts")}  # fmt: skip

    def draw(first: int, total: int) -> tuple[list[Drawing], list]:
        """Every page after the contents, numbered from ``first`` + 1, and the contents' rows."""
        n = first
        made: list[tuple[str, list[Drawing]]] = [("Fitted racks", [])]
        for r in racks:
            made[0][1].extend(rack_sheets(r, cat, before=n, total=total, page=page))
            n = first + len(made[0][1])
        made.append(("Rack frames", [
            frame_sheet(f, cat, sheet=f"{n + i} of {total}", page=page)
            for i, f in enumerate(frames, 1)]))  # fmt: skip
        n += len(frames)
        made.append(("Rack-scale parts", [
            part_sheet(e, cat, sheet=f"{n + i} of {total}", page=page)
            for i, e in enumerate(sized, 1)]))  # fmt: skip
        n += len(sized) + 1
        made[-1][1].append(_unsized_sheet(unsized, cat, f"{n} of {total}", page))
        made.append(("Cables, transceivers and passive parts", sheets(cat, page, before=n)))
        pages: list[Drawing] = []
        sections = []
        for heading, drawn in made:
            rows = []
            for d in drawn:
                pages.append(d)
                d.anchor = f"sheet-{len(pages)}"
                rows.append((names.get(d.title, d.title), d.anchor, len(pages)))
            sections.append((heading, rows))
        return pages, sections

    # Drawn once to learn how many pages there are, then again with their numbers.
    pages, sections = draw(0, 0)
    first = len(_contents(cat, sections, page, 0))
    pages, sections = draw(first, first + len(pages))
    return [*_contents(cat, sections, page, first), *pages]


def write_catalog(path: str | Path, cat: Catalog | None = None, *, page: str = "Letter") -> Path:
    """Write ``master_catalog`` to one PDF, with an outline and working links. Needs
    ``ictdesign[pdf]``.

    Parameters
    ----------
    path
        The ``.pdf`` file to write.
    cat
        As ``master_catalog`` takes it.
    page
        The paper size: ``Letter`` or ``A4``.

    Returns
    -------
    Path
        The file.
    """
    from ..draw.pdf import pdf_pages

    title = cat.title if cat else "Rack and cabling catalog"
    out = Path(path)
    out.write_bytes(pdf_pages(master_catalog(cat, page=page), title=title,
                              subject=cat.notice if cat else NOTICE, outline=True))  # fmt: skip
    return out
