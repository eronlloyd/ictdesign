"""What a run of conduit is built from: elbows by radius, couplings, box connectors, bushings,
straps and pull boxes, from ``data/conduit_fittings.toml``.

``elbow`` picks the elbow a run turns with. Telecom conduit bends wide so that cables pull
through it: at least 6 times its inside diameter up to 2 in, and 10 times above, measured inside
the bend. Most standard elbows are tighter than that, so the pick is the smallest elbow makers
list that is wide enough; power conduit takes the standard one.

>>> from ictdesign.pathways.components import product
>>> for name in ("conduit:emt-27", "conduit:emt-103"):
...     e = elbow(product(name))
...     print(name, e.kind, round(e.radius_mm / 25.4, 2), round(least_radius_mm(product(name))))
conduit:emt-27 large 12.0 160
conduit:emt-103 large 48.0 1101
>>> elbow(product("conduit:emt-103"), "power").radius_mm / 25.4
16.0

Where no listed elbow is wide enough, as in 1/2 in, it is ``made``: bent in the field or made to
order at the least radius, rounded up to a whole inch.

``box_length_mm`` gives the least length of a pull box in a straight run, and ``box_size_mm``
the stock square box that has it:

>>> [round(box_length_mm(103, rule) / 25.4) for rule in box_rules()]
[32, 60]
>>> round(box_size_mm(103) / 25.4)
36

``pathways.components`` draws the elbows, ``pathways.assemblies`` counts the parts, and
``pathways.drops`` checks the pull boxes. Every value needs validation.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..parts.assembly import PartType
from ..precision import EPS
from ..units import in_to_mm, lb_per_ft_to_kg_per_m
from .sizes import TRADE_SIZES

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .components import Product

__all__ = ["BOX_RULE", "Elbow", "box_length_mm", "box_rules", "box_size_mm",
           "conduit_bodies", "elbow", "elbows",
           "empty_kg_per_m", "least_radius_mm", "part_lines"]  # fmt: skip

BOX_RULE = "nec-314-28"  # how pull boxes are sized unless told otherwise


@dataclass(frozen=True, slots=True)
class Elbow:
    """An elbow for a conduit: its ``radius_mm`` to the centerline, its ``kind`` (``standard``,
    ``large``, ``made`` in the field or to order, or ``bent`` by hand from flexible conduit) and
    its source."""

    radius_mm: float
    kind: str
    source: str


def least_radius_mm(prod: Product) -> float:
    """The least inside radius, in mm, of a telecom bend in a conduit.

    Parameters
    ----------
    prod
        The conduit product, such as ``components.product("conduit:emt-53")``.

    Returns
    -------
    float
        The radius, measured inside the bend.
    """
    return _bend_rule(prod.size)["inside_diameters"] * prod.width_mm


def empty_kg_per_m(prod: Product) -> float:
    """What an empty conduit weighs for each meter, from ``data/conduit_dimensions.toml``.

    >>> from ictdesign.pathways.components import product
    >>> [round(empty_kg_per_m(product(f"conduit:{c}-103")), 2) for c in ("emt", "rmc", "pvc40")]
    [5.85, 15.33, 3.38]

    Parameters
    ----------
    prod
        The conduit product.

    Returns
    -------
    float
        Its weight in kg/m.
    """
    for r in data.rows("conduit_dimensions", "weight"):
        if prod.conduit in r["types"] and prod.size in r["metric"]:
            return lb_per_ft_to_kg_per_m(r["lb_per_100_ft"][r["metric"].index(prod.size)] / 100)
    raise data.DataError(f"conduit_dimensions.toml: no [[weight]] row for {prod.name}.")


def _bend_rule(size: int) -> dict:
    return next(r for r in data.rows("conduit_fittings", "bend_rule") if size in r["metric"])


@cache
def elbows(kind: str, size: int) -> tuple[Elbow, ...]:
    """The elbows makers list for a conduit, tightest first.

    >>> [e.radius_mm / 25.4 for e in elbows("rmc", 103)]
    [16.0]

    Parameters
    ----------
    kind
        The conduit type, a key of ``conduit.CONDUIT_TYPES``.
    size
        Its metric designator.

    Returns
    -------
    tuple[Elbow, ...]
        The elbows.
    """
    found = []
    for r in data.rows("conduit_fittings", "elbow"):
        if kind in r["types"] and size in r["metric"]:
            radius_in = (
                r["radii_in"][r["metric"].index(size)] if "radii_in" in r else r["radius_in"]
            )
            found.append(Elbow(round(in_to_mm(radius_in), 3), r["kind"], r["source"]))
    return tuple(sorted(found, key=lambda e: e.radius_mm))


def elbow(prod: Product, service: str = "telecom") -> Elbow:
    """The elbow a conduit turns with: for power the standard one, else the tightest listed one
    whose inside radius is at least ``least_radius_mm``, or one made at that radius.

    Parameters
    ----------
    prod
        The conduit product.
    service
        What the conduit carries, as ``Pathway.service``.

    Returns
    -------
    Elbow
        The elbow.
    """
    listed = elbows(prod.conduit, prod.size)
    if service == "power":
        return next(e for e in listed if e.kind in ("standard", "bent"))
    need_mm = least_radius_mm(prod) + prod.outer_mm / 2
    if listed and listed[0].kind == "bent":  # bent by hand, as wide as it needs to be
        inches = math.ceil(max(need_mm, listed[0].radius_mm) / in_to_mm(1.0) - EPS)
        return Elbow(round(in_to_mm(inches), 3), "bent", listed[0].source)
    for e in listed:
        if e.radius_mm >= need_mm - EPS:
            return e
    return Elbow(round(in_to_mm(math.ceil(need_mm / in_to_mm(1.0) - EPS)), 3), "made",
                 _bend_rule(prod.size)["source"])  # fmt: skip


def part_lines(on: str, prod: Product) -> list[tuple[PartType, float]]:
    """The (part, quantity) lines one piece of a conduit run takes, each part sized for it.

    >>> from ictdesign.pathways.components import product
    >>> [(p.slug, n) for p, n in part_lines("end", product("conduit:rmc-53"))]
    [('conduit:rmc-53-locknut', 2), ('conduit:rmc-53-bushing', 1)]

    Parameters
    ----------
    on
        The piece: ``section-joint``, ``elbow``, ``connector`` (two runs in line), ``end`` (at a
        box, an enclosure or an open sleeve) or ``support``.
    prod
        The conduit product. One with no conduit type takes no parts.

    Returns
    -------
    list[tuple[PartType, float]]
        Each part and how many.
    """
    parts = data.by_slug("conduit_fittings", "part")
    name = f"conduit:{prod.conduit}-{prod.size}"
    out = []
    for r in data.rows("conduit_fittings", "line"):
        if r["on"] != on or prod.conduit not in r["types"]:
            continue
        p = parts[r["part"]]
        out.append((PartType(f"{name}-{p['kind']}", f"{p['name']}, {name}", p["kind"], p["level"],
                             source=p["source"]), r["quantity"]))  # fmt: skip
    return out


def conduit_bodies() -> dict:
    """What to know of conduit bodies such as an LB: the ``services`` they aren't used for, and
    the ``source``."""
    return data.by_slug("conduit_fittings", "body_rule")["telecom"]


def box_rules() -> dict[str, dict]:
    """The rules for how long a pull box is, by slug, each with its ``source``."""
    return data.by_slug("conduit_fittings", "box_rule")


def _box_rule(rule: str) -> dict:
    found = box_rules().get(rule)
    if found is None:
        raise data.DataError(f"“{rule}” is not a pull box rule; use one of "
                             f"{', '.join(box_rules())}.")  # fmt: skip
    return found


def box_length_mm(size: int, rule: str = BOX_RULE) -> float:
    """The least length of a pull box in a straight run of conduit.

    Parameters
    ----------
    size
        The metric designator of the largest conduit that enters it.
    rule
        The rule to size it by, a slug of ``box_rules``.

    Returns
    -------
    float
        The length in mm.
    """
    r = _box_rule(rule)
    if "trade_sizes" in r:
        return in_to_mm(r["trade_sizes"] * TRADE_SIZES[size].trade_in)
    return in_to_mm(next(n for m, n in zip(r["metric"], r["lengths_in"], strict=True)
                         if size <= m))  # fmt: skip


def box_size_mm(size: int, rule: str = BOX_RULE) -> float:
    """The side of the smallest stock square pull box at least ``box_length_mm`` long; that
    length itself where no stock box is as long.

    Parameters
    ----------
    size
        The metric designator of the largest conduit that enters it.
    rule
        The rule to size it by, a slug of ``box_rules``.

    Returns
    -------
    float
        The side in mm.
    """
    need_mm = box_length_mm(size, rule)
    stock = data.by_slug("conduit_fittings", "box_size")["screw-cover"]["sizes_in"]
    return next((in_to_mm(s) for s in stock if in_to_mm(s) >= need_mm - EPS), need_mm)
