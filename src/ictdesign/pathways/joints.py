"""Every joint in a layout's metal trays: where it is, and whether it needs a bonding jumper.

A tray run is made of pieces, and each place two of them meet is a chance for the tray to stop being
one conductor. ``joints`` finds them all: the splices between sections, the turns made on site in
a wire basket, whose wires are cut, the expansion splices a long run needs, and the gaps where two
trays stop short of each other. Where a tray goes over an expansion joint of the building
(``Floor.joints``), it has an expansion splice there too.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("Hall", rect(0, 0, 100000, 6000), ceiling_mm=3600))
>>> lay.pathways += [
...     Pathway("Long", ((500, 1000), (99500, 1000)), product="generic:ladder-12x4"),
...     Pathway("Room", ((500, 3000), (5000, 3000)), product="generic:basket-12x4"),
...     Pathway("Hallway", ((5400, 3000), (9000, 3000), (9000, 5000)),
...             product="generic:basket-12x4")]
>>> found = joints(lay)
>>> for kind in ("splice", "expansion", "site-turn", "gap"):
...     here = [j for j in found if j.kind == kind]
...     print(kind, len(here), sum(j.jumpers for j in here))
splice 28 0
expansion 1 2
site-turn 1 1
gap 1 1

``growth_mm`` is how much a run moves with heat, and ``check_joints`` warns of a straight run that
needs an expansion splice and of a gap to bond across:

>>> round(growth_mm("aluminum", 99, 14), 1)
32.0
>>> for p in check_joints(lay):
...     print(p.kind, p.refs)
tray-expansion ('pathway:Long:1', 'Long')
tray-gap ('Room', 'Hallway')
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import fmt, round_up
from ..problems import Placed, Problem
from ..spaces.building_joints import sure_joints
from ..units import ft_to_m
from .assemblies import FIELD_TURNS
from .components import (
    END_PIECES,
    OPEN_TRAYS,
    Component,
    along,
    components,
    material_key,
    runs,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..spaces.floor import Layout

__all__ = ["BUILDING", "CHANGE_C", "GAP_MM", "Joint", "JointError", "check_joints",
           "growth_mm", "joint_kinds", "joints", "longest_run_m"]  # fmt: skip

CHANGE_C = 14.0  # an indoor space's warmest day less its coldest, about 25 °F: a design default
_MOVE_MM = 25.4  # the most one expansion splice takes: 1 in
FACING = math.cos(math.radians(45))
BUILDING = "building"  # the kind of a joint in a tray at an expansion joint of the building
NEAR_MM = 610.0  # a splice this near the building's joint moves to it: 2 ft
_ASIDE_MM = 3000.0  # and this far from a fitting over it, the splice goes on the straight run
GAP_MM = 1500.0  # two trays that stop this close, facing each other, are one route with a gap in it

Point = tuple[float, float]
Point3 = tuple[float, float, float]


class JointError(ICTDesignError):
    """A material or a temperature change the library can't work with."""


@dataclass(frozen=True, slots=True)
class Joint:
    """A place where two pieces of tray meet: its ``kind`` (``joint_kinds``), where it ``at``, the
    ``refs`` of the pieces or pathways it joins and the bonding ``jumpers`` it takes. At an
    expansion joint of the building they are the joint's name, the tray and the piece it crosses,
    and ``cut`` says that the tray is cut for it, as no splice is near enough to move there."""

    kind: str
    at: Point3
    refs: tuple[str, ...]
    jumpers: int
    cut: bool = False

    @property
    def key(self) -> str:
        """Its key: its kind and the last of what it joins (``joint:gap:Hallway``), after the
        building's own joint where it is at one."""
        if self.kind == BUILDING:
            return f"joint:{self.kind}:{self.refs[0]}:{self.refs[-1]}"
        return f"joint:{self.kind}:{self.refs[-1]}"


def joint_kinds() -> dict[str, dict[str, Any]]:
    """The kinds of joint in ``data/tray_joints.toml``, by slug: each one's ``label``, the
    ``jumpers`` it takes, ``why``, and a ``source``."""
    return by_slug("tray_joints", "joint")


def _growth(material: str) -> float:
    """How much a material grows, in mm for each meter and °C."""
    for row in by_slug("tray_joints", "growth").values():
        if material in row["materials"]:
            return _MOVE_MM / (ft_to_m(row["max_run_ft"]) * 25 * 5 / 9)
    raise JointError(f"No growth with heat is known for a tray of {material}.")


def growth_mm(material: str, length_m: float, change_c: float = CHANGE_C) -> float:
    """How much longer a straight run gets as it warms.

    Parameters
    ----------
    material
        The tray's material, by its slug (``components.MATERIALS``).
    length_m
        The run's length.
    change_c
        How much warmer it gets, in °C.

    Returns
    -------
    float
        The movement, in mm.
    """
    return _growth(material) * length_m * change_c


def longest_run_m(material: str, change_c: float = CHANGE_C) -> float:
    """The longest straight run that needs no expansion splice, moving no more than 1 in.

    >>> round(longest_run_m("aluminum")), round(longest_run_m("black-steel"))
    (79, 155)
    """
    if change_c <= 0:
        raise JointError("The change of temperature must be more than 0 °C.")
    return _MOVE_MM / (_growth(material) * change_c)


def _out(end: Point, near: Point) -> Point:
    """The way from ``near`` out past ``end``, as a unit vector."""
    size = math.dist(end, near) or 1.0
    return (end[0] - near[0]) / size, (end[1] - near[1]) / size


def _joined(parts: list[Component]) -> set[frozenset[str]]:
    """The pairs of pathways a fitting joins."""
    return {frozenset((a, b)) for c in parts for a in c.pathways for b in c.pathways if a != b}


def joints(layout: Layout, *, change_c: float = CHANGE_C) -> list[Joint]:
    """Every joint in the layout's open trays, by kind and then along each run.

    Parameters
    ----------
    layout
        The layout.
    change_c
        The change of temperature that expansion splices are placed for, in °C.

    Returns
    -------
    list[Joint]
        The joints. Trays of fiberglass have none: they don't conduct.
    """
    parts = [c for c in components(layout) if c.carrier in OPEN_TRAYS
             and material_key(c.product) != "fiberglass"]  # fmt: skip
    takes = {slug: row.get("jumpers", 0) for slug, row in joint_kinds().items()}
    out: list[Joint] = []

    def add(kind: str, at: Point3, *refs: str) -> None:
        out.append(Joint(kind, at, refs, takes[kind]))

    straight = [c for c in parts if c.kind == "segment"]
    mouths = [
        c
        for c in parts
        if c.kind not in ("segment", "support", "riser-support", "waterfall", *END_PIECES)
    ]
    between = [  # the second and later sections of each run
        c
        for c in straight
        if c.key.rpartition(":")[2].startswith("s") and not c.key.endswith(":s1")
    ]
    for f in mouths:
        if "hinged-splice" in f.fitted:
            add("hinge", f.points[0], f.key)
        elif f.kind in ("bend", "tee", "cross") and f.carrier in FIELD_TURNS:
            add("site-turn", f.points[0], f.key)
        else:  # a made piece: a splice at each of its arms
            for ux, uy in f.arms:
                x, y, z = f.points[0]
                add("splice", (x + ux * f.reach_mm, y + uy * f.reach_mm, z), f.key)
    for run in runs(parts):
        if run.kind != "segment":
            continue
        longest = longest_run_m(material_key(run.product), change_c) * 1000
        n = round_up(run.length_mm / longest) - 1
        (x0, y0, z), (x1, y1, _) = run.points
        spliced = [c for c in between if c.key.rpartition(":")[0] == run.key]
        for i in range(1, n + 1):  # as evenly as the splices allow
            s = i / (n + 1)
            at = (x0 + (x1 - x0) * s, y0 + (y1 - y0) * s, z)
            if spliced:
                near = min(spliced, key=lambda c: math.dist(c.points[0], at))
                spliced.remove(near)
                between.remove(near)
                add("expansion", near.points[0], run.key, near.key)
            else:
                add("expansion", at, run.key)
    at_joints = _at_building_joints(layout) if layout.floor.joints else []
    moved = {j.refs[-1] for j in at_joints if not j.cut}
    for c in between:
        if c.key not in moved:
            add("splice", c.points[0], c.key)
    out += at_joints
    ends = [(w, w.points[i], _out(w.points[i], w.points[j]))
            for w in layout.pathways for i, j in ((0, 1), (-1, -2))
            if any(c.pathway == w.name for c in straight)]  # fmt: skip
    together, seen = _joined(parts), set()
    ends = [e for e in ends if not any(frozenset((e[0].name, o.name)) in together
                                       and math.dist(e[1], q) <= 1
                                       for o, q, _ in ends if o is not e[0])]  # fmt: skip
    for i, (a, p, way) in enumerate(ends):
        for b, q, back in ends[i + 1 :]:
            pair = frozenset((a.name, b.name))
            if a is b or pair in together or pair in seen or a.service != b.service:
                continue
            here, there = (*p, a.elevation_mm), (*q, b.elevation_mm)
            across = _out(q, p)  # each has to run on toward the other
            facing = way[0] * across[0] + way[1] * across[1] >= FACING and (
                back[0] * across[0] + back[1] * across[1] <= -FACING)  # fmt: skip
            if facing and 1 < math.dist(here, there) <= GAP_MM:
                seen.add(pair)
                add("gap", ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, (here[2] + there[2]) / 2),
                    a.name, b.name)  # fmt: skip
    order = list(takes)
    return sorted(out, key=lambda j: order.index(j.kind))


def held(layout: Layout, *, change_c: float = CHANGE_C) -> dict[str, str]:
    """How the supports of each straight run with expansion splices hold the tray, so that it can
    move: ``fixed`` at the one nearest the middle between two splices, or between a splice and the
    run's end, and ``guide`` at the others, where it slides.

    Parameters
    ----------
    layout
        The layout.
    change_c
        The change of temperature that expansion splices are placed for, in °C.

    Returns
    -------
    dict[str, str]
        ``fixed`` or ``guide`` for each support, by its key. Runs with no expansion splice are left
        out: a clamp holds them at every support.
    """
    return _held(layout, joints(layout, change_c=change_c))


def _held(layout: Layout, found: Sequence[Joint]) -> dict[str, str]:
    splices = [j for j in found if j.kind in ("expansion", BUILDING)]
    if not splices:
        return {}
    parts = components(layout)
    supports = [c for c in parts if c.kind == "support" and c.carrier in OPEN_TRAYS]
    out: dict[str, str] = {}
    for run in runs(parts):
        if run.kind != "segment" or run.carrier not in OPEN_TRAYS:
            continue
        a, b = (p[:2] for p in run.points)
        level = run.points[0][2]
        slides = [s for j in splices if run.pathway == _tray_of(j) and abs(j.at[2] - level) <= 1
                  and (s := along(a, b, j.at[:2])) is not None]  # fmt: skip
        if not slides:
            continue
        here = [(s, c.key) for c in supports if c.pathway == run.pathway
                and (s := along(a, b, c.points[0][:2])) is not None]  # fmt: skip
        for low, high in pairwise((0.0, *sorted(slides), math.dist(a, b))):
            between = [(abs(s - (low + high) / 2), key) for s, key in here if low <= s <= high]
            if between:
                out |= dict.fromkeys((key for _, key in between), "guide")
                out[min(between)[1]] = "fixed"
    return out


def _tray_of(j: Joint) -> str:
    """The pathway an expansion splice is in: ``Tray`` for the run ``pathway:Tray:1``."""
    return j.refs[1] if j.kind == BUILDING else j.refs[0].split(":", 1)[1].rpartition(":")[0]


def _at_building_joints(layout: Layout) -> list[Joint]:
    """The expansion splices where open trays go over the building's expansion joints. A tray that
    goes over one in a fitting has it on the nearest straight run that goes the same way: one that
    runs along the joint would not let the tray move."""
    straight: dict[str, list[Component]] = {}
    for c in components(layout):
        if c.kind == "segment" and c.carrier in OPEN_TRAYS:
            straight.setdefault(c.pathway, []).append(c)
    jumpers = joint_kinds()[BUILDING]["jumpers"]
    out: dict[str, Joint] = {}
    for joint in sure_joints(layout):
        for w in layout.pathways:
            for a, b in pairwise(w.points):
                if w.name not in straight or (over := joint.crossed(a, b)) is None:
                    continue
                pieces = [c for c in straight[w.name] if _same_way(c, a, b)]
                if not pieces:
                    continue
                off, at, c = min(((math.dist(over, p), p, c) for c in pieces
                                  for p in [_nearest(over, c)]), key=lambda x: x[0])  # fmt: skip
                if off > _ASIDE_MM:
                    continue
                later = [o for o in pieces if _starts_at_a_splice(o)
                         and math.dist(o.points[0][:2], at) <= NEAR_MM]  # fmt: skip
                near = min(later, key=lambda o: math.dist(o.points[0][:2], at), default=None)
                metal = material_key(c.product) != "fiberglass"
                j = Joint(BUILDING, (*at, c.points[0][2]), (joint.name, w.name, (near or c).key),
                          jumpers if metal else 0, near is None)  # fmt: skip
                out.setdefault(j.key, j)
    return list(out.values())


def _same_way(c: Component, a: Point, b: Point) -> bool:
    """Whether a straight piece runs the way of the line from ``a`` to ``b``."""
    one, two = _out(c.points[0][:2], c.points[1][:2]), _out(a, b)
    return abs(one[0] * two[0] + one[1] * two[1]) >= FACING


def _starts_at_a_splice(c: Component) -> bool:
    """Whether a piece is the second or a later section of a run."""
    last = c.key.rpartition(":")[2]
    return last[:1] == "s" and last[1:].isdigit() and last != "s1"


def _nearest(p: Point, c: Component) -> Point:
    """The place on a straight piece nearest to a point."""
    (ax, ay, _), (bx, by, _) = c.points
    far = (bx - ax) ** 2 + (by - ay) ** 2
    t = ((p[0] - ax) * (bx - ax) + (p[1] - ay) * (by - ay)) / far if far else 0.0
    t = min(1.0, max(0.0, t))
    return round(ax + (bx - ax) * t, 1), round(ay + (by - ay) * t, 1)


def check_joints(layout: Layout, *, change_c: float = CHANGE_C) -> list[Problem]:
    """Straight runs that need an expansion splice (``tray-expansion``), and gaps between trays
    that need a bonding jumper (``tray-gap``), as warnings.

    Parameters
    ----------
    layout
        The layout.
    change_c
        The change of temperature the trays see, in °C.

    Returns
    -------
    list[Problem]
        The warnings.
    """
    out: list[Problem] = []
    found = joints(layout, change_c=change_c)
    kinds = joint_kinds()
    by_key = {c.key: c for c in runs(components(layout))}
    count: dict[str, int] = {}
    for j in found:
        if j.kind == "expansion":
            count[j.refs[0]] = count.get(j.refs[0], 0) + 1
    for key, n in count.items():
        run = by_key[key]
        moves = growth_mm(material_key(run.product), run.length_mm / 1000, change_c)
        out.append(Problem(
            "tray-expansion", f"{run.pathway} runs straight for "
            f"{fmt(run.length_mm / 1000, 'length_m')} and moves {fmt(moves, 'mm', places=0)} over "
            f"{change_c:g} °C: put in {n} expansion splice{'s' if n > 1 else ''}, each with two "
            "bonding jumpers.", (key, run.pathway), "warning",
            kinds["expansion"]["source"]))  # fmt: skip
    for j in found:
        if j.kind == "gap":
            out.append(Placed("tray-gap", f"{j.refs[0]} and {j.refs[1]} stop short of each other: "
                              "bond across the gap with a jumper.", j.refs, "warning",
                              kinds["gap"]["source"], at_mm=j.at))  # fmt: skip
    return out
