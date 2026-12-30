"""Ceiling grids of strut, and bridges from beam to beam (#1099).

A ``ceiling_grid`` is main channels hung on rods with cross channels under them: a ceiling that
trays, containment, lights and equipment can hang from anywhere, with few holes in the structure.
It is laid out around the building: a channel in the way of a column moves beside it, and with
``beams`` the rods hang only where a main passes under one:

>>> column = (2300, 1500, 2700, 1900)
>>> g = ceiling_grid("Grid", (0, 0, 4800, 3600), z_mm=3000, top_mm=4200, columns=[column])
>>> len([m for m in g.members if m.name.startswith("main")]), len(g.joints), len(g.hangers)
(4, 20, 20)

``grid_loads`` shares what hangs from it among the cross channels on either side, and
``supports.checks.analyze`` follows it up to every anchor:

>>> from ictdesign.supports.checks import analyze
>>> r = analyze(g, grid_loads(g, (1000, 600, 2200, 1200), 60, "Tray"))
>>> r.problems, max(a.load_kg for a in r.anchors)
((), 42.2)

``beam_bridge`` spans between two beams where there is nothing to hang from in between, with a
trapeze under it for what runs along the beams:

>>> from ictdesign.supports.frames import Tier
>>> b = beam_bridge("B1", 3000, [Tier(3200, 600)], z_mm=4000, at_mm=1000)
>>> [m.name for m in b.members], [h.hung_from for h in b.hangers], len(b.seats)
(['bridge', 'tier-1'], ['bridge', 'bridge'], 2)

``pathways.grids`` takes the columns and beams from a layout and says what a frame runs into.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import replace
from itertools import pairwise
from typing import Literal

from ..precision import EPS
from .checks import Load
from .frames import ROD_TAIL_MM, Frame, Hanger, Joint, Member, Seat, Tier, trapeze
from .strut import SupportError, anchor_for, profile

__all__ = ["ceiling_grid", "grid_loads", "beam_bridge"]

SPACING_MM = 1219.2  # 4 ft between channels and between rods, unless asked otherwise
END_MM = 100.0  # from a main's end to its first rod, at most
COLUMN_MM = 25.0  # what a channel keeps from a column
ROD_MM = 75.0  # what a cross channel keeps from a rod, for its washer and a wrench
Box = tuple[float, float, float, float]
Span = tuple[float, float]


def _even(lo: float, hi: float, most: float) -> list[float]:
    """Places from ``lo`` to ``hi`` with no more than ``most`` between them."""
    n = max(1, math.ceil((hi - lo) / most - EPS))
    return [lo + (hi - lo) * i / n for i in range(n + 1)]


def _beside(v: float, taken: Sequence[Span], lo: float, hi: float, name: str) -> float:
    """``v``, or the nearest place to it from ``lo`` to ``hi`` that is in none of ``taken``."""
    places = [v, *(e for span in taken for e in span)]
    free = [p for p in places if lo <= p <= hi and not any(a < p < b for a, b in taken)]
    if not free:
        raise SupportError(f"{name}: there is no room for a channel near {v:g} mm.")
    return min(free, key=lambda p: (abs(p - v), p))


def _under(beams: Sequence[Span], lo: float, hi: float, most: float) -> list[float]:
    """The middles of enough beams from ``lo`` to ``hi`` to hold a main: the first, the last and,
    in between, the furthest within ``most`` of the one before."""
    at = sorted({m for a, b in beams for m in [(a + b) / 2] if lo <= m <= hi})
    out = at[:1]
    for here, after in pairwise(at):
        if out[-1] != here and after - out[-1] > most:
            out.append(here)
    return out + [v for v in at[-1:] if v != out[-1]]


def ceiling_grid(name: str, box: Box, *, z_mm: float, top_mm: float,
                 main_mm: float = SPACING_MM, cross_mm: float = SPACING_MM,
                 rod_mm: float = SPACING_MM, along: Literal["x", "y"] = "x",
                 columns: Iterable[Box] = (), beams: Iterable[Box] = (),
                 profile_: str = "41x41-12ga", hole: str = "slotted", size: str = "3/8",
                 anchor: str = "", nut: str = "1/2") -> Frame:  # fmt: skip
    """A grid of channel over a rectangle: mains on rods, and cross channels under them.

    Parameters
    ----------
    name
        The frame's name.
    box
        The rectangle to cover in plan: x0, y0, x1, y1.
    z_mm
        The height of the cross channels' underside, which things hang from.
    top_mm
        The height the rods hang from: the slab's underside, or the beams'.
    main_mm, cross_mm, rod_mm
        The most between two mains, two cross channels and two rods on a main.
    along
        The way the mains run.
    columns
        The building's columns in plan: a channel or rod in the way of one moves beside it.
    beams
        The beams to hang from in plan, when there is no slab to: rods go only under them, as few
        as ``rod_mm`` allows. Beams further apart than that leave longer spans, which
        ``supports.checks.analyze`` checks.
    profile_, hole, size, anchor, nut
        The channel and its holes, the rods' size, what holds them, and the channel nuts between
        the mains and the cross channels. Without an ``anchor`` the rods get clamps under ``beams``
        and cast-in inserts under a slab (``supports.strut.anchor_for``).

    Returns
    -------
    Frame
        The frame, in the coordinates of ``box``: its channels ``main-1`` and ``cross-1`` on, and
        its rods ``rod-1-1`` on, by main.

    Raises
    ------
    SupportError
        The rectangle is too small, there is no room beside a column, or a main passes under fewer
        than two beams.
    """
    x0, y0, x1, y1 = box
    deep = profile(profile_).height_mm
    main_z = z_mm + 2 * deep  # the mains' top
    if min(main_mm, cross_mm, rod_mm) <= 0 or x1 - x0 < 2 * END_MM or y1 - y0 < 2 * END_MM:
        raise SupportError(f"{name}: a grid needs a size and spacings.")
    if top_mm <= main_z:
        raise SupportError(f"{name}: its channels reach {main_z:g} mm, over the {top_mm:g} mm they "
                           "hang from.")  # fmt: skip
    anchor = anchor or anchor_for("steel" if beams else "concrete")
    turned = along == "y"

    def flat(b: Box) -> Box:
        return (b[1], b[0], b[3], b[2]) if turned else b

    u0, v0, u1, v1 = flat(box)  # u along the mains, v across them
    off = profile(profile_).width_mm / 2
    solid = [flat(c) for c in columns]
    solid = [c for c in solid if c[0] < u1 and c[2] > u0 and c[1] < v1 and c[3] > v0]
    over = [flat(b) for b in beams]
    pad = off + COLUMN_MM
    ends = (u0 + off, u1 - off), (v0 + off, v1 - off)
    stands = [(c[1] - pad, c[3] + pad) for c in solid]
    mains = [_beside(v, stands, *ends[1], name) for v in _even(*ends[1], main_mm)]
    rods = []
    for v in mains:
        if over:
            under = [(b[0], b[2]) for b in over if b[1] <= v <= b[3]]
            rods.append(_under(under, u0 + off, u1 - off, rod_mm))
            if len(rods[-1]) < 2:
                raise SupportError(f"{name}: the main at {v:g} mm passes under {len(rods[-1])} of "
                                   "the beams; it needs two.")  # fmt: skip
        else:
            rods.append(_even(u0 + END_MM, u1 - END_MM, rod_mm))
    taken = [(c[0] - pad, c[2] + pad) for c in solid]
    taken += [(u - ROD_MM, u + ROD_MM) for row in rods for u in row]
    crosses = [_beside(u, taken := _joined(taken), *ends[0], name)
               for u in _even(*ends[0], cross_mm)]  # fmt: skip
    for what, lines in (("mains", mains), ("cross channels", crosses)):
        if any(b - a < 2 * off for a, b in pairwise(sorted(lines))):
            raise SupportError(f"{name}: two {what} meet beside a column: space them further.")

    def at(u: float, v: float) -> tuple[float, float]:
        return (v, u) if turned else (u, v)

    members = [Member(f"main-{i}", at(u0, v), at(u1, v), main_z, profile_, hole)
               for i, v in enumerate(mains, 1)]  # fmt: skip
    members += [Member(f"cross-{i}", at(u, v0), at(u, v1), main_z - deep, profile_, hole)
                for i, u in enumerate(crosses, 1)]  # fmt: skip
    bottom = main_z - deep - ROD_TAIL_MM
    hangers = [Hanger(f"rod-{i}-{j}", *at(u, v), top_mm, bottom, size, anchor)
               for i, (v, row) in enumerate(zip(mains, rods, strict=True), 1)
               for j, u in enumerate(row, 1)]  # fmt: skip
    joints = [Joint(f"cross-{j}", f"main-{i}", 1, nut)
              for j in range(1, len(crosses) + 1) for i in range(1, len(mains) + 1)]  # fmt: skip
    return Frame(name, tuple(members), tuple(hangers), tuple(joints))


def _joined(spans: Iterable[Span]) -> list[Span]:
    """Spans with those that overlap made one."""
    out: list[Span] = []
    for a, b in sorted(spans):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


def grid_loads(grid: Frame, box: Box, kg: float, name: str = "") -> list[Load]:
    """What hangs from a grid, shared among the cross channels it is under or between.

    Parameters
    ----------
    grid
        A frame from ``ceiling_grid``.
    box
        Where it hangs in plan, x0, y0, x1, y1; no size at all for one point.
    kg
        Its weight, spread evenly over the box. What lies between two cross channels loads each by
        how near it is, as a short channel across them would.
    name
        What it is.

    Returns
    -------
    list[Load]
        The loads, for ``supports.checks.analyze``.

    Raises
    ------
    SupportError
        Some of it is outside the grid's outermost cross channels, or past their ends.
    """
    crosses = [m for m in grid.members if m.name.startswith("cross-")]
    if not crosses:
        raise SupportError(f"{grid.name} has no cross channels.")
    run = 0 if crosses[0].start[1] == crosses[0].end[1] else 1  # the axis they run along
    lines = sorted((m.start[1 - run], m) for m in crosses)
    a, b = box[1 - run], box[3 - run]
    lo, hi = box[run], box[run + 2]
    first = lines[0][1].start[run]
    if a < lines[0][0] or b > lines[-1][0] or lo < first or hi > lines[0][1].end[run]:
        raise SupportError(f"{grid.name}: {name or 'a load'} is not all under the grid.")
    share = dict.fromkeys((m.name for _, m in lines), 0.0)
    for (p, left), (q, right) in pairwise(lines):
        s, e = max(a, p), min(b, q)
        if s > e or (s == e and b > a) or (b == a == q and q != lines[-1][0]):
            continue
        part = kg if b == a else kg * (e - s) / (b - a)
        far = ((s + e) / 2 - p) / (q - p)
        share[left.name] += part * (1 - far)
        share[right.name] += part * far
    spread = None if hi == lo else hi - first
    return [Load(n, got, lo - first, spread, name) for n, got in share.items() if got > 0]


def beam_bridge(name: str, span_mm: float, tiers: Sequence[Tier], *, z_mm: float,
                at_mm: float | None = None, bearing_mm: float = 75.0,
                bridge: str = "41x83-12ga", hole: str = "slotted", size: str = "3/8",
                seat: str = "beam-seat", strut: str = "41x41-12ga") -> Frame:  # fmt: skip
    """A channel from beam to beam with a trapeze under it, for what runs along the beams.

    Parameters
    ----------
    name
        The frame's name.
    span_mm
        From the middle of one beam to the middle of the other.
    tiers
        The levels of the trapeze.
    z_mm
        The beams' underside: the bridge's top.
    at_mm
        Where the trapeze's middle is, from the first beam; halfway when left out.
    bearing_mm
        How far the bridge reaches past the middle of each beam.
    bridge, hole
        The bridge's channel and its holes.
    size, seat
        The rods' size, and what holds the bridge to each beam.
    strut
        The channel of the trapeze's struts.

    Returns
    -------
    Frame
        The frame, along x with the first beam at 0: its ``bridge``, struts ``tier-1`` on and rods.

    Raises
    ------
    SupportError
        The trapeze reaches past a beam, or into the bridge.
    """
    under = z_mm - profile(bridge).height_mm
    if tiers and max(t.z_mm for t in tiers) >= under:
        raise SupportError(f"{name}: a tier is not under the bridge, whose underside is at "
                           f"{under:g} mm.")  # fmt: skip
    mid = span_mm / 2 if at_mm is None else at_mm
    hung = trapeze(name, tiers, under, profile=strut, hole=hole, size=size)
    reach = max(m.length_mm for m in hung.members) / 2
    if not reach <= mid <= span_mm - reach:
        raise SupportError(f"{name}: the trapeze is {2 * reach:g} mm wide and does not fit between "
                           "the beams there.")  # fmt: skip
    over = Member("bridge", (-bearing_mm, 0), (span_mm + bearing_mm, 0), z_mm, bridge, hole)
    struts = [replace(m, start=(m.start[0] + mid, 0), end=(m.end[0] + mid, 0))
              for m in hung.members]  # fmt: skip
    rods = [replace(h, x_mm=h.x_mm + mid, hung_from="bridge") for h in hung.hangers]
    seats = [Seat(f"seat-{i}", "bridge", v + bearing_mm, seat)
             for i, v in enumerate((0, span_mm), 1)]  # fmt: skip
    return Frame(name, (over, *struts), tuple(rods), (), tuple(seats))
