"""Predicted coverage on a floor: a grid of cells over the floor's outline, each with the
strongest downlink signal any antenna of the tree gives there (the best server), the uplink a
portable there would put into the BDA, and the share of the floor, or of its critical areas,
above a threshold.

Each antenna's level comes from the tree (``das.downlink``), its gain toward the cell from its
type and placement, and the path from a ``propagation.PathModel`` (``default_model`` unless one
is given) through the walls the path crosses:

>>> from ictdesign.network.wireless.das import parse
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> tree = parse("BDA 33dBm/4 > coax:1/2:20 > split:2(coax:1/2:10 > ant:ceiling-omni:A1 | "
...              "coax:1/2:12 > ant:ceiling-omni:A2)")
>>> place = Placement((PlacedAntenna("A1", 10000, 10000), PlacedAntenna("A2", 30000, 10000)))
>>> floor = ((0, 0), (40000, 0), (40000, 20000), (0, 20000))
>>> c = coverage(tree, place, mhz=770, outline=floor, cell_mm=2000)
>>> len(c.cells), c.model, c.area_m2
(200, 'log-distance, n = 3', 800.0)
>>> c.at(10000, 10000).server, c.at(39000, 1000).server, c.at(39000, 1000).dbm
('A1', 'A2', -41.33)
>>> c.share(-40.0), c.share(-40.0, reliability=0.9)
(0.96, 0.24)

A share counts each cell by its area on the floor (or in the critical areas), so a cell the
outline clips counts for its part. ``reliability`` asks that a cell clear the threshold at that
location probability, the best server's spread (``sigma_db``) taken off as a fade margin;
``margin_db`` gives each cell's margin over a threshold. Measured points calibrate the
prediction, and their residual then stands in for the model's spread:

>>> cal = calibrate(c, [(10000, 14000, -24.0), (30000, 4000, -35.5)])
>>> cal.offset_db, cal.points
(-2.16, 2)
>>> cc = c.calibrated(cal)
>>> cc.at(39000, 1000).dbm, cc.sigma_from, cc.margin_db(cc.at(39000, 1000), -50.0)
(-43.49, 'model', 6.51)

Two points move the prediction but are too few to set its spread; from ten on, their residual
(never under 3 dB) replaces the model's σ.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from statistics import NormalDist, fmean

from ...errors import ICTDesignError
from ...geometry.plan import area_and_centroid, clip_to_box
from ...precision import round_up
from .antennas import AntennaType
from .das import Tree, downlink, uplink
from .materials import Wall, crossed
from .placement import PlacedAntenna, Placement
from .propagation import PathModel, default_model
from .rf import noise_floor_dbm

__all__ = [
    "Cell", "Coverage", "Calibration", "Source", "predict", "coverage", "calibrate",
    "MIN_CRITICAL_CELLS", "MIN_SIGMA_POINTS", "MIN_SIGMA_DB", "CoverageError",
]  # fmt: skip

Point = tuple[float, float]


class CoverageError(ICTDesignError):
    """Coverage that can't be worked out as asked."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


@dataclass(frozen=True, slots=True)
class Cell:
    """One cell of the grid, by the point it is worked out at (mm: its center, or where the
    floor clips it, the centroid of its part on the floor): the best server's downlink at a
    portable's antenna, the uplink a portable there puts into the BDA through its best antenna
    (None unless asked), whether every path to it lies in the model's fitted range, the spread
    its fade margin uses, its area on the floor and the part of that in critical areas."""

    x_mm: float
    y_mm: float
    dbm: float
    server: str
    valid: bool
    sigma_db: float
    area_m2: float
    critical_m2: float = 0.0
    uplink_dbm: float | None = None

    @property
    def critical(self) -> bool:
        return self.critical_m2 > 0


@dataclass(frozen=True, slots=True)
class Coverage:
    """A floor's coverage at ``mhz``: its cells, ``cell_mm`` on a side, the model behind them,
    where the fade margin's spread comes from (``sigma_from``: ``"model"``, or ``"calibration"``
    once measured points have set it), and the uplink noise figure referred to the BDA's input
    (the BDA's own, raised by the noise the tree funnels into it; None without the uplink)."""

    mhz: float
    cell_mm: float
    model: str
    cells: tuple[Cell, ...]
    sigma_from: str = "model"
    uplink_noise_figure_db: float | None = None

    @property
    def area_m2(self) -> float:
        """The floor's area the cells cover."""
        return _round(sum(c.area_m2 for c in self.cells))

    def at(self, x_mm: float, y_mm: float) -> Cell:
        """The cell nearest a point."""
        if not self.cells:
            raise CoverageError("The coverage has no cells.")
        return min(self.cells, key=lambda c: (c.x_mm - x_mm) ** 2 + (c.y_mm - y_mm) ** 2)

    def _cells(self, critical: bool) -> list[Cell]:
        found = [c for c in self.cells if c.critical] if critical else list(self.cells)
        if not found:
            raise CoverageError("No cells in a critical area." if critical else "No cells.")
        return found

    def margin_db(self, cell: Cell, threshold_dbm: float,
                  reliability: float | None = None) -> float:  # fmt: skip
        """How far ``cell`` is above ``threshold_dbm`` (negative below it), after the fade
        margin for ``reliability`` (a location probability, such as 0.95) where one is given:
        z·σ, with the best server's σ alone (no diversity gain from other servers)."""
        fade = 0.0
        if reliability is not None:
            if not 0.5 <= reliability < 1:
                raise CoverageError("A reliability is a probability from 0.5 to under 1.")
            fade = NormalDist().inv_cdf(reliability) * cell.sigma_db
        return _round(cell.dbm - fade - threshold_dbm)

    def passes(self, cell: Cell, threshold_dbm: float, reliability: float | None = None) -> bool:
        """Whether ``cell`` clears ``threshold_dbm`` (see ``margin_db``)."""
        return self.margin_db(cell, threshold_dbm, reliability) >= 0

    def share(self, threshold_dbm: float, *, critical: bool = False,
              reliability: float | None = None) -> float:  # fmt: skip
        """The share of the floor's area (of the critical areas' area, with ``critical``) at
        or above ``threshold_dbm``, each cell counted by its area there, to two places."""
        cells = self._cells(critical)
        weight = (lambda c: c.critical_m2) if critical else (lambda c: c.area_m2)
        hits = sum(weight(c) for c in cells if self.passes(c, threshold_dbm, reliability))
        return _round(hits / sum(weight(c) for c in cells))

    def uplink_cn_db(self, cell: Cell, *, bandwidth_hz: float) -> float:
        """The uplink carrier to noise ratio at the BDA's input from a portable in ``cell``,
        in ``bandwidth_hz``: its uplink against kTB raised by ``uplink_noise_figure_db``."""
        if cell.uplink_dbm is None or self.uplink_noise_figure_db is None:
            raise CoverageError("The coverage was worked out without the uplink.")
        noise = noise_floor_dbm(bandwidth_hz=bandwidth_hz,
                                noise_figure_db=self.uplink_noise_figure_db)  # fmt: skip
        return _round(cell.uplink_dbm - noise)

    def failed(self, threshold_dbm: float, *, critical: bool = False,
               reliability: float | None = None) -> list[Cell]:  # fmt: skip
        """The cells under ``threshold_dbm``."""
        cells = self._cells(critical)
        return [c for c in cells if not self.passes(c, threshold_dbm, reliability)]

    def servers(self) -> dict[str, int]:
        """How many cells each antenna serves best."""
        found: dict[str, int] = {}
        for c in self.cells:
            found[c.server] = found.get(c.server, 0) + 1
        return found

    def shifted(self, offset_db: float) -> Coverage:
        """The coverage with every level moved by ``offset_db`` (a calibration)."""
        cells = tuple(replace(c, dbm=_round(c.dbm + offset_db),
                              uplink_dbm=None if c.uplink_dbm is None
                              else _round(c.uplink_dbm + offset_db))
                      for c in self.cells)  # fmt: skip
        return replace(self, cells=cells)

    def calibrated(self, cal: Calibration) -> Coverage:
        """The coverage shifted by a calibration's offset. With ``MIN_SIGMA_POINTS`` measured
        points or more, its residual RMS, but never under ``MIN_SIGMA_DB`` (the repeatability
        of a measurement), stands in for the model's σ in the fade margin
        (``sigma_from="calibration"``); with fewer, the model's σ stays."""
        moved = self.shifted(cal.offset_db)
        if cal.points < MIN_SIGMA_POINTS:
            return moved
        sigma = max(cal.rms_db, MIN_SIGMA_DB)
        cells = tuple(replace(c, sigma_db=sigma) for c in moved.cells)
        return replace(moved, cells=cells, sigma_from="calibration")


def _grid(outline, cell_mm: float) -> list[tuple[Point, float, tuple[float, float, float, float]]]:
    """Each cell the outline touches: the point to work it out at, its area on the floor
    (mm²) and its box."""
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    nx, ny = round_up((x1 - x0) / cell_mm), round_up((y1 - y0) / cell_mm)
    full = cell_mm * cell_mm
    found = []
    for j in range(ny):
        for i in range(nx):
            box = (x0 + i * cell_mm, y0 + j * cell_mm, x0 + (i + 1) * cell_mm,
                   y0 + (j + 1) * cell_mm)  # fmt: skip
            center = (box[0] + cell_mm / 2, box[1] + cell_mm / 2)
            area, centroid = area_and_centroid(clip_to_box(outline, box))
            if area < full * 1e-6:
                continue
            found.append((center if area > full * (1 - 1e-9) else centroid, area, box))
    return found


#: The fewest measured points whose residual may stand in for the model's σ.
MIN_SIGMA_POINTS = 10
#: The least σ a calibration may set, in dB: about the repeatability of a measurement.
MIN_SIGMA_DB = 3.0

#: The fewest cells' worth of area a critical area may hold before the grid is too coarse for it.
MIN_CRITICAL_CELLS = 4


@dataclass(frozen=True, slots=True)
class Source:
    """One radiating antenna for ``predict``: its ``name`` (the server a cell names), its
    ``antenna`` type, where it is (``placed``), the power per channel fed to it
    (``level_dbm``) and, for the uplink, the gain from its port back to the receiver
    (``path_gain_db``, negative for a loss)."""

    name: str
    antenna: AntennaType
    placed: PlacedAntenna
    level_dbm: float
    path_gain_db: float = 0.0


def predict(
    sources: Sequence[Source],
    *,
    mhz: float,
    outline: Sequence[Point],
    walls: Sequence[Wall] = (),
    model: PathModel | None = None,
    cell_mm: float = 1000.0,
    rx_height_m: float = 1.2,
    rx_gain_dbi: float = 0.0,
    critical: Sequence[Sequence[Point]] = (),
    portable_dbm: float | None = None,
    uplink_mhz: float | None = None,
) -> list[Cell]:
    r"""The grid of cells over ``outline`` from any radiating ``Source``\s: a DAS tree's
    antennas (``coverage``) or Wi-Fi access points (``wifi.coverage``). Each cell gets its best
    server's level and, with ``portable_dbm`` and ``uplink_mhz``, the best uplink back through a
    source's ``path_gain_db``. The arguments are ``coverage``'s.

    Parameters
    ----------
    sources
        The ``Source``\s.
    mhz
        The downlink frequency.
    outline
        The floor's polygon, in plan mm.
    walls
        The ``Wall`` objects on the plan.
    model
        The path loss model; ``propagation.default_model`` by default.
    cell_mm
        The side of each cell.
    rx_height_m
        The height of the receiving antenna above the floor.
    rx_gain_dbi
        The gain of the receiving antenna.
    critical
        The critical areas, as polygons in plan mm.
    portable_dbm
        The power of a portable, for the uplink.
    uplink_mhz
        The uplink frequency.

    Returns
    -------
    list[Cell]
        The cells.
    """
    if cell_mm <= 0:
        raise CoverageError("A cell's size must be positive.")
    if len(outline) < 3:
        raise CoverageError("A floor outline has at least three points.")
    sources = list(sources)
    if not sources:
        raise CoverageError("Nothing radiates: give at least one source.")
    walls = tuple(walls)
    if any(not isinstance(w, Wall) for w in walls):
        raise CoverageError("Walls are Wall objects.")
    model = model or default_model(mhz, walls=bool(walls))
    grid = _grid(outline, cell_mm)
    critical = [tuple(area) for area in critical]
    for area in critical:
        if len(area) < 3:
            raise CoverageError("A critical area's outline has at least three points.")
        on_floor = sum(area_and_centroid(clip_to_box(area, box))[0] for _, _, box in grid)
        if on_floor < MIN_CRITICAL_CELLS * cell_mm * cell_mm:
            finer = math.floor(math.sqrt(max(on_floor, 1.0) / MIN_CRITICAL_CELLS))
            raise CoverageError(
                f"A critical area of {on_floor / 1e6:.3g} m² holds fewer than "
                f"{MIN_CRITICAL_CELLS} cells of {cell_mm:g} mm; use cell_mm={finer} or less."
            )
    cells = []
    for pt, area_mm2, box in grid:
        best = best_up = None
        valid, sigma = True, 0.0
        for src in sources:
            name, kind, p, level, path_gain = (src.name, src.antenna, src.placed, src.level_dbm,
                                               src.path_gain_db)  # fmt: skip
            dx_m = (pt[0] - p.x_mm) / 1000
            dy_m = -(pt[1] - p.y_mm) / 1000  # plan y runs south; the antenna model's, north
            dz_m = rx_height_m - p.height_m
            distance_m = max(math.sqrt(dx_m**2 + dy_m**2 + dz_m**2), 0.1)
            through = [w for w, _ in crossed(walls, p.point, pt)]

            def gain(f: float, kind=kind, p=p, dx_m=dx_m, dy_m=dy_m, dz_m=dz_m) -> float:
                if dx_m == dy_m == dz_m == 0:
                    return kind.peak_gain_dbi(f)
                return kind.gain_at_dbi(dx_m=dx_m, dy_m=dy_m, dz_m=dz_m,
                                        facing_deg=p.facing_deg, mhz=f,
                                        mechanical_tilt_deg=p.mechanical_tilt_deg)  # fmt: skip

            loss = model.loss(distance_m=distance_m, mhz=mhz, walls=through)
            rx = level + gain(mhz) + rx_gain_dbi - loss.loss_db
            if best is None or rx > best[0]:
                best = (rx, name)
                valid, sigma = loss.valid, loss.sigma_db
            if portable_dbm is not None and uplink_mhz is not None:
                ul_loss = model.loss(distance_m=distance_m, mhz=uplink_mhz, walls=through)
                ul = portable_dbm + rx_gain_dbi + gain(uplink_mhz) - ul_loss.loss_db + path_gain
                best_up = ul if best_up is None else max(best_up, ul)
        assert best is not None
        crit_mm2 = min(area_mm2, sum(area_and_centroid(clip_to_box(a, box))[0] for a in critical))
        cells.append(Cell(_round(pt[0]), _round(pt[1]), _round(best[0]), best[1], valid, sigma,
                          area_mm2 / 1e6, crit_mm2 / 1e6,
                          None if best_up is None else _round(best_up)))  # fmt: skip
    if not cells:
        raise CoverageError("The outline encloses no area.")
    return cells


def coverage(
    tree: Tree,
    placement: Placement,
    *,
    mhz: float,
    outline: Sequence[Point],
    walls: Sequence[Wall] = (),
    model: PathModel | None = None,
    cell_mm: float = 1000.0,
    rx_height_m: float = 1.2,
    rx_gain_dbi: float = 0.0,
    critical: Sequence[Sequence[Point]] = (),
    portable_dbm: float | None = None,
    uplink_mhz: float | None = None,
    bda_noise_figure_db: float = 5.0,
) -> Coverage:
    """The coverage of ``tree``, placed by ``placement``, on the floor ``outline`` (a polygon in
    plan mm) at ``mhz``, in cells ``cell_mm`` on a side, received ``rx_height_m`` above the
    floor (1.2 m, the height AHJ test procedures commonly use; to be validated, and a field of
    the ERCES profile) by an antenna of ``rx_gain_dbi`` (0 dBi, the reference antenna the
    downlink thresholds are read with). ``walls``
    are ``Wall``\\s on the plan (with ``multi-wall``, the default where any are given);
    ``critical`` is a list of polygons, the critical areas. With ``portable_dbm`` and
    ``uplink_mhz``, each cell also gives the uplink a portable there puts into the BDA.

    Parameters
    ----------
    tree
        The DAS tree.
    placement
        Where its antennas are on the plan.
    mhz
        The downlink frequency.
    outline
        The floor's polygon, in plan mm.
    walls
        The ``Wall`` objects on the plan.
    model
        The path loss model; ``propagation.default_model`` by default.
    cell_mm
        The side of each cell.
    rx_height_m
        The height of the receiving antenna above the floor.
    rx_gain_dbi
        The gain of the receiving antenna.
    critical
        The critical areas, as polygons in plan mm.
    portable_dbm
        The power of a portable, for the uplink.
    uplink_mhz
        The uplink frequency.
    bda_noise_figure_db
        The BDA's uplink noise figure.

    Returns
    -------
    Coverage
        The level in every cell.
    """
    if cell_mm <= 0:
        raise CoverageError("A cell's size must be positive.")
    if len(outline) < 3:
        raise CoverageError("A floor outline has at least three points.")
    problems = placement.check(tree)
    if problems:
        raise CoverageError(" ".join(p.message for p in problems))
    walls = tuple(walls)
    if any(not isinstance(w, Wall) for w in walls):
        raise CoverageError("Walls are Wall objects.")
    model = model or default_model(mhz, walls=bool(walls))
    down = downlink(tree, mhz=mhz)
    if (portable_dbm is None) != (uplink_mhz is None):
        raise CoverageError("Give both portable_dbm and uplink_mhz for the uplink, or neither.")
    up = None
    if uplink_mhz is not None:
        up = uplink(tree, mhz=uplink_mhz, bda_noise_figure_db=bda_noise_figure_db)
    sources = []
    for ant in tree.antennas():
        p = placement.antenna(ant.name)
        level = down.antenna(ant.name).per_channel_dbm
        path_gain = up.antenna(ant.name).path_gain_db if up else 0.0
        sources.append(Source(ant.name, ant.antenna, p, level, path_gain))
    cells = predict(sources, mhz=mhz, outline=outline, walls=walls, model=model,
                    cell_mm=cell_mm, rx_height_m=rx_height_m, rx_gain_dbi=rx_gain_dbi,
                    critical=critical, portable_dbm=portable_dbm,
                    uplink_mhz=uplink_mhz if up is not None else None)  # fmt: skip
    if not cells:
        raise CoverageError("The outline encloses no area.")
    noise_figure = None
    if up is not None:
        excess = 10 ** (up.funneling_db / 10) - 1
        noise_figure = _round(10 * math.log10(excess + 10 ** (bda_noise_figure_db / 10)))
    return Coverage(mhz, cell_mm, model.loss(distance_m=1, mhz=mhz).model, tuple(cells),
                    uplink_noise_figure_db=noise_figure)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Calibration:
    """The mean of measured minus predicted levels (``offset_db``, to add to the prediction),
    the RMS of what is left after it, and the number of points."""

    offset_db: float
    rms_db: float
    points: int


def calibrate(cov: Coverage, measured: Iterable[tuple[float, float, float]]) -> Calibration:
    """The offset that best fits the prediction to measured ``(x_mm, y_mm, dbm)`` points, each
    compared with the cell it falls in (the nearest).

    Parameters
    ----------
    cov
        The predicted coverage.
    measured
        ``(x_mm, y_mm, dbm)`` readings.

    Returns
    -------
    Calibration
        The offset and how well it fits.
    """
    pts = list(measured)
    if not pts:
        raise CoverageError("Calibration needs at least one measured point.")
    diffs = [dbm - cov.at(x, y).dbm for x, y, dbm in pts]
    offset = fmean(diffs)
    rms = math.sqrt(fmean([(d - offset) ** 2 for d in diffs]))
    return Calibration(_round(offset), _round(rms), len(pts))
