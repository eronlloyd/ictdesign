"""Where a DAS tree's antennas are on the floor: each by its name in the tree, at a point of the
plan, a height above the floor, the way it faces and a tag.

Plan coordinates are the floor's (``spaces.floor``): millimeters, x to the east and y to the
south, down the page. A facing is a compass-free plan angle, counterclockwise from east as seen
on the plan with north up, so 90 faces north (up the page).

>>> from ictdesign.network.wireless.das import parse
>>> tree = parse("BDA 33dBm/4 > coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A1 | "
...              "coax:1/2:12 > ant:ceiling-omni:A2)")
>>> p = Placement((PlacedAntenna("A1", 5000, 5000), PlacedAntenna("A2", 15000, 5000, tag="lobby")))
>>> p.antenna("A2").tag, p.check(tree, outline=((0, 0), (20000, 0), (20000, 10000), (0, 10000)))
('lobby', [])
>>> [x.kind for x in Placement((PlacedAntenna("A1", 5000, 5000),)).check(tree)]
['unplaced']
"""

from collections.abc import Sequence
from dataclasses import dataclass

from ...errors import ICTDesignError
from .das import Tree
from .problems import Problem

__all__ = ["PlacedAntenna", "Placement", "PlacementError", "inside"]

Point = tuple[float, float]


class PlacementError(ICTDesignError):
    """A placement that can't be built."""


def inside(p: Point, outline: Sequence[Point]) -> bool:
    """Whether ``p`` is inside the polygon ``outline`` (even-odd rule; a point on an edge is
    inside).

    Parameters
    ----------
    p
        The point.
    outline
        The polygon.

    Returns
    -------
    bool
        Whether the point is inside.
    """
    x, y = p
    n = len(outline)
    hit = False
    for i in range(n):
        (x1, y1), (x2, y2) = outline[i], outline[(i + 1) % n]
        cross = (x2 - x1) * (y - y1) - (y2 - y1) * (x - x1)
        on_line = abs(cross) <= 1e-6 * max(1.0, abs(x2 - x1) + abs(y2 - y1))
        if on_line and min(x1, x2) <= x <= max(x1, x2) and min(y1, y2) <= y <= max(y1, y2):
            return True
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


@dataclass(frozen=True, slots=True)
class PlacedAntenna:
    """An antenna of the tree, by ``name``, at (``x_mm``, ``y_mm``) on the plan and
    ``height_m`` above the floor (a ceiling antenna's default, 2.7 m), facing ``facing_deg``
    and tilted down ``mechanical_tilt_deg``."""

    name: str
    x_mm: float
    y_mm: float
    height_m: float = 2.7
    facing_deg: float = 0.0
    mechanical_tilt_deg: float = 0.0
    tag: str = ""

    def __post_init__(self):
        if self.height_m < 0:
            raise PlacementError(f"{self.name} can't be below the floor.")

    @property
    def point(self) -> Point:
        return (self.x_mm, self.y_mm)


@dataclass(frozen=True, slots=True)
class Placement:
    """The antennas of one tree on one floor."""

    antennas: tuple[PlacedAntenna, ...]

    def __post_init__(self):
        names = [a.name for a in self.antennas]
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise PlacementError(f"Each antenna is placed once: {', '.join(dupes)}.")

    def antenna(self, name: str) -> PlacedAntenna:
        for a in self.antennas:
            if a.name == name:
                return a
        raise PlacementError(f"No antenna {name!r} is placed.")

    def check(self, tree: Tree, *, outline: Sequence[Point] | None = None) -> list[Problem]:
        """Antennas of the tree that aren't placed, placed antennas the tree doesn't have, and
        (with the floor's ``outline``) antennas off the floor."""
        in_tree = [a.name for a in tree.antennas()]
        placed = [a.name for a in self.antennas]
        found = [Problem("unplaced", f"{n} is in the tree but not placed on the floor.", (n,))
                 for n in in_tree if n not in placed]  # fmt: skip
        found += [Problem("unknown", f"{n} is placed but the tree has no antenna {n}.", (n,))
                  for n in placed if n not in in_tree]  # fmt: skip
        if outline is not None:
            for a in self.antennas:
                if not inside(a.point, outline):
                    msg = f"{a.name} at ({a.x_mm:g}, {a.y_mm:g}) mm is off the floor."
                    found.append(Problem("position", msg, (a.name,)))
        return found
