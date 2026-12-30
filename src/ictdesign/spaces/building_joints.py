"""Expansion joints of a building: the breaks right through it that let its parts move apart.

A long building is built in parts with a joint between them, a few centimeters wide, that opens and
closes with the weather and the ground. What stands on a joint, or is fixed to both of its sides,
is pulled about with it. ``BuildingJoint`` is one of them on a ``Floor``: its line in plan, how wide
it is and how far it moves.

>>> joint = BuildingJoint("EJ1", ((9000, 0), (9000, 12000)), moves_mm=30)
>>> joint.strips()
((8975.0, 0.0, 9025.0, 12000.0),)
>>> joint.under((8000, 2000, 10000, 3000)), joint.crossed((8000, 500), (9900, 500))
(True, (9000.0, 500.0))
>>> joint.assumed
('width_mm', 'splice_takes_mm')

An architect's model seldom says that it has one (``ifc.site`` looks for them), so a joint has a
``status``: ``sure``; ``likely``, found from a gap in the slab or from two lines of columns close
together, which counts for nothing until somebody confirms it; or ``not a joint``, once somebody
said so. ``sure_joints`` gives those a plan has to keep to.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

from ..data import by_slug
from ..errors import ICTDesignError
from ..geometry.plan import Box, Point, boxes_overlap, inside
from ..precision import COINCIDENT_MM, PARALLEL

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .floor import Layout

__all__ = ["JOINT_COLOR", "BuildingJoint", "JointStatus", "clip_joints", "crossing_kinds",
           "joint_defaults", "likely_joints", "sure_joints"]  # fmt: skip

JointStatus = Literal["sure", "likely", "not a joint"]
JOINT_COLOR = "#0b7285"  # what a joint is drawn in
_STEP_MM = 250.0  # a joint at an angle is taken as boxes this long


@lru_cache(maxsize=1)
def _assumed() -> dict[str, dict[str, Any]]:
    return by_slug("building_joints", "assumed")


def joint_defaults() -> dict[str, float]:
    """What a joint is taken to have until somebody gives it, by field: how wide it is, how far it
    moves and how much movement one expansion splice takes."""
    keys = {"width_mm": "width_mm", "moves_mm": "moves_mm", "splice_takes_mm": "takes_mm"}
    return {slug: float(_assumed()[slug][key]) for slug, key in keys.items()}


def crossing_kinds() -> dict[str, dict[str, Any]]:
    """What each kind of thing that crosses a joint needs there (``data/building_joints.toml``)."""
    return by_slug("building_joints", "crossing")


@dataclass(frozen=True, slots=True)
class BuildingJoint:
    """An expansion joint of the building: its ``name``, the ``points`` of its middle line in plan,
    its ``width_mm``, how far it moves (``moves_mm``) and the load its cover is rated for on one
    wheel (``cover_kn``). ``splice_takes_mm`` is the movement that one expansion splice of a tray
    takes. A size left at None is the usual one of ``joint_defaults``, and in ``assumed``. ``found``
    says what it was found from."""

    name: str
    points: tuple[Point, ...]
    width_mm: float | None = None
    moves_mm: float | None = None
    cover_kn: float | None = None
    splice_takes_mm: float | None = None
    status: JointStatus = "sure"
    found: str = ""
    source_id: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        if len(self.points) < 2 or any(a == b for a, b in pairwise(self.points)):
            raise ICTDesignError(f"{self.name}: a joint's line needs two or more places.")
        sizes = self.width_mm, self.moves_mm, self.cover_kn, self.splice_takes_mm
        if any(v is not None and v <= 0 for v in sizes):
            raise ICTDesignError(f"{self.name}: a joint's width, movement and ratings are over 0.")

    def _size(self, what: str) -> float:
        given = getattr(self, what)
        return float(joint_defaults()[what] if given is None else given)

    @property
    def wide_mm(self) -> float:
        """How wide it is, given or assumed."""
        return self._size("width_mm")

    @property
    def movement_mm(self) -> float:
        """How far it moves, given or assumed."""
        return self._size("moves_mm")

    @property
    def splice_mm(self) -> float:
        """The movement one expansion splice takes, given or assumed."""
        return self._size("splice_takes_mm")

    @property
    def assumed(self) -> tuple[str, ...]:
        """The sizes nobody has given."""
        return tuple(k for k in joint_defaults() if getattr(self, k) is None)

    def square(self) -> bool:
        """Whether every part of its line runs along x or y."""
        return all(min(abs(a[0] - b[0]), abs(a[1] - b[1])) <= COINCIDENT_MM
                   for a, b in pairwise(self.points))  # fmt: skip

    def strips(self) -> tuple[Box, ...]:
        """The floor it takes: a box for each part of its line, or several short ones for a part at
        an angle."""
        half, out = self.wide_mm / 2, []
        for (ax, ay), (bx, by) in pairwise(self.points):
            flat, upright = abs(ay - by) <= COINCIDENT_MM, abs(ax - bx) <= COINCIDENT_MM
            n = 1 if flat or upright else math.ceil(math.dist((ax, ay), (bx, by)) / _STEP_MM)
            for i in range(n):
                xs = sorted(ax + (bx - ax) * k / n for k in (i, i + 1))
                ys = sorted(ay + (by - ay) * k / n for k in (i, i + 1))
                dx, dy = 0.0 if flat else half, 0.0 if upright else half
                out.append((float(xs[0] - dx), float(ys[0] - dy),
                            float(xs[1] + dx), float(ys[1] + dy)))  # fmt: skip
        return tuple(out)

    def under(self, box: Box) -> bool:
        """Whether a box in plan stands on any of it."""
        return any(boxes_overlap(box, s) for s in self.strips())

    def crossed(self, a: Point, b: Point) -> Point | None:
        """Where the straight line from ``a`` to ``b`` goes over its middle line, the nearest to
        ``a``; None when it doesn't."""
        rx, ry = b[0] - a[0], b[1] - a[1]
        best: tuple[float, Point] | None = None
        for p, q in pairwise(self.points):
            sx, sy = q[0] - p[0], q[1] - p[1]
            det = rx * sy - ry * sx
            if abs(det) <= PARALLEL * math.hypot(rx, ry) * math.hypot(sx, sy):
                continue
            t = ((p[0] - a[0]) * sy - (p[1] - a[1]) * sx) / det
            u = ((p[0] - a[0]) * ry - (p[1] - a[1]) * rx) / det
            if 0 <= t <= 1 and 0 <= u <= 1 and (best is None or t < best[0]):
                best = t, (round(a[0] + rx * t, 1), round(a[1] + ry * t, 1))
        return best[1] if best else None


def sure_joints(layout: Layout) -> tuple[BuildingJoint, ...]:
    """The joints that a layout has to keep to."""
    return tuple(j for j in layout.floor.joints if j.status == "sure")


def likely_joints(layout: Layout) -> tuple[BuildingJoint, ...]:
    """The joints its model may have, that nobody has confirmed or refused."""
    return tuple(j for j in layout.floor.joints if j.status == "likely")


def clip_joints(joints: Sequence[BuildingJoint], outline: Sequence[Point]
                ) -> tuple[BuildingJoint, ...]:  # fmt: skip
    """The parts of some joints inside an outline, such as a room's walls.

    Parameters
    ----------
    joints
        The joints, such as those of a whole floor.
    outline
        The room.

    Returns
    -------
    tuple[BuildingJoint, ...]
        Those in the room, each cut off at its walls. One that comes in twice is two, the second
        with a number after its name.
    """
    out = []
    for j in joints:
        for n, points in enumerate(_inside(j.points, outline), 1):
            out.append(replace(j, name=j.name if n == 1 else f"{j.name} ({n})", points=points))
    return tuple(out)


def _inside(points: Sequence[Point], outline: Sequence[Point]) -> Iterator[tuple[Point, ...]]:
    """The parts of a line inside an outline."""
    now: list[Point] = []
    for a, b in pairwise(points):
        rx, ry = b[0] - a[0], b[1] - a[1]
        cuts = {0.0, 1.0}
        for p, q in pairwise((*outline, outline[0])):
            sx, sy = q[0] - p[0], q[1] - p[1]
            if det := rx * sy - ry * sx:
                t = ((p[0] - a[0]) * sy - (p[1] - a[1]) * sx) / det
                u = ((p[0] - a[0]) * ry - (p[1] - a[1]) * rx) / det
                if 0 < t < 1 and 0 <= u <= 1:
                    cuts.add(t)
        for s, t in pairwise(sorted(cuts)):
            start, mid, end = ((round(a[0] + rx * v, 1), round(a[1] + ry * v, 1))
                               for v in (s, (s + t) / 2, t))  # fmt: skip
            if start == end:
                continue
            if not inside(mid, outline):
                if now:
                    yield tuple(now)
                now = []
                continue
            now = [*now, end] if now else [start, end]
    if now:
        yield tuple(now)
