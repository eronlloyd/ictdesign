"""What a planned hall takes, counted: its cabinets, trays with their fittings and supports, and
cables by stock length, in one list you can price (#980).

``quantities`` counts what is on the layout, with the bills of materials the library already has:
the pathways' (``pathways.assemblies.bom``) and the cables' (``planning.floor.cable_bom``). A
planned tray names no product, so its pieces are listed by carrier and size, the same size of every
tray in one line.

``Quantities.priced`` puts your own prices on the lines (``parts.prices``). The library has none.

The counts are what the design holds, with nothing added for spares or waste, and each count of a
tray's parts is typical and needs validation. What the layout has that is not counted, such as aisle
containment, is in ``Quantities.notes``, so nothing is left out unsaid.
``planning.floor.part_list`` has the same list part by part, with each part's id.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> hall = example()
>>> rules = hall.ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> q = quantities(plan.place(ask["room"], ask["rack"]))
>>> for x in q.lines[:5]:
...     print(x)
320 × generic-cabinet-42u-600x1070 (Scalable unit)
32 × generic-cabinet-42u-600x1070 (Network)
16 × generic-cabinet-42u-600x1070 (MDA)
44 × generic:basket-30x6-straight
100 × generic:basket-24x6-straight
>>> q.notes
("The cables are not counted: give the hall's bill of cables.",)
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import TYPE_CHECKING, Any

from ...data import by_slug
from ...parts.prices import BomLine, PricedBom, PriceList, price_bom
from ...pathways.assemblies import bom
from ...pathways.components import carrier_of
from ...pathways.services import service_parts
from ...pathways.trapezes import fit_trapezes, is_over
from ...precision import fmt
from ...spaces.netbox import slugify
from ...units import mm_to_in
from .cable_bom import NOT_COVERED, STOCK, CableBill

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Callable, Iterable

    from ...draw import Drawing
    from ...draw.sheets import Table
    from ...pathways.trapezes import Trapeze
    from ...spaces.floor import Layout, Pathway

__all__ = [
    "CABINETS",
    "CABLES",
    "EQUIPMENT",
    "SECTIONS",
    "Quantities",
    "Quantity",
    "priced_rows",
    "quantities",
    "sized_parts",
]

CABINETS, EQUIPMENT, TRAYS, _FITTED, _HARDWARE, CABLES = SECTIONS = (
    "Cabinets", "Equipment", "Pathway pieces", "Accessories", "Hardware", "Cables"
)  # fmt: skip
LEVELS = {"element": TRAYS, "accessory": _FITTED, "hardware": _HARDWARE}
COLUMNS = ("section", "part", "description", "for", "quantity", "unit")
_NOT_COUNTED = {"containment": "aisle containment",
               "devices": "cameras, access points and lights", "outlets": "outlets",
               "perforated": "perforated tiles", "bonding": "bonding",
               "patch_cables": "patch cables"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Quantity:
    """A line of the list: ``quantity`` of one ``part``, in ``unit`` (``each`` or ``m``), under its
    ``section``. ``used_for`` is a cabinet's role or a cable's fabric; a part used for two things
    has two lines, and they are priced as one part."""

    section: str
    part: str
    description: str
    quantity: float
    unit: str = "each"
    used_for: str = ""

    def __str__(self) -> str:
        unit = "" if self.unit == "each" else f" {self.unit}"
        return (f"{round(self.quantity, 1):,}{unit} × {self.part}"
                f"{f' ({self.used_for})' if self.used_for else ''}")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Quantities:
    """Everything counted (``lines``), section by section, and what was not (``notes``)."""

    lines: tuple[Quantity, ...]
    notes: tuple[str, ...] = ()

    def rows(self) -> list[tuple[str | float, ...]]:
        """The lines for a file, after the names of the columns."""
        return [COLUMNS, *((x.section, x.part, x.description, x.used_for, x.quantity, x.unit)
                           for x in self.lines)]  # fmt: skip

    def bom_lines(self) -> list[BomLine]:
        """The lines to price, one for each part."""
        out: dict[tuple[str, str], BomLine] = {}
        for x in self.lines:
            had = out.get((x.part, x.unit))
            much = round(x.quantity + (had.quantity if had else 0), 3)
            out[x.part, x.unit] = BomLine(x.part, much, x.unit,
                                          had.description if had else x.description)  # fmt: skip
        return list(out.values())

    def priced(self, prices: PriceList, *, on: date | None = None,
               max_age_days: int | None = None) -> PricedBom:  # fmt: skip
        """The parts at your own prices, with a problem for each that has none.

        Parameters
        ----------
        prices
            Your price list, by ``part``.
        on
            The budget's date, for the prices' ages.
        max_age_days
            How old a price may be on that date.

        Returns
        -------
        PricedBom
            Every part, priced where it can be. ``parts.prices.budget_table`` makes it a table.
        """
        return price_bom(self.bom_lines(), prices, on=on, max_age_days=max_age_days)

    def table(self, *, title: str = "Quantities", size_mm: float = 2.0) -> Table:
        """The list as a schedule for a sheet, a heading over each section and the notes under it.

        Parameters
        ----------
        title
            The table's title.
        size_mm
            The text height.

        Returns
        -------
        Table
            The schedule; its ``draw`` puts it on a sheet.
        """
        from ...draw.sheets import Column, Heading, Table

        rows: list[Any] = []
        for name in SECTIONS:
            held = [x for x in self.lines if x.section == name]
            if held:
                rows.append(Heading(name))
            rows += [(f"{round(x.quantity, 1):,}", x.unit, x.part, x.description, x.used_for)
                     for x in held]  # fmt: skip
        columns = [Column("Qty", 18, "end"), Column("Unit", 12), Column("Part", 66),
                   Column("Description", 104), Column("For", 30)]  # fmt: skip
        return Table(title, columns, rows, size_mm, [_TYPICAL, *self.notes])

    def drawing(self, *, title: str = "Quantities") -> Drawing:
        """``table`` drawn on its own, to place on a sheet or show in a page.

        Parameters
        ----------
        title
            The table's title.

        Returns
        -------
        Drawing
            The drawing.
        """
        from ...draw import Drawing

        t = self.table(title=title)
        return Drawing(view=(0, 0, t.width, t.height()), units="mm", stroke=0.25, font=2.0,
                       title=title).add(*t.draw(0, 0))  # fmt: skip


_TYPICAL = ("Nothing is added for spares or waste. The parts of a tray are typical counts: confirm "
           "them against the product bought (needs validation, pending).")  # fmt: skip


def quantities(layout: Layout, cables: CableBill | None = None, *, share: bool = False,
               hung: Iterable[Trapeze] | None = None) -> Quantities:  # fmt: skip
    """What the hall takes.

    Parameters
    ----------
    layout
        The hall's layout, with its cabinets and trays placed.
    cables
        Its bill of cables, from ``cable_bom.cable_bill`` or ``read_bill``.
    share
        Hang trays and busways that line up from one trapeze (``pathways.trapezes``).
    hung
        The trapezes to count, such as those of ``power_cooling.PowerCooling.supports``. By default
        each one is on the lightest rods and beam clamps that hold it (``trapezes.fit_trapezes``).

    Returns
    -------
    Quantities
        The list.
    """
    notes = []
    if hung is None:
        fitted = fit_trapezes(layout, share=share)
        hung = [t for t, _ in fitted]
        if over := sum(is_over(r) for _, r in fitted):
            notes.append(f"{over} of {len(fitted)} trapezes are over a rating on the largest rods "
                         "and beam clamps here.")  # fmt: skip
    lines = [*_cabinets(layout), *_pathways(layout, hung)]
    lines += [Quantity(LEVELS[level], part, name, n, unit)
              for n, unit, part, name, level in service_parts(layout)]  # fmt: skip
    if cables is None:
        notes.append("The cables are not counted: give the hall's bill of cables.")
    else:
        lines += _cables(cables)
        notes += cables.notes()
    lines += _backboards(layout)
    left = [what for name, what in _NOT_COUNTED.items() if getattr(layout, name)]
    if any(k.kind in ("equipment", "electrical") for k in layout.floor.keepouts):
        left.append("the equipment on the floor, such as cooling units")
    if layout.floor.structure.raised_floor_mm:
        left.append("the raised floor")
    if left:
        notes.append(f"On the layout but not counted: {', '.join(left)}.")
    lines.sort(key=lambda x: SECTIONS.index(x.section))
    return Quantities(tuple(lines), tuple(notes))


def priced_rows(priced: PricedBom) -> list[tuple[str | float, ...]]:
    """A priced list for a file, after the names of the columns. A part with no price has an empty
    amount.

    Parameters
    ----------
    priced
        The list, from ``Quantities.priced``.

    Returns
    -------
    list[tuple[str | float, ...]]
        The rows.
    """
    head = ("part", "description", "quantity", "unit", "unit_price", "amount", "currency",
            "price_date")  # fmt: skip
    return [head, *((r.line.part, r.line.description, r.line.quantity, r.line.unit,
                     *((str(r.price.unit_price), str(r.amount), r.price.currency,
                        str(r.price.date)) if r.price else ("", "", "", "")))
                    for r in priced.rows)]  # fmt: skip


def _cabinets(layout: Layout) -> list[Quantity]:
    racks: Counter[tuple[str, str, str]] = Counter()
    devices: Counter[tuple[str, str]] = Counter()
    for p in layout.racks:
        t = p.rack.rack_type
        racks[t.slug or slugify(t.model), t.model, p.role.name if p.role else ""] += 1
        for d in p.rack.devices:
            devices[d.device_type.slug or slugify(d.device_type.model), d.device_type.model] += 1
    return [*(Quantity(CABINETS, part, model, n, used_for=role)
              for (part, model, role), n in racks.most_common()),
            *(Quantity(EQUIPMENT, part, model, n)
              for (part, model), n in devices.most_common())]  # fmt: skip


def _pathways(layout: Layout, hung: Iterable[Trapeze]) -> list[Quantity]:
    """The pathway bill, with the pieces of trays that name no product listed by carrier and
    size. A tray tier with a size of its own is a tray here."""
    layout = layout.unstacked()
    sized = sized_parts(layout)
    long_m: defaultdict[str, float] = defaultdict(float)
    for w in layout.pathways:
        if not w.product:
            long_m[_size(w)[0]] += sum(map(math.dist, w.points, w.points[1:])) / 1000
    out: dict[tuple[str, str], Quantity] = {}
    for n, unit, part, name, level in bom(layout, hung=hung):
        part, name, size = sized(part, name)
        if size and part == f"{size}-straight":
            name += f", for {fmt(long_m[size], 'length_m', places=1)} of tray"
        had = out.get((part, unit))
        much = round(n + (had.quantity if had else 0), 3)
        out[part, unit] = Quantity(LEVELS[level], part, name, much, unit)
    # Straight sections first, then the other pieces; accessories and hardware as the bill has them.
    return sorted(out.values(), key=lambda x: (list(LEVELS.values()).index(x.section),
                                               not x.part.endswith("-straight")))  # fmt: skip


def sized_parts(layout: Layout) -> Callable[[str, str], tuple[str, str, str]]:
    """What gives a part of a tray that names no product the name all trays of its size share.

    Parameters
    ----------
    layout
        The layout, each of its tray tiers a tray (``Layout.unstacked``).

    Returns
    -------
    Callable[[str, str], tuple[str, str, str]]
        From a part and its name, as ``pathways.assemblies.bom`` gives them: the part, its name and
        its tray's size, empty for a part that is a product already.
    """
    own = {f"pathway:{w.name}": w for w in layout.pathways if not w.product}
    longest = sorted(own, key=len, reverse=True)  # so that Row 1 is not taken for Row 1-2

    @cache
    def sized(part: str, name: str) -> tuple[str, str, str]:
        way = next((k for k in longest if part.startswith(f"{k}-")), "")
        if not way:
            return part, name, ""
        size, words = _size(own[way])
        return f"{size}{part.removeprefix(way)}", name.replace(way, words), size

    return sized


def _size(w: Pathway) -> tuple[str, str]:
    """A tray's part name by its carrier and size, as the generic catalog writes one, and the same
    in words."""
    carrier, made = carrier_of(w)
    sides = [round(mm_to_in(v), 2) for v in (made.width_mm, made.depth_mm)]
    return (f"generic:{carrier}-{'x'.join(f'{v:g}' for v in sides)}",
            f"{carrier} {made.width_mm:g} × {made.depth_mm:g} mm "
            f"({' × '.join(f'{v:g}' for v in sides)} in)")  # fmt: skip


def _backboards(layout: Layout) -> list[Quantity]:
    """The sheets of plywood on the walls, the treated ones apart from the others."""
    sheets: Counter[tuple[str, str]] = Counter()
    for b in layout.backboards:
        treated = "-fr" if b.fire_retardant else ""
        words = by_slug("backboards", "sheet")[b.sheet]["name"]
        sheets[f"{b.sheet}{treated}", words + (", fire-retardant" if treated else "")] += b.sheets
    return [Quantity(_HARDWARE, part, name, n) for (part, name), n in sorted(sheets.items())]


def _cables(bill: CableBill) -> list[Quantity]:
    """The bill's lines. A cable with no stock length is listed by its assembly alone, and one that
    no stock length covers says so, so neither takes the price of a stock cable."""
    out = []
    for x in bill.summary():
        runs = fmt(x.longest_run_m, "length_m", places=1)
        if x.listed_by == STOCK:
            part, said = f"{x.assembly}, {x.stock_m:g} m", f"for runs up to {runs}"
        elif x.listed_by == NOT_COVERED:
            part, said = f"{x.assembly}, not covered", f"no stock length reaches: runs up to {runs}"
        else:
            part, said = (
                f"{x.assembly}, cut to length",
                f"runs up to {runs}, no stock lengths given",
            )
        out.append(Quantity(CABLES, part, f"{x.assembly}, {said}", x.quantity, used_for=x.fabric))
    return out
