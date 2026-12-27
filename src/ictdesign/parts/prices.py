"""Prices on a bill of materials, from a price list of your own (#946).

The library ships no prices. A ``PriceList`` is a CSV file you keep: one row per part, its
unit, unit price, currency and the date of the price. ``price_bom`` joins it to the lines of a
bill of materials and totals each currency by itself; it never converts one to another. A line
it can't price stays in the result with no amount and is reported, so a total that leaves
something out says so.

>>> prices = PriceList.from_csv('''part,unit,unit_price,currency,date
... FE-4U,each,410.00,USD,2026-11-02
... OS2-24F,m,1.85,USD,2026-01-15
... ''')
>>> lines = [BomLine("FE-4U", 4), BomLine("OS2-24F", 120, "m"), BomLine("LOCK-1", 1)]
>>> b = price_bom(lines, prices)
>>> [(r.line.part, str(r.amount)) for r in b.rows]
[('FE-4U', '1640.00'), ('OS2-24F', '222.00'), ('LOCK-1', 'None')]
>>> b.totals, b.complete
({'USD': Decimal('1862.00')}, False)
>>> b.problems[0].message
'LOCK-1 has no price: add it to the price list.'

Prices go stale. Give the budget's date and how old a price may be, and older ones are
reported:

>>> from datetime import date
>>> [p.message for p in price_bom(lines[:2], prices, on=date(2026, 12, 1), max_age_days=180).problems]
['OS2-24F is priced as of 2026-01-15, 320 days before 2026-12-01: get a new price.']
"""  # noqa: E501 (a doctest's line)

import csv
import io
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from ..draw.sheets import Column, Table
from ..errors import ICTDesignError
from ..problems import Problem

__all__ = ["PriceError", "Price", "PriceList", "BomLine", "PricedLine", "PricedBom",
           "price_bom", "budget_table"]  # fmt: skip

COLUMNS = ("part", "unit", "unit_price", "currency", "date")
_CENT = Decimal("0.01")


class PriceError(ICTDesignError):
    """A price list that can't be read."""


@dataclass(frozen=True, slots=True)
class Price:
    """The price of one ``unit`` of a part, in ``currency``, as of ``date``."""

    part: str
    unit: str
    unit_price: Decimal
    currency: str
    date: date

    def __post_init__(self):
        if not self.part or not self.unit or not self.currency:
            raise PriceError(f"A price names its part, unit and currency: {self}.")
        if not self.unit_price.is_finite() or self.unit_price < 0:
            raise PriceError(f"{self.part}: a price is a number that is not negative.")


@dataclass(frozen=True, slots=True)
class PriceList:
    """Prices by part, one for each."""

    prices: tuple[Price, ...]

    def __post_init__(self):
        seen: set[str] = set()
        for p in self.prices:
            if p.part in seen:
                raise PriceError(f"{p.part} has two prices: keep one row for each part.")
            seen.add(p.part)

    @classmethod
    def from_csv(cls, text: str) -> "PriceList":
        """The price list in CSV ``text``, with the columns part, unit, unit_price, currency
        and date (YYYY-MM-DD). Other columns are ignored.

        Parameters
        ----------
        text
            The file's text.

        Returns
        -------
        PriceList
            The list.
        """
        reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or ())]
        if missing:
            raise PriceError(f"The price list has no column {', '.join(missing)}.")
        out = []
        for r in reader:
            cell = {c: (r[c] or "").strip() for c in COLUMNS}
            if not any(cell.values()):
                continue
            try:
                unit_price, day = Decimal(cell["unit_price"]), date.fromisoformat(cell["date"])
            except (InvalidOperation, ValueError) as e:
                raise PriceError(f"Line {reader.line_num}: give {cell['part'] or 'the part'}'s "
                                 "unit_price as a plain number and its date as YYYY-MM-DD."
                                 ) from e  # fmt: skip
            out.append(Price(cell["part"], cell["unit"], unit_price, cell["currency"], day))
        return cls(tuple(out))

    def get(self, part: str) -> Price | None:
        """The price of ``part``, or None.

        Parameters
        ----------
        part
            The part's name in the list.

        Returns
        -------
        Price or None
            Its price.
        """
        return next((p for p in self.prices if p.part == part), None)


@dataclass(frozen=True, slots=True)
class BomLine:
    """A line to price: a part, how many ``unit``\\s of it, and its words."""

    part: str
    quantity: float
    unit: str = "each"
    description: str = ""

    def __post_init__(self):
        if self.quantity < 0:
            raise PriceError(f"{self.part}: a quantity is not negative.")


@dataclass(frozen=True, slots=True)
class PricedLine:
    """A line with its price and amount; both None when it could not be priced."""

    line: BomLine
    price: Price | None
    amount: Decimal | None


@dataclass(frozen=True, slots=True)
class PricedBom:
    """A priced bill of materials, its total in each currency, and what is wrong with it."""

    rows: tuple[PricedLine, ...]
    problems: tuple[Problem, ...]

    @property
    def totals(self) -> dict[str, Decimal]:
        """The sum of the amounts in each currency."""
        out: dict[str, Decimal] = {}
        for r in self.rows:
            if r.price is not None and r.amount is not None:
                out[r.price.currency] = out.get(r.price.currency, Decimal(0)) + r.amount
        return out

    @property
    def complete(self) -> bool:
        """Whether every line has an amount, so the totals leave nothing out."""
        return all(r.amount is not None for r in self.rows)


def price_bom(lines: Iterable[BomLine], prices: PriceList, *, on: date | None = None,
              max_age_days: int | None = None) -> PricedBom:  # fmt: skip
    """The ``lines`` priced from ``prices``, each amount rounded to the hundredth.

    Parameters
    ----------
    lines
        The bill of materials.
    prices
        Your price list.
    on
        The budget's date, for the prices' ages.
    max_age_days
        How old a price may be on that date.

    Returns
    -------
    PricedBom
        Every line, priced where it can be.
    """
    if max_age_days is not None and on is None:
        raise PriceError("Give the budget's date (on) to check how old the prices are.")
    rows, problems = [], []
    for line in lines:
        p = prices.get(line.part)
        if p is None:
            problems.append(Problem("no-price", f"{line.part} has no price: add it to the "
                                    "price list.", (line.part,)))  # fmt: skip
            rows.append(PricedLine(line, None, None))
            continue
        if p.unit != line.unit:
            problems.append(Problem("unit", f"{line.part} is counted by {line.unit} and priced "
                                    f"by {p.unit}: make them the same.",
                                    (line.part,)))  # fmt: skip
            rows.append(PricedLine(line, None, None))
            continue
        amount = (Decimal(str(line.quantity)) * p.unit_price).quantize(_CENT, ROUND_HALF_UP)
        rows.append(PricedLine(line, p, amount))
        if on is not None and max_age_days is not None and (on - p.date).days > max_age_days:
            problems.append(Problem("old-price", f"{line.part} is priced as of {p.date}, "
                                    f"{(on - p.date).days} days before {on}: get a new price.",
                                    (line.part,), "warning"))  # fmt: skip
    return PricedBom(tuple(rows), tuple(problems))


def budget_table(b: PricedBom, *, title: str = "Budget", size_mm: float = 2.2) -> Table:
    """The priced bill of materials as a schedule, a total under it for each currency.

    Parameters
    ----------
    b
        The priced bill of materials.
    title
        The table's title.
    size_mm
        The text height.

    Returns
    -------
    Table
        One row per line, then the totals.
    """
    columns = [Column("Part", 34), Column("Description", 60), Column("Quantity", 20, "end"),
               Column("Unit", 14), Column("Unit price", 24, "end"), Column("Amount", 28, "end"),
               Column("Currency", 20)]  # fmt: skip
    rows: list[tuple[str, ...]] = [
        (r.line.part, r.line.description, f"{r.line.quantity:g}", r.line.unit,
         f"{r.price.unit_price:,}" if r.price else "", "no price" if r.amount is None
         else f"{r.amount:,}", r.price.currency if r.price else "")
        for r in b.rows
    ]  # fmt: skip
    rows += [("Total", "", "", "", "", f"{v:,}", c) for c, v in sorted(b.totals.items())]
    left = sum(r.amount is None for r in b.rows)
    notes = [f"The total leaves out {left} line{'s' if left > 1 else ''} with no price."]
    return Table(title, columns, rows, size_mm, notes if left else [])
