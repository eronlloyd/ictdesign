"""An array of conduits that turn together: rows and columns copied from one conduit.

``conduit_array`` works as Revit's *Parallel Conduits* tool does. Draw one conduit, say how many
columns stand side by side and how many rows stand above one another, and every copy follows it
round every turn:

>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> first = Pathway("C", ((500, 500), (6000, 500), (6000, 5000)), elevation_mm=2700,
...                 product="conduit:emt-53")
>>> bank = conduit_array(first, columns=4, rows=2, spacing_mm=100, row_spacing_mm=150)
>>> [w.name for w in bank]
['C-A1', 'C-A2', 'C-A3', 'C-A4', 'C-B1', 'C-B2', 'C-B3', 'C-B4']

``bends="concentric"``, the default, gives every turn one center: the conduit on the inside turns at
the radius of its elbow, and each one outside it at that radius plus its distance. The gaps between
the conduits stay the same round the bend, and all of them start and end the turn on one line, so
their couplings and trapezes line up.

>>> [round(r) for w in bank[:4] for r in w.corner_radii_mm]
[653, 553, 453, 353]

``bends="same"`` gives every conduit the radius of the first one, for stock elbows. The gaps open up
round the bend, and each conduit starts to turn at another place.

The supports of an array hang from shared trapezes, with a tier for each row
(``pathways.trapezes`` with ``share=True``).

>>> from ictdesign.pathways.trapezes import trapezes
>>> room = Layout(Floor("Room", rect(0, 0, 8000, 6000), ceiling_mm=3600), pathways=bank)
>>> hung = trapezes(room, share=True)
>>> {(len(t.frame.members), len(t.holds)) for t in hung}  # tiers, conduits
{(2, 8)}
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise
from typing import Literal

from ..errors import ICTDesignError
from ..geometry.plan import Point, offset_curve
from ..precision import EPS, PARALLEL, fmt
from ..spaces.floor import Pathway
from .components import Product, carrier_of, sweep_radius

__all__ = ["ArrayError", "GAP_MM", "ROW_GAP_MM", "conduit_array", "spacing"]

GAP_MM = 45.0  # between conduits side by side, room for their strut clamps, a design default
ROW_GAP_MM = 90.0  # between rows: a 41 mm strut and room for the clamps on it, a design default


class ArrayError(ICTDesignError, ValueError):
    """An array that can't be laid out."""


def _letters(n: int) -> str:
    """The letters of row ``n``, from 1: A to Z, then AA."""
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def _turns(points: Sequence[Point]) -> list[int]:
    """Which way each corner turns: 1 for right as drawn (y down), -1 for left."""
    out = []
    for a, b, c in zip(points, points[1:], points[2:], strict=False):
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cross) <= PARALLEL * math.dist(a, b) * math.dist(b, c):
            raise ArrayError(f"The route has a point at ({b[0]:g}, {b[1]:g}) where it doesn't turn "
                             "or turns back on itself: leave it out.")  # fmt: skip
        out.append(1 if cross > 0 else -1)
    return out


def spacing(prod: Product, spacing_mm: float | None = None) -> float:
    """Center to center across an array: ``spacing_mm``, or the usual one for the conduit."""
    return prod.outer_mm + GAP_MM if spacing_mm is None else spacing_mm


def conduit_array(way: Pathway, *, columns: int = 1, rows: int = 1,
                  spacing_mm: float | None = None, row_spacing_mm: float | None = None,
                  side: Literal["left", "right"] = "right",
                  bends: Literal["concentric", "same"] = "concentric",
                  ) -> list[Pathway]:  # fmt: skip
    """Copy a conduit into columns beside it and rows above it, all with the same turns.

    Parameters
    ----------
    way
        The first conduit, which becomes column 1 of row A.
    columns, rows
        How many stand side by side, and how many above one another.
    spacing_mm, row_spacing_mm
        Center to center, across the run and up. By default the conduit's outside diameter and
        ``GAP_MM``, or ``ROW_GAP_MM`` between rows, where the next row's strut has to fit.
    side
        The side of the first conduit the columns go on, looking along its route.
    bends
        ``concentric`` for turns about one center, or ``same`` for one radius on every conduit.

    Returns
    -------
    list[Pathway]
        The conduits row by row, named after the first with their row's letter and column's
        number: ``C-A1``, ``C-A2``.

    Raises
    ------
    ArrayError
        If the pathway is not a conduit with a product, the conduits would touch, or a straight
        run is too short for its turns.
    """
    carrier, prod = carrier_of(way)
    if carrier != "conduit" or not prod.conduit:
        raise ArrayError(f"{way.name} is not a conduit with a product, such as conduit:emt-53.")
    if columns < 1 or rows < 1:
        raise ArrayError("An array has at least one column and one row.")
    od = prod.outer_mm
    across = spacing(prod, spacing_mm)
    up = od + ROW_GAP_MM if row_spacing_mm is None else row_spacing_mm
    for n, step, word in ((columns, across, "side by side"), (rows, abs(up), "above one another")):
        if n > 1 and step <= od:
            raise ArrayError(f"Conduits {fmt(od, 'mm', places=0)} across touch at "
                             f"{fmt(step, 'mm', places=0)} {word}.")  # fmt: skip
    turns = _turns(way.points)
    base = sweep_radius(way, carrier, prod)[0]
    sign = 1 if side == "right" else -1
    out = []
    for c in range(columns):
        points = offset_curve(way.points, -sign * c * across) if c else list(way.points)
        # A turn toward the columns has the last of them on its inside, else the first.
        radii = tuple(base + across * (columns - 1 - c if t == sign else c) for t in turns)
        if bends == "same":
            radii = (base,) * len(turns)
        _room(way, points, radii, od, c + 1)
        out.append((points, radii if columns > 1 and bends == "concentric" else ()))
    return [replace(way, name=f"{way.name}-{_letters(r + 1)}{c + 1}",
                    points=tuple((round(x, 3), round(y, 3)) for x, y in points),
                    elevation_mm=way.elevation_mm + r * up,
                    corner_radii_mm=tuple(round(v, 3) for v in radii))
            for r in range(rows) for c, (points, radii) in enumerate(out)]  # fmt: skip


def _room(way: Pathway, points: Sequence[Point], radii: Sequence[float], od: float,
          column: int) -> None:  # fmt: skip
    """Raise unless each straight run of a column is long enough for the turns at its ends."""
    if len(points) != len(way.points):
        raise ArrayError(f"{way.name} turns too sharply to copy beside itself.")
    takes = [0.0]
    for (a, b, c), r in zip(zip(points, points[1:], points[2:], strict=False), radii, strict=True):
        u, v = (math.atan2(q[1] - p[1], q[0] - p[0]) for p, q in ((a, b), (b, c)))
        turn = abs(math.remainder(v - u, math.tau))
        takes.append((r + od / 2) * math.tan(turn / 2))
    takes.append(0.0)
    for i, ((a, b), (t0, t1)) in enumerate(zip(pairwise(points), pairwise(takes), strict=True), 1):
        if t0 + t1 > math.dist(a, b) + EPS:
            raise ArrayError(f"Straight run {i} of column {column} is "
                             f"{fmt(math.dist(a, b), 'mm', places=0)} long, and its turns take "
                             f"{fmt(t0 + t1, 'mm', places=0)}: make it longer, put the conduits "
                             "closer or use bends=\"same\".")  # fmt: skip
