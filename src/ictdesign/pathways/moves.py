"""Moves that take a tray past what is in its way: around it, over it or under it.

A tray's route is a ``spaces.floor.Pathway``, and what blocks it a ``Keepout`` with a height range:
a duct, a beam, a column. ``go_around`` turns the tray out and back on its own level, ``go_over``
and ``go_under`` climb to another level and come back. Each works out where the bends have to
start so that the tray, its sweeps included, stays ``clear_mm`` from the obstacle, and says why when
the route has no room for the move.

>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> duct = Keepout("Duct", rect(4000, 0, 600, 3000), "duct", 2500, 2900)
>>> tray = Pathway("T-1", ((500, 1500), (8500, 1500)), product="generic:ladder-12x4",
...                width_mm=304.8, elevation_mm=2600)
>>> for w in go_over(tray, duct, ceiling_mm=3800):
...     print(w.name, w.points, w.elevation_mm)
T-1 ((500, 1500), (3552.7, 1500)) 2600
T-1 over Duct ((3552.7, 1500), (5047.3, 1500)) 3000
T-1 after Duct ((5047.3, 1500), (8500, 1500)) 2600

``check_moves`` finds the turns and climbs that no one can build as drawn: a bend at an angle that
isn't made, a riser that would have to twist, a slope that can't be used, a slab with no
opening where a riser passes it, and a tall riser with nothing to fix it to.

>>> room = Layout(Floor("Room", rect(0, 0, 9000, 3000), ceiling_mm=3800, keepouts=[duct]))
>>> room.pathways += go_over(tray, duct, ceiling_mm=3800)
>>> check_moves(room)
[]
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from itertools import pairwise
from typing import Literal

from .._compat import keywords
from ..errors import ICTDesignError
from ..geometry.plan import inside
from ..precision import PARALLEL, fmt
from ..problems import Problem
from ..spaces.floor import Keepout, Layout, Pathway
from .assemblies import FIELD_TURNS
from .components import (
    SNAP_MM,
    Component,
    carrier_of,
    fitting_kinds,
    support_rules,
    sweep_radius,
    wall_by,
)
from .components import _build as build
from .components import _links as links

__all__ = ["BESIDE_MM", "CLEAR_MM", "HEADROOM_MM", "MoveError", "check_moves", "go_around",
           "go_over", "go_under"]  # fmt: skip

CLEAR_MM = 100.0  # the least gap to leave between a tray and an obstacle, a design default
BESIDE_MM = 200.0  # beside one, where the trapezes reach 5 in past the tray, a design default
HEADROOM_MM = 300.0  # the room to leave over a tray to lay cables in it: 12 in, a design default

Point = tuple[float, float]


class MoveError(ICTDesignError):
    """A move that the route or the ceiling has no room for."""


def _crossed(
    way: Pathway, k: Keepout, clear_mm: float
) -> tuple[int, Point, Point, list[float], list[float]]:
    """The straight run of ``way`` that the obstacle blocks (its number and direction), and how far
    along it and to its left the obstacle's corners are."""
    reach = carrier_of(way)[1].outer_mm / 2 + clear_mm
    for i, (a, b) in enumerate(pairwise(way.points)):
        length = math.dist(a, b)
        u = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        n = u[1], -u[0]  # to the left as you go, with y down the plan
        s = [(x - a[0]) * u[0] + (y - a[1]) * u[1] for x, y in k.outline]
        t = [(x - a[0]) * n[0] + (y - a[1]) * n[1] for x, y in k.outline]
        if max(s) > 0 and min(s) < length and max(t) > -reach and min(t) < reach:
            return i, u, n, s, t
    raise MoveError(f"{way.name} does not pass within {fmt(clear_mm, 'mm')} of {k.name}.")


def _own_radius(way: Pathway, a: Point, b: Point) -> float:
    """The radius of a new bend on the straight from one point to another."""
    return sweep_radius(way, at=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))[0]


def _radii(way: Pathway, i: int, new: tuple[float, ...]) -> tuple[float, ...]:
    """A radius for each turn, with the new ones on run ``i``, where the pathway has them."""
    old = way.corner_radii_mm
    return (*old[:i], *new, *old[i:]) if old else ()


def _room_at_ends(way: Pathway, i: int) -> tuple[float, float]:
    """What the turns at either end of run ``i`` already take of it."""
    half = carrier_of(way)[1].outer_mm / 2
    out = []
    for j in (i, i + 1):
        if j in (0, len(way.points) - 1):
            out.append(0.0)
            continue
        a, b, c = way.points[j - 1 : j + 2]
        turn = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
        turn = abs((turn + math.pi) % (2 * math.pi) - math.pi)
        out.append((sweep_radius(way, at=b)[0] + half) * math.tan(turn / 2))
    return out[0], out[1]


def _q(v: float) -> float:
    r = round(v, 1)
    return int(r) if r == int(r) else r


@keywords("side", "turn_deg", "clear_mm")
def go_around(way: Pathway, obstacle: Keepout, *, side: Literal["left", "right", "near"] = "near",
              turn_deg: float = 45.0, clear_mm: float = BESIDE_MM) -> Pathway:  # fmt: skip
    """The tray turned out beside an obstacle and back into its line, on its own level.

    Parameters
    ----------
    way
        The tray.
    obstacle
        What is in its way.
    side
        The side to pass on, as you go along the tray's points: ``left``, ``right``, or ``near``
        for the shorter way out.
    turn_deg
        The angle of the four bends.
    clear_mm
        The gap to leave between the tray's edge and the obstacle.

    Returns
    -------
    Pathway
        The tray with four more turns.

    Raises
    ------
    MoveError
        The run is too short for the turns, or isn't blocked.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Keepout, Pathway, rect
    >>> column = Keepout("C-3", rect(4000, 1300, 400, 400), "column")
    >>> tray = Pathway("T-1", ((500, 1500), (8500, 1500)), product="generic:ladder-12x4")
    >>> go_around(tray, column).points[1:3]
    ((3058.2, 1500), (3610.6, 947.6))
    """
    if not 0 < turn_deg <= 90:
        raise MoveError(f"A turn is over 0 and up to 90 degrees, not {turn_deg:g}.")
    i, u, n, s, t = _crossed(way, obstacle, clear_mm)
    a, b = way.points[i : i + 2]
    half, radius = carrier_of(way)[1].outer_mm / 2, _own_radius(way, a, b)
    turn = math.radians(turn_deg)
    reach = (radius + half) * math.tan(turn / 2)
    left, right = max(t) + half + clear_mm, half + clear_mm - min(t)
    if side == "near":
        side = "left" if left <= right else "right"
    out_mm = left if side == "left" else right
    out_mm = max(out_mm, 2 * reach * math.sin(turn))  # room for the two bends back to back
    along_mm = out_mm / math.tan(turn) if turn_deg < 90 else 0.0
    s0, s1 = min(s) - clear_mm - reach, max(s) + clear_mm + reach
    before, after = _room_at_ends(way, i)
    short = max(before + reach - (s0 - along_mm), (s1 + along_mm) + reach + after - math.dist(a, b))
    if short > SNAP_MM:
        raise MoveError(
            f"{way.name} is {fmt(short, 'mm', places=0)} too short to go around {obstacle.name} at "
            f"{turn_deg:g} degrees: turn sooner, use a tighter bend, or move the route."
        )
    way_out = 1.0 if side == "left" else -1.0

    def at(along: float, off: float) -> Point:
        off *= way_out
        return (_q(a[0] + u[0] * along + n[0] * off), _q(a[1] + u[1] * along + n[1] * off))

    new = (at(s0 - along_mm, 0), at(s0, out_mm), at(s1, out_mm), at(s1 + along_mm, 0))
    points = (*way.points[: i + 1], *new, *way.points[i + 1 :])
    return replace(way, points=points, corner_radii_mm=_radii(way, i, (radius,) * 4))


def _climb_over(way: Pathway, obstacle: Keepout, z: float, word: str, climb_deg: float,
                clear_mm: float) -> list[Pathway]:  # fmt: skip
    """``way`` cut in three: up to the obstacle, past it at ``z``, and on at its own level."""
    i, u, _, s, _ = _crossed(way, obstacle, clear_mm)
    a, b = way.points[i : i + 2]
    prod, radius = carrier_of(way)[1], _own_radius(way, a, b)
    slope = math.radians(climb_deg)
    turn = radius + prod.depth_mm / 2
    reach = turn * math.tan(slope / 2)
    least = 2 * reach * math.sin(slope)  # the lowest climb its two bends fit in
    rise = z - way.elevation_mm
    if abs(rise) < least:
        rise = math.copysign(math.ceil(least), rise)
        z = way.elevation_mm + rise
    out_mm = 0.0 if climb_deg == 90 else abs(rise) / math.tan(slope) / 2
    p0, p1 = min(s) - clear_mm - out_mm - reach, max(s) + clear_mm + out_mm + reach
    before, after = _room_at_ends(way, i)
    short = max(before + out_mm + reach - p0, p1 + out_mm + reach + after - math.dist(a, b))
    if short > SNAP_MM:
        raise MoveError(
            f"{way.name} is {fmt(short, 'mm', places=0)} too short to go {word} {obstacle.name} at "
            f"{climb_deg:g} degrees: climb more steeply, use a tighter bend, or start sooner."
        )
    p, q = ((_q(a[0] + u[0] * v), _q(a[1] + u[1] * v)) for v in (p0, p1))
    slant = None if climb_deg == 90 else climb_deg
    radii = way.corner_radii_mm
    return [replace(way, points=(*way.points[: i + 1], p), corner_radii_mm=radii[:i],
                    climb_deg=slant),
            replace(way, name=f"{way.name} {word} {obstacle.name}", points=(p, q),
                    corner_radii_mm=(), elevation_mm=_q(z), climb_deg=slant),
            replace(way, name=f"{way.name} after {obstacle.name}", corner_radii_mm=radii[i:],
                    points=(q, *way.points[i + 1 :]), climb_deg=slant)]  # fmt: skip


def _angle(climb_deg: float) -> None:
    made = fitting_kinds()["vertical-outside-bend"]["angles_deg"]
    if climb_deg not in made:
        raise MoveError(f"A tray climbs at {', '.join(map(str, made))} degrees, not {climb_deg:g}.")


@keywords("climb_deg", "clear_mm", "ceiling_mm", "headroom_mm")
def go_over(way: Pathway, obstacle: Keepout, *, climb_deg: float = 45.0,
            clear_mm: float = CLEAR_MM, ceiling_mm: float | None = None,
            headroom_mm: float = HEADROOM_MM) -> list[Pathway]:  # fmt: skip
    """The tray taken up over an obstacle and back down.

    Parameters
    ----------
    way
        The tray.
    obstacle
        What is in its way, with its ``z_max_mm``.
    climb_deg
        How steeply it climbs: 30, 45, 60, or 90 for straight up and over.
    clear_mm
        The gap to leave between the tray and the obstacle, above it and at both sides.
    ceiling_mm
        The height of the ceiling, to check that the tray fits under it; None to leave that out.
    headroom_mm
        The room to leave over the tray for hands and cables.

    Returns
    -------
    list[Pathway]
        The tray up to the obstacle, over it, and after it.

    Raises
    ------
    MoveError
        The run is too short, the ceiling too low, or the angle isn't made.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Keepout, Pathway, rect
    >>> duct = Keepout("Duct", rect(4000, 0, 600, 3000), "duct", 2500, 2900)
    >>> tray = Pathway("T-1", ((500, 1500), (8500, 1500)), product="generic:ladder-12x4",
    ...                elevation_mm=2600)
    >>> [w.elevation_mm for w in go_over(tray, duct, climb_deg=90)]
    [2600, 3312, 2600]
    """
    _angle(climb_deg)
    if obstacle.z_max_mm is None:
        raise MoveError(f"{obstacle.name} reaches the ceiling: go around it or under it.")
    z = max(obstacle.z_max_mm + clear_mm, way.elevation_mm + 1)
    out = _climb_over(way, obstacle, z, "over", climb_deg, clear_mm)
    top = out[1].elevation_mm + carrier_of(way)[1].depth_mm + headroom_mm
    if ceiling_mm is not None and top > ceiling_mm:
        raise MoveError(
            f"{way.name} over {obstacle.name} needs "
            f"{fmt(top - ceiling_mm, 'mm', places=0)} more height under the ceiling for the tray "
            f"and {fmt(headroom_mm, 'mm')} of room over it."
        )
    return out


@keywords("climb_deg", "clear_mm", "lowest_mm")
def go_under(way: Pathway, obstacle: Keepout, *, climb_deg: float = 45.0,
             clear_mm: float = CLEAR_MM, lowest_mm: float = 2134.0) -> list[Pathway]:  # fmt: skip
    """The tray taken down under an obstacle and back up.

    Parameters
    ----------
    way
        The tray.
    obstacle
        What is in its way, with its ``z_min_mm``.
    climb_deg
        How steeply it drops: 30, 45, 60, or 90 for straight down.
    clear_mm
        The gap to leave between the tray and the obstacle.
    lowest_mm
        The lowest the tray's underside may be: 7 ft over a walkway, a design default.

    Returns
    -------
    list[Pathway]
        The tray up to the obstacle, under it, and after it.

    Raises
    ------
    MoveError
        The run is too short, the tray would be too low, or the angle isn't made.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Keepout, Pathway, rect
    >>> beam = Keepout("Beam", rect(4000, 0, 300, 3000), "beam", 2800, 3300)
    >>> tray = Pathway("T-1", ((500, 1500), (8500, 1500)), product="generic:ladder-12x4",
    ...                elevation_mm=3000)
    >>> [w.elevation_mm for w in go_under(tray, beam)]
    [3000, 2598.4, 3000]
    """
    _angle(climb_deg)
    z = min(obstacle.z_min_mm - clear_mm - carrier_of(way)[1].depth_mm, way.elevation_mm - 1)
    out = _climb_over(way, obstacle, z, "under", climb_deg, clear_mm)
    if out[1].elevation_mm < lowest_mm:
        raise MoveError(
            f"{way.name} under {obstacle.name} would be "
            f"{fmt(out[1].elevation_mm, 'mm', places=0)} above the floor, and "
            f"{fmt(lowest_mm, 'mm')} is the least."
        )
    return out


def check_moves(layout: Layout, *, field_turns: Sequence[str] = FIELD_TURNS) -> list[Problem]:
    """The turns and climbs of a layout's trays that can't be built as drawn.

    Six kinds of warning:

    * ``tray-angle``: a bend at an angle makers don't offer, on a carrier that isn't cut and bent
      in the field (``field_turns``, a basket);
    * ``tray-slope``: a slope asked for where the two levels are not in line end to end, or at an
      angle that isn't made;
    * ``tray-short``: two levels too close together for the two bends between them;
    * ``tray-twist``: a riser whose two ends face different ways, so the tray would have to twist;
    * ``tray-slab``: a riser that passes a ``slab`` keepout with no opening that clears it;
    * ``tray-riser-support``: a riser taller than its tray's support span with no wall to fix to.

    Parameters
    ----------
    layout
        The layout.
    field_turns
        The carriers bent on site, at any angle.

    Returns
    -------
    list[Problem]
        The problems, as warnings.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> room = Layout(Floor("Room", rect(0, 0, 9000, 9000)))
    >>> room.pathways.append(Pathway("T-1", ((500, 500), (4000, 500), (7000, 2760)),
    ...                              product="generic:ladder-12x4"))
    >>> for p in check_moves(room):
    ...     print(p.message)
    T-1 turns 37 degrees, and bends are commonly made at 30, 45, 60 and 90: move the turn.
    """
    out: list[Problem] = []

    def say(kind: str, message: str, *refs: str) -> None:
        out.append(Problem(kind, message, refs, "warning"))

    parts, short = build(layout)
    made = fitting_kinds()["bend"]["angles_deg"]
    for c in parts:
        if (c.kind != "bend" or c.carrier in (*field_turns, "conduit") or c.angle_deg is None
                or "hinged-splice" in c.fitted):  # fmt: skip
            continue
        if min(abs(c.angle_deg - a) for a in made) > 0.5:
            say("tray-angle", f"{' and '.join(c.pathways)} turns {c.angle_deg:.0f} degrees, and "
                f"bends are commonly made at {_words(made)}: move the turn.", c.key)  # fmt: skip
    carriers = {w.name: carrier_of(w) for w in layout.pathways}
    joined = links(layout, carriers)
    rises = fitting_kinds()["vertical-outside-bend"]["angles_deg"]
    in_line = {n for lk in joined if lk.in_line for n in (lk.ends.name, lk.other.name)}
    for w in layout.pathways:
        if w.climb_deg is None:
            continue
        if w.climb_deg not in rises:
            say("tray-slope", f"{w.name} climbs at {w.climb_deg:g} degrees, and vertical bends are "
                f"commonly made at {_words(rises)}.", w.name)  # fmt: skip
        elif w.climb_deg < 90 and w.name not in in_line:
            say("tray-slope", f"{w.name} asks for a {w.climb_deg:g} degree climb, but it meets no "
                "other level end to end and in line.", w.name)  # fmt: skip
    for key, name, rise, need in short:
        if key.startswith("riser:"):
            say(
                "tray-short",
                f"{name} changes level by {fmt(rise, 'mm', places=0)}, and its two bends take "
                f"{fmt(need, 'mm', places=0)}: climb at a gentler angle, or farther.",
                key,
            )
    slabs = [k for k in layout.floor.keepouts if k.kind == "slab" and k.z_max_mm is not None]
    for lk in joined:
        if carriers[lk.ends.name][0] == "conduit":
            continue  # a pipe has no side to twist
        (ax, ay), (bx, by) = lk.arms[lk.ends.name][0], lk.arms[lk.other.name][0]
        if abs(ax * by - ay * bx) > PARALLEL:
            say("tray-twist", f"{lk.ends.name} meets {lk.other.name} side on, so the riser between "
                "them would have to twist: turn one of them on its own level first.",
                f"riser:{lk.base}")  # fmt: skip
    for c in parts:
        if c.kind != "riser":
            continue
        name = " and ".join(c.pathways)
        z0, z1 = c.points[0][2], c.points[1][2]
        for k in slabs:
            if not (z0 < (k.z_max_mm or 0) and z1 > k.z_min_mm):
                continue
            if inside(c.points[0][:2], k.outline) and not any(
                all(inside(q, o) for q in _corners(c)) for o in k.openings
            ):
                say("tray-slab", f"The riser of {name} passes {k.name} where it has no opening "
                    "that clears the tray.", c.key, k.name)  # fmt: skip
        tall = c.length_mm > c.product.span_m * 1000
        if tall and c.angle_deg == 90 and wall_by(layout, c) is None:
            reach = support_rules()["riser-wall"]["within_in"]
            tall_m = c.length_mm / 1000
            say("tray-riser-support", f"The riser of {name} is {fmt(tall_m, 'tall_m')} tall with "
                f"no wall within {reach} in to fix it to: move it to a wall, or stand it in a "
                "frame.",
                c.key)  # fmt: skip
    return out


def _corners(c: Component) -> list[Point]:
    """A riser's corners in plan."""
    (x, y, _), (ux, uy) = c.points[0], c.arms[0]
    h, d = c.width_mm / 2, c.depth_mm / 2
    return [(x + ux * d * i - uy * h * j, y + uy * d * i + ux * h * j)
            for i in (-1, 1) for j in (-1, 1)]  # fmt: skip


def _words(values: Sequence[float]) -> str:
    texts = [f"{v:g}" for v in values]
    return f"{', '.join(texts[:-1])} and {texts[-1]}"
