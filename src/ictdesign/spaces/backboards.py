"""Plywood backboards: the sheets fixed to the walls of a telecom room, that equipment, runway and
risers are fastened to.

A ``Backboard`` runs along a wall from ``start`` to ``end``, with the room on its right as you walk
from one to the other. It stands on the layout's ``backboards``, is drawn on the plan and in 3D,
saved with the layout, and counted by the sheet.

>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> room = Layout(Floor("TR-1", rect(0, 0, 3600, 3000)))
>>> board = Backboard("BB-1", (0, 2400), (0, 0))
>>> room.backboards.append(board)
>>> len(board.pieces), board.sheets
(2, 2)
>>> check(room)
[]

``check`` finds a board that isn't on a wall or runs in front of a door, one that would burn, a
fire-retardant one whose stamp was painted over, and a riser, a pull box or a wall enclosure that is
beside its board instead of on it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import EPS, fmt
from ..problems import Problem
from ..units import in_to_mm

if TYPE_CHECKING:
    from .floor import Layout

__all__ = ["Backboard", "BackboardError", "Piece", "check"]

Point = tuple[float, float]
_BESIDE_MM = in_to_mm(24)  # a board this near on the same wall was meant for it: ours
_BEHIND_MM = 25.0  # how far a board may stand from the line of its wall and still be on it


class BackboardError(ICTDesignError, ValueError):
    """A backboard that can't be made."""


@cache
def _sheets() -> dict[str, dict[str, Any]]:
    return by_slug("backboards", "sheet")


@cache
def _rules() -> dict[str, dict[str, Any]]:
    return by_slug("backboards", "rule")


@dataclass(frozen=True, slots=True)
class Piece:
    """A sheet or part of one on the wall: how far along the board and how high over the floor its
    lower left corner is, seen from the start, and its size."""

    along_mm: float
    base_mm: float
    wide_mm: float
    high_mm: float


@dataclass(frozen=True, slots=True)
class Backboard:
    """A plywood backboard on a wall.

    Attributes
    ----------
    name
        Its name.
    start, end
        Its ends on the plan, on the face of the wall, with the room on the right on the way.
    base_mm
        How high its bottom is over the finished floor; 6 in when None.
    height_mm
        How high it is; one sheet when None.
    sheet
        A slug of ``data/backboards.toml``.
    fire_retardant
        Whether the plywood is fire-retardant treated.
    painted
        Whether it gets two coats of fire-retardant paint.
    stamp_visible
        Whether its grade stamp still shows when it is up.
    """

    name: str
    start: Point
    end: Point
    base_mm: float | None = None
    height_mm: float | None = None
    sheet: str = "plywood-3-4"
    fire_retardant: bool = True
    painted: bool = False
    stamp_visible: bool = True

    def __post_init__(self) -> None:
        if self.sheet not in _sheets():
            raise BackboardError(f"{self.name}: use a sheet of {', '.join(_sheets())}.")
        if self.length_mm < EPS or self.high_mm < EPS or self.low_mm < 0:
            raise BackboardError(f"{self.name}: give it a length and a height over the floor.")

    @property
    def length_mm(self) -> float:
        """How long it is along the wall."""
        return math.dist(self.start, self.end)

    @property
    def low_mm(self) -> float:
        """How high its bottom is over the floor."""
        return in_to_mm(_rules()["above-floor-in"]["value"]) if self.base_mm is None \
            else self.base_mm  # fmt: skip

    @property
    def high_mm(self) -> float:
        """How high it is, from its bottom to its top."""
        return self.sheet_mm[1] if self.height_mm is None else self.height_mm

    @property
    def sheet_mm(self) -> tuple[float, float]:
        """A whole sheet's width and height, standing up."""
        row = _sheets()[self.sheet]
        return in_to_mm(row["wide_in"]), in_to_mm(row["high_in"])

    @property
    def thick_mm(self) -> float:
        """How thick it is."""
        return in_to_mm(_sheets()[self.sheet]["thick_in"])

    @property
    def way(self) -> Point:
        """The direction it runs in on the plan."""
        n = self.length_mm
        return (self.end[0] - self.start[0]) / n, (self.end[1] - self.start[1]) / n

    @property
    def outline(self) -> tuple[Point, ...]:
        """Its corners on the plan, from the wall out into the room."""
        (ux, uy), t = self.way, self.thick_mm
        out = (-uy * t, ux * t)  # to the right, where y runs down the plan
        (ax, ay), (bx, by) = self.start, self.end
        return (ax, ay), (bx, by), (bx + out[0], by + out[1]), (ax + out[0], ay + out[1])

    @property
    def pieces(self) -> tuple[Piece, ...]:
        """Its sheets standing up side by side from the start, the last ones cut to fit."""
        wide, high = self.sheet_mm
        return tuple(Piece(i * wide, self.low_mm + j * high,
                           min(wide, self.length_mm - i * wide), min(high, self.high_mm - j * high))
                     for j in range(math.ceil(self.high_mm / high - EPS))
                     for i in range(math.ceil(self.length_mm / wide - EPS)))  # fmt: skip

    @property
    def sheets(self) -> int:
        """How many sheets it takes, a sheet for each piece: offcuts aren't used again."""
        return len(self.pieces)

    def along(self, p: Point) -> tuple[float, float]:
        """A point as how far along the board it is and how far out from the wall.

        Parameters
        ----------
        p
            The point on the plan.

        Returns
        -------
        tuple[float, float]
            The two distances.
        """
        (ux, uy), dx, dy = self.way, p[0] - self.start[0], p[1] - self.start[1]
        return dx * ux + dy * uy, dy * ux - dx * uy


def check(layout: Layout) -> list[Problem]:
    """What is wrong with a layout's backboards.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list[Problem]
        Of these kinds: ``backboard-fire``, ``backboard-stamp``, ``backboard-wall``,
        ``backboard-ceiling``, ``backboard-door``, ``backboard-riser`` and ``backboard-box``.
    """
    out: list[Problem] = []
    rules = _rules()
    for b in layout.backboards:
        if not b.fire_retardant and not b.painted:
            out.append(Problem("backboard-fire", f"{b.name} is neither fire-retardant plywood nor "
                               "painted with fire-retardant paint: use one or the other.",
                               (b.name,), source=str(rules["fire"]["source"])))  # fmt: skip
        if b.fire_retardant and not b.stamp_visible:
            out.append(Problem("backboard-stamp", f"{b.name}: its stamp doesn't show, so nobody "
                               "can see that it is fire-retardant. Turn the stamped face out, or "
                               "mask the stamp before painting.", (b.name,), "warning",
                               str(rules["stamp"]["source"])))  # fmt: skip
        if not _on_wall(layout, b):
            out.append(Problem("backboard-wall", f"{b.name} isn't on a wall for its whole length: "
                               "move it, or make it shorter.", (b.name,)))  # fmt: skip
        top, ceiling = b.low_mm + b.high_mm, layout.ceiling()
        if top > ceiling + EPS:
            out.append(Problem("backboard-ceiling", f"{b.name} reaches {fmt(top, 'mm')}, over the "
                               f"ceiling at {fmt(ceiling, 'mm')}: cut it down.",
                               (b.name,)))  # fmt: skip
        out += [
            Problem(
                "backboard-door",
                f"{b.name} runs in front of {k.name}: stop it at the door's frame.",
                (b.name, k.name),
            )
            for k in layout.floor.keepouts
            if k.kind == "door" and _in_front(b, k.outline)
        ]
    return out + _risers(layout) + _boxes(layout)


def _on_wall(layout: Layout, b: Backboard) -> bool:
    walls = [k.outline for k in layout.floor.keepouts if k.kind == "wall"]
    for outline in (layout.floor.outline, *(s.outline for s in layout.spaces), *walls):
        for c, d in pairwise((*outline, outline[0])):
            (s, off_c), (t, off_d) = b.along(c), b.along(d)
            if max(abs(off_c), abs(off_d)) <= _BEHIND_MM and min(s, t) <= EPS \
                    and max(s, t) >= b.length_mm - EPS:  # fmt: skip
                return True
    return False


def _in_front(b: Backboard, door: tuple[Point, ...]) -> bool:
    """Whether a board covers part of the wall that a door, or its swing, is in."""
    at = [b.along(p) for p in door]
    touches = min(off for _, off in at) <= b.thick_mm + _BEHIND_MM
    inside = max(off for _, off in at) >= -_BEHIND_MM - in_to_mm(12)
    return touches and inside and min(s for s, _ in at) < b.length_mm - EPS \
        and max(s for s, _ in at) > EPS  # fmt: skip


def _risers(layout: Layout) -> list[Problem]:
    """Risers fixed to a wall that has a backboard, but not through it."""
    from ..pathways.components import components

    if not layout.backboards:
        return []
    out = []
    for c in components(layout):
        if c.kind != "riser-support":
            continue
        _, (wx, wy, z) = c.points
        half = c.width_mm / 2
        near = [(b, *b.along((wx, wy))) for b in layout.backboards]
        same = [(b, s) for b, s, off in near if abs(off) <= _BEHIND_MM + b.thick_mm
                and -half - _BESIDE_MM < s < b.length_mm + half + _BESIDE_MM]  # fmt: skip
        held = any(half - EPS <= s <= b.length_mm - half + EPS
                   and b.low_mm <= z <= b.low_mm + b.high_mm for b, s in same)  # fmt: skip
        if same and not held:
            b = same[0][0]
            out.append(Problem("backboard-riser", f"The riser of {c.pathway} is fixed to the wall "
                               f"at {fmt(z, 'mm')}, where {b.name} doesn't reach: make the board "
                               "longer or higher, or move the riser onto it.",
                               (b.name, c.pathway), "warning"))  # fmt: skip
    return out


def _boxes(layout: Layout) -> list[Problem]:
    """Pull boxes and wall enclosures on a wall that has a backboard near them, but not on it. An
    enclosure has no height in a layout, so it is checked on the plan only."""
    from ..pathways.drops import PullBox, box_side_mm

    if not layout.backboards:
        return []
    found: list[tuple[str, Point, float, float, tuple[float, float] | None]] = []
    levels = {w.name: w.elevation_mm for w in layout.pathways}
    for box in layout.pathway_items:
        if isinstance(box, PullBox) and not box.body and box.pathway in levels:
            half, z = box_side_mm(layout, box) / 2, levels[box.pathway]
            found.append((box.tag, (box.x_mm, box.y_mm), half, half, (z - half, z + half)))
    for e in layout.enclosures:
        if e.enclosure_type.mounting == "wall":
            kind = e.enclosure_type
            half = kind.width_mm / 2
            deep = max(half, in_to_mm(12))  # its depth isn't in the data: a deep one's
            found.append((e.tag, (e.x_mm, e.y_mm), half, deep, None))
    out = []
    for tag, at, half, deep, high in found:
        same = []
        for b in layout.backboards:
            s, off = b.along(at)
            top = b.low_mm + b.high_mm
            level = high is None or (high[1] > b.low_mm - _BESIDE_MM
                                     and high[0] < top + _BESIDE_MM)  # fmt: skip
            if (level and -_BEHIND_MM <= off <= deep + b.thick_mm + _BEHIND_MM
                    and -half - _BESIDE_MM < s < b.length_mm + half + _BESIDE_MM):  # fmt: skip
                inside = high is None or (high[0] >= b.low_mm - EPS and high[1] <= top + EPS)
                held = inside and half - EPS <= s <= b.length_mm - half + EPS
                same.append((b, held))
        if same and not any(held for _, held in same):
            b = same[0][0]
            out.append(Problem("backboard-box", f"{tag} is on the wall beside {b.name}, not all of "
                               "it on the board: move it onto the board, or make the board longer "
                               "or higher.", (b.name, tag), "warning"))  # fmt: skip
    return out
