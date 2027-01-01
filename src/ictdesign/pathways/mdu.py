"""Microducts through a multi-dwelling unit (MDU): an empty tube to every home, put in while the
walls are open, so that fiber can be blown in, taken out and replaced without opening them again.

An ``Mdu`` is the building in a few numbers: its floors, the homes on each, their size and the
corridor between them. From those it lays out riser tube cables up the wall of the closet, a box on
every floor where some of their microducts leave, and a single microduct from there over the
corridor ceiling, through the corridor wall and down a framed partition to the outlet in each home.
``runs`` gives the lines, ``network`` the paths and the fiber in them, ``walls`` the partitions
with their studs bored, ``bom`` the parts and ``check`` what is wrong. ``ifc.mdu`` makes the model.

>>> from ictdesign.pathways.blown_fiber import path
>>> building = Mdu(floors=4, homes=8)
>>> [(r.name, r.product.ways) for r in building.risers]
[('R1', 19), ('R2', 19)]
>>> net = building.network
>>> len(net.cables), check(building)
(32, [])
>>> way = path(net, ("D-203", 1))
>>> way.places, way.label
(('Hub', 'Box 2', 'Home 203'), 'R1:11 > D-203:1')

Each riser tube cable serves two floors here. It is opened at the lower one, where half of its
microducts leave, and goes on whole to the upper one. The homes, the corridor and the closet are
simple boxes: this is a sample to test a design on, not an architect's plan.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import cache, cached_property
from typing import Any

from ..data import by_slug
from ..precision import EPS
from ..problems import Problem
from ..spaces.framing import Box, FramedWall, Hole, bore
from ..spaces.framing import check as check_holes
from ..units import in_to_mm
from .blown_fiber import Blown, BlownFiberError, Join, Network, hardware
from .blown_fiber import bom as tube_bom
from .blown_fiber import check as check_network
from .microducts import INDOOR, Product
from .tube_runs import Point3, TubeRun, as_tube, centerline, length_mm, peel

__all__ = ["DistributionBox", "Mdu", "bom", "check", "distribution_box"]

SIZE = "8.5-6"  # the only microduct with indoor jackets on file
OPEN_MM = 420.0  # the oversheath taken off in a box
APART_MM = 14.0  # from one drop to the next, side by side
_MOST_HOMES = 12  # what a box takes with every microduct turned round its own radius
CLOSET_MM = 2400.0  # the closet's depth, at the corridor's end
SIDE_MM = 70.0  # from the side of a box to the riser opened in it
FRONT_MM = 36.0  # how far in front of its riser a microduct crosses the box
_SHELF_MM = 90.0  # from the corridor ceiling to the drops over it
_PARTITION_MM = 3000.0  # the framed partition with the outlet in it
_BOX_LOW_MM = 1000.0  # the bottom of a floor's box over the floor
HUB_TOP_MM = 700.0  # where the risers leave the hub


@dataclass(frozen=True, slots=True)
class DistributionBox:
    """A box on the wall where a riser tube cable is opened: its name, the size inside (width,
    height and depth) and the middle of its back's bottom edge."""

    name: str
    size_mm: tuple[float, float, float]
    at: Point3
    label: str = ""


def distribution_box(slug: str = "large") -> tuple[float, float, float]:
    """The size inside of a box in ``data/microducts.toml``: its width, height and depth in mm.

    Parameters
    ----------
    slug
        The box's slug.

    Returns
    -------
    tuple[float, float, float]
        The size.
    """
    row = _box(slug)
    return in_to_mm(row["wide_in"]), in_to_mm(row["high_in"]), in_to_mm(row["deep_in"])


@cache
def _box(slug: str) -> dict[str, Any]:
    boxes = by_slug("microducts", "box")
    if slug not in boxes:
        raise BlownFiberError(f"No distribution box “{slug}”; use {', '.join(boxes)}.")
    return boxes[slug]


@dataclass(frozen=True)
class Mdu:
    """A building of homes along a corridor, with a closet at its end.

    Attributes
    ----------
    floors
        How many floors, each like the others.
    homes
        How many homes on each floor, half on each side of the corridor.
    home_wide_mm, home_deep_mm
        A home's size along the corridor and away from it.
    corridor_mm
        How wide the corridor is.
    story_mm, slab_mm, ceiling_mm
        From floor to floor, how thick the floor is, and the corridor's ceiling height.
    floors_per_riser
        How many floors each riser tube cable serves.
    spare_pct
        The share of spare microducts in a riser tube cable, over those the homes need.
    jacket
        The jacket of every tube indoors: ``riser``, or ``plenum`` when the space over the corridor
        ceiling carries air.
    cable_od_mm, fibers
        The cable blown to each home.
    """

    floors: int = 4
    homes: int = 8
    home_wide_mm: float = 9000.0
    home_deep_mm: float = 8000.0
    corridor_mm: float = 1800.0
    story_mm: float = 3100.0
    slab_mm: float = 200.0
    ceiling_mm: float = 2440.0
    floors_per_riser: int = 2
    spare_pct: float = 15.0
    jacket: str = "riser"
    cable_od_mm: float = 3.9
    fibers: int = 4

    def __post_init__(self) -> None:
        if self.floors < 1 or self.homes < 2 or self.homes % 2 or self.floors_per_riser < 1:
            raise BlownFiberError("Give at least one floor, and an even number of homes on it.")
        if self.homes > _MOST_HOMES:
            raise BlownFiberError(f"A floor's box here joins {_MOST_HOMES} microducts at most: "
                                  "give fewer homes on a floor.")  # fmt: skip
        if self.story_mm - self.slab_mm < self.ceiling_mm + 2 * _SHELF_MM:
            raise BlownFiberError("There is no room over the corridor ceiling: raise the floors.")
        if self.home_wide_mm < _PARTITION_MM or self.home_deep_mm < _PARTITION_MM + 500:
            raise BlownFiberError("The homes are too small for the partition with the outlet.")
        self._product(min(self.floors_per_riser, self.floors))  # refuses more than it can hold

    def _product(self, floors: int) -> Product:
        """The smallest tube cable for that many floors with the spares."""
        needs = math.ceil(self.homes * floors * (1 + self.spare_pct / 100) - EPS)
        ways = sorted(w for j, w, m in INDOOR if j == self.jacket and m == SIZE and w > 1)
        fit = next((w for w in ways if w >= needs), None)
        if fit is None:
            most = max(ways, default=0)
            raise BlownFiberError(f"{needs} microducts don't fit in one tube cable, which has "
                                  f"{most} at most: serve fewer floors with each.")  # fmt: skip
        return Product.make("fp", fit, microduct=SIZE, jacket=self.jacket)

    @property
    def length_mm(self) -> float:
        """The corridor's length."""
        return self.homes // 2 * self.home_wide_mm

    def level_mm(self, floor: int) -> float:
        """The height of a floor over the first.

        Parameters
        ----------
        floor
            Its number, 1 for the first.

        Returns
        -------
        float
            The height.
        """
        return (floor - 1) * self.story_mm

    def home_names(self, floor: int) -> list[str]:
        """A floor's homes: odd numbers to the north of the corridor and even ones to the south.

        Parameters
        ----------
        floor
            The floor's number.

        Returns
        -------
        list[str]
            Their numbers, from the closet on.
        """
        return [f"{floor}{i:02d}" for i in range(1, self.homes + 1)]

    @cached_property
    def boxes(self) -> tuple[DistributionBox, ...]:
        """The box on each floor's closet wall, in front of the riser that is opened there."""
        size = distribution_box()
        return tuple(DistributionBox(f"Box {f}", size,
                                     (-CLOSET_MM, 0.0, self.level_mm(f) + _BOX_LOW_MM),
                                     str(_box("large")["name"]))
                     for f in range(1, self.floors + 1))  # fmt: skip

    @cached_property
    def _laid(self) -> tuple[tuple[TubeRun, ...], dict[str, tuple[TubeRun, TubeRun]]]:
        """The risers with their openings, and for each home the microduct out of the riser and the
        drop it is joined to."""
        wide, _, deep = distribution_box()
        x = -CLOSET_MM + deep / 2
        risers, homes = [], {}
        starts = range(1, self.floors + 1, self.floors_per_riser)
        for n, first in enumerate(starts, 1):
            served = range(first, min(first + self.floors_per_riser, self.floors + 1))
            product = self._product(len(served))
            y = -wide / 2 + SIDE_MM
            low = self.level_mm(first) + _BOX_LOW_MM
            top = self.level_mm(served[-1]) + _BOX_LOW_MM + 40.0 + OPEN_MM
            aside = -wide / 2 - 90.0 * n
            radius = product.spec.bend_supported_mm if product.spec else 0.0
            start = (x, y, HUB_TOP_MM)
            points: tuple[Point3, ...] = (start, (x, y, top))
            if first > 1:  # past the boxes of the floors below, then over to its own
                lean = abs(aside - y) / math.tan(math.radians(30))
                over = low - radius * math.tan(math.radians(15)) - 40.0
                points = (
                    (x, aside, HUB_TOP_MM),
                    (x, aside, over - lean),
                    (x, y, over),
                    (x, y, top),
                )
            run = TubeRun(f"R{n}", product, points, radius)
            along = length_mm(run) - top
            for k, floor in enumerate(served):
                names = self.home_names(floor)
                tubes = range(k * self.homes + 1, (k + 1) * self.homes + 1)
                base = self.level_mm(floor) + _BOX_LOW_MM
                ways = {t: self._out(i, (x, y, base)) for i, t in enumerate(tubes)}
                run, out = peel(run, along + base + 40.0, tuple(tubes), ways, open_mm=OPEN_MM)
                for i, (home, tube) in enumerate(zip(names, out, strict=True)):
                    homes[home] = (tube, self._drop(floor, i, tube))
            risers.append(run)
        return tuple(risers), homes

    def _lane(self, i: int) -> float:
        """How far a home's drop lies from the corridor's middle: the nearest homes outermost on
        their own side, so that none crosses another."""
        side, k = (-1 if i % 2 == 0 else 1), i // 2
        return side * APART_MM * (self.homes // 2 - k - 0.5)

    def _out(self, i: int, at: Point3) -> tuple[Point3, ...]:
        """The way from the opening across the box and up to the coupler. The ones that go
        furthest across are lowest, so that none crosses another."""
        x, _, base = at
        order = sorted(range(self.homes), key=self._lane, reverse=True)
        lane = self._lane(i) + 60.0
        across = base + 150.0 + APART_MM * order.index(i)
        up = base + distribution_box()[1] - 70.0 - (35.0 if order.index(i) % 2 else 0.0)
        return (x + FRONT_MM, -distribution_box()[0] / 2 + SIDE_MM, across), \
            (x + FRONT_MM, lane, across), (x + FRONT_MM, lane, up)  # fmt: skip

    def _drop(self, floor: int, i: int, tube: TubeRun) -> TubeRun:
        x, y, z = tube.points[-1]
        wall = self._wall(floor, i)
        level = self.level_mm(floor)
        over = level + self.ceiling_mm + _SHELF_MM
        px, py = wall.at(500.0)
        box = wall.boxes[0]
        bx, by = wall.at(box.along_mm)
        run = level + 700.0
        return TubeRun(f"D-{self.home_names(floor)[i]}",
                       Product.make("md", microduct=SIZE, jacket=self.jacket),
                       ((x, y, z), (x, y, over), (px, y, over), (px, py, over), (px, py, run),
                        (bx, by, run), (bx, by, level + box.height_mm + box.size_mm[1] / 2)),
                       tube=tube.tube, out_of=tube.out_of)  # fmt: skip

    def _wall(self, floor: int, i: int) -> FramedWall:
        """The framed partition in a home with its outlet, square to the corridor."""
        side = -1 if i % 2 == 0 else 1
        x = (i // 2 + 0.5) * self.home_wide_mm
        y = side * (self.corridor_mm / 2 + 150.0)
        name = self.home_names(floor)[i]
        studs = FramedWall(name, (x, y), (x, y + side * _PARTITION_MM), self.ceiling_mm).studs
        outlet = Box(f"Outlet {name}", (studs[3] + studs[4]) / 2, 400.0,
                     "left" if side > 0 else "right")  # fmt: skip
        return FramedWall(f"Partition {name}", (x, y), (x, y + side * _PARTITION_MM),
                          self.ceiling_mm, base_mm=self.level_mm(floor),
                          boxes=(outlet,))  # fmt: skip

    @property
    def risers(self) -> tuple[TubeRun, ...]:
        """The riser tube cables, with where each is opened."""
        return self._laid[0]

    @property
    def runs(self) -> tuple[TubeRun, ...]:
        """Every tube: the risers, the microducts led out of them and the drops to the homes."""
        return *self.risers, *(r for pair in self._laid[1].values() for r in pair)

    @cached_property
    def walls(self) -> Mapping[str, tuple[FramedWall, tuple[Hole, ...]]]:
        """Each home's framed partition and the holes bored in it, by the home's number."""
        out = {}
        for floor in range(1, self.floors + 1):
            for i, home in enumerate(self.home_names(floor)):
                wall, drop = self._wall(floor, i), self._laid[1][home][1]
                out[home] = wall, tuple(bore(wall, {drop.name: centerline(drop)}))
        return out

    @cached_property
    def network(self) -> Network:
        """The tubes, the couplers in the boxes, and a cable blown to every home."""
        tubes, joins, cables = [], [], []
        homes = list(self._laid[1].items())
        for n, riser in enumerate(self.risers):
            first = n * self.floors_per_riser + 1
            served = [f"Box {f}" for f in range(first, first + len(riser.openings))]
            stops = {b: o.at_mm + OPEN_MM / 2 for b, o in zip(served, riser.openings, strict=True)}
            tubes.append(as_tube(riser, "Hub", served[-1], space="riser",
                                 stops={b: stops[b] for b in served[:-1]}))  # fmt: skip
        for home, (tube, drop) in homes:
            box = f"Box {int(home[:-2])}"
            way = (tube.name.split(":")[0], tube.tube)
            laid = as_tube(drop, box, f"Home {home}")
            tubes.append(replace(laid, length_m=laid.length_m + length_mm(tube) / 1000))
            joins.append(Join(box, way, (drop.name, 1)))
            cables.append(Blown(f"F-{home}", self.cable_od_mm, "Hub", f"Home {home}", way,
                                self.fibers))  # fmt: skip
        return Network(tuple(tubes), tuple(joins), tuple(cables))


def check(mdu: Mdu) -> list[Problem]:
    """What would stop the tubes or the fiber from going in, and what the holes do to the studs.

    Parameters
    ----------
    mdu
        The building.

    Returns
    -------
    list[Problem]
        The problems of ``blown_fiber.check`` and of ``spaces.framing.check``.
    """
    studs = [p for wall, holes in mdu.walls.values() for p in check_holes(wall, holes)]
    return [*check_network(mdu.network), *studs]


def bom(mdu: Mdu) -> list[tuple[float, str, str, str, str]]:
    """The parts, as ``blown_fiber.bom`` gives them, with the boxes on the walls, the connectors the
    tubes go into them through and the seals at each cable's ends.

    Parameters
    ----------
    mdu
        The building.

    Returns
    -------
    list[tuple]
        The lines: quantity, unit, slug, name and level.
    """
    boxes = (float(len(mdu.boxes)), "each", "distribution-box-large", mdu.boxes[0].label, "element")
    places = [f"Box {f}" for f in range(1, mdu.floors + 1)]
    return [*tube_bom(mdu.network), *hardware(mdu.network, boxes=places), boxes]
