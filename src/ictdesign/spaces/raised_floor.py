"""Raised floors: panels on pedestals and stringers, and what the cabinets on them put on each.

A ``RaisedFloor`` is a room's outline, its tile ``Grid`` (``spaces.floor``), the height of the
panels over the slab and the panel it is laid with. From those come its ``tiles``, cut at the walls
and around columns, a pedestal under every corner, the stringers between them, a parts list and a
plan (``framing_plan``).

``check_loads`` puts the feet of every cabinet on the tiles they stand on. A cabinet rarely stands
evenly, so any one of its feet may carry a third of it, unless its center of gravity is given. The
feet that share a tile are added up, also those of two cabinets side by side, and each foot is
passed on to the tile's four pedestals. One foot over the panel's design load is an error.
``check_move`` compares the heaviest wheel of something rolled over the floor with the panel's
rolling load. For many heavy cabinets the way in decides the panel: a wheel can carry half the
cabinet, and a panel's rolling load is less than its design load.

Design loads are measured on one small spot at the panel's weakest place, and makers don't say what
a panel carries on several. So feet that stand apart on one tile and add up to more than its design
load are a warning, to take to the maker, until they reach the load it may fail at. Ratings hold
for whole panels, so a foot on a cut one is a warning. Lateral loads, seismic bracing and the slab
are the structural engineer's.

>>> from ictdesign.spaces.floor import Grid, rect
>>> floor = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600), height_mm=600)
>>> len(floor.tiles), len(floor.pedestals), floor.panel.label
(60, 77, 'Steel panel filled with concrete, 1,250 lb')
>>> cabinets = [FloorLoad(n, (x, 600, x + 600, 1800), 1470) for n, x in (("R1", 300), ("R2", 900))]
>>> result = check_loads(floor, cabinets)
>>> [(t.tile, t.names, t.load_kn) for t in result.tiles if len(t.names) > 1]
[('AB02', ('R1', 'R2'), 9.61), ('AB03', ('R1', 'R2'), 9.61)]
>>> print(result.problems[0].message)  # doctest: +NORMALIZE_WHITESPACE
AB02: the feet of R1 and R2 may add up to 9.61 kN (2,160 lb); the panel is rated for 5.56 kN
(1,250 lb) on one spot. Ask its maker, or lay a stronger one.
>>> print(check_move(floor, "R1", 1470)[0].message)
R1: one wheel may carry 7.21 kN (1,620 lb), over the 4.45 kN (1,000 lb) a panel takes for 10 passes.
>>> [p.slug for p in panels_for(rolling_kn=7.21)]
['concrete-2500', 'composite-2500', 'concrete-3000']
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cache, cached_property
from typing import TYPE_CHECKING, Any

from ..data import by_slug
from ..errors import ICTDesignError, pick
from ..geometry.plan import Box, Point, bounding_box, boxes_overlap, clip_to_box, polygon_area
from ..precision import COINCIDENT_MM, EPS, fmt, snap, within
from ..problems import Problem
from ..units import STANDARD_GRAVITY, cfm_to_m3_per_h, in_to_mm, lbf_to_n, n_to_lbf, psf_to_pa
from .floor import Grid, Layout, PlacedRack, Structure, _letters

if TYPE_CHECKING:
    from ..draw import Drawing

__all__ = ["RaisedFloorError", "Panel", "panel", "panels", "panels_for", "Understructure",
           "understructure", "FloorLoad", "rack_load", "RowTiles", "Tile", "Pedestal",
           "RaisedFloor", "TileLoad", "PedestalLoad", "FloorResult", "check_loads", "check_move",
           "framing_plan", "floor_rule", "load_text"]  # fmt: skip

_POST_IN = 0.875  # a pedestal's post, where its maker gives no size
FEW_PASSES = 10  # up to this many, the higher of a panel's two rolling loads holds
_SOURCE = "data/raised_floors.toml: the makers' ratings (needs validation, #1140)"
_FILE = "raised_floors"


class RaisedFloorError(ICTDesignError):
    """A floor, panel or load the raised floor can't use."""


def floor_rule(slug: str) -> float:
    """The value of a rule for raised floors, from ``data/raised_floors.toml``."""
    return float(pick(by_slug(_FILE, "rule"), slug, "raised floor rule")["value"])


def _kn(row: Mapping[str, Any], key: str) -> float | None:
    """A rating in pounds as kN; None when the row doesn't give it."""
    return None if key not in row else lbf_to_n(row[key]) / 1000


def _air(row: Mapping[str, Any], key: str) -> float | None:
    """A panel's air in cubic feet a minute as m³/h; None when the row doesn't give it."""
    return None if key not in row else cfm_to_m3_per_h(row[key])


def load_text(kn: float) -> str:
    """A load in kN and, as panels are rated, in pounds."""
    return f"{kn:.2f} kN ({n_to_lbf(kn * 1000):,.0f} lb)"


# --- what a floor is made of ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Panel:
    """A floor panel and its maker's ratings, None where the maker gives none: the ``design_kn``
    on one small spot, the ``ultimate_kn`` it takes before it fails, the load on one wheel for
    ten passes and for ten thousand, the ``uniform_kn_m2`` spread over it, and the share of it
    that is open. ``kind`` is ``solid`` or ``airflow``. ``needs`` is what has to be under it for
    those ratings, when that is not the usual understructure. An airflow panel lets
    ``airflow_m3_per_h`` through with 0.1 in of water under it, ``damper_m3_per_h`` with a damper,
    wide open, and a cabinet beside it takes in ``capture_percent`` of that
    (``spaces.raised_floor_airflow``)."""

    slug: str
    label: str
    kind: str
    design_kn: float
    ultimate_kn: float
    rolling_10_kn: float | None
    rolling_10000_kn: float | None
    uniform_kn_m2: float | None
    weight_kn_m2: float | None
    open_percent: float
    source: str
    needs: str = ""
    airflow_m3_per_h: float | None = None
    damper_m3_per_h: float | None = None
    capture_percent: float | None = None

    def rolling_kn(self, passes: int = FEW_PASSES) -> float | None:
        """The load one wheel may bring over it.

        Parameters
        ----------
        passes
            How often a wheel crosses: up to 10, the higher rating holds.

        Returns
        -------
        float | None
            The load in kN; None when the maker gives none.
        """
        return self.rolling_10_kn if passes <= FEW_PASSES else self.rolling_10000_kn


@cache
def _panels() -> dict[str, Panel]:
    out = {}
    for slug, r in by_slug(_FILE, "panel").items():
        psf = {k: psf_to_pa(r[k]) / 1000 if k in r else None for k in ("uniform_psf", "weight_psf")}
        out[slug] = Panel(slug, r["label"], r["kind"], lbf_to_n(r["design_lb"]) / 1000,
                          lbf_to_n(r["ultimate_lb"]) / 1000, _kn(r, "rolling_10_lb"),
                          _kn(r, "rolling_10000_lb"), psf["uniform_psf"], psf["weight_psf"],
                          r.get("open_percent", 0), r["source"], r.get("needs", ""),
                          _air(r, "airflow_cfm"), _air(r, "damper_cfm"),
                          r.get("capture_percent"))  # fmt: skip
    return out


def panels() -> tuple[Panel, ...]:
    """Every panel in ``data/raised_floors.toml``.

    Returns
    -------
    tuple[Panel, ...]
        The panels, in the file's order.
    """
    return tuple(_panels().values())


def panel(slug: str) -> Panel:
    """A panel by its slug.

    Parameters
    ----------
    slug
        The slug, such as ``"concrete-1250"``.

    Returns
    -------
    Panel
        The panel.

    Raises
    ------
    RaisedFloorError
        There is no such panel.
    """
    try:
        return _panels()[slug]
    except KeyError:
        raise RaisedFloorError(f"No panel “{slug}”; one of {', '.join(_panels())}.") from None


def panels_for(*, point_kn: float = 0.0, rolling_kn: float = 0.0,
               passes: int = FEW_PASSES, kind: str = "solid") -> tuple[Panel, ...]:  # fmt: skip
    """The panels whose ratings cover a load, lightest rated first. A panel whose maker gives no
    rolling load is left out when there is something to roll.

    Parameters
    ----------
    point_kn
        The load on one panel, from the feet on it.
    rolling_kn
        The load on one wheel.
    passes
        How often a wheel crosses.
    kind
        ``solid`` or ``airflow``.

    Returns
    -------
    tuple[Panel, ...]
        The panels.
    """
    found = []
    for p in panels():
        rolls = p.rolling_kn(passes)
        moves = rolling_kn <= 0 or (rolls is not None and within(rolling_kn, rolls))
        if p.kind == kind and within(point_kn, p.design_kn) and moves:
            found.append(p)
    return tuple(sorted(found, key=lambda p: p.design_kn))


@dataclass(frozen=True, slots=True)
class Understructure:
    """The pedestals and stringers under a floor: what one pedestal carries straight down
    (``pedestal_kn``), the turning force its glued base takes (``overturning_n_m``), what a
    stringer carries at the middle of its span, and the length stringers come in."""

    slug: str
    label: str
    pedestal_kn: float
    overturning_n_m: float
    stringer_kn: float
    stringer_mm: float
    least_height_mm: float
    source: str
    post_in: float = _POST_IN


def understructure(slug: str = "bolted-stringer") -> Understructure:
    """An understructure by its slug in ``data/raised_floors.toml``.

    Parameters
    ----------
    slug
        The slug.

    Returns
    -------
    Understructure
        The pedestals and stringers.

    Raises
    ------
    RaisedFloorError
        There is no such understructure.
    """
    rows = by_slug(_FILE, "understructure")
    if slug not in rows:
        raise RaisedFloorError(f"No understructure “{slug}”; one of {', '.join(rows)}.")
    r = rows[slug]
    return Understructure(slug, r["label"], lbf_to_n(r["pedestal_lb"]) / 1000,
                          lbf_to_n(r["overturning_in_lb"]) * in_to_mm(1) / 1000,
                          lbf_to_n(r["stringer_lb"]) / 1000, in_to_mm(r["stringer_in"]),
                          in_to_mm(r.get("least_height_in", 0)), r["source"],
                          r.get("post_in", _POST_IN))  # fmt: skip


# --- the floor -----------------------------------------------------------------------------


def _cells(grid: Grid, box: Box) -> Iterator[tuple[int, int]]:
    """The columns and rows of a grid's cells that a box touches."""
    (i0, j0), (i1, j1) = grid.cell(*box[:2]), grid.cell(*box[2:])
    yield from ((i, j) for j in range(j0, j1 + 1) for i in range(i0, i1 + 1))


class RowTiles(Grid):
    """A grid of tiles named as a hall's plan names them (``planning.floor.areas.FloorGrid``): a
    letter for the row and a number across, such as ``C3``."""

    __slots__ = ()

    def x_label(self, i: int) -> str:
        return str(i + 1)

    def y_label(self, j: int) -> str:
        return chr(65 + j) if j < 26 else _letters(j - 26)  # A to Z, then AA

    def tile_name(self, i: int, j: int) -> str:
        return f"{self.y_label(j)}{i + 1}"


@dataclass(frozen=True, slots=True)
class Tile:
    """One place in the floor: its ``name`` on the grid, its ``box`` (what the walls leave of
    it), the panel laid there, and whether that panel is ``cut``."""

    name: str
    box: Box
    panel: Panel
    cut: bool = False


@dataclass(frozen=True, slots=True)
class Pedestal:
    """A pedestal, by its ``name`` (``P1``, along the rows from the top left) and its place."""

    name: str
    x_mm: float
    y_mm: float


@dataclass(frozen=True)
class RaisedFloor:
    """A raised floor over the ``outline`` of a room, its panels' tops ``height_mm`` over the
    slab.

    Parameters
    ----------
    outline
        The room, as the layout has it (mm, y down the plan).
    grid
        The tile grid: ``pitch_mm`` the panels' size, ``origin_mm`` a corner of any of them.
    height_mm
        From the slab to the top of the panels.
    panel_slug
        The panel it is laid with.
    changed
        Tiles with another panel: a tile's name and the panel's slug.
    columns
        Boxes that go through the floor, such as building columns.
    under_slug
        Its pedestals and stringers.
    cutouts
        Openings cut in its panels for cables (``pathways.underfloor``). A panel with one counts
        as cut.
    """

    outline: tuple[Point, ...]
    grid: Grid = field(default_factory=Grid)
    height_mm: float = 600.0
    panel_slug: str = "concrete-1250"
    changed: Mapping[str, str] = field(default_factory=dict)
    columns: tuple[Box, ...] = ()
    under_slug: str = "bolted-stringer"
    cutouts: tuple[Box, ...] = ()

    def __post_init__(self) -> None:
        least = self.under.least_height_mm
        if not math.isfinite(self.height_mm) or self.height_mm < max(least, 1):
            raise RaisedFloorError(f"A floor {self.height_mm:g} mm high is too low for its "
                                   f"pedestals, which start at {least:g} mm.")  # fmt: skip
        if self.grid.kind != "tiles":
            raise RaisedFloorError("A raised floor needs a grid of tiles, not of columns.")
        (x0, y0, _, _), (gx, gy) = bounding_box(self.outline), self.grid.origin_mm
        # a grid may start at any tile's corner: begin its names at the wall
        px, py = self.grid.pitch_mm, self.grid.py
        x, y = (g - max(0, math.ceil((g - lo - COINCIDENT_MM) / p)) * p
                for g, lo, p in ((gx, x0, px), (gy, y0, py)))  # fmt: skip
        object.__setattr__(self, "grid", replace(self.grid, origin_mm=(snap(x), snap(y))))
        _ = self.panel
        unknown = sorted(set(self.changed) - {t.name for t in self.tiles})
        if unknown:
            raise RaisedFloorError(f"No tile {', '.join(unknown)} on this floor.")

    @classmethod
    def of(cls, layout: Layout, *, panel_slug: str = "concrete-1250",
           changed: Mapping[str, str] | None = None, airflow_slug: str = "perforated-1250",
           under_slug: str = "bolted-stringer") -> RaisedFloor:  # fmt: skip
        """The raised floor of a layout: its outline, tile grid, height, columns and perforated
        tiles.

        Parameters
        ----------
        layout
            The layout. Its ``Structure`` gives the floor's height.
        panel_slug
            The panel it is laid with.
        changed
            Tiles with another panel: a tile's name and the panel's slug.
        airflow_slug
            The panel at each of the layout's perforated tiles.
        under_slug
            Its pedestals and stringers.

        Returns
        -------
        RaisedFloor
            The floor.

        Raises
        ------
        RaisedFloorError
            The layout has no raised floor.
        """
        fl, st = layout.floor, layout.floor.structure
        if st.raised_floor_mm is None:
            raise RaisedFloorError(f"{fl.name} has no raised floor: give its Structure's "
                                   "raised_floor_mm.")  # fmt: skip
        grid = fl.tiles or Grid(origin_mm=fl.bounds[:2], pitch_mm=st.tile_mm or 600.0)
        columns = tuple(bounding_box(k.outline) for k in fl.keepouts
                        if k.on_floor and k.kind in ("column", "shaft"))  # fmt: skip
        plain = cls(tuple(fl.outline), grid, st.raised_floor_mm, panel_slug, {}, columns,
                    under_slug)  # fmt: skip
        air = {plain.grid.location(x, y): airflow_slug for x, y in layout.perforated}
        return replace(plain, changed={**air, **(changed or {})})

    @property
    def panel(self) -> Panel:
        """The panel it is laid with."""
        return panel(self.panel_slug)

    @property
    def under(self) -> Understructure:
        """Its pedestals and stringers."""
        return understructure(self.under_slug)

    @cached_property
    def tiles(self) -> tuple[Tile, ...]:
        """Its tiles, row by row. One that is wholly in a column is left out."""
        g, (*_, x1, y1) = self.grid, bounding_box(self.outline)
        whole = g.pitch_mm * g.py
        cols = math.ceil((x1 - g.origin_mm[0] - COINCIDENT_MM) / g.pitch_mm)
        rows = math.ceil((y1 - g.origin_mm[1] - COINCIDENT_MM) / g.py)
        holes: dict[tuple[int, int], list[Box]] = {}
        for c in (*self.columns, *self.cutouts):
            for cell in _cells(g, c):
                holes.setdefault(cell, []).append(c)
        out = []
        for j in range(rows):
            for i in range(cols):
                x, y = g.origin_mm[0] + i * g.pitch_mm, g.origin_mm[1] + j * g.py
                full = (snap(x), snap(y), snap(x + g.pitch_mm), snap(y + g.py))
                part = clip_to_box(self.outline, full)
                area = polygon_area(part) if len(part) > 2 else 0.0
                if area <= COINCIDENT_MM * max(g.pitch_mm, g.py):
                    continue
                box = bounding_box(part)
                if any(c[0] <= box[0] and c[1] <= box[1] and box[2] <= c[2] and box[3] <= c[3]
                       for c in holes.get((i, j), ()) if c in self.columns):  # fmt: skip
                    continue
                name = g.tile_name(i, j)
                cut = area < whole - 1 or any(boxes_overlap(box, c) for c in holes.get((i, j), ()))
                slug = self.changed.get(name, self.panel_slug)
                out.append(Tile(name, box, panel(slug), cut))
        return tuple(out)

    @cached_property
    def _by_name(self) -> dict[str, Tile]:
        return {t.name: t for t in self.tiles}

    def tile_at(self, place: Point) -> Tile | None:
        """The tile a place is on.

        Parameters
        ----------
        place
            The place. On an edge two tiles share, it is on the one to the right or below.

        Returns
        -------
        Tile | None
            The tile, or None off the floor.
        """
        i, j = self.grid.cell(*place)
        if i < 0 or j < 0:
            return None
        t = self._by_name.get(self.grid.tile_name(i, j))
        e = COINCIDENT_MM
        if t and t.box[0] - e <= place[0] <= t.box[2] + e and t.box[1] - e <= place[1] <= (
                t.box[3] + e):  # fmt: skip
            return t
        return None

    def _stands(self, x: float, y: float) -> bool:
        """Whether a pedestal can stand there: in the room and out of its columns."""
        if any(c[0] < x < c[2] and c[1] < y < c[3] for c in self.columns):
            return False
        near = clip_to_box(self.outline, (x - 1, y - 1, x + 1, y + 1))
        return len(near) > 2 and polygon_area(near) > 0

    @cached_property
    def pedestals(self) -> tuple[Pedestal, ...]:
        """A pedestal under every corner of a tile, row by row; none in a column."""
        at = {(y, x) for t in self.tiles for x in t.box[::2] for y in t.box[1::2]}
        return tuple(Pedestal(f"P{n}", x, y) for n, (y, x) in
                     enumerate(sorted(p for p in at if self._stands(p[1], p[0])), 1))  # fmt: skip

    @cached_property
    def stringers(self) -> tuple[tuple[Point, Point], ...]:
        """The lines between neighboring pedestals along the tiles' edges, each once."""
        stands = {(p.x_mm, p.y_mm) for p in self.pedestals}
        out: dict[tuple[Point, Point], None] = {}
        for t in self.tiles:
            x0, y0, x1, y1 = t.box
            for a, b in (((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)),
                         ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))):  # fmt: skip
                if a in stands and b in stands:
                    out[a, b] = None
        return tuple(out)

    def parts(self) -> list[tuple[str, int]]:
        """What it takes, before spares: panels of each kind (a cut one counts as a whole),
        pedestals, and stringers in the length they come in, from their total length, so pieces
        left over from cutting are not allowed for.

        Returns
        -------
        list[tuple[str, int]]
            Each part's name and how many.
        """
        count = Counter(t.panel.label for t in self.tiles)
        long = sum(math.dist(a, b) for a, b in self.stringers)
        each = self.under.stringer_mm
        return [*count.items(), (f"Pedestal, {self.height_mm:g} mm floor", len(self.pedestals)),
                (f"Stringer, {each:g} mm", math.ceil(long / each - COINCIDENT_MM))]  # fmt: skip

    def structure(self, *, passes: int = FEW_PASSES, casters: int = 4) -> Structure:
        """The floor's ratings as the layout's checks and the equipment routes read them. Where
        the maker gives no uniform load, the ``Structure`` keeps its own default.

        Parameters
        ----------
        passes
            How often a wheel crosses.
        casters
            How many feet a cabinet stands on.

        Returns
        -------
        Structure
            The ratings of the panel the floor is laid with.
        """
        p, roll = self.panel, self.panel.rolling_kn(passes)
        plain = Structure(concentrated_kn=round(p.design_kn, 3),
                          rolling_kn=None if roll is None else round(roll, 3),
                          raised_floor_mm=self.height_mm, tile_mm=self.grid.pitch_mm,
                          casters=casters, source=p.source)  # fmt: skip
        if p.uniform_kn_m2 is None:
            return plain
        return replace(plain, distributed_kn_m2=round(p.uniform_kn_m2, 3))


# --- loads ---------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FloorLoad:
    """Something that stands on the floor: its ``name``, its footprint and its weight. It stands
    on ``feet``, places in the plan; left empty, on four, set in from the corners of its footprint
    by the ``foot-inset-mm`` rule.

    The feet share the weight as its ``center`` of gravity in the plan says. Left out, any one of
    them may carry the ``uneven-foot-share`` of it, a third, and the others the rest evenly.
    ``sideways_kg`` is a push along the floor, such as a racking post's."""

    name: str
    box: Box
    weight_kg: float
    feet: tuple[Point, ...] = ()
    center: Point | None = None
    sideways_kg: float = 0.0

    def __post_init__(self) -> None:
        if not 0 <= self.weight_kg < math.inf:
            raise RaisedFloorError(f"{self.name}: {self.weight_kg} kg is not a weight.")
        if not 0 <= self.sideways_kg < math.inf:
            raise RaisedFloorError(f"{self.name}: {self.sideways_kg} kg is not a push.")
        if not self.feet:
            x0, y0, x1, y1 = self.box
            d = min(floor_rule("foot-inset-mm"), (x1 - x0) / 2, (y1 - y0) / 2)
            feet = ((x0 + d, y0 + d), (x1 - d, y0 + d), (x1 - d, y1 - d), (x0 + d, y1 - d))
            object.__setattr__(self, "feet", feet)
        if self.center and min(self._by_center(self.center)) < -EPS:
            raise RaisedFloorError(f"{self.name}: its center of gravity is where it would tip.")

    def _by_center(self, center: Point) -> list[float]:
        """The share of each foot of something stiff, for its center of gravity."""
        n = len(self.feet)
        mx, my = (sum(f[k] for f in self.feet) / n for k in (0, 1))
        at = [(x - mx, y - my) for x, y in self.feet]
        sxx, syy = sum(x * x for x, _ in at), sum(y * y for _, y in at)
        sxy = sum(x * y for x, y in at)
        det = sxx * syy - sxy * sxy
        dx, dy = center[0] - mx, center[1] - my
        if det <= EPS * max(sxx, syy) ** 2:  # one foot, or all of them in a line
            long = math.sqrt(sxx + syy)
            aside = math.hypot(*(x * dy - y * dx for x, y in at)) / long if long else math.hypot(
                dx, dy)  # fmt: skip
            if aside > COINCIDENT_MM:
                raise RaisedFloorError(f"{self.name}: its center of gravity isn't over its feet.")
            return [1 / n + ((x * dx + y * dy) / long**2 if long else 0.0) for x, y in at]
        a, b = (dx * syy - dy * sxy) / det, (dy * sxx - dx * sxy) / det
        return [1 / n + a * x + b * y for x, y in at]

    def foot_cases(self) -> list[tuple[float, ...]]:
        """What each foot may carry at once.

        Returns
        -------
        list[tuple[float, ...]]
            A load in kN for each of ``feet``: once when the ``center`` is known, else once for
            each foot that may carry the most.
        """
        n, kn = len(self.feet), self.weight_kn
        if self.center:
            return [tuple(max(0.0, s) * kn for s in self._by_center(self.center))]
        most = floor_rule("uneven-foot-share")
        if n * most <= 1:
            most = 1 / n
        if n * most <= 1 + EPS:
            return [(kn / n,) * n]
        rest = (1 - most) / (n - 1)
        return [tuple((most if i == j else rest) * kn for i in range(n)) for j in range(n)]

    @property
    def weight_kn(self) -> float:
        """Its weight as a force."""
        return self.weight_kg * STANDARD_GRAVITY / 1000

    @property
    def foot_kn(self) -> float:
        """The most that one foot may carry."""
        return max(max(case) for case in self.foot_cases())


def rack_load(placed: PlacedRack, name: str, weight_kg: float | None = None) -> FloorLoad:
    """A placed cabinet as a load on the floor.

    Parameters
    ----------
    placed
        The cabinet.
    name
        What to call it.
    weight_kg
        Its weight with all that will be in it; None for the cabinet and what is in it now.

    Returns
    -------
    FloorLoad
        The load, on four feet.
    """
    return FloorLoad(name, placed.box_mm, placed.weight_kg if weight_kg is None else weight_kg)


@dataclass(frozen=True, slots=True)
class TileLoad:
    """What stands on one tile: whose feet, the most they may add up to, the panel's ``limit_kn``,
    and the load spread over the tile (``spread_kn_m2``)."""

    tile: str
    names: tuple[str, ...]
    load_kn: float
    limit_kn: float
    spread_kn_m2: float

    @property
    def used(self) -> float:
        """The share of the panel's design load in use."""
        return round(self.load_kn / self.limit_kn, 3)


@dataclass(frozen=True, slots=True)
class PedestalLoad:
    """The most that one pedestal may hand to the slab, its share of the panels over it included.
    Not every pedestal has its most at once, so all of them add up to more than what stands on the
    floor, unless the center of gravity of all of it is known."""

    name: str
    x_mm: float
    y_mm: float
    load_kn: float


@dataclass(frozen=True, slots=True)
class FloorResult:
    """What ``check_loads`` found: the tiles with something on them, every pedestal's load, and
    the problems."""

    tiles: tuple[TileLoad, ...]
    pedestals: tuple[PedestalLoad, ...]
    problems: tuple[Problem, ...]

    @property
    def heaviest(self) -> PedestalLoad:
        """The pedestal with the most on it, for the structural engineer to check the slab
        under."""
        return max(self.pedestals, key=lambda p: p.load_kn)

    @property
    def ok(self) -> bool:
        """Nothing is over its rating."""
        return not any(p.severity == "error" for p in self.problems)


def _shares(box: Box, at: Point) -> list[tuple[Point, float]]:
    """How a load on a panel held at its four corners goes to each of them."""
    x0, y0, x1, y1 = box
    u, v = (at[0] - x0) / (x1 - x0), (at[1] - y0) / (y1 - y0)
    return [((x0, y0), (1 - u) * (1 - v)), ((x1, y0), u * (1 - v)),
            ((x1, y1), u * v), ((x0, y1), (1 - u) * v)]  # fmt: skip


def _names(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _overlap_mm2(a: Box, b: Box) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def check_loads(floor: RaisedFloor, loads: Iterable[FloorLoad]) -> FloorResult:
    """What stands on the floor, tile by tile and pedestal by pedestal, against its ratings.

    The kinds of problem are ``panel`` (one foot is over the panel's design load, or the feet on
    it are over the load it may fail at), ``uniform`` (weight spread over a tile is more than
    the panel's uniform load, where the maker gives one), ``pedestal`` (a pedestal carries more
    than it may), ``off-floor`` (a foot is on no tile), and as warnings ``shared-panel`` (no
    foot is over the design load, but the feet on the tile add up to more), ``overturning`` (a push
    along the floor turns a pedestal's base more than it is made for, if one pedestal takes it
    all), ``cut-panel`` (a
    foot on a cut panel, which has no rating) and ``corner`` (a loaded tile has a corner in a
    column or past a wall, where the floor's maker has to frame it: its share of the load is in
    no pedestal here) and ``understructure`` (a panel has its ratings only on something else than
    the usual pedestals and stringers).

    Parameters
    ----------
    floor
        The floor.
    loads
        What stands on it. Names are best unique.

    Returns
    -------
    FloorResult
        The loads and the problems.
    """
    found = list(loads)
    problems = [Problem("understructure", f"{p.label}: it has this rating only on {p.needs}.",
                        (p.slug,), "warning", _SOURCE)
                for p in dict.fromkeys(t.panel for t in floor.tiles) if p.needs]  # fmt: skip
    on: dict[str, dict[int, list[int]]] = {}  # on each tile, by load, which of its feet
    down = {(p.x_mm, p.y_mm): 0.0 for p in floor.pedestals}
    cases = [f.foot_cases() for f in found]
    for n, f in enumerate(found):
        off = 0
        share: dict[Point, list[float]] = {}  # of each foot, by pedestal
        for i, foot in enumerate(f.feet):
            t = floor.tile_at(foot)
            if t is None:
                off += 1
                continue
            on.setdefault(t.name, {}).setdefault(n, []).append(i)
            for corner, s in _shares(t.box, foot):
                if corner in down:
                    share.setdefault(corner, [0.0] * len(f.feet))[i] += s
        for corner, each in share.items():
            down[corner] += max(math.sumprod(each, case) for case in cases[n])
        if off:
            what = "1 foot is" if off == 1 else f"{off} feet are"
            problems.append(Problem("off-floor", f"{f.name}: {what} on no tile.", (f.name,)))
    near: dict[tuple[int, int], list[FloorLoad]] = {}
    for f in found:
        for cell in _cells(floor.grid, f.box):
            near.setdefault(cell, []).append(f)
    out = []
    for t in floor.tiles:
        area_m2 = (t.box[2] - t.box[0]) * (t.box[3] - t.box[1]) / 1e6
        dead = t.panel.weight_kn_m2 or psf_to_pa(floor_rule("dead-load-psf")) / 1000
        for corner in [(x, y) for x in t.box[::2] for y in t.box[1::2]]:
            if corner in down:
                down[corner] += dead * area_m2 / 4
        here = on.get(t.name, {})
        middle = floor.grid.cell((t.box[0] + t.box[2]) / 2, (t.box[1] + t.box[3]) / 2)
        over = [f for f in near.get(middle, ()) if _overlap_mm2(f.box, t.box) > 1]
        if not (here or over):
            continue
        names = tuple(dict.fromkeys(found[n].name for n in here))
        load = sum(max(sum(case[i] for i in feet) for case in cases[n])
                   for n, feet in here.items())  # fmt: skip
        spread = (
            sum(
                f.weight_kn
                * _overlap_mm2(f.box, t.box)
                / ((f.box[2] - f.box[0]) * (f.box[3] - f.box[1]))
                for f in over
            )
            / area_m2
        )
        out.append(TileLoad(t.name, names, round(load, 2), round(t.panel.design_kn, 2),
                            round(spread, 2)))  # fmt: skip
        one_kn, worst = max(((case[i], found[n].name) for n, feet in here.items()
                             for case in cases[n] for i in feet), default=(0.0, ""),
                            key=lambda x: x[0])  # fmt: skip
        design, ultimate = t.panel.design_kn, t.panel.ultimate_kn
        if not within(one_kn, design):
            problems.append(Problem("panel", f"{t.name}: one foot of {worst} may put "
                                    f"{load_text(one_kn)} on a panel made for {load_text(design)}.",
                                    (t.name, worst), "error", _SOURCE))  # fmt: skip
        elif not within(load, ultimate):
            problems.append(Problem("panel", f"{t.name}: the feet of {_names(names)} may put "
                                    f"{load_text(load)} on a panel that may fail at "
                                    f"{load_text(ultimate)}.", (t.name, *names), "error",
                                    _SOURCE))  # fmt: skip
        elif not within(load, design):
            problems.append(Problem("shared-panel", f"{t.name}: the feet of {_names(names)} may "
                                    f"add up to {load_text(load)}; the panel is rated for "
                                    f"{load_text(design)} on one spot. "
                                    "Ask its maker, or lay a stronger one.",
                                    (t.name, *names), "warning", _SOURCE))  # fmt: skip
        most = t.panel.uniform_kn_m2
        if most is not None and not within(spread, most):
            who = tuple(f.name for f in over)
            problems.append(Problem("uniform", f"{t.name}: {_names(who)} spread {spread:.1f} "
                                    f"kN/m² over a panel made for {most:.1f} kN/m².",
                                    (t.name, *who), "error", _SOURCE))  # fmt: skip
        if here and t.cut:
            stand = "stands" if len(names) == 1 else "stand"
            problems.append(Problem("cut-panel", f"{t.name}: {_names(names)} {stand} on a cut "
                                    "panel, which has no rating.", (t.name, *names), "warning",
                                    _SOURCE))  # fmt: skip
        if here and any((x, y) not in down for x in t.box[::2] for y in t.box[1::2]):
            problems.append(Problem("corner", f"{t.name}: a corner has no pedestal, so the "
                                    "floor's maker has to frame it.", (t.name,),
                                    "warning"))  # fmt: skip
    stands = tuple(PedestalLoad(p.name, p.x_mm, p.y_mm, round(down[p.x_mm, p.y_mm], 2))
                   for p in floor.pedestals)  # fmt: skip
    most = floor.under.pedestal_kn
    problems += [Problem("pedestal", f"{p.name}: {load_text(p.load_kn)} on a pedestal made for "
                         f"{load_text(most)}.", (p.name,), "error", _SOURCE)
                 for p in stands if not within(p.load_kn, most)]  # fmt: skip
    base = floor.under.overturning_n_m
    for f in found:
        push_kn = f.sideways_kg * STANDARD_GRAVITY / 1000
        turn_n_m = push_kn * floor.height_mm  # kN times mm
        if not within(turn_n_m, base):
            turns, most_n_m = (f"{fmt(v, 'turn_n_m', unit=False, places=0)} N·m"
                               for v in (turn_n_m, base))  # fmt: skip
            problems.append(Problem("overturning", f"{f.name}: a push of {load_text(push_kn)} at "
                                    f"the top of a {floor.height_mm:g} mm pedestal turns its base "
                                    f"with {turns}, over the {most_n_m} it "
                                    "is made for, if one pedestal takes it all. Ask the floor's "
                                    "maker, or stand it on the slab.", (f.name,), "warning",
                                    _SOURCE))  # fmt: skip
    return FloorResult(tuple(out), stands, tuple(problems))


def check_move(floor: RaisedFloor, name: str, weight_kg: float, *, passes: int = FEW_PASSES,
               wheel_share: float | None = None) -> list[Problem]:  # fmt: skip
    """Whether something may be rolled over the floor: its heaviest wheel against the rolling
    load of each kind of panel in it.

    Parameters
    ----------
    floor
        The floor.
    name
        What is moved.
    weight_kg
        Its weight on the way, with its pallet jack or cart.
    passes
        How often a wheel crosses the same panel: twice for each cabinet, as its rear wheels
        follow its front ones.
    wheel_share
        The share of the weight one wheel may carry; None for the ``wheel-share`` rule, a half.

    Returns
    -------
    list[Problem]
        ``rolling`` where the wheel is over a panel's rolling load, and ``rolling-unknown``, a
        warning, where the maker gives none.
    """
    share = floor_rule("wheel-share") if wheel_share is None else wheel_share
    if not 0 < share <= 1 or not 0 <= weight_kg < math.inf or passes < 1:
        raise RaisedFloorError(f"{name}: a move needs a weight, a wheel's share of it from 0 to 1 "
                               "and at least one pass.")  # fmt: skip
    wheel = weight_kg * STANDARD_GRAVITY / 1000 * share
    out = []
    for p in dict.fromkeys(t.panel for t in floor.tiles):
        where = "a panel" if p == floor.panel else f"a tile with “{p.label}”"
        most = p.rolling_kn(passes)
        if most is None:
            out.append(Problem("rolling-unknown", f"{name}: {where} has no published rolling "
                               f"load; keep wheels off it. One wheel may carry {load_text(wheel)}.",
                               (name, p.slug), "warning", _SOURCE))  # fmt: skip
        elif not within(wheel, most):
            for_passes = f"{passes:,} pass{'' if passes == 1 else 'es'}"
            out.append(Problem("rolling", f"{name}: one wheel may carry {load_text(wheel)}, over "
                               f"the {load_text(most)} {where} takes for {for_passes}.",
                               (name, p.slug), "error", _SOURCE))  # fmt: skip
    return out


# --- drawing -------------------------------------------------------------------------------


def framing_plan(floor: RaisedFloor, loads: Iterable[FloorLoad] = (), *,
                 title: str = "") -> Drawing:  # fmt: skip
    """The floor seen from above: its tiles, cut ones gray and those with another panel
    green, its pedestals and stringers, and what stands on it with its feet. A tile, or a
    pedestal, over its rating is red, and a tile whose feet only add up to more than its design
    load is amber.

    Parameters
    ----------
    floor
        The floor.
    loads
        What stands on it.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Circle, Drawing, Line, Polygon, Rect, Text

    found = list(loads)
    result = check_loads(floor, found)
    bad = {p.refs[0] for p in result.problems if p.severity == "error" and p.refs}
    ask = {p.refs[0] for p in result.problems if p.kind == "shared-panel"}
    x0, y0, x1, y1 = bounding_box(floor.outline)
    g = floor.grid
    em = min(g.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    line = em / 14
    ink, red, steel = "#1a202c", "#c53030", "#4a5568"
    fills = {
        "solid": "#ffffff",
        "cut": "#edf2f7",
        "airflow": "#d4e8fb",
        "ask": "#feebc8",
        "other": "#c6f0dd",
        "bad": "#fed7d7",
    }
    d = Drawing(title=title or "Raised floor framing", stroke=line, font=em)
    for t in floor.tiles:
        a, b, c, e = t.box
        look = "other" if t.panel != floor.panel else "cut" if t.cut else "solid"
        look = "airflow" if t.panel.kind == "airflow" else look
        look = "bad" if t.name in bad else "ask" if t.name in ask else look
        d.add(Rect(a, b, c - a, e - b, fill=fills[look],
                   stroke="none", layer="spaces/panels",
                   title=f"{t.name}: {t.panel.label}{', cut' if t.cut else ''}"))  # fmt: skip
    for start, end in floor.stringers:
        d.add(Line(*start, *end, stroke=steel, width=1.5 * line, layer="grid/stringers"))
    for col in floor.columns:
        d.add(Rect(col[0], col[1], col[2] - col[0], col[3] - col[1], fill="#718096", stroke=ink,
                   width=line, layer="underfloor/columns"))  # fmt: skip
    for a, b, c, e in floor.cutouts:
        d.add(Rect(a, b, c - a, e - b, fill="#ffffff", stroke=ink, width=line,
                   layer="grid/cutouts", title="Cable cutout"))  # fmt: skip
    for f in found:
        a, b, c, e = f.box
        d.add(Rect(a, b, c - a, e - b, fill="none", stroke="#2b6cb0", width=3 * line,
                   layer="equipment"))  # fmt: skip
        for x, y in f.feet:
            d.add(Rect(x - em / 4, y - em / 4, em / 2, em / 2, fill="#2b6cb0", stroke="none",
                       layer="equipment"))  # fmt: skip
        x, y = (a + c) / 2, b + (e - b) / 4
        if any(boxes_overlap((a, y - em / 2, c, y + em / 2), hole) for hole in floor.cutouts):
            y = e - (e - b) / 4  # the name goes to the other half
        d.add(Text(x, y, f.name, em, color="#2b6cb0", layer="equipment"))
    for p in result.pedestals:
        d.add(Circle(p.x_mm, p.y_mm, em / 4, fill=red if p.name in bad else ink, stroke="#ffffff",
                     width=line / 2, layer="underfloor/pedestals",
                     title=f"{p.name}: {p.load_kn:g} kN"))  # fmt: skip
    d.add(Polygon(tuple(floor.outline), fill="none", stroke=ink, width=4 * line, layer="grid/room"))
    seen: set[str] = set()
    for t in floor.tiles:
        x, y = (t.box[0] + t.box[2]) / 2, (t.box[1] + t.box[3]) / 2
        i, j = g.cell(x, y)
        for label, at in ((g.x_label(i), (x, y0 - em)),
                          (g.y_label(j), (x0 - 1.1 * em, y))):  # fmt: skip
            if label not in seen:
                seen.add(label)
                d.add(Text(*at, label, em * 0.7, color=steel, layer="dimensions"))
    keys = [("Whole panel", fills["solid"]), ("Cut panel", fills["cut"])]
    if any(t.panel.kind == "solid" and t.panel != floor.panel for t in floor.tiles):
        keys.append(("Another panel", fills["other"]))
    if any(t.panel.kind == "airflow" for t in floor.tiles):
        keys.append(("Airflow panel", fills["airflow"]))
    if ask:
        keys.append(("Feet add up to more than its design load", fills["ask"]))
    if bad:
        keys.append(("Over its rating", fills["bad"]))
    x, y = x0, y1 + 1.2 * em
    for label, fill in keys:
        d.add(Rect(x, y, em, em, fill=fill, stroke=steel, width=line, layer="notes"),
              Text(x + 1.4 * em, y + em / 2, label, em * 0.8, color=ink, anchor="start",
                   layer="notes"))  # fmt: skip
        x += (len(label) * 0.5 + 3) * em
    if title:
        d.add(Text(x0, y0 - 2.8 * em, title, em * 1.2, color=ink, anchor="start", layer="notes"))
    return d.fit(em)
