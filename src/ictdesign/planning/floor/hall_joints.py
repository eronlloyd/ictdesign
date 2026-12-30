"""The building's expansion joints in a hall: given in its file, and what crosses them (#994).

A hall can lie across an expansion joint, where one part of the building moves against the next
(``spaces.building_joints``). The model may name it or only hint at it, and the hall's file gives
what the model leaves out: each ``[[joint]]`` table is a ``HallJoint``. It gives a joint of its own,
says more of one from the model, confirms a likely one, or says that one isn't a joint.

No cabinet stands on a joint and no row runs over it, as ``rows.Room.of`` keeps them off it. Trays,
busways and pipes have to cross, and each takes something there that lets it move. ``crossings``
lists them, and ``check_building_joints`` says what is wrong:

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> hall = Layout(Floor("Hall", rect(0, 0, 18000, 9000), ceiling_mm=4000))
>>> hall.pathways.append(Pathway("Tray 1", ((1000, 4000), (17000, 4000)),
...                              product="generic:ladder-24x4", elevation_mm=2700))
>>> hall = with_joints(hall, [HallJoint("EJ1", x_mm=9000, moves_mm=40)])
>>> [(c.joint, c.label, c.name, c.at_mm) for c in crossings(hall)]
[('EJ1', 'Cable tray', 'Tray 1', (9000.0, 4000.0))]
>>> [p.kind for p in check_building_joints(hall)]
['joint-splice']

What it doesn't do: size the splices of busways and pipes, or say how far a joint moves sideways or
up and down. Those are their makers' and the structural engineer's to give.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ...errors import ICTDesignError
from ...geometry.plan import Box, Point, bounding_box, boxes_overlap
from ...pathways.components import OPEN_TRAYS, carrier_of
from ...pathways.joints import BUILDING, joints
from ...precision import COINCIDENT_MM, fmt
from ...problems import Placed, Problem
from ...spaces.building_joints import (
    BuildingJoint,
    JointStatus,
    clip_joints,
    crossing_kinds,
    likely_joints,
    sure_joints,
)
from ...spaces.containment import closures
from .overhead import over_floor
from .rules import RuleError

if TYPE_CHECKING:
    from ...spaces.floor import Layout, Pathway, PlacedRack
    from .equipment import EquipmentRoutes
    from .walks import Walk

__all__ = ["Crossing", "HallJoint", "check_building_joints", "crossings", "joints_said",
           "with_joints"]  # fmt: skip

_SAME_MM = 1000.0  # a joint from the file this near a likely one, side by side, is that one
_ALONG_MM = 1000.0  # something that lies on a joint for less than this only crosses it


@dataclass(frozen=True, slots=True)
class HallJoint:
    """An expansion joint, or what the file says of one from the model with that ``name``; ``*``
    stands for any letters. It goes straight across the hall at ``x_mm`` (north to south) or
    ``y_mm`` (west to east), or along the places of a ``line``, all from the room's top left
    corner. ``width_mm``, ``moves_mm``, ``cover_kn`` and ``splice_takes_mm`` are those of
    ``spaces.building_joints.BuildingJoint``. ``is_joint`` is false for a likely joint that isn't
    one."""

    name: str
    x_mm: float | None = None
    y_mm: float | None = None
    line: tuple[tuple[float, float], ...] = ()
    width_mm: float | None = None
    moves_mm: float | None = None
    cover_kn: float | None = None
    splice_takes_mm: float | None = None
    is_joint: bool = True

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise RuleError("joint: each one needs a name.")
        ways = [self.x_mm is not None, self.y_mm is not None, bool(self.line)]
        if sum(ways) > 1:
            raise RuleError(f"joint.{self.name}: give x_mm, y_mm or a line, not two of them.")
        if len(self.line) == 1:
            raise RuleError(f"joint.{self.name}: line: it needs two or more places.")
        for what, v in self.sizes().items():
            if v is not None and v <= 0:
                raise RuleError(f"joint.{self.name}: {what} is over 0.")
        if not self.is_joint and (any(ways) or any(v is not None for v in self.sizes().values())):
            raise RuleError(f"joint.{self.name}: it isn't a joint, so it has no place or size: "
                            "give its name alone.")  # fmt: skip

    def sizes(self) -> dict[str, float | None]:
        """Its sizes and ratings, None for those the file leaves out."""
        return {k: getattr(self, k) for k in ("width_mm", "moves_mm", "cover_kn",
                                              "splice_takes_mm")}  # fmt: skip

    def points(self, bounds: Box) -> tuple[Point, ...]:
        """Its line on a floor with these bounds, from wall to wall; empty when the file gives
        none."""
        x0, y0, x1, y1 = bounds
        if self.x_mm is not None:
            return (x0 + self.x_mm, y0), (x0 + self.x_mm, y1)
        if self.y_mm is not None:
            return (x0, y0 + self.y_mm), (x1, y0 + self.y_mm)
        return tuple((x0 + x, y0 + y) for x, y in self.line)


def with_joints(layout: Layout, given: Iterable[HallJoint]) -> Layout:
    """A room with the expansion joints its hall's file gives.

    Parameters
    ----------
    layout
        The room, with the joints found in its model. It is left as it is.
    given
        What the file says.

    Returns
    -------
    Layout
        A copy. A joint of the file with a place is one of its own, and takes the place of one from
        the model with its name or, side by side with it, of a likely one. One with no place adds
        its sizes to those from the model with its name, and confirms them.

    Raises
    ------
    RuleError
        A joint has no place in the file, and the model has none with its name; or it isn't in the
        room.
    """
    now = list(layout.floor.joints)
    for g in given:
        sizes: dict[str, Any] = {k: v for k, v in g.sizes().items() if v is not None}
        if points := g.points(layout.floor.bounds):
            try:
                new = BuildingJoint(g.name, points, **sizes, found="the hall's file")
            except ICTDesignError as e:
                raise RuleError(f"joint.{e}") from None
            inside = clip_joints([new], layout.floor.outline)
            if not inside:
                raise RuleError(f"joint.{g.name}: it isn't in the room.")
            now = [j for j in now if j.name != g.name
                   and not (j.status == "likely" and _beside(j, new))]  # fmt: skip
            now += inside
            continue
        named = [j for j in now if fnmatchcase(j.name, g.name)]
        if not named:
            has = ", ".join(j.name for j in now) or "none"
            raise RuleError(f"joint.{g.name}: the building model has no joint of that name (it has "
                            f"{has}): give its place, x_mm or y_mm.")  # fmt: skip
        status: JointStatus = "sure" if g.is_joint else "not a joint"
        now = [replace(j, **sizes, status=status) if j in named else j for j in now]
    return replace(layout, floor=replace(layout.floor, joints=tuple(now)))


def _beside(a: BuildingJoint, b: BuildingJoint) -> bool:
    """Whether two joints run side by side, near enough to be one."""
    grown = [(x0 - _SAME_MM, y0 - _SAME_MM, x1 + _SAME_MM, y1 + _SAME_MM)
             for x0, y0, x1, y1 in a.strips()]  # fmt: skip
    ends = zip(a.points, a.points[1:], strict=False), zip(b.points, b.points[1:], strict=False)
    same = {p[0] == q[0] for p, q in ends[0]} == {p[0] == q[0] for p, q in ends[1]}
    return same and any(boxes_overlap(g, s) for g in grown for s in b.strips())


@dataclass(frozen=True, slots=True)
class Crossing:
    """Something that goes over an expansion joint: the ``joint``, its ``kind`` (a slug of
    ``crossing_kinds``), its ``name`` and where it does (``at_mm``, in plan). ``wrong`` says what is
    wrong there, if anything is."""

    joint: str
    kind: str
    name: str
    at_mm: Point
    wrong: str = ""

    @property
    def label(self) -> str:
        """Its kind in words."""
        return str(crossing_kinds()[self.kind]["label"])

    @property
    def needs(self) -> str:
        """What it takes there."""
        return str(crossing_kinds()[self.kind]["needs"])


def _kind(w: Pathway) -> str:
    if w.product.startswith("busway:"):
        return "busway"
    if carrier_of(w)[0] not in OPEN_TRAYS:
        return "conduit"
    return "power-tray" if w.service == "power" else "tray"


def _middle(a: Box, b: Box) -> Point:
    """The middle of what two boxes share."""
    return (round((max(a[0], b[0]) + min(a[2], b[2])) / 2, 1),
            round((max(a[1], b[1]) + min(a[3], b[3])) / 2, 1))  # fmt: skip


def _over(joint: BuildingJoint, box: Box) -> Point | None:
    """Where a box goes over a joint, or None when it doesn't."""
    return next((_middle(box, s) for s in joint.strips() if boxes_overlap(box, s)), None)


def _mm(v: float) -> str:
    return fmt(v, "moves_mm", commas=True)


def crossings(layout: Layout, routes: Sequence[EquipmentRoutes] = (),
              walks: Sequence[Walk] = ()) -> tuple[Crossing, ...]:  # fmt: skip
    """Everything that goes over the building's expansion joints.

    Parameters
    ----------
    layout
        The layout, with its aisles closed, its racking up and its services in place.
    routes
        The routes of its equipment, to list the loads that roll over a joint.
    walks
        The walks through it, to say whether people go over one.

    Returns
    -------
    tuple[Crossing, ...]
        Joint by joint: its trays and busways, busbars and pipes, raised floor, racking, closed
        aisles, equipment and walks. Empty when the building has no joint.
    """
    sure = sure_joints(layout)
    if not sure:
        return ()
    flat = layout.unstacked()
    splices = {(j.refs[0], j.refs[1]): j.at[:2] for j in joints(flat) if j.kind == BUILDING}
    out: list[Crossing] = []
    for joint in sure:
        for w in flat.pathways:
            for a, b in pairwise(w.points):
                if (at := joint.crossed(a, b)) is None:
                    continue
                kind, wrong = _kind(w), ""
                if kind.endswith("tray"):
                    at, wrong = _tray(joint, w, at, splices.get((joint.name, w.name)))
                out.append(Crossing(joint.name, kind, w.name, at, wrong))
                break
        for r in flat.service_runs:
            if (at := joint.crossed(*r.points)) is not None:
                kind = "pipe" if r.service == "coolant" else (
                    "busway" if r.kind == "ac-busway" else "busbar")  # fmt: skip
                out.append(Crossing(joint.name, kind, r.name, at))
        if layout.floor.structure.raised_floor_mm:
            (ax, ay), (bx, by) = joint.points[:2]
            out.append(Crossing(joint.name, "raised-floor", "Raised floor",
                                (round((ax + bx) / 2, 1), round((ay + by) / 2, 1))))  # fmt: skip
        out += _stiff(layout, joint)
        out += _rolling(joint, routes)
        for walk in walks:
            at = next((p for a, b in pairwise(walk.points) if (p := joint.crossed(a, b))), None)
            if at is not None:
                out.append(Crossing(joint.name, "walk", f"Walk to {walk.door}", at))
                break
    return tuple(out)


def _tray(joint: BuildingJoint, w: Pathway, at: Point, splice: Any) -> tuple[Point, str]:
    """Where a tray's expansion splice is at a joint, and what is wrong with it."""
    if splice is None:
        return at, (f"{w.name} goes over {joint.name} with no straight run beside it for an "
                    "expansion splice: move the tray or its turn.")  # fmt: skip
    if joint.movement_mm > joint.splice_mm + COINCIDENT_MM:
        return splice, (f"{w.name} goes over {joint.name}, which moves {_mm(joint.movement_mm)}, "
                        f"and an expansion splice takes {_mm(joint.splice_mm)}: use one that takes "
                        "more, or two with a short length of tray between them.")  # fmt: skip
    return splice, ""


def _stiff(layout: Layout, joint: BuildingJoint) -> Iterator[Crossing]:
    """Racking and closed aisles over a joint: neither may be."""
    for r in layout.racking:
        boxes = [bounding_box((a, b)) for a, b, _ in r.pieces]
        if at := next((p for box in boxes if (p := _over(joint, box))), None):
            yield Crossing(joint.name, "racking", r.name, at,
                           f"A beam of {r.name} goes over {joint.name}: put up racking of its own "
                           "on each side.")  # fmt: skip
    for c in closures(layout) if layout.containment else ():
        if c.containment.roof and (at := _over(joint, c.box_mm)):
            yield Crossing(joint.name, "aisle", c.label, at,
                           f"The roof of {c.label} goes over {joint.name}, and would be fixed to "
                           "both sides: end the closed aisle on each side of it.")  # fmt: skip


def _rolling(joint: BuildingJoint, routes: Iterable[EquipmentRoutes]) -> Iterator[Crossing]:
    """The loads that roll over a joint, and whether its cover carries them."""
    for r in routes:
        if (at := r.over(joint)) is None:
            continue
        load, wrong = r.load, ""
        wheel = f"{load.wheel_kn:.1f} kN"
        if joint.cover_kn is None:
            wrong = (f"{load.name} rolls over {joint.name} with {wheel} on one wheel, and nobody "
                     "has said what the joint's cover carries: ask its maker.")  # fmt: skip
        elif load.wheel_kn > joint.cover_kn:
            wrong = (f"{load.name} rolls over {joint.name} with {wheel} on one wheel, and its "
                     f"cover carries {joint.cover_kn:g} kN: lay a plate over it, or ask for a "
                     "stronger cover.")  # fmt: skip
        yield Crossing(joint.name, "route", load.name, at, wrong)


def _row(r: PlacedRack) -> str:
    return r.group.name if r.group else r.rack.name


_KINDS = {"racking": "joint-racking", "aisle": "joint-aisle", "route": "joint-cover",
          "tray": "joint-splice", "power-tray": "joint-splice"}  # fmt: skip


def check_building_joints(layout: Layout, routes: Sequence[EquipmentRoutes] = (),
                          found: Sequence[Crossing] | None = None) -> list[Problem]:  # fmt: skip
    """What is wrong where a layout meets the building's expansion joints.

    Parameters
    ----------
    layout
        The layout.
    routes
        The routes of its equipment, for the loads on the joints' covers.
    found
        Its ``crossings``, when they were found already.

    Returns
    -------
    list[Problem]
        Errors: a cabinet on a joint (``joint-cabinet``), a tray whose splice doesn't take the
        movement or has no room (``joint-splice``), racking (``joint-racking``) or a closed aisle's
        roof (``joint-aisle``) that goes over one, and a cover too weak for a load
        (``joint-cover``). Warnings: a cover nobody has rated; something that runs along on top of a
        joint (``joint-along``); a hanger or stand on one (``joint-support``); a likely joint to
        confirm or refuse (``joint-likely``); and one at an angle, which the search doesn't keep
        rows off (``joint-angle``).
    """
    out: list[Problem] = []
    ratings = {j.name: j.cover_kn for j in sure_joints(layout)}
    for joint in sure_joints(layout):
        on: dict[str, list[tuple[int, Point]]] = {}
        for n, r in enumerate(layout.racks):
            if at := _over(joint, r.box_mm):
                on.setdefault(_row(r), []).append((n, at))
        for row, racks in on.items():
            many = f"{len(racks)} cabinets of {row} stand" if len(racks) > 1 else (
                f"A cabinet of {row} stands")  # fmt: skip
            out.append(Placed("joint-cabinet", f"{many} on {joint.name}, an expansion joint of "
                              "the building.", tuple(n for n, _ in racks),
                              at_mm=(*racks[0][1], 0.0)))  # fmt: skip
        out += _on_top(layout, joint)
        if not joint.square():
            out.append(Problem("joint-angle", f"{joint.name} runs at an angle to the walls, so the "
                               "search doesn't keep rows off it: check them here.", (joint.name,),
                               "warning"))  # fmt: skip
    for c in crossings(layout, routes) if found is None else found:
        if c.wrong:
            unrated = c.kind == "route" and ratings[c.joint] is None
            out.append(Placed(_KINDS[c.kind], c.wrong, (c.name, c.joint),
                              "warning" if unrated else "error",
                              at_mm=(*c.at_mm, 0.0)))  # fmt: skip
    for j in likely_joints(layout):
        out.append(Placed("joint-likely", f"The building may have an expansion joint at "
                          f"{_where(layout, j)} ({j.found}). Nothing keeps to it until somebody "
                          f"says: give a [[joint]] named “{j.name}”, with is_joint = false if it "
                          "isn't one.", (j.name,), "warning",
                          at_mm=(*j.points[0], 0.0)))  # fmt: skip
    return out


def _where(layout: Layout, joint: BuildingJoint) -> str:
    """Where a joint is, from the room's top left corner."""
    x0, y0, *_ = layout.floor.bounds
    (ax, ay), (bx, _) = joint.points[0], joint.points[-1]
    if abs(ax - bx) <= COINCIDENT_MM:
        return f"x {fmt((ax - x0) / 1000, 'x_m')}"
    return f"y {fmt((ay - y0) / 1000, 'y_m')}"


def _on_top(layout: Layout, joint: BuildingJoint) -> Iterator[Problem]:
    """What runs along on top of a joint, and the hangers and stands on it or across it."""
    along: set[str] = set()
    runs = [(w.name, b) for w in layout.pathways for b in w.boxes()]
    for name, box in runs + [(r.name, r.box_mm) for r in layout.service_runs]:
        for s, (p, q) in zip(joint.strips(), pairwise(joint.points), strict=False):
            axis = 0 if p[1] == q[1] else 1
            shared = min(box[axis + 2], s[axis + 2]) - max(box[axis], s[axis])
            lies = box[axis + 2] - box[axis] > box[3 - axis] - box[1 - axis]
            if lies and shared >= _ALONG_MM and boxes_overlap(box, s) and name not in along:
                along.add(name)
                yield Placed("joint-along", f"{name} runs along on top of {joint.name} for "
                             f"{fmt(shared / 1000, 'length_m')}: hold it from one side only, or "
                             "move it off the joint.", (name, joint.name), "warning",
                             at_mm=(*_middle(box, s), 0.0))  # fmt: skip
    held = {o.holds: at for o in over_floor(layout) if o.kind == "support"
            and not along.intersection(h.partition(", tray tier ")[0] for h in o.holds)
            and (at := _over(joint, o.box_mm))}  # fmt: skip
    if held:
        names = sorted({h for holds in held for h in holds})
        more = f" and {len(names) - 1} more" if len(names) > 1 else ""
        yield Placed("joint-support", f"A support of {names[0]}{more} is on {joint.name} or "
                     "reaches across it: move it to one side.", (*names, joint.name), "warning",
                     at_mm=(*next(iter(held.values())), 0.0))  # fmt: skip


def joints_said(layout: Layout, found: Sequence[Crossing],
                laid: Mapping[str, int] | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """The building's joints as plain data, each with what crosses it.

    Parameters
    ----------
    layout
        The layout.
    found
        Its ``crossings``.
    laid
        The phase each tray, busway and pipe is laid in, for a hall that opens in phases.

    Returns
    -------
    list[dict]
        For each joint its ``name``, ``status``, what it was ``found`` from, its line from the
        room's top left corner (``line_mm``), ``width_mm``, ``moves_mm``, the sizes ``assumed`` and
        what ``crosses`` it: the ``kind``, the ``name``, where (``x_mm``, ``y_mm``), what it
        ``needs``, whether that is ``ok``, and the ``phase`` it is laid in.
    """
    x0, y0, *_ = layout.floor.bounds
    out = []
    for j in layout.floor.joints:
        crossed = []
        for c in found:
            if c.joint != j.name or j.status != "sure":
                continue
            row = {"kind": c.kind, "name": c.name,
                   "x_mm": round(c.at_mm[0] - x0, 1),
                   "y_mm": round(c.at_mm[1] - y0, 1),
                   "needs": c.needs, "ok": not c.wrong}  # fmt: skip
            if laid and c.kind not in ("route", "walk", "aisle", "racking", "raised-floor"):
                row["phase"] = laid.get(c.name.partition(", tray tier ")[0], 1)
            crossed.append(row)
        out.append({"name": j.name, "status": j.status, "found": j.found,
                    "line_mm": [[round(x - x0, 1), round(y - y0, 1)] for x, y in j.points],
                    "width_mm": j.wide_mm, "moves_mm": j.movement_mm, "assumed": list(j.assumed),
                    "crosses": crossed})  # fmt: skip
    return out
