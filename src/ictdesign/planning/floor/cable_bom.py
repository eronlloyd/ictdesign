"""The cable bill of materials of a hall: how many of each assembly to buy, by fabric and by stock
length (#980, #994).

``cable_bill`` takes the cables as they were laid (``planning.floor.pod_cables``), each with its
routed length, both drops and the slack at both ends, and gives each the shortest stock length that
reaches. A cable longer than every stock length is never left out: the bill lists it as not covered,
with the length it needs. An assembly with no stock lengths is listed by its routed lengths.

A hall's file gives an assembly's stock lengths as its ``lengths_m`` (``planning.floor.hall_file``).

>>> from ictdesign.planning.floor.hall_file import example, example_texts, loads
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> text = example_texts()[0].replace("od_mm = 3.0", "od_mm = 3.0\\nlengths_m = [5, 10, 20]")
>>> hall, rules = loads(text), example().ruleset()
>>> ask = hall.request(rules)
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(rules), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> bill = cable_bill(laid, hall.stock_lengths())
>>> for x in bill.summary():
...     print(x)
25,056 × MPO cord: stock length 5 m, for runs of 2.5 m to 4.9 m
17,568 × MPO cord: stock length 10 m, for runs of 5.5 m to 9.7 m
12,672 × MPO cord: stock length 20 m, for runs of 10.5 m to 18.1 m
768 × MPO trunk: no stock lengths given, runs of 7.5 m to 37.4 m
>>> bill.total("assembly")
{'MPO cord': 55296, 'MPO trunk': 768}
"""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from ...precision import fmt, within
from .pod_cables import PodCabling
from .rules import RuleError

__all__ = ["NOT_COVERED", "ROUTED", "STOCK", "BillLine", "CableBill", "cable_bill", "read_bill"]

STOCK, ROUTED, NOT_COVERED = "stock", "routed", "not covered"
COLUMNS = ("fabric", "assembly", "listed_by", "stock_m", "shortest_run_m", "longest_run_m",
           "quantity")  # fmt: skip


@dataclass(frozen=True, slots=True)
class BillLine:
    """The ``quantity`` of one ``assembly`` a ``fabric`` takes, and the shortest and the longest
    run they have to reach. ``listed_by`` is ``"stock"`` for cables of one stock length,
    ``stock_m``; ``"routed"`` where the assembly has no stock lengths; and ``"not covered"``
    where none is long enough. The last two have no ``stock_m``."""

    fabric: str
    assembly: str
    listed_by: str
    stock_m: float | None
    shortest_run_m: float
    longest_run_m: float
    quantity: int

    def __str__(self) -> str:
        runs = fmt(self.longest_run_m, "length_m", places=1)
        if self.shortest_run_m != self.longest_run_m:
            runs = f"{fmt(self.shortest_run_m, 'length_m', places=1)} to {runs}"
        what = f"{self.fabric}, {self.assembly}" if self.fabric else self.assembly
        said = {STOCK: f"stock length {self.stock_m or 0:g} m, for runs of {runs}",
                ROUTED: f"no stock lengths given, runs of {runs}",
                NOT_COVERED: f"not covered: runs of {runs}, longer than any stock length",
                }[self.listed_by]  # fmt: skip
        return f"{self.quantity:,} × {what}: {said}"


@dataclass(frozen=True, slots=True)
class CableBill:
    """Every line of a bill (``lines``), by fabric, assembly and length. Cables with no stock length
    have a line for each length they need, to the millimeter."""

    lines: tuple[BillLine, ...]

    def summary(self) -> tuple[BillLine, ...]:
        """The bill with one line for all the cables of an assembly that have no stock length."""
        groups: dict[tuple[str, str, str, float | None], list[BillLine]] = defaultdict(list)
        for x in self.lines:
            groups[x.fabric, x.assembly, x.listed_by, x.stock_m].append(x)
        return tuple(BillLine(*k, min(x.shortest_run_m for x in v),
                              max(x.longest_run_m for x in v), sum(x.quantity for x in v))
                     for k, v in groups.items())  # fmt: skip

    def total(self, by: str = "") -> dict[str, int]:
        """How many cables there are.

        Parameters
        ----------
        by
            ``"fabric"``, ``"assembly"`` or ``"listed_by"``; everything together by default.

        Returns
        -------
        dict[str, int]
            The number for each, in the bill's order; under ``""`` when nothing is asked for.

        Raises
        ------
        RuleError
            The bill can't be added up by that.
        """
        if by not in ("", "fabric", "assembly", "listed_by"):
            raise RuleError(f"A bill adds up by fabric, assembly or listed_by, not {by}.")
        out: Counter[str] = Counter()
        for x in self.lines:
            out[getattr(x, by) if by else ""] += x.quantity
        return dict(out)

    def notes(self) -> list[str]:
        """What to look at before buying: the cables no stock length covers, and the assemblies
        with no stock lengths."""
        out = [str(x) for x in self.summary() if x.listed_by == NOT_COVERED]
        bare = dict.fromkeys(x.assembly for x in self.lines if x.listed_by == ROUTED)
        if bare:
            out.append(f"no stock lengths were given for {', '.join(bare)}: the bill lists the "
                       "routed lengths.")  # fmt: skip
        return out

    def rows(self) -> list[tuple[str | float | None, ...]]:
        """The lines for a file, after the names of the columns."""
        return [COLUMNS, *((x.fabric, x.assembly, x.listed_by, x.stock_m, x.shortest_run_m,
                            x.longest_run_m, x.quantity) for x in self.lines)]  # fmt: skip


def cable_bill(cabling: PodCabling, stock_lengths_m: Mapping[str, Iterable[float]] | None = None
               ) -> CableBill:  # fmt: skip
    """The bill of materials of a hall's cables.

    Parameters
    ----------
    cabling
        The cables, from ``pod_cables.cabling``; ``PodCabling.on`` keeps one scenario's fabrics.
    stock_lengths_m
        The lengths each assembly comes in, by its name. One that is left out is listed by its
        routed lengths.

    Returns
    -------
    CableBill
        The bill.

    Raises
    ------
    RuleError
        A stock length isn't over 0.
    """
    offered: dict[str, Sequence[float]] = {
        k: sorted(set(v)) for k, v in (stock_lengths_m or {}).items()
    }
    for name, lengths in offered.items():
        if lengths and not lengths[0] > 0:
            raise RuleError(f"{name}: a stock length is over 0 m, not {lengths[0]:g} m.")
    held: dict[tuple[str, str, int, str, float], list[tuple[float, int]]] = defaultdict(list)
    fabrics = {f: n for n, f in enumerate(cabling.fabrics)}
    for x in cabling.runs:
        need_m = round(cabling.routes[x.route].length_mm / 1000, 6)
        lengths = offered.get(x.assembly, ())
        fits = next((m for m in lengths if within(need_m, m)), None)
        if fits is not None:
            key = (x.fabric, x.assembly, 0, STOCK, fits)
        else:
            key = (x.fabric, x.assembly, 1, NOT_COVERED if lengths else ROUTED, round(need_m, 3))
        held[key].append((need_m, x.quantity))
    lines = []
    for (fabric, assembly, _, how, at), got in sorted(
            held.items(), key=lambda e: (fabrics[e[0][0]], *e[0][1:])):  # fmt: skip
        runs = [round(need_m, 3) for need_m, _ in got]
        lines.append(BillLine(fabric, assembly, how, at if how == STOCK else None, min(runs),
                              max(runs), sum(n for _, n in got)))  # fmt: skip
    return CableBill(tuple(lines))


def read_bill(text: str) -> CableBill:
    """The bill in a CSV file that ``CableBill.rows`` was written to, such as the
    ``layout-1-bom.csv`` that ``ictutils hall-plan`` writes.

    >>> line = BillLine("", "MPO cord", STOCK, 5.0, 2.5, 4.9, 12)
    >>> text = "\\n".join(",".join("" if v is None else str(v) for v in row)
    ...                  for row in CableBill((line,)).rows())
    >>> read_bill(text).lines == (line,)
    True

    Parameters
    ----------
    text
        The file's text.

    Returns
    -------
    CableBill
        The bill.

    Raises
    ------
    RuleError
        It is not such a file.
    """
    table = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if missing := [c for c in COLUMNS if c not in (table.fieldnames or ())]:
        raise RuleError(f"This is not a bill of cables: it has no column {', '.join(missing)}.")
    lines = []
    for row in table:
        how = row["listed_by"]
        if how not in (STOCK, ROUTED, NOT_COVERED):
            raise RuleError(f"Line {table.line_num} of the bill of cables is listed by {how}, not "
                            f"{STOCK}, {ROUTED} or {NOT_COVERED}.")  # fmt: skip
        try:
            lines.append(BillLine(row["fabric"], row["assembly"], how,
                                  float(row["stock_m"]) if how == STOCK else None,
                                  float(row["shortest_run_m"]), float(row["longest_run_m"]),
                                  int(row["quantity"])))  # fmt: skip
        except (TypeError, ValueError):
            raise RuleError(f"Line {table.line_num} of the bill of cables can't be read.") from None
    return CableBill(tuple(lines))
