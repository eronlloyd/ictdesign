"""The true shape of a tube cable: how its microducts lie in it, the oversheath drawn tight round
them, and its colors.

A tube cable is not round. Its oversheath follows the packed tubes, so a 2-way is an oval, a 3-way
a rounded triangle and a 7-way a rounded hexagon. The outside diameter a maker gives is the circle
that would hold it, which is what counts in a tray or a conduit.

>>> from ictdesign.pathways.microducts import Product
>>> seven = Product.make("fp", 7, microduct="8.5-6", jacket="plenum")
>>> {n: (round(x, 1), round(y, 1)) for n, (x, y) in places(seven).items() if n < 4}
{1: (0.0, 0.0), 2: (4.2, -7.4), 3: (8.5, 0.0)}
>>> across, tall = extent(seven)
>>> round(across, 1), round(tall, 1), round(seven.size_mm[0], 1)
(26.8, 24.5, 26.9)
"""

from __future__ import annotations

import math
from functools import cache
from itertools import combinations

from .. import data
from ..cabling.cables import FillError
from ..draw import circle_hull
from ..precision import EPS
from .microducts import MICRODUCTS, Product

__all__ = ["extent", "outline", "places", "tube_look"]

Point = tuple[float, float]  # mm, x to the right and y down the page
STEPS = 36  # points for a whole turn of a round corner


@cache
def _arrangement(ways: int) -> dict[int, Point]:
    """Each tube's place by its number, in tube diameters about the middle of the bundle."""
    row = next((r for r in data.rows("microducts", "arrangement") if r["ways"] == ways), None)
    if row is None:
        raise FillError(f"How the tubes of a {ways}-way tube cable lie in it is not on file.")
    lines = row.get("rows") or row["columns"]
    apart = 1.0 if row["packing"] == "square" else math.sqrt(3) / 2
    at: dict[int, Point] = {}
    for k, line in enumerate(lines):
        for i, n in enumerate(line):
            along = i - (len(line) - 1) / 2 + (k / 2 if row["packing"] == "shifted" else 0.0)
            at[n] = (along, k * apart) if "rows" in row else (k * apart, along)
    mx, my = _middle(list(at.values()))
    return {n: (at[n][0] - mx, at[n][1] - my) for n in sorted(at)}


def _middle(points: list[Point]) -> Point:
    """The middle of the least circle that holds the points: the one a maker's diameter is of."""
    if len(points) == 1:
        return points[0]
    tries = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in combinations(points, 2)]
    for (ax, ay), (bx, by), (cx, cy) in combinations(points, 3):
        twice = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
        if abs(twice) > EPS:
            a, b, c = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
            tries.append(((a * (by - cy) + b * (cy - ay) + c * (ay - by)) / twice,
                          (a * (cx - bx) + b * (ax - cx) + c * (bx - ax)) / twice))  # fmt: skip
    return min(tries, key=lambda m: round(max(math.dist(m, p) for p in points), 9))


def places(product: Product) -> dict[int, Point]:
    """The middle of each microduct by its number, in mm about the middle of the tube cable.

    Parameters
    ----------
    product
        A round or flat tube cable, or a single microduct.

    Returns
    -------
    dict[int, Point]
        Each tube's place, x to the right and y down.
    """
    if product.kind == "flat":
        mid = (product.ways + 1) / 2
        found = {n: (n - mid, 0.0) for n in range(1, product.ways + 1)}
    elif product.kind in ("fp", "md"):
        found = _arrangement(product.ways)
    else:
        raise FillError("A section is drawn of a round or flat tube cable, or a single microduct.")
    od = MICRODUCTS[product.microduct].od_mm
    return {n: (x * od, y * od) for n, (x, y) in found.items()}


def outline(product: Product, *, inside: bool = False) -> tuple[Point, ...]:
    """The line of the oversheath, drawn tight round the tubes: straight from one to the next and
    round their outsides.

    Parameters
    ----------
    product
        A round or flat tube cable, or a single microduct.
    inside
        Whether to give the oversheath's inner line, where it lies on the tubes.

    Returns
    -------
    tuple[Point, ...]
        The line's points in mm, in one turn round.
    """
    spec = product.spec
    sheath = 0.0 if inside or product.kind == "md" or spec is None else spec.sheath_mm
    r = MICRODUCTS[product.microduct].od_mm / 2 + sheath
    return circle_hull(((x, y, r) for x, y in places(product).values()), STEPS)


def extent(product: Product) -> tuple[float, float]:
    """How wide and how tall the tube cable is as its section is drawn, in mm.

    Parameters
    ----------
    product
        A round or flat tube cable, or a single microduct.

    Returns
    -------
    tuple[float, float]
        Its width and height.
    """
    line = outline(product)
    xs, ys = [x for x, _ in line], [y for _, y in line]
    return max(xs) - min(xs), max(ys) - min(ys)


def tube_look(product: Product, tube: int = 0) -> tuple[str, bool]:
    """The color of the oversheath (``tube`` 0) or of one microduct, and whether it has a stripe.

    Parameters
    ----------
    product
        The tube cable.
    tube
        A microduct's number, or 0 for the oversheath.

    Returns
    -------
    tuple[str, bool]
        The color, and whether a stripe tells it from an earlier tube of that color.
    """
    look = next(r for r in data.rows("microducts", "look") if r["jacket"] == product.jacket)
    if not tube:
        return look["sheath"], False
    if look["tubes"] != "code":
        return look["tubes"], False
    code = data.rows("fiber_colors", "color")
    return code[(tube - 1) % len(code)]["hex"], tube > len(code)
