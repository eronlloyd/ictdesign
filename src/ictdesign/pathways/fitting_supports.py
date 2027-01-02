"""Supports under wide bends, tees and crosses, beside the ones on their runs (#1084).

A wide or long fitting is not held well by the supports on the runs it joins, so it gets its own,
by the ``basket-fitting-center`` and ``fitting-center`` rules of ``data/support_rules.toml``. A
basket tray 12 in wide gets one across the middle of its bend, and a tee one on the diagonal from
18 in:

>>> from ictdesign.pathways.components import components
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> room = Layout(Floor("TR", rect(0, 0, 6000, 6000), ceiling_mm=3600))
>>> room.pathways.append(Pathway("T1", ((500, 500), (5500, 500), (5500, 5500)), elevation_mm=2600,
...                              product="generic:basket-12x4"))
>>> [c.key for c in components(room) if c.key.startswith("fitting:") and c.kind == "support"]
['fitting:T1:v1:support:1']

They hang from trapezes, or from what the pathway's ``held_by`` names where that suits the middle of
a room. ``components.components`` adds them by itself, and none where racking holds the tray.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from ..geometry.plan import Box, grow_box, polygons_overlap
from ..precision import EPS, PARALLEL
from ..units import in_to_mm
from .tray_supports import size_for, support

if TYPE_CHECKING:
    from ..spaces.floor import Layout
    from .components import Component

__all__ = ["fitting_rule", "needs_support", "fitting_supports", "without_support"]

Point = tuple[float, float]
_STRUT_MM = in_to_mm(1.625)
_Place = tuple[Point, Point, float]  # a strut's middle, the way the tray runs, how wide it is
_WIDTH_SLACK_MM = 10.0  # a tray sold as 300 mm is a 12 in one, 305 mm


def _at_least(mm: float, inches: float) -> bool:
    return mm + _WIDTH_SLACK_MM >= in_to_mm(inches)


def fitting_rule(c: Component) -> dict[str, Any]:
    """The rule for how near a fitting the supports on its runs must be: within 18 in of a basket
    tray 24 in wide or more, and 2 ft of any other.

    Parameters
    ----------
    c
        A bend, tee or cross.
    """
    from .components import support_rules

    wide = support_rules()["fitting-wide"]
    if c.carrier in wide["carriers"] and _at_least(c.width_mm, wide["from_width_in"]):
        return wide
    return support_rules()["fitting"]


def _opening(u: Point, v: Point) -> float:
    """The angle between two arms, in radians."""
    return math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1])))


def needs_support(c: Component) -> bool:
    """Whether a fitting is wide or long enough to need a support of its own.

    Parameters
    ----------
    c
        A component. Only a flat bend, tee or cross may need one.
    """
    from .components import support_rules

    if c.kind not in ("bend", "tee", "cross") or c.vertical or len(c.arms) < 2:
        return False
    rules = support_rules()
    rail, basket = rules["fitting-center"], rules["basket-fitting-center"]
    if c.carrier in rail["carriers"]:
        return _at_least(c.radius_mm or 0.0, rail["from_radius_in"])
    if c.carrier not in basket["carriers"] or c.kind == "cross":
        return False
    if c.kind == "bend":
        turn_deg = 180 - math.degrees(_opening(*c.arms[:2]))
        return (_at_least(c.width_mm, basket["bend_from_width_in"])
                and turn_deg >= basket["bend_from_deg"] - EPS)  # fmt: skip
    if _branch(c)[2] > PARALLEL:  # a wye
        return _at_least(c.width_mm, basket["bend_from_width_in"])
    return (_at_least(c.width_mm, basket["tee_from_width_in"])
            and _at_least(c.depth_mm, basket["tee_from_depth_in"]))  # fmt: skip


def _branch(c: Component) -> tuple[Point, Point, float]:
    """A tee's branch, the run's arm on its wider side, and how far it is from square to it."""
    u, v = max(((p, q) for i, p in enumerate(c.arms) for q in c.arms[i + 1 :]),
               key=lambda two: _opening(*two))  # fmt: skip
    branch = next(a for a in c.arms if a not in (u, v))
    side = max((u, v), key=lambda a: _opening(branch, a))
    return branch, side, abs(branch[0] * side[0] + branch[1] * side[1])


def _toward(u: Point, v: Point) -> Point:
    x, y = u[0] + v[0], u[1] + v[1]
    long = math.hypot(x, y)
    return x / long, y / long


def _places(c: Component) -> list[_Place]:
    (x, y), h, r = c.points[0][:2], c.width_mm / 2, c.radius_mm or 0.0
    if c.kind == "cross":  # a strut across two thirds of the radius from two facing mouths
        (ux, uy), far = c.arms[0], h + r / 3
        wide = 2 * (h + r * (1 - math.sqrt(1 - (2 / 3) ** 2)))
        return [((x + ux * s, y + uy * s), (ux, uy), wide) for s in (-far, far)]
    if c.kind == "bend":  # across the middle of its turn
        u, v = c.arms[:2]
        dx, dy = _toward(u, v)
        out = (r + h) / math.sin(_opening(u, v) / 2) - (r + h)
        return [((x + dx * out, y + dy * out), (-dy, dx), c.width_mm)]
    branch, side, _ = _branch(c)  # from behind the run's back to past the inside of the branch
    dx, dy = _toward(branch, side)
    back = h / abs(dx * side[1] - dy * side[0])
    sine = math.sin(_opening(branch, side) / 2)
    front = h / sine + r * (1 / sine - 1)
    off = (front - back) / 2
    return [((x + dx * off, y + dy * off), (-dy, dx), front + back)]


def fitting_supports(layout: Layout, parts: Sequence[Component]) -> list[Component]:
    """The supports that the wide fittings of a layout's overhead pathways need of their own.

    Parameters
    ----------
    layout
        The layout.
    parts
        Its components, with the supports on the runs.

    Returns
    -------
    list[Component]
        Supports named for the fitting (``fitting:A+B:support:1``). A fitting whose runs racking
        holds gets none, and neither does one where a pathway or a service is in the way
        (``without_support``).
    """
    from .components import Component, _ceiling, _pt

    ways = {w.name: w for w in layout.pathways}
    racked = {c.pathway for c in parts if c.kind == "support" and c.mount.startswith("racking:")}
    out: list[Component] = []
    legs: list[_Leg] = []
    for f in parts:
        names = f.pathways or (f.pathway,)
        if not needs_support(f) or any(n not in ways or ways[n].kind != "overhead" for n in names):
            continue
        if racked & set(names):
            continue
        if _on_cabinets(ways[f.pathway].held_by):  # the cabinets are under the runs
            continue
        legs = legs or _legs(layout)
        z, slug = f.points[0][2], ways[f.pathway].held_by
        kind = support(slug) if slug else None
        made = []
        for i, (at, along, wide) in enumerate(_places(f), 1):
            mount, points = "trapeze", (_pt(*at, _ceiling(layout, at, z)), _pt(*at, z))
            if kind and kind.mount in ("rope", "roof") and f.carrier in kind.carriers:
                size = size_for(kind, wide)
                if size and kind.mount == "rope":
                    mount = kind.slug
                elif size and abs(z - size.high_mm) <= _WIDTH_SLACK_MM:
                    mount, points = kind.slug, (_pt(*at, z), _pt(*at, 0.0))
            made.append(Component(f"{f.key}:support:{i}", "support", f.pathway, f.carrier,
                                  f.product, points, round(wide, 1), f.depth_mm, f.service,
                                  arms=(along,), mount=mount))  # fmt: skip
        if made and not any(_in_the_way(o, s, set(names)) for s in made for o in legs):
            out += made
    return out


_Leg = tuple[str, Box, float, float]  # what runs, its box in plan, its lowest and highest


def _legs(layout: Layout) -> list[_Leg]:
    """Each straight length of the layout's overhead pathways, pipes, busbars and busways."""
    from .components import carrier_of
    from .services import as_pathways

    return [(w.name, box, w.elevation_mm, w.elevation_mm + carrier_of(w)[1].depth_mm)
            for w in [*layout.pathways, *as_pathways(layout)] if w.kind == "overhead"
            for box in w.boxes()]  # fmt: skip


def _in_the_way(leg: _Leg, c: Component, own: set[str]) -> bool:
    """Whether a pathway or a service runs where a support's strut or rods are to be."""
    from .components import ROD_CLEARANCE_MM, TRAPEZE_OVERHANG_MM, rods

    name, box, low, high = leg
    top, bottom = c.points[0][2], c.points[1][2]
    if name in own or high <= bottom - _STRUT_MM or low >= max(top, bottom):
        return False
    near = grow_box(box, ROD_CLEARANCE_MM)
    if low >= bottom:  # over the strut: only the rods pass it
        return any(near[0] < x < near[2] and near[1] < y < near[3] for x, y in rods(c))
    (x, y), (ux, uy) = c.points[0][:2], c.arms[0]
    reach = c.width_mm / 2 + TRAPEZE_OVERHANG_MM
    half = [(-uy * reach + ux * _STRUT_MM / 2, ux * reach + uy * _STRUT_MM / 2),
            (-uy * reach - ux * _STRUT_MM / 2, ux * reach - uy * _STRUT_MM / 2)]  # fmt: skip
    strut = [(x + i, y + j) for i, j in half] + [(x - i, y - j) for i, j in half]
    x0, y0, x1, y1 = near
    return polygons_overlap(strut, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


def without_support(layout: Layout, parts: Sequence[Component]) -> list[Component]:
    """The wide fittings of overhead pathways with no support of their own, because something is in
    its way, for ``components.check_supports``.

    Parameters
    ----------
    layout
        The layout.
    parts
        Its components.
    """
    racked = {c.pathway for c in parts if c.kind == "support" and c.mount.startswith("racking:")}
    ways = {w.name for w in layout.pathways if w.kind == "overhead" and w.name not in racked
            and not _on_cabinets(w.held_by)}  # fmt: skip
    held = {c.key.rsplit(":support:", 1)[0] for c in parts if c.kind == "support"}
    return [f for f in parts if needs_support(f) and f.key not in held
            and ways.issuperset(f.pathways or (f.pathway,))]  # fmt: skip


def _on_cabinets(held_by: str) -> bool:
    return bool(held_by) and support(held_by).mount == "cabinet"
