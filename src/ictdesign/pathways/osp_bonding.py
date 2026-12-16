"""Bonding and grounding of outside plant (#670, phase 5): where a site's messenger strand is
grounded, where the metallic members of its cables are bonded across a splice closure, and
where they are bonded at a building entrance. ``spaces.bonding`` is the bonding inside a
building, to ANSI/TIA-607.

``data/osp_bonding.toml`` holds the rules (``bond_rule``). ``bonds`` lays them out on a site:

* **strand**: each run of strand (spans of ``pathways.aerial`` joined at poles) is grounded at
  every end, bonded to the supply system's vertical ground at every joint use pole (one that
  carries supply or neutral attachments, ``pathways.structures.Attachment``), and grounded
  often enough between that no run of strand between grounds passes the rule's interval (the
  NESC's four times a mile);
* **closure**: in a splice closure (``cabling.osp.Closure``) where a cable with metal in it
  (armor, a metallic strength member or copper: any cable not ``dielectric``) is spliced or
  passes, the metallic members are bonded across the splice and to the structure's ground, or
  to the strand on a pole;
* **entrance**: a cable with metal in it that ends at a building has its metallic members
  bonded where it enters, to the building's bonding point (NEC 770.100, 800.100).

An all-dielectric cable needs no bond: buried, it needs a tracer wire instead
(``pathways.locates``).

>>> from ictdesign.cabling.osp import Closure, Placement
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Attachment, Pole
>>> from ictdesign.spaces.site import Site
>>> poles = [Pole(f"P-{k}", 50000 * k, 0, 12.2) for k in range(10)]
>>> poles[4] = Pole("P-4", 200000, 0, 12.2, attachments=(Attachment(9.0, "neutral"),))
>>> site = Site("Campus", poles=poles)
>>> site.pathways += [Span(f"S-{k}", ((50000 * k, 0), (50000 * (k + 1), 0)),
...                        a=f"P-{k}", b=f"P-{k + 1}") for k in range(9)]
>>> site.cables.append(Placement("F-1", "figure-8-96", tuple(f"S-{k}" for k in range(9))))
>>> site.closures.append(Closure("SC-1", "P-5"))
>>> [(b.kind, b.at, b.to) for b in bonds(site)]  # doctest: +NORMALIZE_WHITESPACE
[('strand', 'P-0', 'ground rod'), ('strand', 'P-9', 'ground rod'),
 ('joint-use', 'P-4', 'supply vertical ground'), ('closure', 'SC-1', 'strand')]
>>> [b.refs for b in bonds(site) if b.kind == "joint-use"]
[('S-0', 'S-1', 'S-2', 'S-3', 'S-4', 'S-5', 'S-6', 'S-7', 'S-8')]
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS

if TYPE_CHECKING:
    from ..spaces.site import Site

__all__ = ["OspBondingError", "BondRule", "bond_rule", "Bond", "bonds", "SCHEDULE_HEADER",
           "schedule"]  # fmt: skip


class OspBondingError(ICTDesignError):
    """A bonding rule the library doesn't have."""


@dataclass(frozen=True, slots=True)
class BondRule:
    """A rule of ``data/osp_bonding.toml``: the smallest ``conductor``, and the longest run of
    strand between grounds (``max_interval_m``) or bonding conductor (``max_length_m``), None
    where it doesn't apply."""

    slug: str
    label: str
    conductor: str
    max_interval_m: float | None
    max_length_m: float | None
    source: str


@cache
def _rules() -> dict[str, BondRule]:
    return {r["slug"]: BondRule(r["slug"], r["label"], r["conductor"], r.get("max_interval_m"),
                                r.get("max_length_m"), r["source"])
            for r in data.rows("osp_bonding", "bond")}  # fmt: skip


def bond_rule(slug: str) -> BondRule:
    """A bonding rule.

    Parameters
    ----------
    slug
        ``strand``, ``closure`` or ``entrance``.

    Returns
    -------
    BondRule
        The rule.

    Raises
    ------
    OspBondingError
        There is no such rule.

    Examples
    --------
    >>> r = bond_rule("entrance")
    >>> r.conductor, r.max_length_m
    ('14 AWG', 6.0)
    """
    try:
        return _rules()[slug]
    except KeyError:
        raise OspBondingError(f"Unknown bonding rule {slug!r}; one of "
                              f"{', '.join(_rules())}.") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class Bond:
    """One bond: its ``kind`` (``strand``, ``joint-use``, ``closure``, ``entrance``), the pole,
    structure, closure or building it is ``at``, what it bonds (``refs``: the spans of the run
    of strand, or the cables), what it bonds them ``to``, the smallest ``conductor``, the
    longest that conductor may be (``max_length_m``, None for no limit) and the rule's
    ``source``."""

    kind: str
    at: str
    refs: tuple[str, ...]
    to: str
    conductor: str
    max_length_m: float | None
    source: str


def _runs(site: Site) -> list[list]:
    """The site's spans joined into runs of strand at shared poles, in site order."""
    from .aerial import Span

    spans = [w for w in site.pathways if isinstance(w, Span)]
    seen: set[str] = set()
    out = []
    for w in spans:
        if w.name in seen:
            continue
        run, poles = [], {w.a, w.b}
        grew = True
        while grew:
            grew = False
            for x in spans:
                if x.name not in seen and ({x.a, x.b} & poles or x is w):
                    seen.add(x.name)
                    run.append(x)
                    poles |= {x.a, x.b}
                    grew = True
        out.append([x for x in spans if x in run])
    return out


def _grounds(run: list, interval_m: float, always: set[str]) -> list[str]:
    """The poles a run of strand is grounded at: every end and every pole of ``always``, then,
    walking out from the first end, the last pole before the strand since the last ground would
    pass ``interval_m``."""
    adjacent: dict[str, list[tuple[str, float]]] = {}
    for w in run:
        adjacent.setdefault(w.a, []).append((w.b, w.length_m))
        adjacent.setdefault(w.b, []).append((w.a, w.length_m))
    ends = [p for p, n in adjacent.items() if len(n) == 1] or [run[0].a]
    grounded = list(ends) + [p for p in adjacent if p in always and p not in ends]
    stack: list[tuple[str, str, float]] = [(ends[0], "", 0.0)]  # (pole, from, m since ground)
    while stack:
        pole, came, since = stack.pop()
        for nxt, length in adjacent[pole]:
            if nxt == came:
                continue
            here = since
            if here + length > interval_m + EPS and pole not in grounded:
                grounded.append(pole)
            if pole in grounded:
                here = 0.0
            stack.append((nxt, pole, here + length))
    return grounded


def _joint_use(pole) -> bool:
    return any(a.kind in ("supply", "neutral") for a in pole.attachments)


def bonds(site: Site) -> list[Bond]:
    """The bonds and grounds of the site's outside plant: strand grounds, closure bonds and
    entrance bonds, in that order.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[Bond]
        The bonds.
    """
    from ..cabling.osp import marks, osp_cable

    out: list[Bond] = []
    strand = bond_rule("strand")
    interval = strand.max_interval_m or float("inf")
    poles = {p.tag: p for p in site.poles}
    joint = []
    joint_poles = {t for t, p in poles.items() if _joint_use(p)}
    for run in _runs(site):
        names = tuple(w.name for w in run)
        for tag in _grounds(run, interval, joint_poles):
            pole = poles.get(tag)
            if pole is not None and _joint_use(pole):
                joint.append(Bond("joint-use", tag, names, "supply vertical ground",
                                  strand.conductor, None, strand.source))  # fmt: skip
            else:
                out.append(Bond("strand", tag, names, "ground rod", strand.conductor, None,
                                strand.source))  # fmt: skip
    out.sort(key=lambda b: (b.refs, b.at))
    out += joint
    closure = bond_rule("closure")
    metal = [p for p in site.cables if not osp_cable(p.cable).dielectric]
    for c in site.closures:
        cables = tuple(p.name for p in metal if any(m.at == c.at for m in marks(site, p)))
        if cables:
            to = "strand" if c.at in poles else "structure ground"
            out.append(Bond("closure", c.tag, cables, to, closure.conductor, None,
                            closure.source))  # fmt: skip
    entrance = bond_rule("entrance")
    buildings = {b.name for b in site.buildings}
    for p in metal:
        ms = marks(site, p)
        for end in dict.fromkeys(m.at for m in (ms[0], ms[-1]) if m.at in buildings):
            out.append(Bond("entrance", end, (p.name,), "building bonding point",
                            entrance.conductor, entrance.max_length_m,
                            entrance.source))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Kind", "At", "Bonds", "To", "Conductor", "Max length (m)")


def schedule(site: Site) -> list[tuple]:
    """The site's bonds, one row each: kind, where, what it bonds, to what, the smallest
    conductor and its longest length.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    list[tuple]
        The rows, under ``SCHEDULE_HEADER``.
    """
    return [(b.kind, b.at, ", ".join(b.refs), b.to, b.conductor,
             "" if b.max_length_m is None else b.max_length_m) for b in bonds(site)]  # fmt: skip
