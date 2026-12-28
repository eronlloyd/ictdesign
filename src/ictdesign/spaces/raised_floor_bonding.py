"""The bonding grid under a raised floor (#1140): a mesh bonding network, once called a signal
reference grid, clamped to the floor's pedestals.

* ``bonding_grid`` lays conductors along lines of pedestals, at most so many tiles apart, from
  wall to wall both ways, with a clamp where two cross.
* ``BondingGrid.bonds`` ties it to the room's busbar and gives each rack and metal tray a bond of
  its own to the nearest conductor, as ``spaces.bonding.Bond`` rows. In ``Layout.bonding``,
  ``bonding.plan_check``, ``bonding.schedule`` and the floor plan read them.
* ``check_grid`` compares it with the spacing, the least conductor and the ties the sources in
  ``data/raised_floors.toml`` give, and finds a grid that columns cut in two.
* ``bonding_plan`` draws it over the floor's framing.

>>> from ictdesign.spaces.floor import Grid, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> floor = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600), height_mm=600)
>>> grid = bonding_grid(floor)
>>> grid.x_lines_mm, grid.y_lines_mm
((0.0, 2400.0, 4800.0, 6000.0), (0.0, 2400.0, 3600.0))
>>> grid.length_m, len(grid.clamps)
(32.4, 12)
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise
from math import dist, floor
from typing import TYPE_CHECKING

from ..data import by_slug
from ..geometry.plan import Point, bounding_box
from ..precision import COINCIDENT_MM, fmt, snap, within
from ..problems import Problem
from .bonding import Bond, Busbar, _samples, area_kcmil, bond_length_m, conductor_size, needs_bond
from .raised_floor import (
    FloorLoad,
    Pedestal,
    RaisedFloor,
    RaisedFloorError,
    floor_rule,
)

if TYPE_CHECKING:
    from ..draw import Drawing
    from .floor import Layout

__all__ = ["BondingGrid", "bonding_grid", "check_grid", "bonding_plan"]


def _size(slug: str) -> str:
    return str(by_slug("raised_floors", "conductor")[slug]["size"])


def _source(table: str, slug: str) -> str:
    return str(by_slug("raised_floors", table)[slug]["source"])


@dataclass(frozen=True)
class BondingGrid:
    """Conductors under a raised floor, along lines of its pedestals.

    Parameters
    ----------
    floor
        The floor.
    x_lines_mm
        Where the conductors that run along y are.
    y_lines_mm
        Where the conductors that run along x are.
    size
        The conductors' size.
    """

    floor: RaisedFloor
    x_lines_mm: tuple[float, ...]
    y_lines_mm: tuple[float, ...]
    size: str = "6 AWG"

    def __post_init__(self) -> None:
        object.__setattr__(self, "size", conductor_size(self.size))

    def _has(self, v: float, axis: int) -> bool:
        lines = self.y_lines_mm if axis else self.x_lines_mm
        return any(abs(v - q) <= COINCIDENT_MM for q in lines)

    @cached_property
    def conductors(self) -> tuple[tuple[Point, Point], ...]:
        """The grid's stretches from one pedestal to the next. A line stops at a column."""
        return tuple((a, b) for a, b in self.floor.stringers
                     if (abs(a[0] - b[0]) <= COINCIDENT_MM and self._has(a[0], 0))
                     or (abs(a[1] - b[1]) <= COINCIDENT_MM and self._has(a[1], 1)))  # fmt: skip

    @cached_property
    def clamps(self) -> tuple[Pedestal, ...]:
        """The pedestals where two conductors cross, each with a clamp for both."""
        on = {p for c in self.conductors for p in c}
        return tuple(p for p in self.floor.pedestals if (p.x_mm, p.y_mm) in on
                     and self._has(p.x_mm, 0) and self._has(p.y_mm, 1))  # fmt: skip

    @property
    def length_m(self) -> float:
        """The conductors' length, before waste."""
        return round(sum(dist(a, b) for a, b in self.conductors) / 1000, 1)

    @cached_property
    def pieces(self) -> int:
        """How many separate grids it is: 1 where all of it is joined at clamps."""
        clamps = {(p.x_mm, p.y_mm) for p in self.clamps}
        # stretches meet at a post when they are on one line, or on two at a clamp
        at: dict[tuple[Point, bool], list[int]] = {}
        for n, (a, b) in enumerate(self.conductors):
            along_x = abs(a[1] - b[1]) <= COINCIDENT_MM
            for p in (a, b):
                at.setdefault((p, along_x and p not in clamps), []).append(n)
        group = list(range(len(self.conductors)))

        def root(n: int) -> int:
            while group[n] != n:
                n = group[n]
            return n

        for first, *rest in at.values():
            for n in rest:
                group[root(n)] = root(first)
        return len({root(n) for n in group})

    def nearest(self, at: Point) -> Point:
        """The point on the grid nearest a place.

        Parameters
        ----------
        at
            The place, on the plan.

        Returns
        -------
        Point
            The point.

        Raises
        ------
        RaisedFloorError
            The grid has no conductors.
        """
        if not self.conductors:
            raise RaisedFloorError("The bonding grid has no conductors.")

        def onto(a: Point, b: Point) -> Point:
            (x0, x1), (y0, y1) = sorted((a[0], b[0])), sorted((a[1], b[1]))
            return snap(min(max(at[0], x0), x1)), snap(min(max(at[1], y0), y1))

        cells, side = self._cells
        near = cells.get((floor(at[0] / side), floor(at[1] / side)), ())
        best = min((onto(a, b) for a, b in near), key=lambda p: dist(p, at), default=None)
        if best is None or dist(best, at) > side - 1:  # there may be a nearer one farther out
            best = min((onto(a, b) for a, b in self.conductors), key=lambda p: dist(p, at))
        return best

    @cached_property
    def _cells(self) -> tuple[dict[tuple[int, int], list[tuple[Point, Point]]], float]:
        """The stretches near each square of the plan, in order, and the squares' side: every
        stretch no farther than a side from a place is with that place's square."""
        side = 4 * max(self.floor.grid.pitch_mm, self.floor.grid.py)
        out: dict[tuple[int, int], list[tuple[Point, Point]]] = {}
        for a, b in self.conductors:
            (x0, x1), (y0, y1) = sorted((a[0], b[0])), sorted((a[1], b[1]))
            for i in range(floor((x0 - side) / side), floor((x1 + side) / side) + 1):
                for j in range(floor((y0 - side) / side), floor((y1 + side) / side) + 1):
                    out.setdefault((i, j), []).append((a, b))
        return out, side

    def bonds(self, layout: Layout, busbar: Busbar, *, ties: int | None = None,
              tie_size: str = "", bond_size: str = "6 AWG") -> list[Bond]:  # fmt: skip
        """The bonds that make the grid part of the room's bonding: ties from the busbar to clamps
        on as many of the conductors, one bond to each rack and one to each metal telecom
        pathway under the floor.

        Parameters
        ----------
        layout
            The layout.
        busbar
            The room's busbar.
        ties
            How many ties; None for what the ``grid-ties`` rule gives.
        tie_size
            The ties' size; empty for the ``grid-tie`` row's.
        bond_size
            The racks' and pathways' bonds.

        Returns
        -------
        list[Bond]
            The bonds, for ``Layout.bonding``, as long as if the grid lay
            on the slab. Those of racks and pathways start at the first tie's
            tag, which stands for the grid.

        Raises
        ------
        RaisedFloorError
            The grid has too few conductors for that many ties, each on two of its own.
        """
        count = int(floor_rule("grid-ties")) if ties is None else ties
        bar = (busbar.x_mm, busbar.y_mm)
        chosen: list[Pedestal] = []
        for p in sorted(self.clamps, key=lambda p: dist((p.x_mm, p.y_mm), bar)):
            # on conductors no other tie is on, so that one cut conductor leaves the others
            if len(chosen) < count and all(p.x_mm != q.x_mm and p.y_mm != q.y_mm for q in chosen):
                chosen.append(p)
        if len(chosen) < count or not chosen:
            raise RaisedFloorError(f"The grid has too few conductors for {count} separate ties to "
                                   f"{busbar.tag}.")  # fmt: skip
        rise = self.floor.height_mm / 1000
        tie = tie_size or _size("grid-tie")
        out = [Bond(f"GRID-{n}", "grid", busbar.tag, p.name, tie, ((p.x_mm, p.y_mm),), rise)
               for n, p in enumerate(chosen, 1)]  # fmt: skip
        for r in layout.racks:
            x0, y0, x1, y1 = r.box_mm
            at = self.nearest(((x0 + x1) / 2, (y0 + y1) / 2))
            name = layout.label(r)
            out.append(Bond(f"RBC-{name}", "rbc", "GRID-1", name, bond_size, (at,), rise))
        for w in layout.pathways:
            if w.kind == "underfloor" and needs_bond(w):
                at = min((self.nearest(q) for q in _samples(w)),
                         key=lambda p: min(dist(p, q) for q in _samples(w)))  # fmt: skip
                up = max(self.floor.height_mm + w.elevation_mm, 0) / 1000
                out.append(Bond(f"PB-{w.name}", "pathway", "GRID-1", w.name, bond_size, (at,), up))
        return out

    def parts(self, layout: Layout) -> list[tuple[str, float]]:
        """What it takes, before waste: conductor in meters by size, clamps, and for each bond a
        tap where it leaves the grid and a two-hole lug at its other end.

        Parameters
        ----------
        layout
            The layout, with the grid's bonds in its ``bonding``.

        Returns
        -------
        list[tuple[str, float]]
            Each part and how much of it.
        """
        ours = _grid_bonds(layout)
        by_size = {self.size: self.length_m}
        for b in ours:
            by_size[b.size] = by_size.get(b.size, 0.0) + bond_length_m(layout, b)
        return [*((f"Conductor, {size} copper, m", round(v, 1)) for size, v in by_size.items()),
                ("Pedestal clamp for two conductors", len(self.clamps)),
                ("Tap from a conductor to a bond", len(ours)),
                ("Two-hole lug", len(ours))]  # fmt: skip


def _grid_bonds(layout: Layout) -> list[Bond]:
    """The ties of a grid in a layout and the bonds that start at them."""
    found = [b for b in layout.bonding if isinstance(b, Bond)]
    ties = {b.tag for b in found if b.kind == "grid"}
    return [b for b in found if b.kind == "grid" or b.busbar in ties]


def _lines(at: Iterable[float], most_mm: float) -> tuple[float, ...]:
    """The first and last of some lines, and as few between as keep them ``most_mm`` apart."""
    rows = sorted({float(v) for v in at})
    out = rows[:1]
    for v, after in pairwise(rows):
        if after - out[-1] > most_mm + COINCIDENT_MM and v != out[-1]:
            out.append(v)
    return tuple(out + [v for v in rows[-1:] if v not in out])


def bonding_grid(floor: RaisedFloor, *, every: int = 4, size: str = "") -> BondingGrid:
    """A bonding grid along the floor's pedestals: a conductor at every wall and at most
    ``every`` tiles apart between, both ways.

    Parameters
    ----------
    floor
        The floor.
    every
        How many tiles from one conductor to the next.
    size
        The conductors' size; empty for the least, the ``grid`` row's.

    Returns
    -------
    BondingGrid
        The grid.

    Raises
    ------
    RaisedFloorError
        ``every`` is under 1.
    """
    if every < 1:
        raise RaisedFloorError(f"A conductor can't be every {every} tiles; give 1 or more.")
    g, posts = floor.grid, floor.pedestals
    return BondingGrid(floor, _lines((p.x_mm for p in posts), every * g.pitch_mm),
                       _lines((p.y_mm for p in posts), every * g.py),
                       size or _size("grid"))  # fmt: skip


def check_grid(grid: BondingGrid, layout: Layout) -> list[Problem]:
    """What is wrong with a bonding grid. That each rack and tray has its bond is
    ``bonding.plan_check``'s to say.

    The kinds of problem are ``grid-spacing`` (two conductors further apart than the
    ``grid-most-mm`` rule, or as a warning, than ``grid-spacing-mm``), ``grid-size`` (a conductor
    under the least one, or one its clamps don't take), ``grid-pieces`` (it isn't all joined) and
    ``grid-ties`` (fewer ties to the busbar than the rule, or a tie under the least size).

    Parameters
    ----------
    grid
        The grid.
    layout
        The layout, with the grid's bonds in its ``bonding``.

    Returns
    -------
    list[Problem]
        The problems.
    """
    out: list[Problem] = []
    good, most = floor_rule("grid-spacing-mm"), floor_rule("grid-most-mm")
    for lines, way in ((grid.x_lines_mm, "x"), (grid.y_lines_mm, "y")):
        gap = max((b - a for a, b in pairwise(lines)), default=0.0)
        if not within(gap, good):
            over = not within(gap, most)
            slug = "grid-most-mm" if over else "grid-spacing-mm"
            out.append(Problem("grid-spacing", f"The grid's conductors are up to "
                               f"{fmt(gap, 'length_mm', places=0)} apart along {way}; "
                               f"{'keep' if over else 'better'} "
                               f"{fmt(most if over else good, 'length_mm', places=0)} or less.",
                               (), "error" if over else "warning",
                               _source("rule", slug)))  # fmt: skip
    least, largest = _size("grid"), _size("grid-clamp-largest")
    if area_kcmil(grid.size) < area_kcmil(least):
        out.append(Problem("grid-size", f"The grid is {grid.size}; use {least} or larger.", (),
                           source=_source("conductor", "grid")))  # fmt: skip
    if area_kcmil(grid.size) > area_kcmil(largest):
        out.append(Problem("grid-size", f"The grid is {grid.size}; its pedestal clamps take up to "
                           f"{largest}.", (),
                           source=_source("conductor", "grid-clamp-largest")))  # fmt: skip
    if grid.pieces != 1:
        out.append(Problem("grid-pieces", f"The grid is in {grid.pieces} pieces. Add conductors "
                           "that join them.", ()))  # fmt: skip
    ties = [b for b in _grid_bonds(layout) if b.kind == "grid"]
    need = int(floor_rule("grid-ties"))
    if len(ties) < need:
        out.append(Problem("grid-ties", f"The grid's ties to the room's busbar: {len(ties)}; "
                           f"give it {need} or more.", tuple(b.tag for b in ties),
                           source=_source("rule", "grid-ties")))  # fmt: skip
    thick = _size("grid-tie")
    thin = [b.tag for b in ties if b.size and area_kcmil(b.size) < area_kcmil(thick)]
    if thin:
        out.append(Problem("grid-ties", f"{', '.join(thin)} to the busbar: use {thick} or larger.",
                           tuple(thin), source=_source("conductor", "grid-tie")))  # fmt: skip
    return out


def bonding_plan(grid: BondingGrid, layout: Layout, loads: Iterable[FloorLoad] = (), *,
                 title: str = "") -> Drawing:  # fmt: skip
    """The grid over the floor's framing and trays (``underfloor_plan``): its conductors and
    clamps, the busbar with its ties, and each rack's and pathway's bond.

    Parameters
    ----------
    grid
        The grid.
    layout
        The layout, with the busbar and the grid's bonds in its ``bonding``.
    loads
        What stands on the floor.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Circle, Line, Polyline, Rect, Text
    from ..pathways.underfloor import underfloor_plan
    from .bonding import bond_path

    d = underfloor_plan(grid.floor, layout, loads, title=title)
    x0, y0, x1, y1 = bounding_box(grid.floor.outline)
    em = min(grid.floor.grid.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    line, green, amber, ink = em / 14, "#2f9e44", "#b7791f", "#1a202c"
    for a, b in grid.conductors:
        d.add(Line(*a, *b, stroke=green, width=4 * line, layer="power/bonding"))
    for p in grid.clamps:
        d.add(Rect(p.x_mm - em / 3, p.y_mm - em / 3, em / 1.5, em / 1.5, fill=green,
                   stroke="#ffffff", width=line, layer="power/bonding",
                   title=f"Clamp at {p.name}"))  # fmt: skip
    for bond in _grid_bonds(layout):
        path = bond_path(layout, bond)
        tie = bond.kind == "grid"
        if len(path) > 1:
            d.add(Polyline(path, stroke=ink if tie else amber, width=(5 if tie else 3) * line,
                           layer="notes", title=f"{bond.tag}, {bond.size}"))  # fmt: skip
        d.add(Circle(*path[-1], em / 5, fill=ink if tie else amber, stroke="none", layer="notes"))
    for bar in (b for b in layout.bonding if isinstance(b, Busbar)):
        d.add(Rect(bar.x_mm - bar.length_mm / 2, bar.y_mm - em / 4, bar.length_mm, em / 2,
                   fill=ink, stroke="none", layer="notes", title=bar.tag),
              Text(bar.x_mm - bar.length_mm / 2 - 0.4 * em, bar.y_mm, bar.tag, em * 0.8,
                   color=ink, anchor="end", halo="#ffffff",
                   layer="notes"))  # fmt: skip
    trays = any(w.kind == "underfloor" for w in layout.pathways)
    x, y = x0, y1 + (4.5 if trays else 2.8) * em  # under the trays' own key
    for label, color in (
        (f"Bonding grid, {grid.size}, with clamps", green),
        ("Bond to a rack or tray", amber),
        ("Tie to the busbar", ink),
    ):
        d.add(Line(x, y + em / 2, x + em, y + em / 2, stroke=color, width=4 * line, layer="notes"),
              Text(x + 1.4 * em, y + em / 2, label, em * 0.8, color=ink, anchor="start",
                   layer="notes"))  # fmt: skip
        x += (len(label) * 0.45 + 3) * em
    return d.fit(em)
