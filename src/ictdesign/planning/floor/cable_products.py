"""The cables of a planned hall as products you can buy: what each choice does to the trays, the
bill and the cost.

A hall's file calls its cables by a name, such as ``MPO trunk``. ``with_products`` puts a
``cabling.products.CableProduct`` in place of each name you choose one for, and ``compare_products``
lays each set of products in the trays of one layout, so that only the cables differ. Each
``ProductOption`` has its bill by stock length, what that costs at your own prices, and the tray
nearest its fill limit.

The layout is the one that was planned with the hall's own cables. Thicker ones can overfill its
trays: the option says so (``keeps``), and a new search may find wider trays or another layout.

>>> from ictdesign.cabling.products import CableProduct, SoldLength
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.precision import fmt
>>> hall = example()
>>> rules = hall.ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> def trunk(od_mm):
...     return CableProduct(f"{od_mm} mm trunk", hall.assembly[1].build, tuple(SoldLength(
...         m, price=m * 10, priced_on="2026-12-01") for m in (20, 40)), od_mm=od_mm)
>>> for x in compare_products(hall, laid, {"Slim": {"MPO trunk": trunk(8)},
...                                        "Armored": {"MPO trunk": trunk(14)}}):
...     print(x.name, x.cables, fmt(x.at.fill_pct, "fill_pct"), x.at.tray, x.keeps, x.priced.totals)
Slim 56064 19.7 % Row 11 tray True {'USD': Decimal('230400.00')}
Armored 56064 38.2 % Corridor 2 backbone tray True {'USD': Decimal('230400.00')}
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING

from ...cabling.build import describe, parse
from ...errors import ICTDesignError
from ...parts.prices import BomLine, PricedBom, PricedLine, PriceList, price_bom
from ...precision import fmt
from ...problems import Problem, errors
from .cable_bom import NOT_COVERED, STOCK, BillLine, CableBill, cable_bill
from .fabrics import Scenario, ScenarioFill, compare
from .hall_file import HallAssembly, HallFile, load_map
from .pod_cables import cabling
from .rules import RuleError

if TYPE_CHECKING:
    from datetime import date

    from ...cabling.assemblies import Assembly
    from ...cabling.products import CableProduct
    from .pod_cables import PodCabling
    from .rules import RuleSet

__all__ = ["ProductOption", "compare_products", "differences", "price_cables", "with_products"]


def with_products(hall: HallFile, products: Mapping[str, CableProduct]) -> HallFile:
    """The hall with products in place of some of its cables. The hall given stays as it was.

    Parameters
    ----------
    hall
        The hall.
    products
        The product for each name the hall gives an assembly, in its own file or a fabric map. A
        name left out keeps the hall's own assembly.

    Returns
    -------
    HallFile
        The hall, for ``search`` or ``pod_cables.cabling``. The assemblies and cables of its fabric
        maps are in the hall itself, so it needs those files no more.

    Raises
    ------
    RuleError
        The hall has no assembly of that name, or a product can't be used.
    """
    there = hall.assemblies()
    wrong = [f"The hall has no assembly called {name}; there are: {', '.join(there) or 'none'}."
             for name in products if name not in there]  # fmt: skip
    for name, p in products.items():
        wrong += [f"{name}: {p.name}: {x.message}" for x in errors(p.problems())]
    if wrong:
        raise RuleError("\n".join(wrong))
    maps = [load_map(Path(hall.folder) / file) for file in hall.fabric_maps]
    own = tuple(_as_product(a, products.get(name)) for name, a in there.items())
    more = tuple(replace(c, fabric=m.name) for m in maps for c in m.cable)
    return replace(hall, assembly=own, cable=(*hall.cable, *more), fabric_maps=())


def _as_product(a: HallAssembly, p: CableProduct | None) -> HallAssembly:
    if p is None:
        return a
    # the longest length stands for the product where one is asked for
    longest = max(p.lengths, key=lambda s: s.length_m, default=None)
    return HallAssembly(
        a.name,
        describe(p.assembly(longest)),
        p.od_mm,
        min_bend_radius_mm=p.min_bend_radius_mm,
        lengths_m=p.lengths_m(),
    )


def differences(hall: HallFile, products: Mapping[str, CableProduct]) -> list[Problem]:
    """What a product changes beside its size: another type of cable, other connectors or another
    number of fibers than the hall's own. It may be what you want to test, but the equipment at both
    ends has to take it.

    Parameters
    ----------
    hall
        The hall.
    products
        The product for each name, as ``with_products`` takes them.

    Returns
    -------
    list[Problem]
        One warning for each difference. ``refs`` has the name.
    """
    there = hall.assemblies()
    out = []
    for name, p in products.items():
        if name not in there:
            continue
        try:
            was, now = _said(parse(there[name].build)), _said(p.assembly())
        except ICTDesignError:
            continue  # its own problem, which with_products reports
        out += [Problem("differs", f"{name}: {p.name} has {now[what]}, and the hall asks for "
                        f"{was[what]}.", (name,), "warning")
                for what in was if was[what] != now[what]]  # fmt: skip
    return out


def _said(a: Assembly) -> dict[str, str]:
    def side(which: str) -> str:
        ends = a.ends(which)
        return ", ".join(f"{ends.count(e)} × {e.connector}{'/' + e.polish if e.polish else ''}"
                         for e in dict.fromkeys(ends)).upper()  # fmt: skip

    return {"type": f"{a.type} cable", "lanes": f"{a.profile.lanes} fibers or pairs",
            "ends": " to ".join(sorted((side("A"), side("B"))))}  # fmt: skip


def price_cables(bill: CableBill, products: Mapping[str, CableProduct], *,
                 on: date | None = None, max_age_days: int | None = None) -> PricedBom:  # fmt: skip
    """A bill of cables with each line's part to order, and what it costs at your own prices.

    Parameters
    ----------
    bill
        The bill, by the lengths of the same products.
    products
        The product for each assembly. A cable without one is listed with no price.
    on
        The budget's date, for the prices' ages.
    max_age_days
        How old a price may be on that date.

    Returns
    -------
    PricedBom
        One row for each assembly and length, all fabrics together. ``problems`` names each line
        with no price, so a total that leaves something out says so.
    """
    count: dict[tuple[str, str, float | None], int] = {}
    longest: dict[tuple[str, str, float | None], float] = {}
    for x in bill.summary():
        k = x.assembly, x.listed_by, x.stock_m
        count[k] = count.get(k, 0) + x.quantity
        longest[k] = max(longest.get(k, 0.0), x.longest_run_m)
    rows: list[PricedLine] = []
    problems: list[Problem] = []
    for (name, how, stock_m), n in count.items():
        p = products.get(name)
        sold = p.of_length(stock_m) if p and stock_m is not None else None
        runs = fmt(longest[name, how, stock_m], "length_m", places=1)
        if p and sold:
            line = BomLine(p.part(sold), n, description=f"{name}: {p.name}, {sold}")
            priced = price_bom([line], p.prices(), on=on, max_age_days=max_age_days)
        else:
            said = {STOCK: fmt(stock_m or 0, "length_m"), NOT_COVERED: "not covered"}.get(
                how, "cut to length")  # fmt: skip
            line = BomLine(f"{name}, {said}", n, description=f"runs up to {runs}")
            priced = price_bom([line], PriceList(()))
        rows += priced.rows
        problems += priced.problems
    return PricedBom(tuple(rows), tuple(problems))


@dataclass(frozen=True, slots=True)
class ProductOption:
    """What a set of ``products`` does in a hall: its ``bill`` of cables, what they cost
    (``priced``), the tray nearest its limit (``at``), and what is worth a look (``notes``)."""

    name: str
    products: Mapping[str, CableProduct]
    bill: CableBill
    priced: PricedBom
    at: ScenarioFill
    notes: tuple[str, ...]

    @property
    def cables(self) -> int:
        """How many cables there are."""
        return self.at.cables

    @property
    def keeps(self) -> bool:
        """Whether every tray keeps its fill limit."""
        return self.at.keeps

    @property
    def not_covered(self) -> tuple[BillLine, ...]:
        """The cables that no length sold reaches, by fabric and assembly."""
        return tuple(x for x in self.bill.summary() if x.listed_by == NOT_COVERED)


def compare_products(hall: HallFile, laid: PodCabling,
                     options: Mapping[str, Mapping[str, CableProduct]], *,
                     rules: RuleSet | None = None) -> list[ProductOption]:  # fmt: skip
    """Lay each set of products in the trays of one layout, along the same routes.

    Parameters
    ----------
    hall
        The hall.
    laid
        Its own cables in the layout, from ``pod_cables.cabling`` or a design of a search.
    options
        The sets to compare, by a name for each: the products as ``with_products`` takes them.
        An empty set is the hall as its file has it.
    rules
        A rule file whose limits on the trays' fill count beside the standard's.

    Returns
    -------
    list[ProductOption]
        One for each set, in order.

    Raises
    ------
    RuleError
        A set names an assembly that the hall doesn't have, or a product can't be used.
    """
    out = []
    for name, products in options.items():
        try:
            out.append(_option(name, hall, laid, products, rules))
        except RuleError as e:
            raise RuleError(f"{name}: {e}") from None
    return out


def _option(name: str, hall: HallFile, laid: PodCabling, products: Mapping[str, CableProduct],
            rules: RuleSet | None) -> ProductOption:  # fmt: skip
    own = with_products(hall, products)
    got = cabling(laid.plan, laid.layout, own.cables(), slack_mm=laid.slack_mm,
                  standard=laid.standard, fill_limit_pct=laid.fill_limit_pct)  # fmt: skip
    bill = cable_bill(got, own.stock_lengths())
    [at] = compare(got, [Scenario(name, got.fabrics)], rules)
    notes: Iterable[str] = (*bill.notes(), *(p.message for p in differences(hall, products)))
    return ProductOption(name, products, bill, price_cables(bill, products), at, tuple(notes))
