"""Loading on poles and guys of aerial outside plant (#670, phase 2): the pull of the spans
strung to a pole, the wind across them, what its down guys take, and the moment left at the
pole's groundline against its class.

This is a **planning check, not a structural design**: it finds the poles and guys a design
should look at again, and the engineer of record decides (``DISCLAIMER``).

**What a pole carries.** Each placed span (``pathways.aerial.Span`` with ``heights_m``) that
ends at a pole pulls it toward the span's other end with its section's loaded tension
(``aerial.sag_tension`` under the loading case), at the span's attachment height; spans in a
straight line cancel, and a dead end or an angle leaves an unbalanced pull. The wind presses on
half of each span's iced bundle, at its height, and is taken in the direction of the
unbalanced pull (the worse case). A construction ``grade`` of ``data/pole_loading.toml``
multiplies the wind and the tension by its load factors.

**Guys** (``pathways.structures.Guy`` on ``Pole.guys``) take the unbalanced pull: one guy takes
what lies along its lead, two share it by their directions. A guy's tension is its horizontal
pull times its length over its lead, held to its strand's rated breaking strength times the
grade's guy strength factor, and to its anchor's rated holding strength when given. Guyed at
the attachment's height, the pull leaves no moment at the groundline.

**Groundline moment.** What is left, the unguyed pull and the wind times their heights, is set
against the pole's capacity: its ANSI O5.1 class load, applied 2 ft below its top, times its
height above grade less those 2 ft, times the grade's wood strength factor. Only wood poles have
class loads; a pole of another material is rated by its maker and not checked. Not counted:
wind on the pole itself, the guys' downward pull and buckling, and other owners' spans.

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Guy, Pole
>>> from ictdesign.spaces.site import Site
>>> from ictdesign.units import ft_to_m
>>> h = (ft_to_m(26), ft_to_m(26))
>>> site = Site("Campus", poles=[Pole(f"P-{i}", i * 45000, 0, length_m=ft_to_m(40))
...                              for i in range(3)])
>>> fiber = CableLine.of("fiber-osp", 1)
>>> site.pathways += [Span(f"S-{i}", ((i * 45000, 0), ((i + 1) * 45000, 0)), a=f"P-{i}",
...                        b=f"P-{i + 1}", cables=(fiber,), section="A", heights_m=h)
...                   for i in range(2)]
>>> [(x.pole, round(x.tension_n), round(x.ratio, 2)) for x in loads(site)]
[('P-0', 9480, 1.16), ('P-1', 0, 0.11), ('P-2', 9480, 1.16)]
>>> [p.kind for p in check(site)]
['pole-loading', 'pole-loading']
>>> for i, bearing in ((0, 180), (2, 0)):
...     site.poles[i].guys = (Guy(ft_to_m(26), ft_to_m(20), bearing, strand="10m"),)
>>> [(x.pole, round(x.residual_n), round(x.ratio, 2)) for x in loads(site)]
[('P-0', 0, 0.05), ('P-1', 0, 0.11), ('P-2', 0, 0.05)]
>>> [(g.pole, round(g.tension_n), round(g.allowed_n)) for g in guy_loads(site)]
[('P-0', 15548, 44838), ('P-2', 15548, 44838)]
>>> check(site)
[]
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS
from ..problems import Problem as BaseProblem
from ..units import ft_to_m, lbf_to_n

if TYPE_CHECKING:
    from ..spaces.site import Site
    from .aerial import Span
    from .structures import Guy, Pole

__all__ = ["DISCLAIMER", "PoleLoadingError", "Grade", "grade", "class_load_n",
           "capacity_n_m", "PoleLoad", "loads", "GuyLoad", "guy", "guy_loads", "Problem", "check",
           "SCHEDULE_HEADER", "schedule"]  # fmt: skip

DISCLAIMER = "Planning check, not a structural design: the engineer of record decides."
_LOAD_BELOW_TOP_M = ft_to_m(2)  # ANSI O5.1 applies the class load 2 ft below the top


class PoleLoadingError(ICTDesignError):
    """A pole loading row that is not there."""


@dataclass(frozen=True, slots=True)
class Grade:
    """A construction grade: load factors on the wind across the spans and on wire tension,
    and strength factors on a wood pole and on a guy."""

    slug: str
    label: str
    wind_factor: float
    tension_factor: float
    wood_strength_factor: float
    guy_strength_factor: float
    source: str


@cache
def _grades() -> dict[str, Grade]:
    return {r["slug"]: Grade(r["slug"], r["label"], r["wind_factor"], r["tension_factor"],
                             r["wood_strength_factor"], r["guy_strength_factor"], r["source"])
            for r in data.rows("pole_loading", "grade")}  # fmt: skip


def grade(slug: str = "grade-b") -> Grade:
    """A construction grade of ``data/pole_loading.toml``.

    Parameters
    ----------
    slug
        ``grade-b`` or ``grade-c``.

    Returns
    -------
    Grade
        The grade.

    Raises
    ------
    PoleLoadingError
        There is no such grade.
    """
    try:
        return _grades()[slug]
    except KeyError:
        raise PoleLoadingError(f"Unknown grade {slug!r}; one of {', '.join(_grades())}.") from None


@cache
def _class_loads() -> dict[str, tuple[float, str]]:
    return {r["pole_class"]: (lbf_to_n(r["load_lbf"]), r["source"])
            for r in data.rows("pole_loading", "class_load")}  # fmt: skip


def class_load_n(pole_class: str) -> float | None:
    """The horizontal load a wood pole class is rated for, 2 ft below its top.

    Parameters
    ----------
    pole_class
        An ANSI O5.1 class, ``H6`` to ``7``.

    Returns
    -------
    float or None
        The load, N; None for a class with no row.

    >>> round(class_load_n("4"))
    10676
    """
    row = _class_loads().get(pole_class)
    return row[0] if row else None


def capacity_n_m(pole: Pole, grade_slug: str = "grade-b") -> float | None:
    """A wood pole's groundline moment capacity: its class load times its height above grade
    less 2 ft, times the grade's wood strength factor.

    Parameters
    ----------
    pole
        The pole.
    grade_slug
        The construction grade.

    Returns
    -------
    float or None
        The capacity, N·m; None for a pole that is not wood or whose class has no load.
    """
    load = class_load_n(pole.pole_class) if pole.material == "wood" else None
    if load is None:
        return None
    return load * (pole.height_m - _LOAD_BELOW_TOP_M) * grade(grade_slug).wood_strength_factor


@dataclass(frozen=True, slots=True)
class PoleLoad:
    """What a pole carries: the unbalanced pull of its spans (``tension_n``, factored), what is
    left once its guys take theirs (``residual_n``), the wind across its spans (``wind_n``,
    factored), the groundline ``moment_n_m``, its ``capacity_n_m`` (None: not rated here) and
    their ``ratio`` (None likewise)."""

    pole: str
    spans: tuple[str, ...]
    tension_n: float
    residual_n: float
    wind_n: float
    moment_n_m: float
    capacity_n_m: float | None
    guyed: bool

    @property
    def ratio(self) -> float | None:
        """The moment over the capacity; more than 1 is overloaded."""
        return None if self.capacity_n_m is None else self.moment_n_m / self.capacity_n_m


@dataclass(frozen=True, slots=True)
class GuyLoad:
    """A guy's load: its ``tension_n`` (factored), what its strand allows
    (``allowed_n``: rated breaking strength times the guy strength factor) and its anchor's
    rated holding strength (``anchor_n``, None: not given)."""

    pole: str
    guy: str
    tension_n: float
    allowed_n: float
    anchor_n: float | None

    @property
    def ok(self) -> bool:
        """Whether the strand and the anchor hold it."""
        held = self.anchor_n is None or self.tension_n <= self.anchor_n + EPS
        return self.tension_n <= self.allowed_n + EPS and held


def _pulls(site: Site, case: str) -> dict[str, list[tuple[Span, float, tuple[float, float],
                                                          float, float]]]:  # fmt: skip
    """Each pole's placed spans: (span, tension N, unit vector toward the far end, height m,
    wind N on half the span), unfactored."""
    from .aerial import _worked, bundle, loading, sections

    c = loading(case)
    out: dict[str, list] = {p.tag: [] for p in site.poles}
    for group in sections(site).values():
        placed = [w for w in group if w.heights_m]
        if not placed:
            continue
        tension = _worked(group, case).loaded.tension_n
        b = bundle(group[0].strand, group[0].cables, bundle_mm=group[0].bundle_mm)
        wind_per_m = c.wind_pa * (b.diameter_mm + 2 * c.ice_mm) / 1000
        for w in placed:
            (ax, ay), (bx, by) = w.points
            d = math.dist(w.points[0], w.points[1])
            u = ((bx - ax) / d, (by - ay) / d)
            half = wind_per_m * w.length_m / 2
            if w.a in out:
                out[w.a].append((w, tension, u, w.heights_m[0], half))
            if w.b in out:
                out[w.b].append((w, tension, (-u[0], -u[1]), w.heights_m[1], half))
    return out


def _share(guys: tuple[Guy, ...], rx: float, ry: float) -> list[float]:
    """The horizontal pull each guy gives toward (rx, ry), the opposite of the spans' pull: one
    guy what lies along its lead, two by solving for both (falling back to one at a time if
    either would have to push)."""
    if not guys:
        return []
    if len(guys) == 2:
        (g1x, g1y), (g2x, g2y) = guys[0].direction, guys[1].direction
        det = g1x * g2y - g2x * g1y
        if abs(det) > EPS:
            h1 = (rx * g2y - ry * g2x) / det
            h2 = (g1x * ry - g1y * rx) / det
            if h1 >= -EPS and h2 >= -EPS:
                return [max(h1, 0.0), max(h2, 0.0)]
    out = []
    for g in guys:
        gx, gy = g.direction
        h = max(rx * gx + ry * gy, 0.0)
        out.append(h)
        rx, ry = rx - h * gx, ry - h * gy
    return out


def _work(site: Site, case: str, grade_slug: str) -> list[tuple[PoleLoad, list[GuyLoad]]]:
    from .aerial import strand

    g = grade(grade_slug)
    out = []
    pulls = _pulls(site, case)
    for pole in site.poles:
        items = pulls[pole.tag]
        if not items:
            continue
        fx = sum(t * u[0] for _w, t, u, _h, _wind in items) * g.tension_factor
        fy = sum(t * u[1] for _w, t, u, _h, _wind in items) * g.tension_factor
        mx = sum(t * u[0] * h for _w, t, u, h, _wind in items) * g.tension_factor
        my = sum(t * u[1] * h for _w, t, u, h, _wind in items) * g.tension_factor
        shares = _share(pole.guys, -fx, -fy)
        guys: list[GuyLoad] = []
        rx, ry = fx, fy
        for guy, hz in zip(pole.guys, shares, strict=True):
            gx, gy = guy.direction
            rx, ry = rx + hz * gx, ry + hz * gy
            mx, my = mx + hz * gx * guy.height_m, my + hz * gy * guy.height_m
            s = strand(guy.strand)
            guys.append(GuyLoad(pole.tag, guy.label or f"guy {len(guys) + 1}",
                                hz * guy.slope_factor, s.breaking_n * g.guy_strength_factor,
                                guy.anchor_n))  # fmt: skip
        wind = sum(x[4] for x in items) * g.wind_factor
        moment = math.hypot(mx, my) + sum(x[4] * x[3] for x in items) * g.wind_factor
        load = PoleLoad(pole.tag, tuple(dict.fromkeys(x[0].name for x in items)),
                        math.hypot(fx, fy), math.hypot(rx, ry), wind, moment,
                        capacity_n_m(pole, grade_slug), bool(pole.guys))  # fmt: skip
        out.append((load, guys))
    return out


def loads(site: Site, *, case: str = "heavy", grade_slug: str = "grade-b") -> list[PoleLoad]:
    """What each pole with placed spans carries, in the site's pole order.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case of ``data/aerial_loading.toml``.
    grade_slug
        The construction grade of ``data/pole_loading.toml``.

    Returns
    -------
    list[PoleLoad]
        A load per pole.
    """
    return [load for load, _guys in _work(site, case, grade_slug)]


def guy(
    site: Site,
    *,
    case: str = "heavy",
    grade_slug: str = "grade-b",
    over_ratio: float = 0.5,
    strand_slug: str = "6m",
) -> Site:
    """The site with a down guy on each unguyed pole whose groundline moment passes
    ``over_ratio`` of its class's capacity: at the height of its highest span, its lead as long
    as that height, pointing away from where its spans pull. A guyed pole is left as it is.
    Planning only, like ``check``: the engineer of record sizes the guys and anchors.

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with placed spans.
    case
        The loading case of ``data/aerial_loading.toml``.
    grade_slug
        The construction grade of ``data/pole_loading.toml``.
    over_ratio
        Guy a pole past this share of its capacity (0 guys every pole with any pull).
    strand_slug
        The guy's strand (``data/strand.toml``).

    Returns
    -------
    Site
        A copy of the site with the guys added.
    """
    import dataclasses

    from .structures import Guy

    pulls = _pulls(site, case)
    worked = {load.pole: load for load, _ in _work(site, case, grade_slug)}
    poles = []
    for pole in site.poles:
        load = worked.get(pole.tag)
        items = pulls.get(pole.tag, [])
        fx = sum(t * u[0] for _w, t, u, _h, _wind in items)
        fy = sum(t * u[1] for _w, t, u, _h, _wind in items)
        if (pole.guys or load is None or load.ratio is None or load.ratio <= over_ratio
                or math.hypot(fx, fy) <= 0):  # fmt: skip
            poles.append(pole)
            continue
        h = round(max(x[3] for x in items), 2)
        bearing = round(math.degrees(math.atan2(fy, -fx)) % 360, 1)  # away from the pull
        poles.append(dataclasses.replace(pole, guys=(Guy(h, h, bearing, strand=strand_slug,
                                                         label="down guy"),)))  # fmt: skip
    return dataclasses.replace(site, poles=poles)


def guy_loads(site: Site, *, case: str = "heavy", grade_slug: str = "grade-b") -> list[GuyLoad]:
    """What each guy of a pole with placed spans carries.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case.
    grade_slug
        The construction grade.

    Returns
    -------
    list[GuyLoad]
        A load per guy.
    """
    return [x for _load, guys in _work(site, case, grade_slug) for x in guys]


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a site's pole loading: its ``kind`` (``guy``, ``anchor``,
    ``pole-loading``), a ``message`` and the names it concerns (``refs``)."""


def check(site: Site, *, case: str = "heavy", grade_slug: str = "grade-b") -> list[Problem]:
    """The poles and guys to look at again: a guy whose strand or anchor is loaded past what
    it holds, a guy on an unknown strand, and a wood pole whose groundline moment passes its
    capacity. Every message ends with ``DISCLAIMER``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case.
    grade_slug
        The construction grade.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from .aerial import AerialError, strand

    out: list[Problem] = []
    for pole in site.poles:
        for i, guy in enumerate(pole.guys):
            try:
                strand(guy.strand)
            except AerialError as e:
                out.append(Problem("guy", f"Pole {pole.tag} guy {guy.label or i + 1}: {e}",
                                   (pole.tag,)))  # fmt: skip
    if out:
        return out
    g = grade(grade_slug)
    for load, guys in _work(site, case, grade_slug):
        for x in guys:
            if x.tension_n > x.allowed_n + EPS:
                out.append(Problem("guy", f"Pole {x.pole} {x.guy} pulls {x.tension_n / 1000:.1f} "
                                   f"kN; its strand allows {x.allowed_n / 1000:.1f} kN under "
                                   f"{g.label}. Use heavier strand, a longer lead or a "
                                   f"second guy. {DISCLAIMER}", (x.pole, x.guy),
                                   source=g.source))  # fmt: skip
            if x.anchor_n is not None and x.tension_n > x.anchor_n + EPS:
                out.append(Problem("anchor", f"Pole {x.pole} {x.guy} pulls "
                                   f"{x.tension_n / 1000:.1f} kN; its anchor holds "
                                   f"{x.anchor_n / 1000:.1f} kN. Use a larger anchor. "
                                   f"{DISCLAIMER}", (x.pole, x.guy)))  # fmt: skip
        if load.ratio is not None and load.ratio > 1 + EPS:
            pull = (f" with {load.residual_n / 1000:.1f} kN of unguyed pull"
                    if load.residual_n > EPS else "")  # fmt: skip
            out.append(Problem("pole-loading", f"Pole {load.pole} reaches "
                               f"{load.moment_n_m / 1000:.1f} kN·m at its groundline{pull}, "
                               f"{load.ratio:.0%} of its class's capacity under {g.label}. Guy "
                               f"it or use a stronger class. {DISCLAIMER}",
                               (load.pole, *load.spans), source=g.source))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Pole", "Spans", "Unbalanced pull (kN)", "Unguyed pull (kN)", "Wind (kN)",
                   "Groundline moment (kN·m)", "Capacity (kN·m)", "Of capacity (%)",
                   "Guyed")  # fmt: skip


def schedule(site: Site, *, case: str = "heavy", grade_slug: str = "grade-b") -> list[tuple]:
    """The pole loading schedule: a row for each pole with placed spans, with the columns of
    ``SCHEDULE_HEADER`` (factored loads; blank capacity for a pole not rated here).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    case
        The loading case.
    grade_slug
        The construction grade.

    Returns
    -------
    list[tuple]
        The rows.
    """
    rows = []
    for x in loads(site, case=case, grade_slug=grade_slug):
        cap = "" if x.capacity_n_m is None else f"{x.capacity_n_m / 1000:.1f}"
        pct = "" if x.ratio is None else f"{x.ratio * 100:.0f}"
        rows.append((x.pole, ", ".join(x.spans), f"{x.tension_n / 1000:.2f}",
                     f"{x.residual_n / 1000:.2f}", f"{x.wind_n / 1000:.2f}",
                     f"{x.moment_n_m / 1000:.1f}", cap, pct,
                     "yes" if x.guyed else "no"))  # fmt: skip
    return rows
