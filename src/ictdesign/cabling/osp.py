"""Outside plant cable (#670, phase 3): the constructions of fiber and copper cable placed in
duct, lashed to strand, self-supporting on poles, buried or blown into microduct.

``data/osp_cables.toml`` lists typical constructions (``osp_cables``): loose tube and ribbon,
armored and direct buried, ADSS and figure-8, micro cable, flat drop and filled copper. Each
row says where it may go (``placements``: ``duct``, ``microduct``, ``lashed``,
``self-support``, ``buried``), its installation and long-term tension and bend radius limits,
whether it is armored, all-dielectric (so a buried run needs a tracer wire) or filled, and for a
self-supporting cable the longest span it is typically rated for. The values are typical of the
construction across makers' data sheets, not a product: check the data sheet of the cable you
buy (needs validation). ``cabling.constructions`` has makers' fiber cables by count, with their
published diameters and cross-sections.

``OspCable.line`` turns a type into a ``cabling.cables.CableLine``, so it can be pulled
(``pathways.underground.pull_cables``), lashed to a span (``pathways.aerial.Span.cables``) or
filled into a duct like any other cable. ``check_placement`` says whether a cable may go where
a design puts it.

>>> lt = osp_cable("loose-tube-144")
>>> lt.fibers, lt.od_mm, lt.placements
(144, 13.5, ('duct', 'lashed'))
>>> [c.slug for c in osp_cables(placement="self-support")]
['adss-144', 'figure-8-96', 'drop-flat-12']
>>> line = lt.line(2)
>>> line.count, line.od_mm, line.max_tension_n, line.min_bend_radius_mm
(2, 13.5, 2700.0, 270.0)
>>> check_placement("loose-tube-144", "buried")
['Loose tube, single jacket, all-dielectric, 144F may go in duct or lashed, not buried.']
>>> check_placement("adss-144", "self-support", span_m=180)
['ADSS, all-dielectric self-supporting, 144F spans 180 m; its type is typically rated for 150 m.']
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from .cables import CableLine

__all__ = ["CONSTRUCTIONS", "PLACEMENTS", "OspCableError", "OspCable", "osp_cables",
           "osp_cable", "check_placement"]  # fmt: skip

CONSTRUCTIONS = ("loose-tube", "ribbon", "armored", "direct-buried", "adss", "figure-8",
                 "micro", "drop", "filled-copper")  # fmt: skip
PLACEMENTS = ("duct", "microduct", "lashed", "self-support", "buried")


class OspCableError(ICTDesignError):
    """An outside plant cable type that is not there, or a placement it can't take."""


@dataclass(frozen=True, slots=True)
class OspCable:
    """An outside plant cable type: its ``construction``, fiber or pair count, outside
    diameter, weight, installation and long-term limits (None: not given), where it may go
    (``placements``), whether it is ``armored``, ``dielectric`` and ``filled``, and for a
    self-supporting cable its typical longest span (``max_span_m``)."""

    slug: str
    label: str
    construction: str
    fibers: int
    pairs: int
    od_mm: float
    weight_kg_per_m: float
    max_tension_n: float | None
    long_term_tension_n: float | None
    min_bend_radius_mm: float | None
    long_term_bend_radius_mm: float | None
    placements: tuple[str, ...]
    armored: bool
    dielectric: bool
    filled: bool
    max_span_m: float | None
    source: str

    def line(self, count: int = 1, *, label: str | None = None) -> CableLine:
        """``count`` cables of this type, as a ``cabling.cables.CableLine``.

        Parameters
        ----------
        count
            How many.
        label
            A label for reports; None for the type's.

        Returns
        -------
        CableLine
            The cables.
        """
        return CableLine.custom(self.od_mm, count, weight_kg_per_m=self.weight_kg_per_m,
                                max_tension_n=self.max_tension_n,
                                label=self.label if label is None else label,
                                min_bend_radius_mm=self.min_bend_radius_mm)  # fmt: skip


def _optional(row: dict, key: str) -> float | None:
    v = row.get(key)
    return None if v is None else float(v)


@cache
def _types() -> dict[str, OspCable]:
    out = {}
    for r in data.rows("osp_cables", "cable"):
        if r["construction"] not in CONSTRUCTIONS:
            raise data.DataError(f"osp_cables {r['slug']}: unknown construction "
                                 f"{r['construction']!r}.")  # fmt: skip
        bad = [p for p in r["placements"] if p not in PLACEMENTS]
        if bad:
            raise data.DataError(f"osp_cables {r['slug']}: unknown placements {bad}.")
        out[r["slug"]] = OspCable(
            r["slug"], r["label"], r["construction"], r.get("fibers", 0), r.get("pairs", 0),
            float(r["od_mm"]), float(r["weight_kg_per_m"]), _optional(r, "max_tension_n"),
            _optional(r, "long_term_tension_n"), _optional(r, "min_bend_radius_mm"),
            _optional(r, "long_term_bend_radius_mm"), tuple(r["placements"]), r["armored"],
            r["dielectric"], r["filled"], _optional(r, "max_span_m"), r["source"],
        )  # fmt: skip
    return out


def osp_cables(*, placement: str | None = None,
               construction: str | None = None) -> tuple[OspCable, ...]:  # fmt: skip
    """The outside plant cable types of ``data/osp_cables.toml``.

    Parameters
    ----------
    placement
        Only the types that may go there (one of ``PLACEMENTS``); None for all.
    construction
        Only the types of this construction (one of ``CONSTRUCTIONS``); None for all.

    Returns
    -------
    tuple[OspCable, ...]
        The types, in file order.

    Raises
    ------
    OspCableError
        The placement or construction is not one the library knows.
    """
    if placement is not None and placement not in PLACEMENTS:
        raise OspCableError(f"Unknown placement {placement!r}; one of {', '.join(PLACEMENTS)}.")
    if construction is not None and construction not in CONSTRUCTIONS:
        raise OspCableError(f"Unknown construction {construction!r}; one of "
                            f"{', '.join(CONSTRUCTIONS)}.")  # fmt: skip
    return tuple(c for c in _types().values()
                 if (placement is None or placement in c.placements)
                 and (construction is None or c.construction == construction))  # fmt: skip


def osp_cable(slug: str) -> OspCable:
    """An outside plant cable type by its slug.

    Parameters
    ----------
    slug
        A row of ``data/osp_cables.toml``, such as ``loose-tube-144`` or ``adss-144``.

    Returns
    -------
    OspCable
        The type.

    Raises
    ------
    OspCableError
        There is no such type.
    """
    try:
        return _types()[slug]
    except KeyError:
        raise OspCableError(f"Unknown OSP cable type {slug!r}; one of "
                            f"{', '.join(_types())}.") from None  # fmt: skip


def check_placement(slug: str, placement: str, *, span_m: float | None = None) -> list[str]:
    """What is wrong with putting a cable type somewhere: a placement it can't take, and a
    self-supporting span longer than it is typically rated for.

    Parameters
    ----------
    slug
        The cable type.
    placement
        One of ``PLACEMENTS``.
    span_m
        For ``self-support``, the longest span it hangs in; None not to check it.

    Returns
    -------
    list[str]
        The messages; empty when it fits.

    Raises
    ------
    OspCableError
        The type or the placement is not one the library knows.
    """
    c = osp_cable(slug)
    if placement not in PLACEMENTS:
        raise OspCableError(f"Unknown placement {placement!r}; one of {', '.join(PLACEMENTS)}.")
    out = []
    if placement not in c.placements:
        where = " or ".join(_words(p) for p in c.placements)
        out.append(f"{c.label} may go {where}, not {_words(placement)}.")
    elif (placement == "self-support" and span_m is not None and c.max_span_m is not None
          and span_m > c.max_span_m + EPS):  # fmt: skip
        out.append(f"{c.label} spans {span_m:g} m; its type is typically rated for "
                   f"{c.max_span_m:g} m.")  # fmt: skip
    return out


def _words(placement: str) -> str:
    return {"duct": "in duct", "microduct": "in microduct", "lashed": "lashed",
            "self-support": "self-supporting", "buried": "buried"}[placement]  # fmt: skip
