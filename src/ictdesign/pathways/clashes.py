"""What runs into what: the one clash test for pathways overhead and under a raised floor.

A ``Solid`` is a box in plan with a bottom and a top. The steel of a ceiling grid
(``grids.in_the_way``), a racking's posts and beams (``racking.in_the_way``) and the pedestals of a
raised floor (``underfloor``) are all solids, and ``touching`` finds those a pathway, a rack or a
duct runs into. ``check_crossings`` finds pathways that cross at one height, wherever they are.

>>> from ictdesign.spaces.floor import Pathway
>>> row = Pathway("Row", ((0, 0), (5000, 0)), 300, 2600, depth_mm=100)
>>> busway = Pathway("Busway", ((2000, -900), (2000, 900)), 200, 2650,
...                  service="power", depth_mm=100)
>>> for problem in check_crossings([row, busway]):
...     print(problem.message)
Row and Busway cross at one height. Put one of them 50 mm higher or lower.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

from ..geometry.plan import Box, boxes_overlap
from ..precision import COINCIDENT_MM, fmt
from ..problems import Problem
from .components import joins

if TYPE_CHECKING:
    from ..spaces.floor import Pathway

__all__ = ["Solid", "solids", "touching", "joined", "check_crossings"]


@dataclass(frozen=True, slots=True)
class Solid:
    """Something in the way: its ``name``, its ``box`` in plan, and its bottom and top over the
    finished floor."""

    name: str
    box: Box
    low_mm: float
    high_mm: float


def solids(pathway: Pathway) -> list[Solid]:
    """A pathway as solids, one for each leg.

    Parameters
    ----------
    pathway
        The pathway.

    Returns
    -------
    list[Solid]
        The solids, all with the pathway's name.
    """
    low = pathway.elevation_mm
    return [Solid(pathway.name, b, low, low + pathway.depth_mm) for b in pathway.boxes()]


def touching(among: Iterable[Solid], thing: Sequence[Solid], *,
             slack_mm: float = COINCIDENT_MM) -> list[str]:  # fmt: skip
    """The names of the solids that something runs into, in their order, each once.

    Parameters
    ----------
    among
        The solids it may run into.
    thing
        What may run into them.
    slack_mm
        How much of their heights may overlap before it counts.

    Returns
    -------
    list[str]
        The names.
    """
    found = (s.name for s in among if any(
        s.low_mm < t.high_mm - slack_mm and t.low_mm + slack_mm < s.high_mm
        and boxes_overlap(s.box, t.box) for t in thing))  # fmt: skip
    return list(dict.fromkeys(found))


def joined(a: Pathway, b: Pathway) -> bool:
    """Whether a fitting joins two pathways where they meet, as ``components.components`` has it:
    they are at one elevation and their services join (``components.joins``).

    Parameters
    ----------
    a
        A pathway.
    b
        Another.

    Returns
    -------
    bool
        Whether it does.
    """
    return abs(a.elevation_mm - b.elevation_mm) <= COINCIDENT_MM and joins(a.service) == joins(
        b.service)  # fmt: skip


def check_crossings(pathways: Iterable[Pathway]) -> list[Problem]:
    """Pathways in one place at one height where no fitting joins them.

    Parameters
    ----------
    pathways
        The pathways, overhead and under the floor.

    Returns
    -------
    list[Problem]
        A ``pathway-crossing`` problem for each two of them.
    """
    out = []
    for a, b in combinations(pathways, 2):
        if joined(a, b) or not touching(solids(a), solids(b)):
            continue
        by = min(a.elevation_mm + a.depth_mm - b.elevation_mm,
                 b.elevation_mm + b.depth_mm - a.elevation_mm)  # fmt: skip
        out.append(Problem("pathway-crossing", f"{a.name} and {b.name} cross at one height. Put "
                           f"one of them {fmt(by, 'length_mm', places=0)} higher or lower.",
                           (a.name, b.name)))  # fmt: skip
    return out
