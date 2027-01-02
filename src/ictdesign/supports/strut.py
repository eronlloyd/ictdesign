"""Strut channel, threaded rod, channel nuts and anchors, with their rated loads.

A ``Profile`` is a 1-5/8 in wide steel channel by height and gauge, single or two welded back to
back; ``profile`` finds one by its slug, which gives width by height in mm and the gauge:

>>> p = profile("41x41-12ga")
>>> p.name, p.weight_kg_per_m, p.moment_n_m
('Strut channel, 1-5/8 x 1-5/8 in, 12 gauge', 2.813, 572.8)

``uniform_load_kg`` is the most a simple span carries spread along it, by bending and by how
far it may sag. Holes and a length that is not braced sideways both take from it:

>>> uniform_load_kg("41x41-12ga", 3048, sag_ratio=None)
153.3
>>> uniform_load_kg("41x41-12ga", 3048)
55.0
>>> uniform_load_kg("41x41-12ga", 3048, hole="slotted", unbraced_mm=3048, sag_ratio=None)
86.0

Rods, nuts and anchors go by the rod's nominal size in inches:

>>> rod("3/8").load_kg, nut("3/8", 12).pull_out_kg, anchor("beam-clamp").load_kg("3/8")
(331.1, 453.6, 149.7)

The ratings are in ``data/strut.toml``, each with its source, and need validation (pending):
confirm them against the product bought and the code in force.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from itertools import pairwise

from .._frozen import read_only
from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import fmt, within
from ..units import ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m, lb_to_kg, lbf_to_n, psi_to_mpa

__all__ = ["G_N_PER_KG", "SupportError", "Profile", "Rod", "Nut", "AnchorType", "profiles",
           "profile", "rods", "rod", "nut", "anchors", "anchor", "anchor_for",
           "holes", "hole_factor",
           "lateral_factor", "sag_ratio_default", "modulus_mpa", "uniform_load_kg",
           "column_load_kg"]  # fmt: skip

G_N_PER_KG = 9.80665  # standard gravity


class SupportError(ICTDesignError):
    """A strut part, frame or load the library can't use."""


@dataclass(frozen=True, slots=True)
class Profile:
    """A strut channel: its size, weight, section about the axis it bends on under a downward
    load, and allowable bending moment (``moment_n_m``). ``double`` is two channels welded back
    to back, and ``weld_kg`` the most uniform load their welds take on one span. ``material`` is
    ``steel`` or ``fiberglass``, which doesn't conduct (``dielectric``)."""

    slug: str
    name: str
    height_mm: float
    width_mm: float
    thickness_mm: float
    gauge: int
    double: bool
    weight_kg_per_m: float
    inertia_mm4: float
    moment_n_m: float
    weld_kg: float | None
    material: str
    lateral_factors: tuple[float, ...]
    source: str

    @property
    def dielectric(self) -> bool:
        """Whether it doesn't conduct electricity."""
        return self.material != "steel"

    @property
    def modulus_mpa(self) -> float:
        """Its material's modulus of elasticity."""
        return modulus_mpa(self.material)


@dataclass(frozen=True, slots=True)
class Rod:
    """A threaded rod by nominal ``size``, with the tension it is rated for."""

    size: str
    name: str
    diameter_mm: float
    load_kg: float
    weight_kg_per_m: float
    threads_per_in: int
    source: str

    @property
    def thread(self) -> str:
        """Its thread, coarse as all-thread rod is unless asked for otherwise: ``3/8-16 UNC``.
        Its nuts and anchors must have the same."""
        return f"{self.size}-{self.threads_per_in} UNC"


@dataclass(frozen=True, slots=True)
class Nut:
    """A channel nut for a rod or bolt ``size`` in channel of one ``gauge``: the load that pulls
    it out of the channel's open side, and the load that slips it along the channel."""

    size: str
    gauge: int
    pull_out_kg: float
    slip_kg: float
    source: str


@dataclass(frozen=True, slots=True)
class AnchorType:
    """What holds a hanger or a member to the ``structure`` (``steel``, ``concrete`` or
    ``deck``), with its load for each rod size it takes. ``safety_factor`` is what its maker put
    in that load; None where the source doesn't say."""

    slug: str
    name: str
    structure: str
    loads_kg: tuple[tuple[str, float], ...]
    source: str
    safety_factor: float | None = None

    def load_kg(self, size: str) -> float:
        """Its rated tension with a rod of ``size``."""
        for s, kg in self.loads_kg:
            if s == size:
                return kg
        sizes = ", ".join(s for s, _ in self.loads_kg)
        raise SupportError(f"{self.name} has no rating for a {size} in rod: it takes {sizes}.")


def _find(kind: str, table: dict, slug):
    if slug not in table:
        raise SupportError(f"No {kind} {slug!r}: use one of {', '.join(map(str, table))}.")
    return table[slug]


@cache
@read_only
def profiles() -> dict[str, Profile]:
    """Every channel profile, by slug."""
    return {
        s: Profile(
            s, r["name"], round(in_to_mm(r["height_in"]), 1), round(in_to_mm(r["width_in"]), 1),
            round(in_to_mm(r["thickness_in"]), 2), r.get("gauge", 0), r["double"],
            round(lb_per_ft_to_kg_per_m(r["weight_lb_per_ft"]), 3),
            round(r["inertia_in4"] * in_to_mm(1) ** 4),
            round(lbf_to_n(r["moment_lb_in"]) * in_to_mm(1) / 1000, 1),
            round(lb_to_kg(r["weld_load_lb"]), 1) if "weld_load_lb" in r else None,
            r.get("material", "steel"), tuple(r["lateral_factors"]), r["source"],
        )
        for s, r in by_slug("strut", "profile").items()
    }  # fmt: skip


def profile(slug: str) -> Profile:
    """The channel profile with this slug, such as ``41x41-12ga`` or ``41x41-12ga-double``."""
    return _find("strut profile", profiles(), slug)


@cache
@read_only
def rods() -> dict[str, Rod]:
    """Every threaded rod, by nominal size."""
    return {
        s: Rod(s, r["name"], round(in_to_mm(r["diameter_in"]), 2),
               round(lb_to_kg(r["load_lb"]), 1),
               round(lb_to_kg(r["weight_lb_per_100ft"]) / ft_to_m(100), 3), r["threads_per_in"],
               r["source"])
        for s, r in by_slug("strut", "rod").items()
    }  # fmt: skip


def rod(size: str) -> Rod:
    """The threaded rod of a nominal size in inches, such as ``3/8``."""
    return _find("threaded rod", rods(), size)


@cache
def _nuts() -> dict[tuple[str, int], Nut]:
    return {
        (r["rod"], r["gauge"]): Nut(r["rod"], r["gauge"], round(lb_to_kg(r["pull_out_lb"]), 1),
                                    round(lb_to_kg(r["slip_lb"]), 1), r["source"])
        for r in by_slug("strut", "nut").values()
    }  # fmt: skip


def nut(size: str, gauge: int) -> Nut:
    """The channel nut for a rod or bolt size in channel of a gauge."""
    found = _nuts().get((size, gauge))
    if found is None:
        known = ", ".join(f"{s} in {g} gauge" for s, g in _nuts())
        raise SupportError(f"No channel nut rating for {size} in {gauge} gauge: use {known}.")
    return found


@cache
@read_only
def anchors() -> dict[str, AnchorType]:
    """Every anchor type, by slug."""
    return {
        s: AnchorType(s, r["name"], r["structure"],
                      tuple((d, round(lb_to_kg(lb), 1))
                            for d, lb in zip(r["rods"], r["loads_lb"], strict=True)),
                      r["source"], r.get("safety_factor"))
        for s, r in by_slug("strut", "anchor").items()
    }  # fmt: skip


def anchor(slug: str) -> AnchorType:
    """The anchor type with this slug, such as ``beam-clamp``."""
    return _find("anchor", anchors(), slug)


_USUAL = {"steel": "beam-clamp", "concrete": "spot-insert", "deck": "deck-insert"}


def anchor_for(structure: str = "") -> str:
    """The usual anchor for a rod that hangs from a structure: a clamp on the flange of a ``steel``
    beam, or an insert cast in ``concrete`` or in a metal ``deck``. Steel is assumed when nothing is
    said. An insert has to be there before the concrete is: for a slab that stands already, the
    structural engineer chooses the anchor.

    >>> anchor_for("concrete"), anchor_for()
    ('spot-insert', 'beam-clamp')
    """
    if structure and structure not in _USUAL:
        raise SupportError(f"No structure {structure!r}: use one of {', '.join(_USUAL)}.")
    return _USUAL[structure or "steel"]


def holes() -> dict[str, float]:
    """The share of a solid channel's load each hole pattern leaves, by slug."""
    return {s: r["factor"] for s, r in by_slug("strut", "hole").items()}


def hole_factor(hole: str) -> float:
    """The share of a solid channel's load a channel with this hole pattern carries."""
    return _find("hole pattern", holes(), hole)


def lateral_factor(p: str | Profile, unbraced_mm: float) -> float:
    """The share of its load a channel carries when it is not held sideways for
    ``unbraced_mm``, read between the published lengths; a longer length than the table's last
    is refused."""
    p = profile(p) if isinstance(p, str) else p
    spans = [in_to_mm(v) for v in by_slug("strut", "lateral")["unbraced-length"]["spans_in"]]
    spans = spans[: len(p.lateral_factors)]
    if unbraced_mm <= spans[0]:
        return p.lateral_factors[0]
    for (a, fa), (b, fb) in zip(
        zip(spans, p.lateral_factors, strict=True),
        zip(spans[1:], p.lateral_factors[1:], strict=True), strict=False,
    ):  # fmt: skip
        if within(unbraced_mm, b):
            return fa + (fb - fa) * (unbraced_mm - a) / (b - a)
    raise SupportError(f"{p.name}: no lateral bracing factor past {spans[-1]:.0f} mm. Brace it "
                       "sideways or shorten the span.")  # fmt: skip


def column_load_kg(p: str | Profile, height_mm: float) -> float:
    """The most a channel carries standing up, with its load on its open face, when it is not held
    sideways for ``height_mm``: read between the published heights, and the first one's load for a
    shorter post.

    >>> column_load_kg("41x41-12ga", 1000), column_load_kg("41x41-12ga", 2400)
    (1393.5, 768.4)

    Parameters
    ----------
    p
        The channel, or its slug. Only those in ``data/strut.toml``'s ``column`` rows are rated.
    height_mm
        The height it isn't held over. For a post whose top can sway, give twice its height.

    Returns
    -------
    float
        The load, in kilograms.
    """
    p = profile(p) if isinstance(p, str) else p
    row = _find("post rating for strut profile", by_slug("strut", "column"), p.slug)
    at = [(in_to_mm(h), lb_to_kg(lb))
          for h, lb in zip(row["heights_in"], row["loads_lb"], strict=True)]  # fmt: skip
    if height_mm <= at[0][0]:
        return round(at[0][1], 1)
    for (a, one), (b, two) in pairwise(at):
        if within(height_mm, b):
            return round(one + (two - one) * (height_mm - a) / (b - a), 1)
    raise SupportError(f"{p.name}: no rating as a post past "
                       f"{fmt(at[-1][0], 'height_mm', places=0)}.")  # fmt: skip


def sag_ratio_default() -> float:
    """The default limit on sag: the span over this number."""
    return by_slug("strut", "deflection")["span-over"]["ratio"]


def modulus_mpa(material: str = "steel") -> float:
    """A strut material's modulus of elasticity: ``steel`` or ``fiberglass``."""
    found = _find("strut material", by_slug("strut", "material"), material)
    return psi_to_mpa(found["modulus_psi"])


def uniform_load_kg(p: str | Profile, span_mm: float, *, hole: str = "solid",
                    unbraced_mm: float = 0.0,
                    sag_ratio: float | Callable[[], float] | None = sag_ratio_default,
                    ) -> float:  # fmt: skip
    """The most load, its own weight included, a simple span carries spread evenly.

    Parameters
    ----------
    p
        The channel, or its slug.
    span_mm
        The span between supports.
    hole
        The channel's hole pattern (``holes``).
    unbraced_mm
        The longest length not held sideways; 0 for a channel braced all along.
    sag_ratio
        The span over its largest sag, ``None`` for no limit; 240 when left out.

    Returns
    -------
    float
        The least of the loads for bending, the welds of a double channel, and sag.
    """
    p = profile(p) if isinstance(p, str) else p
    if span_mm <= 0:
        raise SupportError("A span must be more than 0 mm.")
    ratio = sag_ratio() if callable(sag_ratio) else sag_ratio
    share = hole_factor(hole) * (lateral_factor(p, unbraced_mm) if unbraced_mm else 1.0)
    loads = [8 * p.moment_n_m * 1000 * share / span_mm / G_N_PER_KG]
    if p.weld_kg is not None:
        loads.append(p.weld_kg)
    if ratio is not None:
        # 5 W L^3 / 384 E I = L / ratio
        loads.append(384 * p.modulus_mpa * p.inertia_mm4 / (5 * ratio * span_mm**2) / G_N_PER_KG)
    return round(min(loads), 1)
