"""The assembly schedule of a planned hall (#980, #994): every cable assembly each fabric takes, as
sheets to order from, with the counts of the bill of materials (``planning.floor.cable_bom``).

An assembly's row draws it, prints the line that makes it again with ``cabling.build.parse``, says
whether it is simplex, duplex or multifiber, gives its diameter and counts it by stock length. What
isn't known is said in the row itself: a diameter that is only typical of the cable's type, an
assembly with no stock lengths, runs longer than any stock length. Each fabric starts a sheet, and
every sheet names the hall, the scenario the hall was planned for and the fabric.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> hall = example()
>>> ask = hall.request()
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> for row in assembly_rows(hall, laid):
...     print(row.name, "|", row.makeup, "|", row.diameter, "|", f"{row.quantity:,}")
MPO cord | Multifiber, 12 fibers | 3 mm | 55,296
MPO trunk | Multifiber, 12 fibers | 10.7 mm | 768
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ...draw import Dim, Drawing, Line, Rect, Text, wrap
from ...draw.sheets import fold
from ...draw.transform import Transform
from ...precision import fmt
from .cable_bom import NOT_COVERED, ROUTED, STOCK, BillLine, cable_bill

if TYPE_CHECKING:
    from ...cabling.assemblies import Assembly
    from .hall_file import HallFile
    from .pod_cables import PodCabling

__all__ = ["AssemblyRow", "assembly_rows", "makeup", "schedule_pages", "schedule_pdf"]

PAGE_MM = (420.0, 297.0)  # A3, landscape
_EDGE, _TOP, _FOOT = 12.0, 44.0, 280.0  # the margin; where the rows start and must end
_COLS = (_EDGE, 128.0, 268.0, 298.0, 326.0)  # drawing, assembly, length, count, runs
_DRAWN_MM, _DETAIL = 108.0, 0.3  # an assembly's drawing: its width, and its scale at most
_ROW_MM, _STEP_MM = 36.0, 4.8
_MOST_LINES = 40  # stock lengths in one row; the rest go on in another
_INK, _MUTED, _RULE, _FLAG, _LINE = "#1a1a19", "#5f6b7a", "#d5d9de", "#a8541a", "#1c5cab"


@dataclass(frozen=True, slots=True)
class AssemblyRow:
    """One assembly a ``fabric`` takes: its ``name``, the ``line`` the library makes it from (with
    the length the hall's file writes: put the one to order in its place), what it is made of
    (``makeup``), its cable's diameter (``od_mm``) and, in ``od_typical_of``, the type of cable the
    diameter is typical of where nobody gave it. ``lines`` are its lines of the bill, one for each
    stock length."""

    fabric: str
    name: str
    line: str
    makeup: str
    od_mm: float
    od_typical_of: str
    lines: tuple[BillLine, ...]

    @property
    def quantity(self) -> int:
        """How many the fabric takes, of every length."""
        return sum(x.quantity for x in self.lines)

    @property
    def diameter(self) -> str:
        """The diameter in words, with where an estimate comes from."""
        said = fmt(self.od_mm, "od_mm", places=1)
        if self.od_typical_of:
            return f"{said}, estimated: typical of {self.od_typical_of}"
        return said


def makeup(asm: Assembly) -> str:
    """What an assembly is made of: simplex, duplex or multifiber for a fiber one, so nobody has to
    guess what a bare "cord" is.

    Parameters
    ----------
    asm
        The assembly.

    Returns
    -------
    str
        Such as ``Duplex fiber`` or ``Multifiber, 12 fibers``.

    >>> from ictdesign.cabling.build import parse
    >>> makeup(parse("LC/UPC -> LC/UPC, OS2, 10 m")), makeup(parse("RJ45 -> RJ45, Cat6, 2 m"))
    ('Simplex fiber', 'Twisted pair')
    >>> makeup(parse("2 x LC/UPC -> 2 x LC/UPC, OS2, 10 m"))
    'Duplex fiber'
    >>> makeup(parse("MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 10 m"))
    'Multifiber, 12 fibers'
    """
    if asm.type.startswith(("smf", "mmf")):
        fibers = asm.profile.fibers or asm.profile.lanes
        text = {1: "Simplex fiber", 2: "Duplex fiber"}.get(fibers, f"Multifiber, {fibers} fibers")
        return f"{text}, with power" if asm.power else text
    if asm.type.startswith("cat"):
        return "Twisted pair"
    return "Active optical cable" if asm.type.startswith("aoc") else "Copper"


def assembly_rows(hall: HallFile, cabling: PodCabling) -> tuple[AssemblyRow, ...]:
    """Every assembly of each fabric, counted as the hall's bill of materials counts them.

    Parameters
    ----------
    hall
        The hall's file, for the assemblies and their stock lengths.
    cabling
        The cables: ``hall_results.every_cable`` for those of every fabric.

    Returns
    -------
    tuple[AssemblyRow, ...]
        The rows, by fabric and then by name.

    Raises
    ------
    RuleError
        A stock length isn't over 0, or a fabric map can't be read.
    """
    from ...cabling.build import describe, parse
    from ...cabling.cables import CABLE_TYPES

    given = hall.assemblies()
    lines: dict[tuple[str, str], list[BillLine]] = defaultdict(list)
    for x in cable_bill(cabling, hall.stock_lengths()).summary():
        lines[x.fabric, x.assembly].append(x)
    out = []
    for (fabric, name), got in lines.items():
        asm = parse(given[name].build)
        typical = ""
        if given[name].od_mm is None and asm.cable_od_mm is None:
            typical = CABLE_TYPES[asm.cable or asm.type].label
        od_mm = cabling.assemblies[name].cable.od_mm
        out.append(
            AssemblyRow(fabric, name, describe(asm), makeup(asm), od_mm, typical, tuple(got))
        )
    return tuple(out)


def schedule_pages(hall: HallFile, cabling: PodCabling) -> list[Drawing]:
    """The schedule's sheets, A3 in landscape, in mm at full size: each fabric starts one, and goes
    on over as many as it needs.

    Parameters
    ----------
    hall
        The hall's file.
    cabling
        The cables: ``hall_results.every_cable`` for those of every fabric.

    Returns
    -------
    list[Drawing]
        The sheets, in order; none for a hall with no cables.
    """
    from ...refsheets.layout import notice

    rows = assembly_rows(hall, cabling)
    planned = hall.planned()
    pages = []
    for fabric in dict.fromkeys(r.fabric for r in rows):
        mine = [r for r in rows if r.fabric == fabric]
        scenario = ""
        if planned is not None:
            scenario = f"Planned for the scenario {planned.name}"
            if fabric not in planned.fabrics:
                scenario += ", which leaves this fabric out"
        for n, sheet in enumerate(_sheets(mine)):
            page = _Page(hall.name, fabric, scenario, mine, n > 0)
            y = _TOP
            for row, lines, more in sheet:
                y = page.row(row, lines, more, y)
            pages.append(page)
    for i, page in enumerate(pages, 1):
        page.text(_EDGE, PAGE_MM[1] - 7, notice(), 2.8, _MUTED)
        page.text(PAGE_MM[0] - _EDGE, 10, f"Sheet {i} of {len(pages)}", 3.2, _MUTED, "end")
    return [p.d for p in pages]


def schedule_pdf(hall: HallFile, cabling: PodCabling) -> bytes:
    """The schedule as a PDF, the same bytes for the same hall.

    Parameters
    ----------
    hall
        The hall's file.
    cabling
        The cables: ``hall_results.every_cable`` for those of every fabric.

    Returns
    -------
    bytes
        The PDF file's bytes.
    """
    from ...draw.pdf import pdf_pages
    from ...refsheets.layout import notice

    return pdf_pages(schedule_pages(hall, cabling), f"Cable assembly schedule: {hall.name}",
                     invariant=True, outline=True, subject=notice())  # fmt: skip


_Part = tuple[AssemblyRow, tuple[BillLine, ...], bool]


def _height(lines: tuple[BillLine, ...]) -> float:
    return max(_ROW_MM, 13.0 + _STEP_MM * len(lines))


def _sheets(rows: list[AssemblyRow]) -> list[list[_Part]]:
    """The rows on as many sheets as they take. One with more stock lengths than a sheet holds is
    cut, and its parts after the first are marked."""
    sheets: list[list[_Part]] = [[]]
    y = _TOP
    for r in rows:
        for k in range(0, len(r.lines), _MOST_LINES):
            lines = r.lines[k : k + _MOST_LINES]
            if sheets[-1] and y + _height(lines) > _FOOT:
                sheets.append([])
                y = _TOP
            sheets[-1].append((r, lines, k > 0))
            y += _height(lines)
    return sheets


class _Page:
    """One sheet, with its heading; ``row`` adds an assembly."""

    def __init__(self, hall: str, fabric: str, scenario: str, rows: list[AssemblyRow], more: bool):
        kinds, cables = len(rows), sum(r.quantity for r in rows)
        title = f"{fabric or 'All cables'}{', continued' if more else ''}"
        what = "1 assembly" if kinds == 1 else f"{kinds:,} assemblies"
        lead = f"{hall}. {what}, {cables:,} cables{' in this fabric' if fabric else ''}."
        lead += f" {scenario}." if scenario else ""
        w, h = PAGE_MM
        self.d = Drawing(view=(0, 0, w, h), units="mm", title=title, desc=lead)
        self.d.add(Rect(0, 0, w, h, fill="#ffffff", stroke="#ffffff"))
        self.text(_EDGE, 10, "Cable assembly schedule", 3.2, _MUTED)
        self.rule(12.5, _INK)
        self.text(_EDGE, 20, title, 7.2)
        self.text(_EDGE, 28.5, lead, 3.8, _MUTED)
        heads = ("Drawn at one width: the cable is not to scale", "Assembly", "Stock length",
                 "Count", "For runs of")  # fmt: skip
        for i, (x, head) in enumerate(zip(_COLS, heads, strict=True)):
            count = i == 3
            self.text(x + 18 if count else x, 37, head, 2.8, _MUTED, "end" if count else "start")
        self.rule(40.5, _INK)

    def text(self, x: float, y: float, text: str, size: float = 3.0, color: str = _INK,
             anchor: str = "start") -> None:  # fmt: skip
        self.d.add(Text(x, y, text, size, color=color, anchor=anchor))

    def rule(self, y: float, color: str = _RULE) -> None:
        self.d.add(Line(_EDGE, y, PAGE_MM[0] - _EDGE, y, stroke=color,
                        width=0.15 if color == _RULE else 0.3))  # fmt: skip

    def block(self, x: float, y: float, text: str, width: float, size: float,
              color: str = _INK) -> float:  # fmt: skip
        """Text wrapped to ``width``, from ``y`` down; returns where the next line would go."""
        for line in wrap(text, size, width):
            self.text(x, y, line, size, color)
            y += size * 1.45
        return y

    def row(self, r: AssemblyRow, lines: tuple[BillLine, ...], more: bool, y: float) -> float:
        """An assembly's row, or the part of it with ``lines``; returns where the next one goes."""
        from ...cabling.build import parse

        high = _height(lines)
        _draw(self.d, parse(r.line), _COLS[0], y + _ROW_MM / 2 - 2, _ROW_MM - 8)
        t, wide = y + 4, _COLS[2] - _COLS[1] - 8
        t = self.block(_COLS[1], t, f"{r.name}, continued" if more else r.name, wide, 4.0) + 0.6
        t = self.block(_COLS[1], t, r.makeup, wide, 3.2)
        t = self.block(_COLS[1], t, f"Diameter {r.diameter}", wide, 3.2,
                       _FLAG if r.od_typical_of else _INK) + 0.6  # fmt: skip
        t = self.block(_COLS[1], t, r.line, wide, 2.9, _LINE)
        self.text(_COLS[1], t, "The library's line: put the length you order in it.", 2.6, _MUTED)
        t = y + 4
        for x in lines:
            flag = _INK if x.listed_by == STOCK else _FLAG
            said = {STOCK: f"{x.stock_m or 0:g} m", ROUTED: "None given",
                    NOT_COVERED: "None reaches"}[x.listed_by]  # fmt: skip
            self.text(_COLS[2], t, said, 3.2, flag)
            self.text(_COLS[3] + 18, t, f"{x.quantity:,}", 3.2, flag, "end")
            self.text(_COLS[4], t, _runs(x), 3.2, flag)
            t += _STEP_MM
        if len(r.lines) > 1 and lines[-1] is r.lines[-1]:
            self.text(_COLS[2], t + 0.6, "Total", 3.2)
            self.text(_COLS[3] + 18, t + 0.6, f"{r.quantity:,}", 3.2, anchor="end")
        self.rule(y + high - 2)
        return y + high


def _runs(x: BillLine) -> str:
    runs = fmt(x.longest_run_m, "length_m", places=1)
    if (shortest := fmt(x.shortest_run_m, "length_m", places=1)) != runs:
        runs = f"{shortest} to {runs}"
    if x.listed_by == NOT_COVERED:
        return f"{runs}, longer than any stock length"
    return f"{runs}; no stock lengths given" if x.listed_by == ROUTED else runs


def _side(asm: Assembly, width_mm: float | None = None) -> Drawing:
    """An assembly from the side, without its dimensions, mating faces and text."""
    from ...cabling.assemblies import assembly_drawing

    d = assembly_drawing(asm, width_mm=width_mm)
    floor = min(min(i.y1, i.y2) for i in d.items if isinstance(i, Dim)) + 4
    kept = []
    for item in d.items:
        if isinstance(item, Dim | Text) or (getattr(item, "style", "") or "").startswith("radius"):
            continue
        alone = Drawing(items=[item], styles=d.styles)
        alone.fit()
        if alone.view[1] + alone.view[3] / 2 < floor:
            kept.append(item)
    d.items = kept
    d.fit()
    return d


def _draw(page: Drawing, asm: Assembly, x: float, y: float, height: float) -> None:
    """An assembly ``_DRAWN_MM`` wide and centered on ``y``: only its cable is stretched."""
    from ...cabling.assemblies import assembly_drawing

    own = _side(asm)
    s = min(_DRAWN_MM / own.view[2], height / own.view[3], _DETAIL)
    margin = assembly_drawing(asm).view[2] - own.view[2]
    d = _side(asm, _DRAWN_MM / s + margin)
    s = min(s, _DRAWN_MM / d.view[2])
    vx, vy, vw, vh = d.view
    at = Transform(s, 0, 0, s, x + (_DRAWN_MM - vw * s) / 2 - vx * s, y - vh * s / 2 - vy * s)
    page.add(*fold(d, at, page.styles))
