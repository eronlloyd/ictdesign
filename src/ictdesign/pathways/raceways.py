"""Fiber raceway: the closed plastic duct that carries patch cords over cabinets, sold as a kit of
sections, fittings and exits (#1081).

A ``spaces.floor.Pathway`` with a raceway ``product`` (``generic:raceway-12x4``, 12 in wide and 4 in
deep) is one. It is cut into sections and fittings, drawn, counted and written to IFC like a tray
(``pathways.components``), with a junction kit at every joint, and over each rack an *exit*: a hood
that clips over the side wall and lets cords down outside it, or a *downspout*, a section open at
the bottom. A pathway's ``fitted`` names the exit, such as ``side-exit-4`` or ``downspout``; the
smallest one made for its size is the default.

Raceways of different sizes join through adapters, and a tee or cross takes a smaller branch where
one is made: ``pathways.raceway_parts`` has the parts of each size and works out what is made where
raceways meet.

``size_for`` picks the raceway for a count of cords. Makers advise filling a new one to a quarter
of its section, and no more than half later:

>>> from ictdesign.cabling.cables import CableLine
>>> cords = [CableLine.custom(2.0, 1200, label="Duplex cord")]
>>> size_for(cords).name, round(fill_pct("generic:raceway-6x4", cords), 1)
('generic:raceway-6x4', 24.3)

An exit takes only so many cords, fewer of thick ones:

>>> exit_share("side-exit-2", [CableLine.custom(2.0, 175, label="Cord")])
0.5

A pathway's ``slack_at`` puts a section with spools in it at each of its points, to hold the
slack of cords in loops. The longest loop goes round all of a section's spools:

>>> slack_loop_m(5), slack_loop_m(3)
(2.72, 1.5)

From an exit, a flexible tube leads the cords down to the top of their rack (``exit_tubes``).

``check`` finds the fittings a design needs that no one makes in its size, such as a 90 degree
elbow 24 in wide, and with the cables' routes the exits that have too many cords.

The figures are in ``data/raceways.toml``, ``data/raceway_parts.toml`` and
``data/tray_accessories.toml``, facts from makers'
public documents that need validation. The working load of a size no maker gives is taken in
proportion to its section, which fits the sizes that are published.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import data
from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import EPS, fmt
from ..units import ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Sequence

    from ..cabling.cables import CableLine
    from ..spaces.floor import Layout, PlacedRack
    from .components import Component, Point3, Product
    from .routing import CablePlan, Problem
    from .tray import LoadInput

__all__ = ["RacewayError", "RacewaySize", "sizes", "size_of", "fill_pct", "size_for", "rating",
           "SlackSection", "slack_section", "slack_loop_m", "TubeFit", "tube_fit", "exit_tubes",
           "tube_od_mm", "tube_length_ft", "opening_mm", "usual_exit", "exit_share", "exit_for",
           "check"]  # fmt: skip

SPAN_M = ft_to_m(5.0)  # the span the published loads are for
_NAMES = {"bend": "flat elbow", "up": "elbow that turns up", "down": "elbow that turns down",
          "tee": "tee", "cross": "cross"}  # fmt: skip


class RacewayError(ICTDesignError):
    """Cords no raceway or exit takes, or a size that is not in the data."""


@dataclass(frozen=True, slots=True)
class RacewaySize:
    """One size of fiber raceway: its ``product``, inside ``width_mm`` and ``depth_mm``, the
    ``fittings`` makers sell in it (``bend-90``, ``up-45``, ``tee``, ``tee-6x4``, from
    ``pathways.raceway_parts``) and its working load over a 5 ft span (``load_kg_per_m``), where one
    is published."""

    slug: str
    product: str
    width_mm: float
    depth_mm: float
    fittings: tuple[str, ...]
    load_kg_per_m: float | None
    source: str


@cache
def sizes() -> tuple[RacewaySize, ...]:
    """Every size, from the smallest section to the largest.

    Returns
    -------
    tuple[RacewaySize, ...]
        The sizes.
    """
    from .components import product
    from .raceway_parts import fittings as made

    out = []
    for r in data.rows("raceways", "size"):
        p, load = product(r["product"]), r.get("load_lb_per_ft")
        out.append(RacewaySize(r["slug"], r["product"], p.width_mm, p.depth_mm,
                               made(r["slug"]),
                               None if load is None else lb_per_ft_to_kg_per_m(load),
                               r["source"]))  # fmt: skip
    return tuple(sorted(out, key=lambda s: s.width_mm * s.depth_mm))


def size_of(product: str) -> RacewaySize:
    """A raceway product's size.

    Parameters
    ----------
    product
        Its name, such as ``generic:raceway-12x4``.

    Returns
    -------
    RacewaySize
        The size.
    """
    found = next((s for s in sizes() if s.product == product), None)
    if found is None:
        raise RacewayError(f"“{product}” is not a fiber raceway; use one of "
                           f"{', '.join(s.product for s in sizes())}.")  # fmt: skip
    return found


def fill_pct(product: str, lines: Sequence[CableLine]) -> float:
    """How much of a raceway's section some cords take.

    Parameters
    ----------
    product
        The raceway.
    lines
        The cords.

    Returns
    -------
    float
        The share in percent.
    """
    s = size_of(product)
    return 100 * sum(line.area_total_mm2 for line in lines) / (s.width_mm * s.depth_mm)


@keywords("most_pct")
def size_for(lines: Sequence[CableLine], *, most_pct: float | None = None) -> Product:
    """The smallest raceway for some cords.

    Parameters
    ----------
    lines
        The cords.
    most_pct
        The most of its section they may take; when not given, what makers advise for a new one
        (``[fill]`` in ``data/raceways.toml``).

    Returns
    -------
    Product
        The raceway.
    """
    from .components import product

    limit = float(data.load("raceways")["fill"]["design_pct"]) if most_pct is None else most_pct
    for s in sizes():
        if fill_pct(s.product, lines) <= limit + EPS:
            return product(s.product)
    big = sizes()[-1]
    raise RacewayError(f"{sum(line.count for line in lines)} cords fill the largest raceway, "
                       f"{big.product}, to {fmt(fill_pct(big.product, lines), "pct", places=0)}, "
                       f"over {fmt(limit, 'pct', places=0)}. "
                       "Run two.")  # fmt: skip


def rating(width_mm: float, depth_mm: float, span_m: float) -> LoadInput:
    """A raceway's working load, for ``pathways.tray.calculate``: the published one for its size,
    else in proportion to its section.

    Parameters
    ----------
    width_mm
        Its inside width.
    depth_mm
        Its inside depth.
    span_m
        The distance between its supports.

    Returns
    -------
    LoadInput
        The rating.
    """
    from .tray import LoadInput

    given = [s for s in sizes() if s.load_kg_per_m is not None]
    same = _size_at(width_mm, depth_mm)
    if same is not None and same.load_kg_per_m is not None:
        load, basis = same.load_kg_per_m, "a maker's working load for this size at a 5 ft span"
    else:
        per_mm2 = min((s.load_kg_per_m or 0.0) / (s.width_mm * s.depth_mm) for s in given)
        load = per_mm2 * width_mm * depth_mm
        basis = "in proportion to its section, from the sizes makers rate at a 5 ft span"
    return LoadInput(span_m=span_m, rating_kg_per_m=load, rating_span_m=SPAN_M, rating_basis=basis)


def opening_mm(exit_slug: str, width_mm: float, depth_mm: float) -> tuple[float, float]:
    """An exit's opening on a size of raceway, along the raceway and across it.

    Parameters
    ----------
    exit_slug
        The exit, a slug of ``components.accessories``.
    width_mm
        The raceway's inside width.
    depth_mm
        Its inside depth.

    Returns
    -------
    tuple[float, float]
        The opening's two sides.
    """
    from .components import accessories

    row = accessories()[exit_slug]
    if "openings_in" in row:
        size = _size_at(width_mm, depth_mm)
        slug = size.slug if size is not None else ""
        by_size = {s: (a, b) for s, a, b in row["openings_in"]}
        long, across = by_size.get(slug, row["openings_in"][-1][1:])
    else:
        long = row["opening_in"]
        across = row.get("opening_out_in", long)
    return in_to_mm(long), in_to_mm(across)


@dataclass(frozen=True, slots=True)
class SlackSection:
    """A straight section of raceway with spools in it, to hold slack: the ``sizes`` it is made in,
    its length, and its spools' diameter and how far along it each is."""

    sizes: tuple[str, ...]
    length_mm: float
    spool_mm: float
    spools_mm: tuple[float, ...]
    source: str


@cache
def slack_section() -> SlackSection:
    """The section that holds slack, from ``data/raceways.toml``.

    Returns
    -------
    SlackSection
        The section.
    """
    row = data.load("raceways")["slack"]
    long, pitch = round(ft_to_m(row["section_ft"]) * 1000, 1), float(row["pitch_mm"])
    n = round(long / pitch) - 1  # one pitch clear at each end, as drawn
    first = (long - (n - 1) * pitch) / 2
    return SlackSection(
        tuple(row["sizes"]),
        long,
        float(row["spool_mm"]),
        tuple(round(first + i * pitch, 1) for i in range(n)),
        row["source"],
    )


def slack_loop_m(spools: int) -> float:
    """How much cord one loop round the spools of a slack section takes up.

    Parameters
    ----------
    spools
        How many spools in a row it goes round, from one to all of a section's.

    Returns
    -------
    float
        The length, in m, where the cord lies on the spools.
    """
    made = slack_section()
    if not 1 <= spools <= len(made.spools_mm):
        raise RacewayError(f"A slack section has {len(made.spools_mm)} spools: go round 1 to "
                           f"{len(made.spools_mm)} of them.")  # fmt: skip
    apart = made.spools_mm[spools - 1] - made.spools_mm[0]
    return round((2 * apart + math.pi * made.spool_mm) / 1000, 2)


@dataclass(frozen=True, slots=True)
class TubeFit:
    """How many flexible tubes an exit's opening takes: the opening's size and the count."""

    slug: str
    tubes: int
    source: str


def tube_fit(exit_slug: str, width_mm: float, depth_mm: float) -> TubeFit | None:
    """The tubes that fit an exit on a size of raceway.

    Parameters
    ----------
    exit_slug
        The exit, a slug of ``components.accessories``.
    width_mm
        The raceway's inside width.
    depth_mm
        Its inside depth.

    Returns
    -------
    TubeFit | None
        None for one that takes none: a flare or an elbow, or an opening wider than tubes fit.
    """
    from .components import accessories

    if accessories()[exit_slug]["on"] != "drops":
        return None
    opening = opening_mm(exit_slug, width_mm, depth_mm)
    return next((TubeFit(r["slug"], r["tubes"], r["source"])
                 for r in data.rows("raceways", "tube_fit")
                 if all(abs(in_to_mm(v) - o) < 1
                        for v, o in zip(r["opening_in"], opening, strict=True))), None)  # fmt: skip


TUBE_INSET_MM = 60.0  # how far in from a rack's edge a tube enters its top, as our default


def exit_tubes(c: Component, rack: PlacedRack) -> tuple[tuple[Point3, ...], ...]:
    """The way of each tube from an exit down to the top of its rack: straight down where the rack
    is under it, or else in an easy S to the nearest place on it.

    Parameters
    ----------
    c
        The exit, a ``waterfall`` of a fiber raceway.
    rack
        The rack it serves.

    Returns
    -------
    tuple[tuple[tuple[float, float, float], ...], ...]
        The points of each tube, from the exit; none where the exit takes no tube, or the rack's
        top is not below it.
    """
    from ..spaces.hall import top_mm

    size = c.product.width_mm, c.product.depth_mm
    if not c.fitted or (fit := tube_fit(c.fitted[0], *size)) is None:
        return ()
    long, across = opening_mm(c.fitted[0], *size)
    (x, y, z), (nx, ny) = c.points[0], c.arms[0]
    mid = 0.0 if c.fitted[0] == "downspout" else across / 2
    high, low = z - across, top_mm(rack)
    if high - low <= EPS:
        return ()
    x0, y0, x1, y1 = rack.box_mm
    dx, dy = min(TUBE_INSET_MM, (x1 - x0) / 2), min(TUBE_INSET_MM, (y1 - y0) / 2)
    out = []
    for i in range(fit.tubes):
        off = ((i + 0.5) / fit.tubes - 0.5) * long
        ax, ay = x + nx * mid - ny * off, y + ny * mid + nx * off
        bx, by = min(max(ax, x0 + dx), x1 - dx), min(max(ay, y0 + dy), y1 - dy)
        n = 1 if math.dist((ax, ay), (bx, by)) < 1 else 12
        eased = [(1 - math.cos(math.pi * k / n)) / 2 for k in range(n + 1)]
        out.append(tuple((round(ax + (bx - ax) * f, 1), round(ay + (by - ay) * f, 1),
                          round(high + (low - high) * k / n, 1))
                         for k, f in enumerate(eased)))  # fmt: skip
    return tuple(out)


def tube_od_mm() -> float:
    """The outside diameter of the tube an exit takes.

    Returns
    -------
    float
        The diameter, in mm.
    """
    return in_to_mm(data.load("raceways")["tube"]["od_in"])


def tube_length_ft(length_mm: float) -> int:
    """The length of tube to buy for a way from an exit to its rack: the shortest sold that reaches.

    Parameters
    ----------
    length_mm
        The length of the way.

    Returns
    -------
    int
        The length, in ft, as makers sell it.

    Examples
    --------
    >>> tube_length_ft(600), tube_length_ft(1600)
    (5, 10)
    """
    sold: list[int] = data.load("raceways")["tube"]["lengths_ft"]
    fits = next((ft for ft in sold if ft_to_m(ft) * 1000 + EPS >= length_mm), None)
    if fits is None:
        raise RacewayError(f"No tube is sold as long as {fmt(length_mm / 1000, 'm')}.")
    return fits


def usual_exit(width_mm: float, depth_mm: float) -> str:
    """The exit a raceway has where its pathway names none: the smallest that is made for it.

    Parameters
    ----------
    width_mm
        Its inside width.
    depth_mm
        Its inside depth.

    Returns
    -------
    str
        The exit's slug.
    """
    size = _size_at(width_mm, depth_mm)
    if size is None or size.slug in _all_exits()["side-exit-2"]["sizes"]:
        return "side-exit-2"
    return next(k for k, r in _all_exits().items() if size.slug in r["sizes"])


def _size_at(width_mm: float, depth_mm: float) -> RacewaySize | None:
    return next((s for s in sizes() if abs(s.width_mm - width_mm) < 1
                 and abs(s.depth_mm - depth_mm) < 1), None)  # fmt: skip


def _all_exits() -> dict[str, dict[str, Any]]:
    from .components import accessories

    return {k: r for k, r in accessories().items() if r["on"] == "drops" and "sizes" in r}


def _exits(size: str = "") -> dict[str, dict[str, Any]]:
    """The exits with a published count of cords, and only those made for ``size``."""
    return {k: r for k, r in _all_exits().items()
            if "cords" in r and (not size or size in r["sizes"])}  # fmt: skip


def exit_share(exit_slug: str, lines: Sequence[CableLine]) -> float:
    """How much of what an exit takes some cords use: 1.0 is a full one. A cord counts by the
    maker's figure for its size or the next one up, and one thicker than any it lists by its area.

    Parameters
    ----------
    exit_slug
        ``side-exit-2`` or ``side-exit-4``.
    lines
        The cords.

    Returns
    -------
    float
        The share.
    """
    known = _exits()
    if exit_slug not in known:
        raise RacewayError(f"“{exit_slug}” is not an exit; use one of {', '.join(known)}.")
    table = sorted((float(od), float(n)) for od, n in known[exit_slug]["cords"])
    share = 0.0
    for line in lines:
        fits = next((n for od, n in table if line.od_mm <= od + EPS), None)
        if fits is None:
            od, n = table[-1]
            fits = n * (od / line.od_mm) ** 2
        share += line.count / fits
    return share


@keywords("product")
def exit_for(lines: Sequence[CableLine], *, product: str = "") -> tuple[str, int]:
    """The exit, and how many of it, for the cords of one rack: the smallest that takes them all,
    or as many of the largest as they need. Only the exits makers give a count of cords for.

    Parameters
    ----------
    lines
        The cords.
    product
        The raceway, for only the exits made in its size.

    Returns
    -------
    tuple[str, int]
        The exit's slug and the count.
    """
    size = size_of(product).slug if product else ""
    slugs = sorted(_exits(size), key=lambda k: _exits()[k]["opening_in"])
    if not slugs:
        raise RacewayError(f"No maker says how many cords an exit of {product} takes.")
    for slug in slugs:
        if exit_share(slug, lines) <= 1 + EPS:
            return slug, 1
    share = exit_share(slugs[-1], lines)
    return slugs[-1], int(-(-(share - EPS) // 1))


def _fitting(c: Component) -> str:
    """The fitting a component is, as ``RacewaySize.fittings`` names it, or "" for another piece."""
    from .raceway_parts import piece

    if c.kind in ("tee", "cross", "reducer", "vertical-tee", "bend"):
        return piece(c)
    way = {"vertical-outside-bend": "down", "vertical-inside-bend": "up"}.get(c.kind)
    return f"{way}-{90 if c.angle_deg is None else round(c.angle_deg)}" if way else ""


def _named(need: str) -> str:
    """A fitting in words: ``tee-6x4`` is “a tee with a 6 x 4 in branch”."""
    if need == "vertical-tee":
        return "a vertical tee"
    kind, _, rest = need.partition("-")
    if rest.isdigit():
        return f"a {rest} degree {_NAMES[kind]}"
    if kind == "reducer":
        small, _, side = rest.partition("-")
        to = {"": "an adapter to", "dual": "an adapter to two"}.get(side, f"a {side} adapter to")
        return f"{to} {small.replace('x', ' x ')} in"
    return f"a {_NAMES[kind]}" + (f" with a {rest.replace('x', ' x ')} in branch" if rest else "")


@keywords("maker")
def _no_slack(layout: Layout, parts: Sequence[Component], maker: str, whose: str) -> list[Problem]:
    """The slack sections a layout asks for that no one makes, or that there is no room for."""
    from .components import along, carrier_of
    from .raceway_parts import part
    from .routing import Problem

    made, out = slack_section(), []
    for w in layout.pathways:
        prod = carrier_of(w)[1]
        if not w.slack_at or prod.carrier != "raceway":
            continue
        size = _size_at(prod.width_mm, prod.depth_mm)
        if size is None or part(f"{size.slug}-slack-section", maker) is None:
            out.append(Problem("raceway-slack", f"{w.name} has a section for slack, which is "
                               f"{whose} for {prod.name}: it is made in "
                               f"{' and '.join(made.sizes)} in.",
                               (w.name,), "error", made.source))  # fmt: skip
        there = [c for c in parts if c.spools and c.pathway == w.name]
        free = list(there)
        for p in w.slack_at:
            on = next(
                (c for c in free if along(c.points[0][:2], c.points[1][:2], p) is not None), None
            )
            if on is None and len(there) >= len(w.slack_at):
                continue  # moved along to make room
            if on is None:
                out.append(Problem("raceway-slack", f"There is no room on {w.name} for a slack "
                                   f"section of {fmt(made.length_mm / 1000, 'm')} at ({p[0]:g}, "
                                   f"{p[1]:g}): put it on a longer straight run.", (w.name,),
                                   "error", made.source, p))  # fmt: skip
            else:
                free.remove(on)
    return out


def check(layout: Layout, plan: CablePlan | None = None, *, maker: str = "") -> list[Problem]:
    """What is wrong with a layout's fiber raceways: a size, a fitting or an exit no one makes, and,
    with the cables' routes, an exit with more cords than it takes. Its fill and load are among the
    plan's own problems, and its supports in ``components.check_supports``.

    Parameters
    ----------
    layout
        The layout.
    plan
        The cables routed through it (``pathways.routing.route_cables``).
    maker
        A maker of ``raceway_parts.makers``, to find what that one does not make; when not given,
        what neither does.

    Returns
    -------
    list[Problem]
        The problems, of kinds ``raceway-size``, ``raceway-fitting``, ``raceway-slack`` (a slack
        section no one makes in that size, or with no room for it) and ``raceway-exit``.
    """
    from .components import accessories, carrier_of, components
    from .raceway_parts import cut_in, fittings, makers, part
    from .raceway_parts import parts as sold
    from .routing import Problem

    has = {p.size for p in sold(maker)}
    whose = next((f"not made by {m.name}" for m in makers() if m.slug == maker), "not made")
    out: list[Problem] = []
    out += [Problem("raceway-slack", f"{w.name} is not a fiber raceway, so it has no section for "
                    "slack.", (w.name,), "error")
            for w in layout.pathways if w.slack_at and carrier_of(w)[0] != "raceway"]  # fmt: skip
    if not any(carrier_of(w)[0] == "raceway" for w in layout.pathways):
        return out
    parts = [c for c in components(layout) if c.carrier == "raceway"]
    out += _no_slack(layout, parts, maker, whose)
    unmade: set[str] = set()
    for c in parts:
        size, need = _size_at(c.product.width_mm, c.product.depth_mm), _fitting(c)
        if size is None and c.pathway not in unmade:
            unmade.add(c.pathway)
            wide, deep = (fmt(v, "mm", places=0, unit=False)
                          for v in (c.product.width_mm, c.product.depth_mm))  # fmt: skip
            out.append(Problem("raceway-size", f"{c.pathway} is {wide} mm wide and {deep} mm deep, "
                               "a size fiber raceway is not made in: use one of "
                               f"{', '.join(s.product for s in sizes())}.",
                               (c.pathway,), "error"))  # fmt: skip
        if size is None:
            continue
        spot = (round(c.points[0][0], 1), round(c.points[0][1], 1))
        if size.slug not in has:
            if c.kind == "segment" and c.pathway not in unmade:
                unmade.add(c.pathway)
                out.append(Problem("raceway-size", f"{c.pathway} is {size.product}, which is "
                                   f"{whose}.", (c.pathway,), "error", size.source))  # fmt: skip
            continue
        if c.kind == "waterfall" and c.fitted[0] in _all_exits():
            slug = c.fitted[0]
            if part(f"{size.slug}-{slug}", maker) is None:
                fits = [k for k in _all_exits() if part(f"{size.slug}-{k}", maker)]
                label = _all_exits()[slug]["label"]
                out.append(Problem("raceway-fitting", f"{c.pathway} has a {label[0].lower()}"
                                   f"{label[1:]} over {c.mount.removeprefix('rack:')}, which is "
                                   f"{whose} for {size.product}: use {' or '.join(fits)}.",
                                   (c.key,), "error", size.source, spot))  # fmt: skip
            continue
        end = c.fitted[0] if c.kind == "waterfall" and c.fitted else c.kind
        if end in ("trumpet-flare", "end-elbow"):
            takes = ["trumpet-flare"] + ["vertical-outside-bend-90"] * (end == "end-elbow")
            if any(part(f"{size.slug}-{k}", maker) is None for k in takes):
                label = accessories()[end]["label"]
                out.append(Problem("raceway-fitting", f"{c.pathway} ends in a {label[0].lower()}"
                                   f"{label[1:]}, which is {whose} for {size.product}.",
                                   (c.key,), "error", size.source, spot))  # fmt: skip
            continue
        if need.startswith("cut-in-tee-"):
            branch = need.removeprefix("cut-in-tee-")
            if cut_in(size.slug, branch, maker) is None:
                out.append(Problem("raceway-fitting", f"{c.pathway} takes a cut-in tee with a "
                                   f"{branch.replace('x', ' x ')} in branch, which is {whose} for "
                                   f"{size.product}: use a tee.",
                                   (c.key,), "error", size.source, spot))  # fmt: skip
            continue
        kind, _, turn = need.partition("-")
        known = part(f"{size.slug}-{need}", maker) if kind == "reducer" else (
            need in (sized := fittings(size.slug, maker)))  # fmt: skip
        if not need or known:
            continue
        two = kind in ("bend", "up", "down") and turn == "90" and f"{kind}-45" in sized
        met = [name for name in dict.fromkeys(c.pathways) if name != c.pathway]
        where = f"{c.pathway}, where it meets {' and '.join(met)}," if met else c.pathway
        out.append(Problem("raceway-fitting", f"{where} needs {_named(need)}, which is {whose} "
                           f"for {size.product}: "
                           + ("turn in two 45 degree elbows." if two else "change the route."),
                           (c.key,), "error", size.source, spot))  # fmt: skip
    if plan is None:
        return out
    through: dict[str, list[CableLine]] = {}
    for rc in plan.cables:
        for key in rc.waterfalls:
            through.setdefault(key, []).append(rc.cable.line)
    for c in parts:
        lines = through.get(c.key)
        if c.kind != "waterfall" or not lines or c.fitted[0] not in _exits():
            continue
        share = exit_share(c.fitted[0], lines)
        if share <= 1 + EPS:
            continue
        size = _size_at(c.product.width_mm, c.product.depth_mm)
        slug, n = exit_for(lines, product=size.product if size else "")
        opening = fmt(in_to_mm(_exits()[c.fitted[0]]["opening_in"]), "mm", places=0)
        out.append(Problem("raceway-exit", f"{sum(line.count for line in lines)} cords leave "
                           f"{c.pathway} for {c.mount.removeprefix('rack:')} by one exit of "
                           f"{opening}, {share:.1f} times what it takes: use {n} of {slug}.",
                           (c.key,), "error", _exits()[c.fitted[0]]["source"],
                           (round(c.points[0][0], 1), round(c.points[0][1], 1))))  # fmt: skip
    return out
