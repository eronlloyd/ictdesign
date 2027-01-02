"""The bends of a pathway between two points: each one, and what they add up to.

Every bend a cable is pulled round makes the pull harder, so conduit is held to a number of
degrees between pull points. The count takes in every turn on the plan and every one up or down, and
turns to opposite sides add up: they don't cancel. ``bends`` lists them for a pathway, for several
that run on into one another, or for a whole system (``pathways.systems``), and ``total_bend_deg``
adds them up:

>>> from ictdesign.pathways.moves import go_over
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> duct = Keepout("Duct", rect(3000, 0, 700, 3000), "duct", 2550, 2900)
>>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3900, keepouts=[duct]))
>>> line = Pathway("C-3", ((500, 1500), (8000, 1500), (8000, 5500)), 55.8, 2700,
...                product="conduit:emt-53")
>>> hall.pathways += go_over(line, duct)
>>> run = [w.name for w in hall.pathways]
>>> for b in bends(hall, run):
...     print(b.number, b.plane, b.way, f"{b.turn_deg:g}, {b.total_deg:g} so far")
1 elevation up 45, 45 so far
2 elevation level 45, 90 so far
3 elevation down 45, 135 so far
4 elevation level 45, 180 so far
5 plan right 90, 270 so far
>>> total_bend_deg(hall, run)
270.0

``start`` and ``end`` ask for the bends between two points of the run, each a pull box's tag or a
point on the plan:

>>> total_bend_deg(hall, run, start=(6500, 1500))
90.0

A pathway system has both as methods, ``System.bends`` and ``System.total_bend_deg``. Pathways that
branch have no one way from end to end, so they raise a ``BendError`` that says where the branch is.
``mark`` numbers the bends on a plan or a 3D view, and ``bend_table`` lists them for a sheet.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import combinations, pairwise
from typing import TYPE_CHECKING, Literal

from ..errors import ICTDesignError
from ..precision import EPS, fmt

if TYPE_CHECKING:
    from ..draw import Drawing
    from ..draw.label_rules import LabelRule
    from ..draw.sheets import Table
    from ..geometry.plan import Box
    from ..routing.bends import BendPoint
    from ..spaces.floor import Layout, Pathway

__all__ = ["Bend", "BendError", "bend_table", "bends", "mark", "total_bend_deg"]

Plane = Literal["plan", "elevation"]
Point = tuple[float, float]
Point3 = tuple[float, float, float]
End = tuple[str, int]  # a pathway's name, and 0 for its start or 1 for its end
COLOR = "#1864ab"
TIGHT = "#c92a2a"  # a bend too tight for the cable


class BendError(ICTDesignError, ValueError):
    """Pathways whose bends can't be listed one after another, or a point that isn't on them."""


@dataclass(frozen=True, slots=True)
class Bend:
    """One bend on the way along a run.

    Attributes
    ----------
    number
        Its place in the list, from 1.
    pathway
        The pathway it is on, or the one it leads out of.
    at
        Where it is: its corner on the plan, and the height of the pathway over the floor.
    turn_deg
        The angle the pathway turns through: 0 is straight on.
    plane
        ``plan`` for a turn on the level, ``elevation`` for one up or down.
    way
        Where it goes: ``left`` or ``right`` on the plan, ``up``, ``down`` or back to ``level``.
    along_mm
        How far along the run its corner is, from where the list starts.
    total_deg
        What the bends come to, this one with them.
    on
        The middle of the bend itself, on the centerline of the elbow that rounds the corner.
    """

    number: int
    pathway: str
    at: Point3
    turn_deg: float
    plane: Plane
    way: str
    along_mm: float
    total_deg: float
    on: Point3


@dataclass(frozen=True, slots=True)
class _Joint:
    """Where two pathways run on into one another: the end of each, how much longer a change of
    level makes the way, and the turns there, each with its height, seen from the first."""

    one: End
    two: End
    extra_mm: float
    turns: tuple[tuple[float, float], ...]  # degrees, and the height


def turn_deg(a: Point, b: Point, c: Point) -> float:
    """How far a line through three points turns at the middle one."""
    return abs(_signed_deg(a, b, c))


def _signed_deg(a: Point, b: Point, c: Point) -> float:
    """The same, over 0 for a turn to the right, where y runs down the plan."""
    ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], c[0] - b[0], c[1] - b[1]
    if math.hypot(ux, uy) == 0 or math.hypot(vx, vy) == 0:
        return 0.0
    return math.degrees(math.atan2(ux * vy - uy * vx, ux * vx + uy * vy))


def _joints(layout: Layout, names: Iterable[str]) -> list[_Joint]:
    """Every place where two of the pathways named, and no more of them, run on into one
    another."""
    from .components import SNAP_MM, _links, carrier_of, components

    named = set(names)
    pipes = [w for w in layout.pathways if w.name in named]
    out = []
    ends = [(w, i, w.points[-i]) for w in pipes for i in (0, 1)]
    for a, b in combinations(ends, 2):
        if a[0] is b[0] or math.dist(a[2], b[2]) > SNAP_MM or a[0].service != b[0].service:
            continue
        if abs(a[0].elevation_mm - b[0].elevation_mm) > SNAP_MM:
            continue
        if len(_meet(ends, a)) == 2:
            before, after = _inner(a[0], a[1]), _inner(b[0], b[1])
            out.append(_Joint((a[0].name, a[1]), (b[0].name, b[1]), 0.0,
                              ((turn_deg(before, a[2], after), a[0].elevation_mm),)))  # fmt: skip
    links = [lk for lk in _links(layout, {w.name: carrier_of(w) for w in layout.pathways})
             if {lk.ends.name, lk.other.name} <= named
             and len(lk.arms[lk.other.name]) == 1]  # fmt: skip
    if links:
        turn = {c.key: c.angle_deg or 90.0 for c in components(layout) if c.vertical}
        for lk in links:
            one, two = ((w.name, int(math.dist(w.points[0], lk.point) > SNAP_MM))
                        for w in (lk.ends, lk.other))  # fmt: skip
            deg = turn.get(f"fitting:{lk.base}:top", 90.0)
            rise = abs(lk.ends.elevation_mm - lk.other.elevation_mm)
            out.append(_Joint(one, two, rise / math.sin(math.radians(deg)) - (
                0.0 if deg == 90 else rise / math.tan(math.radians(deg))),
                ((deg, lk.ends.elevation_mm), (deg, lk.other.elevation_mm))))  # fmt: skip
    return out


def _meet(ends: Sequence[tuple[Pathway, int, Point]], at: tuple[Pathway, int, Point]
          ) -> list[tuple[Pathway, int, Point]]:  # fmt: skip
    """The ends in one place with this one."""
    from .components import SNAP_MM

    return [e for e in ends if math.dist(e[2], at[2]) <= SNAP_MM
            and abs(e[0].elevation_mm - at[0].elevation_mm) <= SNAP_MM]  # fmt: skip


def _leaving(w: Pathway, at: Point) -> int:
    """How many ways a pathway goes from a point on it: one from an end, two from the middle."""
    from .components import SNAP_MM

    return 2 - sum(math.dist(p, at) <= SNAP_MM for p in (w.points[0], w.points[-1]))


def _inner(w: Pathway, end: int) -> Point:
    """The point of a pathway next to one of its ends."""
    return w.points[-2] if end else w.points[1]


def _named(layout: Layout, of: str | Sequence[str]) -> tuple[str, list[str]]:
    """What is asked for, in words, and its pathways."""
    if not hasattr(layout, "floor"):
        raise BendError("The bends of duct routes are in pathways.underground.bends.")
    known = {w.name for w in layout.pathways}
    if isinstance(of, str):
        system = next((s for s in layout.systems if s.name == of), None)
        said, names = of, list(system.pathways) if system else [of]
    else:
        said, names = ", ".join(of), list(of)
    lost = [n for n in names if n not in known]
    if lost or not names:
        raise BendError(f"No pathway or system is named {', '.join(lost) or said or 'nothing'}.")
    return said, list(dict.fromkeys(names))


def _branch(layout: Layout, names: Sequence[str]) -> tuple[Point, set[str]] | None:
    """The first place where three or more ways leave one point, and the pathways there."""
    from .components import _links, carrier_of, components

    mine = set(names)
    ends = [(w, i, w.points[-i]) for w in layout.pathways if w.name in mine for i in (0, 1)]
    for e in ends:
        if len(met := _meet(ends, e)) > 2:
            return e[2], {w.name for w, _, _ in met}
    ways = {w.name: w for w in layout.pathways}
    for c in components(layout):
        both = mine & set(c.pathways)
        if (len(c.arms) > 2 and len(both) > 1 and not c.vertical
                and sum(_leaving(ways[n], c.points[0][:2]) for n in both) > 2):  # fmt: skip
            return c.points[0][:2], both
    for lk in _links(layout, {w.name: carrier_of(w) for w in layout.pathways}):
        both = {lk.ends.name, lk.other.name}
        if both <= mine and len(lk.arms[lk.other.name]) > 1:
            return lk.point, both
    return None


def _walk(layout: Layout, said: str, names: Sequence[str]) -> tuple[
        list[tuple[Pathway, bool]], dict[End, tuple[End, _Joint]]]:  # fmt: skip
    """The pathways in the order a cable goes through them, each with whether it is drawn the
    other way, and what joins their ends."""
    ways = {w.name: w for w in layout.pathways}
    if found := _branch(layout, names):
        (x, y), there = found
        names_there = sorted(there)
        raise BendError(f"{said} branches at ({fmt(x, 'mm')}, {fmt(y, 'mm')}), where "
                        f"{', '.join(names_there[:-1])} and {names_there[-1]} meet, so there is "
                        "no one way from end to end. Name the pathways of one way "
                        "through.")  # fmt: skip
    joined: dict[End, tuple[End, _Joint]] = {}
    for j in _joints(layout, names):
        joined[j.one], joined[j.two] = (j.two, j), (j.one, j)
    end: End = (names[0], 0)
    seen = {names[0]}
    while end in joined and joined[end][0][0] not in seen:  # back to where the run starts
        other, side = joined[end][0]
        seen.add(other)
        end = (other, 1 - side)
    if end in joined:
        raise BendError(f"{said} closes on itself, so it has no two ends.")
    out: list[tuple[Pathway, bool]] = []
    while True:
        out.append((ways[end[0]], bool(end[1])))
        on = joined.get((end[0], 1 - end[1]))
        if on is None:
            break
        end = on[0]
    if left := [n for n in names if n not in {w.name for w, _ in out}]:
        raise BendError(f"{said} isn't one run: {', '.join(left)} "
                        f"{'is' if len(left) == 1 else 'are'} not joined end to end with "
                        f"{out[0][0].name}.")  # fmt: skip
    if out[-1][0].name == names[0] and len(out) > 1:  # start at the pathway named first
        out = [(w, not back) for w, back in reversed(out)]
    return out, joined


def _run(layout: Layout, of: str | Sequence[str]) -> tuple[str, list[Bend], list[
        tuple[str, float, Point, Point]]]:  # fmt: skip
    """What was asked for, every bend from end to end, and the straight pieces: the pathway of
    each, how far along it starts, and its ends."""
    said, names = _named(layout, of)
    order, joined = _walk(layout, said, names)
    found: list[Bend] = []
    pieces: list[tuple[str, float, Point, Point]] = []
    along = 0.0

    def add(w: Pathway, at: Point, z: float, turn: float, way: str, u: Point3, v: Point3,
            back_mm: float = 0.0) -> None:  # fmt: skip
        """The bend at a corner, ``back_mm`` before where the walk is now, from one way into the
        next."""
        if turn > EPS:
            plane: Plane = "plan" if way in ("left", "right") else "elevation"
            found.append(Bend(0, w.name, (at[0], at[1], z), turn, plane, way, along - back_mm, 0.0,
                              _middle(w, (at[0], at[1], z), turn, u, v)))  # fmt: skip

    first, drawn_back = order[0]
    if first.foot_mm is not None and not drawn_back:  # it comes up from the floor
        along += first.elevation_mm - first.foot_mm
        add(first, first.points[0], first.elevation_mm, 90.0, "level", (0.0, 0.0, 1.0),
            _flat(*first.points[:2]))  # fmt: skip
    for n, (w, back) in enumerate(order):
        points = [(float(x), float(y)) for x, y in (w.points[::-1] if back else w.points)]
        for i, (a, b) in enumerate(pairwise(points)):
            pieces.append((w.name, along, a, b))
            along += math.dist(a, b)
            if i + 2 < len(points):
                turn = _signed_deg(a, b, points[i + 2])
                add(w, b, w.elevation_mm, abs(turn), "right" if turn > 0 else "left",
                    _flat(a, b), _flat(b, points[i + 2]))  # fmt: skip
        if n + 1 == len(order):
            break
        after, other_way = order[n + 1]
        joint = joined[w.name, 0 if back else 1][1]
        at, on = points[-1], _inner(after, int(other_way))
        u, v = _flat(points[-2], at), _flat(at, on)
        if len(joint.turns) == 1:
            turn = _signed_deg(points[-2], at, on)
            add(w, at, w.elevation_mm, abs(turn), "right" if turn > 0 else "left", u, v)
            continue
        rise, deg = after.elevation_mm - w.elevation_mm, joint.turns[0][0]
        cos = 0.0 if deg == 90 else math.cos(math.radians(deg))
        sin = math.copysign(math.sin(math.radians(deg)), rise)
        half = abs(rise * cos / sin) / 2  # the corners stand this far each side of where they meet
        slope = (u[0] * cos, u[1] * cos, sin)
        add(w, (at[0] - u[0] * half, at[1] - u[1] * half), w.elevation_mm, deg,
            "up" if rise > 0 else "down", u, slope, half)  # fmt: skip
        along += joint.extra_mm
        add(w, (at[0] + u[0] * half, at[1] + u[1] * half), after.elevation_mm, deg, "level",
            slope, v, -half)  # fmt: skip
    last, drawn_back = order[-1]
    if last.foot_mm is not None and drawn_back:
        add(last, last.points[0], last.elevation_mm, 90.0, "down",
            _flat(last.points[1], last.points[0]), (0.0, 0.0, -1.0))  # fmt: skip
        along += last.elevation_mm - last.foot_mm
    pieces.append(("", along, pieces[-1][3], pieces[-1][3]))
    return said, found, pieces


def _flat(a: Point, b: Point) -> Point3:
    """The way from one plan point to another, 1 long."""
    size = math.dist(a, b) or 1.0
    return (b[0] - a[0]) / size, (b[1] - a[1]) / size, 0.0


def _middle(w: Pathway, at: Point3, turn_deg: float, u: Point3, v: Point3) -> Point3:
    """The middle of the elbow that rounds a corner, on the pathway's centerline."""
    from .components import carrier_of, sweep_radius

    carrier, made = carrier_of(w)
    across = made.outer_mm if u[2] == v[2] == 0 else made.depth_mm
    radius = sweep_radius(w, carrier, made, (at[0], at[1]))[0] + across / 2
    inward = [q - p for p, q in zip(u, v, strict=True)]
    size = math.hypot(*inward)
    off = radius * (1 / math.cos(math.radians(turn_deg) / 2) - 1) / size if size > EPS else 0.0
    x, y, z = (p + off * d for p, d in zip(at, inward, strict=True))
    return x, y, z + made.depth_mm / 2


def _place(layout: Layout, said: str, pieces: Sequence[tuple[str, float, Point, Point]],
           at: str | Point) -> float:  # fmt: skip
    """How far along the run a pull box or a point is."""
    from .components import SNAP_MM, along
    from .drops import PullBox

    on: set[str] | None = None
    if isinstance(at, str):
        box = next(
            (b for b in layout.pathway_items if isinstance(b, PullBox) and b.tag == at), None
        )
        if box is None:
            raise BendError(f"No pull box is tagged {at}.")
        name, on, p = at, {box.pathway}, (box.x_mm, box.y_mm)
    else:
        name, p = f"The point ({fmt(at[0], 'mm')}, {fmt(at[1], 'mm')})", (at[0], at[1])
    for pathway, start, a, b in pieces[:-1]:
        if (on is None or pathway in on) and (t := along(a, b, p)) is not None:
            return start + t
    if on is not None and math.dist(pieces[-1][2], p) <= SNAP_MM:
        return pieces[-1][1]
    raise BendError(f"{name} isn't on {said}.")


def bends(layout: Layout, of: str | Sequence[str], *, start: str | Point | None = None,
          end: str | Point | None = None) -> tuple[Bend, ...]:  # fmt: skip
    """Every bend of a run, in the order a cable meets them.

    Works for any pathway that turns: conduit, tray, raceway. The pathways may be given in any order
    and drawn in either direction. The list goes from the free end nearest the first one named, or
    from ``start`` to ``end``.

    Parameters
    ----------
    layout
        The layout.
    of
        A pathway's name, a system's, or the names of pathways that run on into one another.
    start
        Where to start counting: a pull box's tag or a point (x, y) on the plan. The run's
        first end when None.
    end
        Where to stop, given the same way. The run's other end when None. When it comes before
        ``start``, the bends are listed the other way round.

    Returns
    -------
    tuple[Bend, ...]
        The bends. A bend right at ``start`` isn't among them, and one right at ``end`` is.

    Raises
    ------
    BendError
        The pathways branch, close on themselves or aren't joined, a name isn't in the layout, or
        a point isn't on the run.
    """
    said, found, pieces = _run(layout, of)
    whole = pieces[-1][1]
    first = 0.0 if start is None else _place(layout, said, pieces, start)
    last = whole if end is None else _place(layout, said, pieces, end)
    # a point where the run stands up from the floor is its foot, not the bend over it
    foot_mm, top_mm = pieces[0][1], pieces[-2][1] + math.dist(*pieces[-2][2:])
    if not isinstance(start, str):
        first = _to_foot(first, foot_mm, top_mm, whole)
    if not isinstance(end, str):
        last = _to_foot(last, foot_mm, top_mm, whole)
    if last < first:
        turned = {"left": "right", "right": "left"}
        found = [replace(b, along_mm=whole - b.along_mm, way=turned.get(b.way, b.way))
                 for b in reversed(found)]  # fmt: skip
        found = _level_last(found)
        first, last = whole - first, whole - last
    out: list[Bend] = []
    total = 0.0
    for b in found:
        if (start is None or b.along_mm > first + EPS) and b.along_mm <= last + EPS:
            total += b.turn_deg
            out.append(replace(b, number=len(out) + 1, turn_deg=round(b.turn_deg, 1),
                               along_mm=round(b.along_mm - first, 1),
                               total_deg=round(total, 1)))  # fmt: skip
    return tuple(out)


def _to_foot(at_mm: float, foot_mm: float, top_mm: float, whole_mm: float) -> float:
    """How far along a place is, where one over the foot of a riser means that foot."""
    if at_mm <= foot_mm + EPS:
        return 0.0
    return whole_mm if at_mm >= top_mm - EPS else at_mm


def _level_last(found: list[Bend]) -> list[Bend]:
    """The bends of a run walked backward, whose climbs start where they ended."""
    out = list(found)
    if found and found[0].way in ("up", "down"):  # up from the floor at what was the far end
        out[0] = replace(found[0], way="level")
    if found and found[-1].plane == "elevation" and found[-1].way == "level":  # down to the floor
        out[-1] = replace(found[-1], way="down")
    for i, (a, b) in enumerate(pairwise(found)):
        if a.plane == "elevation" and a.way == "level" and b.plane == "elevation":
            out[i] = replace(a, way="down" if a.at[2] > b.at[2] else "up")
            out[i + 1] = replace(b, way="level")
    return out


def total_bend_deg(layout: Layout, of: str | Sequence[str], *, start: str | Point | None = None,
                   end: str | Point | None = None) -> float:  # fmt: skip
    """What the bends of a run add up to, in degrees.

    Parameters
    ----------
    layout
        The layout.
    of
        A pathway's name, a system's, or the names of pathways that run on into one another.
    start
        Where to start counting, as for ``bends``.
    end
        Where to stop.

    Returns
    -------
    float
        The total, on the plan and in elevation together.

    Raises
    ------
    BendError
        As for ``bends``.
    """
    found = bends(layout, of, start=start, end=end)
    return found[-1].total_deg if found else 0.0


def mark(drawing: Drawing, found: Sequence[Bend] | Sequence[BendPoint], *,
         project: Callable[[Point3], tuple[float, float, float]] | None = None,
         text_mm: float = 130.0) -> Drawing:  # fmt: skip
    """The bends numbered on a view of the layout: a dot on each, and its number and angle beside
    it.

    Parameters
    ----------
    drawing
        A plan of the layout (``pathways.detail.pathway_plan``) or a 3D view of its model
        (``ifc.view.model_view``). The marks are added to it.
    found
        What ``bends`` gave, or the bends of a cable (``pathways.routing.RoutedCable.bend_points``),
        where one too tight for it is red.
    project
        A 3D view's ``ifc.view.projection`` with ``plan=True``; straight down by default.
    text_mm
        The height of the text, on the floor.

    Returns
    -------
    Drawing
        The drawing.
    """
    from ..draw import Circle, Line, Rect, Text
    from ..draw.text import text_width

    spots: dict[Point, list[_Mark]] = {}
    for b in map(_mark_of, found):  # on a plan, the two bends of a riser are in one place
        x, y = (b.on[0], b.on[1]) if project is None else project(b.on)[:2]
        spots.setdefault((round(x, 1), round(y, 1)), []).append(b)
    taken = _clear_of(list(spots), text_mm)
    vx, vy, vw, vh = drawing.view
    labels = []
    for at, there in spots.items():
        text = ", ".join(f"{b.number}: {b.turn_deg:g}°" for b in there)
        wide = text_width(text, text_mm) + text_mm
        box = _beside(at, wide, text_mm * 1.7, text_mm, taken, (vx, vy, vx + vw, vy + vh))
        taken.append(box)
        labels.append((at, there, text, box))
    line = text_mm / 12
    for at, there, _, (x0, y0, x1, y1) in labels:
        color = TIGHT if any(b.tight for b in there) else COLOR
        drawing.add(Line(*at, (x0 + x1) / 2, (y0 + y1) / 2, stroke=color, width=line,
                         layer="bends"))  # fmt: skip
    for at, there, text, (x0, y0, x1, y1) in labels:
        color = TIGHT if any(b.tight for b in there) else COLOR
        said = "; ".join(b.said for b in there)
        drawing.add(
            Circle(*at, r=text_mm * 0.3, fill=color, stroke=None, layer="bends", title=said),
            Rect(x0, y0, x1 - x0, y1 - y0, rx=text_mm / 4, fill="#ffffff", stroke=color,
                 width=line, layer="bends", title=said),
            Text((x0 + x1) / 2, (y0 + y1) / 2, text, text_mm, color=color,
                 layer="bends"))  # fmt: skip
    return drawing


def _label(drawing: Drawing, text: str, line: Sequence[tuple[Point3, Point3]], *, tight: bool,
           project: Callable[[Point3], tuple[float, float, float]] | None,
           text_mm: float) -> Drawing:  # fmt: skip
    """One label for a whole run, tied to the middle of its longest straight and clear of the text
    on the drawing."""
    from ..draw import Line, Rect, Text
    from ..draw._clear import outlines
    from ..draw.drawing import text_box
    from ..draw.text import text_width

    if not line:
        raise BendError(f"There is nothing to label with {text!r}.")

    def flat(p: Point3) -> Point:
        x, y = (p[0], p[1]) if project is None else project(p)[:2]
        return (x, y)

    drawn = [(flat(a), flat(b)) for a, b in line]
    vx, vy, vw, vh = drawing.view

    def rank(e: tuple[Point, Point]) -> tuple[bool, float]:
        """A straight whose middle shows comes first, then a longer one."""
        x, y = (e[0][0] + e[1][0]) / 2, (e[0][1] + e[1][1]) / 2
        return vx <= x <= vx + vw and vy <= y <= vy + vh, round(math.dist(*e), 1)

    a, b = max(drawn, key=rank)
    at = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    taken = [box for e in drawn for box in _clear_of(e, text_mm)]
    for it in drawing.items:
        if isinstance(it, Text) and it.text:
            xs, ys = zip(*text_box(it), strict=True)
            taken.append((min(xs), min(ys), max(xs), max(ys)))
        elif isinstance(it, Rect) and it.layer == "bends":
            taken.append((it.x, it.y, it.x + it.w, it.y + it.h))
    wide = text_width(text, text_mm) + text_mm
    if project is None:
        taken += outlines(drawing, vw * vh, text_mm * 0.4)  # off the walls
    x0, y0, x1, y1 = _beside(at, wide, text_mm * 1.7, text_mm, taken, (vx, vy, vx + vw, vy + vh))
    middle = ((x0 + x1) / 2, (y0 + y1) / 2)
    color = TIGHT if tight else COLOR
    return drawing.add(
        Line(*at, *middle, stroke=color, width=text_mm / 12, layer="bends"),
        Rect(x0, y0, x1 - x0, y1 - y0, rx=text_mm / 4, fill=color, stroke=color,
             width=text_mm / 12, layer="bends", title=text),
        Text(*middle, text, text_mm, color="#ffffff", layer="bends"))  # fmt: skip


def _label_by(drawing: Drawing, rule: LabelRule, record: Mapping[str, object],
              runs: Sequence[Sequence[Point3]],
              project: Callable[[Point3], tuple[float, float, float]] | None,
              text_mm: float) -> Drawing:  # fmt: skip
    """The labels a rule asks for on one run, drawn as some lines: one on the longest, and with
    ``repeat`` more."""
    from ..draw.label_rules import Thing, place

    def flat(p: Point3) -> Point:
        x, y = (p[0], p[1]) if project is None else project(p)[:2]
        return (x, y)

    lines = [tuple(flat(p) for p in run) for run in runs]
    rule = replace(rule, per=rule.per or "id", size=text_mm if rule.size is None else rule.size)
    return place(drawing, [rule], parts=[Thing(record, (at,), at) for at in lines])[0]


@dataclass(frozen=True, slots=True)
class _Mark:
    """What ``mark`` shows of a bend, of a pathway or of a cable."""

    number: str
    turn_deg: float
    on: tuple[float, float, float]
    said: str
    tight: bool = False


def _mark_of(b: Bend | BendPoint) -> _Mark:
    if isinstance(b, Bend):
        return _Mark(str(b.number), b.turn_deg, b.on, f"{b.number}. {b.turn_deg:g}° {b.way}, "
                     f"{b.total_deg:g}° so far")  # fmt: skip
    radius = "in free air" if b.radius_mm is None else f"inside radius {fmt(b.radius_mm, 'mm')}"
    least = f", least {fmt(b.need_mm, 'mm', places=0)}" if b.need_mm else ""
    return _Mark(b.name, b.turn_deg, b.at, f"{b.name}. {b.turn_deg:g}°, {radius}{least}: {b.risk}",
                 b.risk in ("tight", "square"))  # fmt: skip


def _clear_of(spots: Sequence[Point], text_mm: float) -> list[Box]:
    """Boxes along the lines from bend to bend, for the labels to stay off."""
    r = text_mm * 0.4
    out = [(x - r, y - r, x + r, y + r) for x, y in spots]
    for a, b in pairwise(spots):
        for i in range(1, n := math.ceil(math.dist(a, b) / text_mm)):
            x, y = (p + (q - p) * i / n for p, q in zip(a, b, strict=True))
            out.append((x - r, y - r, x + r, y + r))
    return out


def _beside(at: Point, wide: float, high: float, text_mm: float, taken: Sequence[Box],
            view: Box) -> Box:  # fmt: skip
    """A box near a point, inside the view and clear of what is there: over it, under it, or to a
    side. Where none is clear, the first inside the view."""
    from ..geometry.plan import boxes_overlap

    first: Box | None = None
    for gap in (text_mm * k for k in (1.5, 3, 4.5, 6)):
        for ux, uy in ((0, -1), (0, 1), (1, -1), (-1, 1), (1, 1), (-1, -1), (1, 0), (-1, 0)):
            x, y = at[0] + ux * (gap + wide / 2), at[1] + uy * (gap + high / 2)
            box = (x - wide / 2, y - high / 2, x + wide / 2, y + high / 2)
            if box[0] < view[0] or box[1] < view[1] or box[2] > view[2] or box[3] > view[3]:
                continue
            first = first or box
            if not any(boxes_overlap(box, other) for other in taken):
                return box
    if first is not None:
        return first
    return (at[0] - wide / 2, at[1] - high / 2, at[0] + wide / 2, at[1] + high / 2)


def bend_table(found: Sequence[Bend]) -> Table:
    """The bends as a table for a sheet: each one, its angle, and the total as it grows.

    Parameters
    ----------
    found
        What ``bends`` gave.

    Returns
    -------
    draw.sheets.Table
        The table.
    """
    from ..draw.sheets import Column, Table

    rows = [(str(b.number), b.pathway, f"{b.along_mm / 1000:.2f}", b.way.capitalize(),
             f"{b.turn_deg:g}", f"{b.total_deg:g}") for b in found]  # fmt: skip
    return Table("Bends", [Column("No.", 10, "middle"), Column("Pathway", 40),
                           Column("Along, m", 18, "end"), Column("Way", 16),
                           Column("Degrees", 18, "end"), Column("Total", 16, "end")],
                 rows)  # fmt: skip
