"""Wall arms, center hangers and raceway brackets, by what each holds at the tray's width (#1084).

An overhead pathway hangs from trapezes unless its ``held_by`` names another support: an arm from
the wall it runs along, or one rod through its middle, which leaves both sides open to lay cable in:

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> room = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3600))
>>> room.pathways.append(Pathway("T1", ((500, 200), (5500, 200)), elevation_mm=2600,
...                              product="generic:ladder-12x4", held_by="wall-arm"))
>>> from ictdesign.pathways.components import components
>>> [c.mount for c in components(room) if c.kind == "support"]
['wall-arm', 'wall-arm', 'wall-arm']

``check`` puts the load on them, each tray at its full rated load unless a cable plan is given:

>>> check(room)
[]

``choose`` is the lightest wall arm that holds a tray, and ``spacing_m`` how far apart it may be:

>>> choose("wall", 300, 200).slug, choose("wall", 600, 200).slug
('wall-arm', 'wall-arm-heavy')
>>> round(spacing_m("wall-arm", 300, 150), 2)
1.94

Fiber raceway has brackets of its own: ``rod-bracket`` on one rod beside it, ``c-bracket`` and
``c-bracket-low`` on one rod over it, ``ladder-rack-bracket``, which holds it on the cable runway
under it, and ``post-bracket`` on a raised floor's pedestals (``pathways.underfloor.on_posts``).
Their maker publishes no load for them, so ``check`` says what each carries and leaves the rest to
you.

Trays have more: ``wire-rope``, a strut on two wire ropes; ``basket-c-bracket``, which leaves one
side of a basket tray open; ``cabinet-top``, clips on the cabinets a basket tray lies on;
``post-clamp`` on a raised floor's pedestals; and ``roof-base`` and ``roof-base-high``, which stand
on a roof, the layout's floor:

>>> spacing_m("wire-rope", 300, 75) < spacing_m("roof-base-high", 300, 75)
True
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

from .. import data
from ..precision import EPS, PARALLEL, fmt
from ..supports.strut import anchor as anchor_of
from ..supports.strut import rod
from ..units import ft_to_m, in_to_mm, lb_to_kg

if TYPE_CHECKING:
    from ..parts.assembly import Line
    from ..spaces.floor import Layout, Pathway
    from .components import Component
    from .routing import CablePlan, Problem

__all__ = ["SupportSize", "TraySupport", "supports", "support", "size_for", "choose",
           "spacing_m", "wall_beside", "runway_under", "cabinet_under", "reach", "rod_at",
           "rods_at", "lines", "check"]  # fmt: skip

_WIDTH_SLACK_MM = 10.0  # a tray sold as 300 mm is a 12 in one, 305 mm
Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class SupportSize:
    """One size of a support: the widest tray it takes, its arm's or strut's length, what it holds
    spread over the tray's width (None where no load is published), and how far down the wall its
    brace reaches (0 for none). For a bracket on a rod, ``rod_mm`` is how far the rod is from the
    middle of the tray, ``rod_end_mm`` from it to the bracket's end, and ``rod`` its size, or the
    wire rope's. ``high_mm`` is how far over the tray's bottom a C-bracket's rod ends, how far a
    plate on a ladder rack or a base on a roof lifts the tray, or the most a cabinet's clips may."""

    tray_mm: float
    arm_mm: float
    load_kg: float | None
    brace_mm: float = 0.0
    rod_mm: float = 0.0
    rod_end_mm: float = 0.0
    high_mm: float = 0.0
    rod: str = "1/2"


@dataclass(frozen=True, slots=True)
class TraySupport:
    """A support from ``data/tray_supports.toml``: how it is fixed (``mount``: ``wall``,
    ``center``, ``trapeze``, ``rod`` for one rod beside the tray, ``c`` for one over it,
    ``runway`` for the ladder rack under it, ``post`` for a raised floor's pedestals, ``rope`` for
    two wire ropes, ``cabinet`` for the cabinet under it, or ``roof`` for a base on a roof),
    the ``carriers`` it takes, its ``sizes`` from the narrowest, the ``safety_factor`` its loads
    have already, for a center hanger the most of its load on one side (``heavier_side_pct``), the
    furthest two may be apart (``most_span_m``) and the narrowest tray it takes (``least_mm``)."""

    slug: str
    name: str
    mount: str
    carriers: tuple[str, ...]
    sizes: tuple[SupportSize, ...]
    safety_factor: float
    source: str
    heavier_side_pct: float | None = None
    most_span_m: float | None = None
    least_mm: float = 0.0


@cache
def _rows() -> dict[str, TraySupport]:
    return {row["slug"]: _support(row) for row in data.load("tray_supports")["support"]}


def _support(row: dict[str, Any]) -> TraySupport:
    sizes = tuple(SupportSize(in_to_mm(s["tray_in"]), in_to_mm(s["arm_in"]),
                              lb_to_kg(s["load_lb"]) if "load_lb" in s else None,
                              in_to_mm(s.get("brace_in", 0)), in_to_mm(s.get("rod_in", 0)),
                              in_to_mm(s.get("rod_end_in", 0)), in_to_mm(s.get("high_in", 0)),
                              s.get("rod", "1/2"))
                  for s in row["size"])  # fmt: skip
    span = row.get("most_span_ft")
    return TraySupport(row["slug"], row["name"], row["mount"], tuple(row["carriers"]), sizes,
                       row["safety_factor"], row["source"], row.get("heavier_side_pct"),
                       None if span is None else ft_to_m(span),
                       in_to_mm(row.get("least_tray_in", 0)))  # fmt: skip


def supports() -> tuple[TraySupport, ...]:
    """Every support in ``data/tray_supports.toml``."""
    return tuple(_rows().values())


def support(slug: str) -> TraySupport:
    """One support by its slug.

    Raises
    ------
    ComponentError
        There is none with that slug.
    """
    from .components import ComponentError

    if slug not in _rows():
        raise ComponentError(f"No tray support {slug!r}: use one of {', '.join(_rows())}.")
    return _rows()[slug]


def size_for(kind: TraySupport, width_mm: float, gap_mm: float = 0.0) -> SupportSize | None:
    """The smallest size of a support for a tray.

    Parameters
    ----------
    kind
        The support.
    width_mm
        The tray's width.
    gap_mm
        For an arm, from the wall or the post to the near side of the tray, which the arm has to
        reach past.

    Returns
    -------
    SupportSize | None
        None when it is not made wide or long enough, or not for a tray so narrow.
    """
    if width_mm + _WIDTH_SLACK_MM < kind.least_mm:
        return None
    need = gap_mm + width_mm if kind.mount in ("wall", "post") else 0.0
    return next((s for s in kind.sizes if s.tray_mm + _WIDTH_SLACK_MM >= width_mm
                 and s.arm_mm + EPS >= need), None)  # fmt: skip


def choose(mount: str, width_mm: float, load_kg: float, gap_mm: float = 0.0) -> TraySupport:
    """The lightest support of a kind that holds a load.

    Parameters
    ----------
    mount
        ``wall`` or ``center``.
    width_mm
        The tray's width.
    load_kg
        What one support carries.
    gap_mm
        As for ``size_for``.

    Returns
    -------
    TraySupport
        The first in the order of the data, which goes from light to heavy. One with no published
        load is never chosen.

    Raises
    ------
    ComponentError
        None holds it.
    """
    from .components import ComponentError

    for kind in supports():
        size = size_for(kind, width_mm, gap_mm) if kind.mount == mount else None
        if size is None or size.load_kg is None:
            continue
        if size.load_kg + EPS >= load_kg:
            return kind
    raise ComponentError(f"No {mount} support holds {fmt(load_kg, 'kg', places=0)} of tray "
                         f"{fmt(width_mm, 'mm', places=0)} wide: put supports closer, or use "
                         "trapezes.")  # fmt: skip


def spacing_m(slug: str, width_mm: float, kg_per_m: float, gap_mm: float = 0.0) -> float:
    """How far apart a support may be under a tray, by what it holds, or where no load is published
    by the span its tray is rated at. The tray's own span may be less
    (``components.Product.span_m``).

    Parameters
    ----------
    slug
        The support.
    width_mm
        The tray's width.
    kg_per_m
        The weight of the tray and what is in it.
    gap_mm
        As for ``size_for``.

    Raises
    ------
    ComponentError
        No such support, it is not made in that size, or the tray weighs nothing.
    """
    from .components import ComponentError

    kind = support(slug)
    size = size_for(kind, width_mm, gap_mm)
    if size is None:
        raise ComponentError(f"{kind.name} is not made for a tray "
                             f"{fmt(width_mm, 'mm', places=0)} wide.")  # fmt: skip
    if kg_per_m <= 0:
        raise ComponentError("The weight of the tray must be more than nothing.")
    held_m = math.inf if size.load_kg is None else size.load_kg / kg_per_m
    return min(held_m, kind.most_span_m or math.inf)


def wall_beside(layout: Layout, at: Point, along: Point) -> tuple[Point, float] | None:
    """The nearest wall that runs along a tray, square to a place on it.

    Parameters
    ----------
    layout
        The layout. Its walls are the edges of its floor and rooms, and the keepouts of kind
        ``wall``.
    at
        A point on the tray's centerline.
    along
        The way the tray runs, a unit vector.

    Returns
    -------
    tuple[Point, float] | None
        The way to the wall, a unit vector, and how far it is; None where none runs beside it.
    """
    outlines = [layout.floor.outline, *(s.outline for s in layout.spaces),
                *(k.outline for k in layout.floor.keepouts if k.kind == "wall")]  # fmt: skip
    best: tuple[Point, float] | None = None
    ux, uy = along
    for outline in outlines:
        for (ax, ay), (bx, by) in pairwise((*outline, outline[0])):
            length = math.hypot(bx - ax, by - ay)
            if length <= EPS or abs(ux * (by - ay) - uy * (bx - ax)) > PARALLEL * length:
                continue
            ends = sorted((x - at[0]) * ux + (y - at[1]) * uy for x, y in ((ax, ay), (bx, by)))
            off = -(ax - at[0]) * uy + (ay - at[1]) * ux
            if (ends[0] <= EPS and ends[1] >= -EPS and abs(off) > EPS
                    and (best is None or abs(off) < best[1] - EPS)):  # fmt: skip
                side = math.copysign(1.0, off)
                best = (-uy * side, ux * side), abs(off)
    return best


def reach(c: Component) -> tuple[SupportSize, Point, Point]:
    """The size of a support component that is not a trapeze or a stand, and the ends of its arm,
    strut or plate in plan: an arm's at the wall or post and at its tip, a bracket's at its rod
    and past the tray, and any other's either side of the tray's middle."""
    kind = support(c.mount)
    (x0, y0), (x1, y1) = c.points[0][:2], c.points[1][:2]
    arm = kind.mount in ("wall", "post")
    size = size_for(kind, c.width_mm, _gap(c) if arm else 0.0) or kind.sizes[-1]
    if arm:
        far = math.dist((x0, y0), (x1, y1))
        nx, ny = (x0 - x1) / far, (y0 - y1) / far
        return size, (x1, y1), (x1 + nx * size.arm_mm, y1 + ny * size.arm_mm)
    ux, uy = c.arms[0]
    if kind.mount == "rod":
        near = size.rod_mm + size.rod_end_mm
        far = near - size.arm_mm
        return size, (x0 + uy * near, y0 - ux * near), (x0 + uy * far, y0 - ux * far)
    h = size.arm_mm / 2
    return size, (x0 - uy * h, y0 + ux * h), (x0 + uy * h, y0 - ux * h)


def rod_at(c: Component) -> tuple[Point, float] | None:
    """Where the one rod of a support is in plan, and how high its lower end is.

    Parameters
    ----------
    c
        A support component.

    Returns
    -------
    tuple[Point, float] | None
        None for a support that hangs from no rod of its own, or from two.
    """
    if c.mount not in _rows() or support(c.mount).mount not in ("center", "rod", "c"):
        return None
    (x, y, top), (_, _, z) = c.points
    size, _, _ = reach(c)
    ux, uy = c.arms[0]
    low = z + size.high_mm
    if top - low <= EPS:
        return None
    return (x + uy * size.rod_mm, y - ux * size.rod_mm), low


def runway_under(layout: Layout, w: Pathway, at: Point) -> tuple[Pathway, float] | None:
    """The ladder rack (cable runway) under a place on a pathway.

    Parameters
    ----------
    layout
        The layout.
    w
        The pathway.
    at
        A point on its centerline.

    Returns
    -------
    tuple[Pathway, float] | None
        The highest one under it there, and how far the pathway's bottom is over its top, in mm.
    """
    from .components import _foot, carrier_of

    found = []
    for o in layout.pathways:
        if o is w or o.kind != w.kind or carrier_of(o)[0] != "runway":
            continue
        gap = w.elevation_mm - o.elevation_mm - carrier_of(o)[1].depth_mm
        half = carrier_of(o)[1].outer_mm / 2
        over = any(math.dist(at, _foot(at, a, b)) <= half for a, b in pairwise(o.points))
        if over and gap >= -EPS:
            found.append((o, gap))
    return min(found, key=lambda got: got[1], default=None)


def rods_at(c: Component) -> list[tuple[Point, float]]:
    """As ``rod_at``, for a support on one rod or on two wire ropes: where each is, and how high
    its lower end is. Empty for a support that hangs from neither.

    Parameters
    ----------
    c
        A support component.
    """
    if c.mount in _rows() and support(c.mount).mount == "rope":
        from .components import ROD_INSET_MM

        _, (ax, ay), (bx, by) = reach(c)
        f = ROD_INSET_MM / math.dist((ax, ay), (bx, by))
        z = c.points[1][2]
        return [((ax + (bx - ax) * t, ay + (by - ay) * t), z) for t in (f, 1 - f)]
    found = rod_at(c)
    return [found] if found else []


def cabinet_under(layout: Layout, at: Point, z_mm: float) -> tuple[str, float] | None:
    """The cabinet under a place on a pathway.

    Parameters
    ----------
    layout
        The layout.
    at
        A point on the pathway's centerline.
    z_mm
        The height of the pathway's bottom.

    Returns
    -------
    tuple[str, float] | None
        The cabinet's name, and how far the pathway's bottom is over its top, in mm.
    """
    from ..spaces.rack_views import frame

    for p in layout.racks:
        x0, y0, x1, y1 = p.box_mm
        gap = z_mm - frame(p.rack.rack_type).height_mm
        if x0 - EPS <= at[0] <= x1 + EPS and y0 - EPS <= at[1] <= y1 + EPS and gap >= -EPS:
            return layout.label(p), max(0.0, gap)
    return None


def lines(c: Component) -> list[Line]:
    """What one of these supports is bought as: the arm and its wall anchors, or the strut, its rod
    and what holds it. The clamps on the tray are counted as at a trapeze."""
    from ..parts.assembly import Line, PartType

    kind = support(c.mount)
    size, _, _ = reach(c)
    if c.carrier == "raceway":
        return _kit(c, kind, size)
    arm = PartType(f"generic:{kind.slug}-{round(size.arm_mm / in_to_mm(1))}",
                   f"{kind.name}, {fmt(size.arm_mm, 'mm', places=0)}", "strut", "accessory",
                   source=kind.source)  # fmt: skip
    if kind.mount == "wall":
        anchor = PartType("generic:wall-anchor", "Wall anchor", "anchor", "hardware",
                          source="Two an arm, as our default: the wall and the load decide "
                                 "(needs validation, pending)")  # fmt: skip
        return [Line(arm), Line(anchor, 2)]
    if kind.mount in ("post", "roof"):  # the U-bolts come with a bracket; a base lies loose
        return [Line(arm)]
    if kind.mount == "cabinet":
        return [Line(arm, 2)]
    found = rods_at(c)
    drop_m = (c.points[0][2] - found[0][1]) / 1000 if found else 0.0
    if kind.mount == "rope":
        slug = size.rod.replace("/", "-")
        rope = PartType(f"generic:wire-rope-{slug}", f"Wire rope, {size.rod} in", "rod",
                        "accessory", "m", source=kind.source)  # fmt: skip
        clamp = PartType(f"generic:wire-rope-clamp-{slug}",
                         f"Clamp for {size.rod} in wire rope", "anchor", "hardware",
                         source=kind.source)  # fmt: skip
        return [Line(arm), Line(rope, round(2 * drop_m, 4)), Line(clamp, 2)]
    steel = rod("1/2")
    out = [Line(arm)]
    if drop_m > EPS:
        out += [Line(PartType("generic:rod-1-2", steel.name, "rod", "accessory", "m",
                              source=steel.source), round(drop_m, 4)),
                Line(PartType("generic:beam-clamp-1-2", "Beam clamp, 1/2 in", "anchor",
                              "hardware", source=anchor_of("beam-clamp").source))]  # fmt: skip
    return [*out, Line(PartType("generic:hex-nut-1-2", "Hex nut, 1/2 in", "hex-nut", "hardware"),
                       2),
            Line(PartType("generic:square-washer-1-2", "Square washer, 1/2 in", "square-washer",
                          "hardware"))]  # fmt: skip


def _kit(c: Component, kind: TraySupport, size: SupportSize) -> list[Line]:
    """A raceway maker's bracket kit, with the rod it hangs from and the clamp that holds that."""
    from ..parts.assembly import Line, PartType
    from .raceway_parts import size_slug

    made = size_slug(c.product.width_mm, c.product.depth_mm)
    out = [Line(PartType(f"generic:raceway-{made}-{kind.slug}",
                         f"{kind.name}, {made.replace('x', ' x ')} in", "hold-down", "accessory",
                         source=kind.source))]  # fmt: skip
    found = rod_at(c)
    if found is None:
        return out
    steel, slug = rod(size.rod), size.rod.replace("/", "-")
    drop_m = (c.points[0][2] - found[1]) / 1000
    return [*out, Line(PartType(f"generic:rod-{slug}", steel.name, "rod", "accessory", "m",
                                source=steel.source), round(drop_m, 4)),
            Line(PartType(f"generic:beam-clamp-{slug}", f"Beam clamp, {size.rod} in", "anchor",
                          "hardware", source=anchor_of("beam-clamp").source))]  # fmt: skip


def check(layout: Layout, parts: Sequence[Component] | None = None, *,
          plan: CablePlan | None = None, kg_per_m: Mapping[str, float] | None = None
          ) -> list[Problem]:  # fmt: skip
    """What is wrong with the wall arms, center hangers and raceway brackets of a layout.

    Each carries its tray from halfway to the support before it to halfway to the next. The kinds
    are ``support-carrier`` and ``support-width`` (not made for that tray), ``support-wall`` (no
    wall in reach, so a trapeze stands in), ``support-runway`` (no ladder rack right under it, so a
    trapeze stands in), ``support-room`` (no room for a C-bracket over it, likewise),
    ``support-load`` and ``support-span``. ``support-unrated`` is a note of what
    one carries where its maker publishes no load to check that against.

    Parameters
    ----------
    layout
        The layout.
    parts
        Its pathway components; ``components(layout)`` by default.
    plan
        A ``pathways.routing.CablePlan``: load each tray with the cables it routes there, in place
        of its full rated load.
    kg_per_m
        The weight of a pathway itself, by its name, in place of the assumed one.

    Returns
    -------
    list[Problem]
        One of each kind for a pathway, at its worst support.

    Raises
    ------
    ComponentError
        A pathway names no such support.
    """
    from .components import components, support_loads
    from .racking import load_kg_per_m
    from .trapezes import carried_mm, rated_kg_per_m

    parts = components(layout) if parts is None else list(parts)
    length_mm = carried_mm(parts)
    cables = {r.key: r.cable_kg / r.tributary_m for r in support_loads(layout, plan, parts)[0]
              if r.tributary_m} if plan else {}  # fmt: skip
    given = kg_per_m or {}
    out: list[Problem] = []
    for w in layout.pathways:
        if not w.held_by or w.kind != "overhead":
            continue
        kind = support(w.held_by)
        held = [c for c in parts if c.kind == "support" and c.pathway == w.name
                and not c.mount.startswith("racking:")
                and (c.mount == kind.slug or not c.key.startswith("fitting:"))]  # fmt: skip
        if not held:
            continue
        c = held[0]
        wide = fmt(c.width_mm, "mm", places=0)

        def say(what: str, text: str, at: Component | None = None,
                bad: Literal["error", "warning"] = "error",
                name: str = w.name, source: str = kind.source) -> None:  # fmt: skip
            from .routing import Problem

            refs = (name,) if at is None else (name, at.key)
            where = None if at is None else at.points[0][:2]
            out.append(Problem(what, text, refs, bad, source, where))

        if c.carrier not in kind.carriers:
            say("support-carrier", f"{kind.name} does not take a {c.carrier} tray, so {w.name} "
                "hangs from trapezes.")  # fmt: skip
            continue
        if size_for(kind, c.width_mm) is None:
            say("support-width", f"{kind.name} is not made for a tray {wide} wide, so {w.name} "
                "hangs from trapezes.")  # fmt: skip
            continue
        bare = [s for s in held if s.mount == "trapeze"]
        if bare and kind.mount == "runway":
            say("support-runway", f"{len(bare)} of the {len(held)} supports of {w.name} have no "
                f"ladder rack right under them, so they are trapezes{_lower(layout, w, bare)}.",
                bare[0], "warning")  # fmt: skip
        elif bare and kind.mount == "c":
            say("support-room", f"{len(bare)} of the {len(held)} supports of {w.name} have no room "
                f"for a {kind.slug} under the ceiling, so they are trapezes: use a lower one, or "
                "lower the raceway.", bare[0], "warning")  # fmt: skip
        elif bare and kind.mount == "cabinet":
            say("support-cabinet", f"{len(bare)} of the {len(held)} supports of {w.name} have no "
                "cabinet right under them, so they are trapezes: lay the tray on the cabinets' "
                f"tops, or at most {fmt(_size_of(kind, c).high_mm, 'mm', places=0)} over them.",
                bare[0], "warning")  # fmt: skip
        elif bare and kind.mount == "roof":
            say("support-roof", f"{w.name} is at {fmt(w.elevation_mm, 'mm', places=0)}, and a "
                f"{kind.slug} holds it {fmt(_size_of(kind, c).high_mm, 'mm', places=0)} over the "
                "roof, so it has trapezes: set its elevation to that.", bare[0])  # fmt: skip
        elif bare and kind.mount == "wall":
            say("support-wall", f"{len(bare)} of the {len(held)} supports of {w.name} have no wall "
                f"in reach of a {kind.name.lower()}, so they are trapezes: move the tray to "
                "the wall, or use a longer arm.", bare[0], "warning")  # fmt: skip
        mine = [s for s in held if s.mount == kind.slug]
        own = given.get(w.name)
        loads = []
        unrated = []
        for s in mine:
            carried_m = length_mm[s.key] / 1000
            all_kg = load_kg_per_m(s, own) * carried_m
            if plan and not s.key.startswith(
                "fitting:"
            ):  # the cables that are there, in place of the most that may be
                all_kg += (cables.get(s.key, 0.0) - (rated_kg_per_m(s) or 0.0)) * carried_m
            size = size_for(kind, s.width_mm, _gap(s))
            if size is not None and size.load_kg is not None:
                loads.append((all_kg / size.load_kg, all_kg, size.load_kg, s))
            elif size is not None:
                unrated.append((all_kg, s))
        if unrated:
            kg, s = max(unrated, key=lambda got: got[0])
            say("support-unrated", f"Each support of {w.name} carries up to "
                f"{fmt(kg, 'kg', places=1)}, and no load is published for a {kind.slug}: "
                "ask its maker.", s, "warning")  # fmt: skip
        if loads and (worst := max(loads, key=lambda got: got[0]))[0] > 1 + EPS:
            _, kg, most_kg, s = worst
            say("support-load", f"A {kind.name.lower()} under {w.name} carries "
                f"{fmt(kg, 'kg', places=0)}, over the {fmt(most_kg, 'kg', places=0)} it "
                "holds for that width: put them closer, or use a stronger one.", s)  # fmt: skip
        if kind.most_span_m is not None:
            far = _widest(mine)
            if far > kind.most_span_m * 1000 + 1:
                say("support-span", f"Two of {w.name}'s supports are {fmt(far / 1000, 'm')} apart, "
                    f"over the {fmt(kind.most_span_m, 'm')} a {kind.name.lower()} allows.", None,
                    "warning")  # fmt: skip
    return out


def _lower(layout: Layout, w: Pathway, bare: Sequence[Component]) -> str:
    """What to do about a raceway that is not right over the ladder rack under it."""
    for s in bare:
        found = runway_under(layout, w, s.points[0][:2])
        size = size_for(support(w.held_by), s.width_mm)
        if found and size:
            best = w.elevation_mm - found[1] + size.high_mm
            return f": set its elevation to {fmt(best, 'mm', places=0)}, on {found[0].name}"
    return ": run it along a cable runway, or hold it from rods"


def _size_of(kind: TraySupport, c: Component) -> SupportSize:
    """The size of a support that fits a component, or its largest."""
    return size_for(kind, c.width_mm) or kind.sizes[-1]


def _gap(c: Component) -> float:
    """From the wall to the near side of the tray on a wall arm."""
    return max(0.0, math.dist(c.points[0][:2], c.points[1][:2]) - c.width_mm / 2)


def _widest(held: Sequence[Component]) -> float:
    """The most between two neighbors on one run."""
    runs: dict[str, list[Point]] = {}
    for c in held:
        runs.setdefault(c.key.rsplit(":support:", 1)[0], []).append(c.points[0][:2])
    return max((math.dist(a, b) for got in runs.values() for a, b in pairwise(got)), default=0.0)
