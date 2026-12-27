"""What holds a conduit up, and how far it moves: clamps, hangers and clips by the load they are
rated for, and expansion fittings for PVC.

A conduit is supported at least as often as the NEC asks, and each support carries the
conduit and its cables from halfway to the one before it to halfway to the next.
``check_support`` compares that weight with the support's rating, and the distance with the
conduit's, for one support; ``check_conduits`` does it for every conduit of a layout:

>>> from ictdesign.cabling.cables import CableLine
>>> held = check_support("conduit:rmc-53", "pedestal-clip", [CableLine.of("cat6a", 9)])
>>> held.load_kg, held.rated_kg, [p.kind for p in held.problems]
(17.23, 11.34, ['support-load'])

The ratings are in ``data/conduit_supports.toml``, by maker with their sources. What the support
itself hangs from is checked elsewhere: ``pathways.trapezes`` for a strut on rods, with its beam
clamps.

PVC grows and shrinks with temperature about five times as much as steel, so a straight run
between two fixed ends needs ``expansion`` fittings:

>>> e = expansion("conduit:pvc40-53", 30, low_c=5, high_c=40)
>>> e.change_mm, e.fittings
(63.9, 1)

Every figure needs validation (pending) against the product bought and the code in force.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS, fmt
from ..problems import Problem
from ..units import in_to_mm, lb_to_kg, mm_to_in
from .components import Component, Product, carrier_of, components, product
from .conduit_parts import empty_kg_per_m

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine
    from ..spaces.floor import Layout

__all__ = [
    "ConduitSupport", "Expansion", "SupportCheck", "SupportError", "check_conduits",
    "check_expansion", "check_support", "expansion", "support", "supports_for",
]  # fmt: skip


class SupportError(ICTDesignError):
    """A support that isn't made for a conduit, or a conduit that isn't one."""


@dataclass(frozen=True, slots=True)
class ConduitSupport:
    """A support for one size of conduit: its rated load, whether that is the ``ultimate`` load
    at which it fails, and whether it needs a wire or rod of its own (``extra_wire``)."""

    slug: str
    name: str
    maker: str
    load_kg: float
    source: str
    ultimate: bool = False
    extra_wire: bool = False


@dataclass(frozen=True, slots=True)
class SupportCheck:
    """One support checked: the ``load_kg`` of conduit and cable on it, over ``spacing_m``, its
    ``rated_kg``, and the ``problems``."""

    name: str
    support: str
    spacing_m: float
    load_kg: float
    rated_kg: float
    problems: tuple[Problem, ...]


@dataclass(frozen=True, slots=True)
class Expansion:
    """How much a straight run changes in length (``change_mm``), how many expansion fittings it
    needs, and the travel of each."""

    change_mm: float
    fittings: int
    travel_mm: float
    low_c: float
    high_c: float
    source: str

    def opening_mm(self, install_c: float) -> float:
        """How far open to set each fitting when it is installed at ``install_c``, so that it is
        closed at the hottest and has the rest of the change left for the coldest.

        >>> e = expansion("conduit:pvc40-53", 30, low_c=5, high_c=40)
        >>> e.opening_mm(20), e.opening_mm(40)
        (36.5, 0.0)
        """
        if not self.fittings:
            return 0.0
        share = (self.high_c - install_c) / (self.high_c - self.low_c)
        return round(self.change_mm / self.fittings * min(max(share, 0.0), 1.0), 1)


def _conduit(of: str | Product) -> Product:
    prod = product(of) if isinstance(of, str) else of
    if not prod.conduit:
        raise SupportError(f"{prod.name} isn't a conduit such as conduit:emt-27.")
    return prod


@cache
def _load_lb(
    slug: str, conduit: str, size: int, od_in: float
) -> tuple[dict[str, Any], float] | None:
    """The row that gives a support for a conduit, and its load in pounds."""
    for r in data.rows("conduit_supports", "support"):
        if r["support"] != slug:
            continue
        if "od_max_in" in r:
            if r["od_min_in"] - EPS <= od_in <= r["od_max_in"] + EPS:
                return r, r["load_lb"]
        elif conduit in r["types"] and size in r["metric"]:
            return r, r["loads_lb"][r["metric"].index(size)] if "loads_lb" in r else r["load_lb"]
    return None


def supports_for(of: str | Product) -> tuple[str, ...]:
    """The supports on file for a conduit.

    >>> supports_for("conduit:fmc-27"), supports_for("conduit:rmc-155")
    (('cushion-clamp', 'wire-clip'), ())
    """
    prod = _conduit(of)
    slugs = dict.fromkeys(r["support"] for r in data.rows("conduit_supports", "support"))
    od_in = round(mm_to_in(prod.outer_mm), 3)
    return tuple(s for s in slugs if _load_lb(s, prod.conduit, prod.size, od_in))


def support(slug: str, of: str | Product) -> ConduitSupport:
    """A support of a kind for a conduit, with its rating.

    >>> support("hanger", "conduit:emt-103").load_kg
    104.33

    Parameters
    ----------
    slug
        The kind, such as ``strut-clamp`` or ``hanger``: one of ``supports_for``.
    of
        The conduit, a product or its name.

    Returns
    -------
    ConduitSupport
        The support.
    """
    prod = _conduit(of)
    found = _load_lb(slug, prod.conduit, prod.size, round(mm_to_in(prod.outer_mm), 3))
    if found is None:
        fit = ", ".join(supports_for(prod))
        raise SupportError(f"No {slug} for {prod.name} on file: it could hang from {fit}." if fit
                           else f"No support for {prod.name} on file.")  # fmt: skip
    r, load_lb = found
    return ConduitSupport(slug, r["name"], r["maker"], round(lb_to_kg(load_lb), 2), r["source"],
                          r.get("ultimate", False), r.get("extra_wire", False))  # fmt: skip


def _check(prod: Product, slug: str, lines: Sequence[CableLine], spacing_m: float, carries_m: float,
           name: str) -> SupportCheck:  # fmt: skip
    held = support(slug, prod)
    what = held.name[0].lower() + held.name[1:]
    unknown = [ln.label for ln in lines if ln.weight_kg_per_m is None]
    kg = (empty_kg_per_m(prod) + sum(ln.weight_total_kg_per_m or 0.0 for ln in lines)) * carries_m
    problems = []
    if unknown:
        problems.append(Problem("cable-weight", f"{name}: no weight for {', '.join(unknown)}, so "
                                "the load is too low: give weight_kg_per_m.", (name,),
                                "warning"))  # fmt: skip
    if kg > held.load_kg + EPS:
        problems.append(Problem("support-load", f"{name}: {_kg(kg)} of conduit and cable on the "
                                f"{what}, over its {_kg(held.load_kg)} rating: bring the "
                                "supports closer or use a stronger one.", (name,),
                                source=held.source))  # fmt: skip
    if spacing_m > prod.span_m + EPS:
        problems.append(Problem("support-span", f"{name}: supports {_m(spacing_m)} apart, more "
                                f"than the {_m(prod.span_m)} allowed.", (name,),
                                source=prod.source))  # fmt: skip
    if held.ultimate:
        problems.append(Problem("support-ultimate", f"{name}: the {what}'s rating is the load at "
                                "which it fails: ask its maker for a load to design to.", (name,),
                                "warning", held.source))  # fmt: skip
    if held.extra_wire:
        problems.append(Problem("support-wire", f"{name}: the {what} needs a wire or rod of its "
                                "own, not one that holds up a ceiling.", (name,), "warning",
                                held.source))  # fmt: skip
    return SupportCheck(name, slug, spacing_m, round(kg, 2), held.load_kg, tuple(problems))


def check_support(of: str | Product, slug: str = "strut-clamp", lines: Sequence[CableLine] = (),
                  spacing_m: float | None = None, *, name: str = "Conduit",
                  ) -> SupportCheck:  # fmt: skip
    """Check one support along a run of conduit: the load on it, and how far it is from the next.

    Parameters
    ----------
    of
        The conduit, a product or its name, such as ``conduit:emt-53``.
    slug
        What holds it: one of ``supports_for``.
    lines
        The cables in it.
    spacing_m
        The distance between supports; the most the conduit may have when left out.
    name
        What to call it in the problems.

    Returns
    -------
    SupportCheck
        The figures and problems: ``support-load``, ``support-span``, ``support-ultimate`` (no
        load to design to), ``support-wire`` (needs a wire of its own) and ``cable-weight``.
    """
    prod = _conduit(of)
    spacing = prod.span_m if spacing_m is None else spacing_m
    return _check(prod, slug, lines, spacing, spacing, name)


def check_conduits(layout: Layout, cables: Mapping[str, Sequence[CableLine]] | None = None, *,
                   support: str | Mapping[str, str] = "strut-clamp",
                   parts: Sequence[Component] | None = None) -> list[SupportCheck]:  # fmt: skip
    """Check the most loaded support of every conduit in a layout, where its supports are laid out.

    Parameters
    ----------
    layout
        The layout. Conduit pathways with no trade size are left out.
    cables
        The cables in each conduit pathway, by its name; one left out is empty.
    support
        What holds the conduits, for all of them or by pathway name.
    parts
        The layout's components, when already worked out.

    Returns
    -------
    list[SupportCheck]
        One check for each conduit pathway, by name.
    """
    from .trapezes import tributaries_mm

    cables = cables or {}
    parts = components(layout) if parts is None else parts
    held: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "support" and c.product.conduit:
            held.setdefault(c.pathway, []).append(c)
    unknown = sorted(set(cables) - set(held))
    if unknown:
        raise SupportError(f"Not a conduit pathway of the layout: {', '.join(unknown)}.")
    carries_mm = tributaries_mm(parts)
    out = []
    for name, own in sorted(held.items()):
        slug = support if isinstance(support, str) else support.get(name, "strut-clamp")
        # supports are numbered along each straight run, so only those of one run are neighbors
        gaps = [math.dist(a.points[0], b.points[0]) / 1000 for a, b in pairwise(own)
                if a.key.split(":support:")[0] == b.key.split(":support:")[0]]  # fmt: skip
        worst = max(carries_mm[c.key] for c in own) / 1000
        out.append(_check(own[0].product, slug, cables.get(name, ()),
                          round(max(gaps, default=worst), 3), worst, name))  # fmt: skip
    return out


def expansion(of: str | Product, length_m: float, *, low_c: float, high_c: float,
              fitting: str = "one-piece") -> Expansion:  # fmt: skip
    """The expansion fittings a straight run of PVC conduit needs between two fixed ends.

    Parameters
    ----------
    of
        The conduit, a product or its name.
    length_m
        The length of the straight run.
    low_c, high_c
        The coldest and the hottest the conduit will be.
    fitting
        ``one-piece`` or ``two-piece``, which take up different lengths.

    Returns
    -------
    Expansion
        The change in length and the fittings: none where the change is less than the code asks
        them for, or where the conduit isn't PVC.
    """
    prod = _conduit(of)
    if high_c < low_c:
        raise SupportError(f"The hottest, {high_c:g} °C, is colder than the coldest, {low_c:g} °C.")
    rule = next((r for r in data.rows("conduit_fittings", "movement")
                 if prod.conduit in r["types"]), None)  # fmt: skip
    if rule is None:
        return Expansion(0.0, 0, 0.0, low_c, high_c, "")
    change_mm = rule["per_deg_f"] * 1.8 * (high_c - low_c) * length_m * 1000
    if change_mm < in_to_mm(rule["least_in"]) - EPS:
        return Expansion(round(change_mm, 1), 0, 0.0, low_c, high_c, rule["source"])
    kinds = data.by_slug("conduit_fittings", "expansion")
    if fitting not in kinds:
        raise SupportError(f"No {fitting} expansion fitting: use one of {', '.join(kinds)}.")
    r = kinds[fitting]
    if prod.size not in r["metric"]:
        raise SupportError(f"No {fitting} expansion fitting for {prod.name} on file.")
    travel_mm = in_to_mm(r["travel_in"][r["metric"].index(prod.size)])
    return Expansion(round(change_mm, 1), math.ceil(change_mm / travel_mm - EPS),
                     round(travel_mm, 1), low_c, high_c, rule["source"])  # fmt: skip


def check_expansion(layout: Layout, *, low_c: float, high_c: float,
                    fitting: str = "two-piece") -> list[Problem]:  # fmt: skip
    """The straight runs of PVC conduit in a layout that need expansion fittings: each one between
    two turns, ends or pull boxes.

    Parameters
    ----------
    layout
        The layout.
    low_c, high_c
        The coldest and the hottest the conduits will be.
    fitting
        ``one-piece`` or ``two-piece``.

    Returns
    -------
    list[Problem]
        An ``expansion`` warning for each run, with how many fittings it needs.
    """
    from .drops import PullBox, _on

    out = []
    for w in layout.pathways:
        prod = carrier_of(w)[1]
        if not prod.conduit:
            continue
        boxes = [(b.x_mm, b.y_mm) for b in layout.pathway_items
                 if isinstance(b, PullBox) and b.pathway == w.name]  # fmt: skip
        for i, (a, b) in enumerate(pairwise(w.points), 1):
            cuts = [t for p in boxes if (t := _on(a, b, p)) is not None]
            stops = sorted({0.0, *cuts, math.dist(a, b)})
            length_mm = max(q - p for p, q in pairwise(stops))
            e = expansion(prod, length_mm / 1000, low_c=low_c, high_c=high_c, fitting=fitting)
            if e.fittings:
                n = f"{e.fittings} expansion fitting{'s' if e.fittings > 1 else ''}"
                out.append(Problem("expansion", f"{w.name}, straight run {i}: "
                                   f"{fmt(length_mm / 1000, 'm', places=1)} of PVC changes by "
                                   f"{fmt(e.change_mm, 'mm', places=0)} from {low_c:g} to "
                                   f"{high_c:g} °C: put in {n}.", (w.name,), "warning",
                                   e.source))  # fmt: skip
    return out


def _kg(kg: float) -> str:
    return fmt(kg, "kg", places=1)


def _m(m: float) -> str:
    return fmt(m, "m", places=2)
