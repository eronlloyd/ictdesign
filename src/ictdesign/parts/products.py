"""Parts and assemblies of any type as products you can buy, in the packs they are sold in.

A bill of materials (``parts.assembly.bom``) counts what a design takes: splice kits, meters of
strut, nuts. A shop sells a box of 50 nuts and a 3 m strut. A ``PartProduct`` says which part or
assembly it is, by its slug, and the ``Pack``s it comes in, with your own part numbers and prices.
The library ships none. ``buy`` turns the count into an order: whole packs, and what is left over.

>>> nut = PartProduct("Hex nut 3/8", "generic:hex-nut-3-8", packs=(
...     Pack(50, vendor_part="N-50", price=9, priced_on="2026-12-01"),
...     Pack(1, vendor_part="N-1", price=0.4, priced_on="2026-12-01")))
>>> rod = PartProduct("Rod 3/8", "generic:rod-3-8", "m", (Pack(3, vendor_part="R-3"),))
>>> rows = [(19.36, "m", "generic:rod-3-8", "Threaded rod", "accessory"),
...         (56, "each", "generic:hex-nut-3-8", "Hex nut", "hardware")]
>>> order = buy(rows, [nut, rod])
>>> for x in order.lines:
...     print(x.packs, "x", x.pack.vendor_part, "with", x.left_over, x.product.unit, "left over")
7 x R-3 with 1.64 m left over
2 x N-50 with 44 each left over
>>> order.priced.totals, order.priced.complete
({'USD': Decimal('18.00')}, False)

A product can also be a whole assembly, such as a tray's turn or a fitted rack that comes built.
``needs`` counts what is placed and doesn't take such an assembly apart, so that buying it whole can
be compared with buying its parts:

>>> from ictdesign.parts.assembly import AssemblyType, Line, Occurrence, PartType
>>> plate, bolt = PartType("a:plate", "Plate", "plate"), PartType("a:bolt", "Bolt", "bolt")
>>> kit = AssemblyType("a:kit", "Splice kit", "splice-kit", (Line(plate), Line(bolt, 4)))
>>> placed = [Occurrence("kit:1", kit), Occurrence("kit:2", kit)]
>>> [(n, slug) for n, _, slug, *_ in needs(placed)]
[(2, 'a:plate'), (8, 'a:bolt')]
>>> [(n, slug) for n, _, slug, *_ in needs(placed, [PartProduct("Kit", "a:kit")])]
[(2, 'a:kit')]

A cable assembly has its own kind of product (``cabling.products``), since its length is part of
what it is.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, Protocol

from ..errors import ICTDesignError
from ..precision import close, round_up
from ..problems import Problem, errors
from ..serialize import from_dict, to_dict
from .assembly import LEVELS, UNITS, AssemblyType, Composite, Occurrence, PartType, bom, explode
from .prices import BomLine, Price, PricedBom, PricedLine, PriceList, price_bom

__all__ = ["Order", "OrderLine", "Pack", "PartProduct", "ProductError", "buy", "needs",
           "purchase_problems"]  # fmt: skip

Row = tuple[float, str, str, str, str]  # as parts.assembly.BOM_HEADER names them


class ProductError(ICTDesignError):
    """A product that can't be used, or two for one part."""


class Purchasable(Protocol):
    """What you know about buying one length or pack of a product."""

    @property
    def vendor_part(self) -> str: ...
    @property
    def price(self) -> float | None: ...
    @property
    def currency(self) -> str: ...
    @property
    def priced_on(self) -> str: ...
    @property
    def lead_time_days(self) -> int | None: ...


def purchase_problems(sold: Sequence[Purchasable]) -> list[Problem]:
    """What is wrong with the purchasing fields of a product's lengths or packs.

    Parameters
    ----------
    sold
        The lengths or packs, each of which prints as what it is.

    Returns
    -------
    list[Problem]
        The problems. ``refs`` has the place in ``sold``.
    """
    found: list[Problem] = []
    parts: set[str] = set()
    for i, s in enumerate(sold):

        def wrong(kind: str, words: str, i: int = i, s: Purchasable = s) -> None:
            found.append(Problem(kind, f"{s}: {words}", (i,)))

        if s.vendor_part and s.vendor_part in parts:
            wrong("part", f"another one has the part number {s.vendor_part}.")
        parts.add(s.vendor_part)
        if s.lead_time_days is not None and s.lead_time_days < 0:
            wrong("lead-time", "the lead time can't be negative.")
        if s.price is None:
            continue
        if s.price < 0:
            wrong("price", "a price can't be negative.")
        if not s.currency:
            wrong("price", "give the currency of its price.")
        if not s.priced_on:
            wrong("price-date", "give the day of its price (priced_on).")
            continue
        try:
            date.fromisoformat(s.priced_on)
        except ValueError:
            wrong("price-date", f"write the day of its price as YYYY-MM-DD, not {s.priced_on}.")
    return found


@dataclass(frozen=True, slots=True)
class Pack:
    """One way a product is sold: how much of the part is in it (``quantity``: 50 for a box of 50,
    3 for a 3 m length), and what you know about buying it: the ``vendor``, their part number, the
    ``price`` of the pack in ``currency`` on the day ``priced_on`` (YYYY-MM-DD), and the days it
    takes to arrive."""

    quantity: float = 1
    vendor: str = ""
    vendor_part: str = ""
    price: float | None = None
    currency: str = "USD"
    priced_on: str = ""
    lead_time_days: int | None = None

    def __str__(self) -> str:
        return f"pack of {self.quantity:g}"


@dataclass(frozen=True, slots=True)
class PartProduct:
    """A part or an assembly you can buy: your ``name`` for it, the slug of the ``part`` it is, the
    ``unit`` that part is counted in (``each`` or ``m``) and the ``packs`` it is sold in."""

    name: str
    part: str
    unit: str = "each"
    packs: tuple[Pack, ...] = ()
    notes: str = ""

    def order_by(self, pack: Pack) -> str:
        """What to order a pack by: the vendor's part number, or the product and the pack where you
        gave none.

        Parameters
        ----------
        pack
            The pack.

        Returns
        -------
        str
            The part number, or the words.
        """
        if pack.vendor_part:
            return pack.vendor_part
        if self.unit == "m":
            return f"{self.name}, {pack.quantity:g} m"
        return self.name if pack.quantity == 1 else f"{self.name}, {pack}"

    def prices(self) -> PriceList:
        """The prices given, as a list for ``parts.prices.price_bom``.

        Raises
        ------
        PriceError
            A price can't be used, or two packs have the same part number.
        """
        return PriceList(tuple(
            Price(self.order_by(p), "each", Decimal(str(p.price)), p.currency,
                  date.fromisoformat(p.priced_on))
            for p in self.packs if p.price is not None))  # fmt: skip

    def order(self, quantity: float) -> OrderLine | None:
        """How many packs hold ``quantity``, all of one size: the size that costs least where every
        pack has a price in one currency, or else the one that leaves least over. What is sold by
        length is taken end to end, so a design that can't use the offcuts needs more.

        Parameters
        ----------
        quantity
            How much is needed, in the product's unit.

        Returns
        -------
        OrderLine or None
            The order; None for a product with no packs.
        """
        lines = [OrderLine(self, p, int(round_up(quantity / p.quantity)), quantity)
                 for p in self.packs]  # fmt: skip
        by_cost = len({p.currency for p in self.packs}) == 1 and all(
            p.price is not None for p in self.packs
        )

        def least(x: OrderLine) -> tuple[float, float, int]:
            cost = x.packs * (x.pack.price or 0) if by_cost else 0
            return cost, x.left_over, x.packs

        return min(lines, key=least, default=None)

    def problems(self) -> list[Problem]:
        """What is wrong with it; none when it can be used.

        Returns
        -------
        list[Problem]
            The problems. ``refs`` has the pack's place in ``packs``, where it is about one.
        """
        found: list[Problem] = []
        if not self.name.strip():
            found.append(Problem("name", "Give the product a name."))
        if not self.part.strip():
            found.append(Problem("part", "Say which part it is, by its slug, such as "
                                 "generic:hex-nut-3-8."))  # fmt: skip
        if self.unit not in UNITS:
            found.append(Problem("unit", f"A part is counted by {' or '.join(UNITS)}, not "
                                 f"{self.unit}."))  # fmt: skip
        seen: list[float] = []
        for i, p in enumerate(self.packs):
            if not 0 < p.quantity < float("inf"):
                found.append(Problem("quantity", f"{p}: a pack holds more than 0.", (i,)))
            elif self.unit == "each" and p.quantity != int(p.quantity):
                found.append(Problem("quantity", f"{p}: a pack holds a whole number.", (i,)))
            elif any(close(p.quantity, q) for q in seen):
                found.append(Problem("quantity", f"{p} is there twice.", (i,)))
            seen.append(p.quantity)
        return [*found, *purchase_problems(self.packs)]

    def to_dict(self) -> dict[str, Any]:
        """The product as plain data for JSON (``serialize``)."""
        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PartProduct:
        """The product from ``to_dict`` data.

        Raises
        ------
        SerializationError
            Something is missing, unknown or of the wrong kind.
        """
        made: PartProduct = from_dict(data, cls)
        return made


@dataclass(frozen=True, slots=True)
class OrderLine:
    """``packs`` of one ``pack`` of a ``product``, for the ``quantity`` that is needed."""

    product: PartProduct
    pack: Pack
    packs: int
    quantity: float

    @property
    def left_over(self) -> float:
        """How much more the packs hold than is needed, in the product's unit."""
        over = round(self.packs * self.pack.quantity - self.quantity, 6)
        return int(over) if over == int(over) else over


@dataclass(frozen=True, slots=True)
class Order:
    """What to buy: the ``lines``, the bill ``priced`` with every row that was needed, and the rows
    that no product is for (``unmatched``), which are in the bill with no price."""

    lines: tuple[OrderLine, ...]
    priced: PricedBom
    unmatched: tuple[Row, ...]


def needs(occurrences: Iterable[Occurrence], products: Iterable[PartProduct] = ()) -> list[Row]:
    """The parts under every occurrence, as ``parts.assembly.bom`` counts them, but for the
    assemblies that a product is for: those are counted whole.

    Parameters
    ----------
    occurrences
        What is placed.
    products
        The products you can buy.

    Returns
    -------
    list[tuple]
        Quantity, unit, slug, name and level: elements first, then accessories, then hardware.

    Raises
    ------
    AssemblyError
        A part is counted two ways.
    """
    whole = {p.part for p in products}
    return bom([o for top in occurrences for o in _down_to(top, whole)])


def _down_to(top: Occurrence, whole: set[str]) -> list[Occurrence]:
    """The parts of an occurrence and its assemblies that are bought whole, each as a plain part."""
    out: list[Occurrence] = []
    taken: list[str] = []
    for o in explode(top):
        if any(o.key.startswith(f"{key}/") for key in taken):
            continue
        slug = getattr(o.type, "slug", "") or getattr(o.type, "part_number", "")
        if slug in whole and isinstance(o.type, Composite):
            taken.append(o.key)
            out.append(Occurrence(o.key, _plain(o.type, slug), o.at, o.quantity, o.parent))
        elif not isinstance(o.type, Composite):
            out.append(o)
    return out


def _plain(t: AssemblyType, slug: str) -> PartType:
    return PartType(slug, getattr(t, "name", "") or slug, getattr(t, "kind", "") or "assembly",
                    getattr(t, "level", LEVELS[0]), getattr(t, "unit", UNITS[0]))  # fmt: skip


def buy(rows: Iterable[Row], products: Iterable[PartProduct], *, on: date | None = None,
        max_age_days: int | None = None) -> Order:  # fmt: skip
    """An order in whole packs for a bill of materials, at your own prices.

    Parameters
    ----------
    rows
        The bill, from ``needs`` or any ``bom`` of the library: quantity, unit, slug, name, level.
    products
        The products you can buy, one for each part.
    on
        The budget's date, for the prices' ages.
    max_age_days
        How old a price may be on that date.

    Returns
    -------
    Order
        The packs to buy. A part with no product, no pack or another unit than its product keeps its
        row with no price, so a total that leaves something out says so.

    Raises
    ------
    ProductError
        A product has an error, or two are for the same part.
    """
    mine: dict[str, PartProduct] = {}
    wrong = []
    for p in products:
        wrong += [f"{p.name}: {x.message}" for x in errors(p.problems())]
        if p.part in mine:
            wrong.append(f"{mine[p.part].name} and {p.name} are both for {p.part}: choose one.")
        mine[p.part] = p
    if wrong:
        raise ProductError("\n".join(wrong))
    lines, unmatched, problems = [], [], []
    priced: list[PricedLine] = []
    for row in rows:
        quantity, unit, slug, name, _ = row
        product = mine.get(slug)
        if product and product.unit != unit:
            problems.append(Problem("unit", f"{slug} is counted by {unit} and {product.name} is "
                                    f"sold by {product.unit}: make them the same.",
                                    (slug,)))  # fmt: skip
        line = product.order(quantity) if product and product.unit == unit else None
        if product is None or line is None:
            unmatched.append(row)
            got = price_bom([BomLine(slug, quantity, unit, name)], PriceList(()))
        else:
            lines.append(line)
            asked = BomLine(product.order_by(line.pack), line.packs, description=f"{name}: "
                            f"{product.name}")  # fmt: skip
            got = price_bom([asked], product.prices(), on=on, max_age_days=max_age_days)
        priced += got.rows
        problems += got.problems
    return Order(tuple(lines), PricedBom(tuple(priced), tuple(problems)), tuple(unmatched))
