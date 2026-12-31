"""Cable assemblies as products you can buy: one construction, in the lengths it comes in.

A ``CableProduct`` is a line that ``cabling.build`` reads, or a part number of ``cabling.catalog``,
with the lengths it is sold in and what a data sheet adds: the cable's real diameter and bend
radius. Each ``SoldLength`` may carry your own purchasing fields, as a row of ``cabling.catalog``
does: the library never fills them in. The length in the product's line doesn't matter, since each
length sold replaces it.

``planning.floor.cable_products`` puts products in a planned hall, to count and price what it takes
and to compare one set of products with another.

A product saves and loads as the others do (``serialize``), so an app can keep it as JSON.

>>> cord = CableProduct("Trunk cord", "MPO-12/APC/unpinned -> MPO-12/APC/unpinned, OS2, 5 m",
...                     (SoldLength(5, price=40, priced_on="2026-12-01"), SoldLength(10)),
...                     od_mm=3.0)
>>> [cord.part(s) for s in cord.lengths]
['MPO12AF-MPO12AF-OS2-5M-A', 'MPO12AF-MPO12AF-OS2-10M-A']
>>> cord.problems()
[]
>>> CableProduct("Cord", "2 x LC/UPC -> 2 x LC/UPC, OS2, 3 m", (SoldLength(3, price=9),),
...              od_mm=2.0).problems()
[Problem(kind='price-date', message='3 m: give the day of its price (priced_on).', refs=(0,), \
severity='error', source='')]
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from typing import Any

from ..errors import ICTDesignError
from ..parts.prices import Price, PriceList
from ..precision import close
from ..problems import Problem
from ..serialize import from_dict, to_dict
from .assemblies import LENGTH_UNITS, Assembly
from .build import resolve
from .catalog import check, part_number

__all__ = ["CableProduct", "SoldLength"]


@dataclass(frozen=True, slots=True)
class SoldLength:
    """One length a product is sold in, and what you know about buying it: the ``vendor``, their
    part number, the ``price`` of one in ``currency`` on the day ``priced_on`` (YYYY-MM-DD), and the
    days it takes to arrive."""

    length_value: float
    length_unit: str = "m"
    vendor: str = ""
    vendor_part: str = ""
    price: float | None = None
    currency: str = "USD"
    priced_on: str = ""
    lead_time_days: int | None = None

    @property
    def length_m(self) -> float:
        """The length in meters."""
        return self.length_value * LENGTH_UNITS.get(self.length_unit, 1.0)

    def __str__(self) -> str:
        return f"{self.length_value:g} {self.length_unit}"


@dataclass(frozen=True, slots=True)
class CableProduct:
    """A cable assembly you can buy: your ``name`` for it, the line it is built from (``build``),
    the ``lengths`` it is sold in, and its cable's diameter (``od_mm``) and least bend radius from
    the maker's data sheet, which win over what the line says."""

    name: str
    build: str
    lengths: tuple[SoldLength, ...] = ()
    od_mm: float | None = None
    min_bend_radius_mm: float | None = None
    notes: str = ""

    def assembly(self, sold: SoldLength | None = None) -> Assembly:
        """The assembly, in one of its lengths.

        Parameters
        ----------
        sold
            The length; the line's own by default.

        Returns
        -------
        Assembly
            The assembly, with its generic part number. In a length it is sold in, it is named
            after the product and that length.

        Raises
        ------
        ICTDesignError
            The line doesn't read, or the assembly can't be made in that length.
        """
        made = resolve(self.build)
        if self.od_mm and not made.power:  # a hybrid cable's diameter isn't modeled in an assembly
            made = replace(made, cable_od_mm=self.od_mm)
        if sold is None:
            return made
        made = replace(made, name=f"{self.name}, {sold}", length=sold.length_value,
                       length_unit=sold.length_unit)  # fmt: skip
        return replace(made, part_number=part_number(made))

    def part(self, sold: SoldLength) -> str:
        """What to order one of its lengths by: the vendor's part number, or the generic one of
        ``cabling.catalog`` where you gave none.

        Parameters
        ----------
        sold
            The length.

        Returns
        -------
        str
            The part number.
        """
        return sold.vendor_part or self.assembly(sold).part_number

    def lengths_m(self) -> tuple[float, ...]:
        """The lengths it is sold in, in meters, the shortest first."""
        return tuple(sorted(s.length_m for s in self.lengths))

    def of_length(self, length_m: float) -> SoldLength | None:
        """The length sold that is ``length_m`` long, or None.

        Parameters
        ----------
        length_m
            The length in meters.

        Returns
        -------
        SoldLength or None
            The length.
        """
        return next((s for s in self.lengths if close(s.length_m, length_m)), None)

    def prices(self) -> PriceList:
        """The prices given, as a list for ``parts.prices.price_bom``.

        Raises
        ------
        PriceError
            A price can't be used, or two lengths have the same part number.
        """
        return PriceList(tuple(
            Price(self.part(s), "each", Decimal(str(s.price)), s.currency,
                  date.fromisoformat(s.priced_on))
            for s in self.lengths if s.price is not None))  # fmt: skip

    def problems(self) -> list[Problem]:
        """What is wrong with it, in every length; none when it can be used.

        Returns
        -------
        list[Problem]
            The problems. ``refs`` has the length's place in ``lengths``, where it is about one.
        """
        found: list[Problem] = []
        if not self.name.strip():
            found.append(Problem("name", "Give the product a name."))
        for what, v in (("diameter", self.od_mm), ("bend radius", self.min_bend_radius_mm)):
            if v is not None and v <= 0:
                found.append(Problem("size", f"The cable's {what} must be over 0 mm."))
        try:
            found += [Problem(p.kind, p.message, (), p.severity, p.source)
                      for p in check(self.assembly())]  # fmt: skip
        except ICTDesignError as e:
            return [*found, Problem("build", str(e))]
        if self.od_mm is None and self.assembly().od_mm is None:
            found.append(Problem("diameter", "The cable's diameter isn't known: give it (od_mm) to "
                                 "use the product in a hall.", (), "warning"))  # fmt: skip
        return [*found, *self._lengths_wrong()]

    def _lengths_wrong(self) -> Iterable[Problem]:
        seen: list[float] = []
        parts: set[str] = set()
        for i, s in enumerate(self.lengths):
            try:
                self.assembly(s)
            except ICTDesignError as e:
                yield Problem("length", f"{s}: {e}", (i,))
                continue
            if any(close(s.length_m, m) for m in seen):
                yield Problem("length", f"{s} is there twice.", (i,))
            seen.append(s.length_m)
            if s.vendor_part and s.vendor_part in parts:
                yield Problem("part", f"{s}: another length has the part number {s.vendor_part}.",
                              (i,))  # fmt: skip
            parts.add(s.vendor_part)
            if s.lead_time_days is not None and s.lead_time_days < 0:
                yield Problem("lead-time", f"{s}: the lead time can't be negative.", (i,))
            if s.price is None:
                continue
            if s.price < 0:
                yield Problem("price", f"{s}: a price can't be negative.", (i,))
            if not s.currency:
                yield Problem("price", f"{s}: give the currency of its price.", (i,))
            if not s.priced_on:
                yield Problem("price-date", f"{s}: give the day of its price (priced_on).", (i,))
                continue
            try:
                date.fromisoformat(s.priced_on)
            except ValueError:
                yield Problem("price-date", f"{s}: write the day of its price as YYYY-MM-DD, not "
                              f"{s.priced_on}.", (i,))  # fmt: skip

    def to_dict(self) -> dict[str, Any]:
        """The product as plain data (``serialize.to_dict``)."""
        return to_dict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CableProduct:
        """A product from its data (``serialize.from_dict``).

        Parameters
        ----------
        data
            What ``to_dict`` gave.

        Returns
        -------
        CableProduct
            The product.
        """
        product: CableProduct = from_dict(data, cls)
        return product
