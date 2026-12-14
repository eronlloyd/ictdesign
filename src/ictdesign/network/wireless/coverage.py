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

``reliability`` asks that a cell clear the threshold at that location probability, the model's
spread (``sigma_db``) taken off as a fade margin. Measured points calibrate the prediction:

>>> cal = calibrate(c, [(10000, 14000, -24.0), (30000, 4000, -35.5)])
>>> cal.offset_db, cal.points
(-2.16, 2)
>>> c.shifted(cal.offset_db).at(39000, 1000).dbm
-43.49
"""

import math
from dataclasses import dataclass, replace
from statistics import NormalDist, fmean

from ...errors import ICTDesignError
from .das import Tree, downlink, uplink
from .materials import Wall, crossed
from .placement import Placement, inside
from .propagation import PathModel, default_model

__all__ = ["Cell", "Coverage", "Calibration", "coverage", "calibrate", "CoverageError"]

Point = tuple[float, float]


class CoverageError(ICTDesignError):
    """Coverage that can't be worked out as asked."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


@dataclass(frozen=True, slots=True)
class Cell:
    """One cell of the grid, by its center on the plan (mm): the best server's downlink at a
    portable's antenna, the uplink a portable there puts into the BDA through its best antenna
    (None unless asked), whether every path to it lies in the model's fitted range, the
    model's spread, and whether it lies in a critical area."""

    x_mm: float
    y_mm: float
    dbm: float
    server: str
    valid: bool
    sigma_db: float
    critical: bool = False
    uplink_dbm: float | None = None


@dataclass(frozen=True, slots=True)
class Coverage:
    """A floor's coverage at ``mhz``: its cells, ``cell_mm`` on a side, and the model behind
    them."""

    mhz: float
    cell_mm: float
    model: str
    cells: tuple[Cell, ...]

    @property
    def area_m2(self) -> float:
        return _round(len(self.cells) * (self.cell_mm / 1000) ** 2)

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

    def passes(self, cell: Cell, threshold_dbm: float, reliability: float | None = None) -> bool:
        """Whether ``cell`` clears ``threshold_dbm``, with the fade margin for ``reliability``
        (a location probability, such as 0.95) where one is given."""
        margin = 0.0
        if reliability is not None:
            if not 0.5 <= reliability < 1:
                raise CoverageError("A reliability is a probability from 0.5 to under 1.")
            margin = NormalDist().inv_cdf(reliability) * cell.sigma_db
        return cell.dbm - margin >= threshold_dbm

    def share(self, threshold_dbm: float, *, critical: bool = False,
              reliability: float | None = None) -> float:  # fmt: skip
        """The share of the cells (of the critical areas' cells, with ``critical``) at or above
        ``threshold_dbm``, to two places."""
        cells = self._cells(critical)
        hits = sum(self.passes(c, threshold_dbm, reliability) for c in cells)
        return _round(hits / len(cells))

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


def _grid(outline, cell_mm: float) -> list[Point]:
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    nx, ny = math.ceil((x1 - x0) / cell_mm), math.ceil((y1 - y0) / cell_mm)
    pts = []
    for j in range(ny):
        for i in range(nx):
            p = (x0 + (i + 0.5) * cell_mm, y0 + (j + 0.5) * cell_mm)
            if inside(p, outline):
                pts.append(p)
    return pts


def coverage(tree: Tree, placement: Placement, *, mhz: float, outline, walls=(),
             model: PathModel | None = None, cell_mm: float = 1000.0,
             rx_height_m: float = 1.2, rx_gain_dbi: float = 0.0, critical=(),
             portable_dbm: float | None = None, uplink_mhz: float | None = None,
             bda_noise_figure_db: float = 5.0) -> Coverage:  # fmt: skip
    """The coverage of ``tree``, placed by ``placement``, on the floor ``outline`` (a polygon in
    plan mm) at ``mhz``, in cells ``cell_mm`` on a side, received ``rx_height_m`` above the
    floor by an antenna of ``rx_gain_dbi`` (a portable's is about 0 dBi or less). ``walls``
    are ``Wall``\\s on the plan (with ``multi-wall``, the default where any are given);
    ``critical`` is a list of polygons, the critical areas. With ``portable_dbm`` and
    ``uplink_mhz``, each cell also gives the uplink a portable there puts into the BDA."""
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
        sources.append((ant.name, ant.antenna, p, level, path_gain))
    cells = []
    for pt in _grid(outline, cell_mm):
        best = best_up = None
        valid, sigma = True, 0.0
        for name, kind, p, level, path_gain in sources:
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
            if up is not None and portable_dbm is not None and uplink_mhz is not None:
                ul_loss = model.loss(distance_m=distance_m, mhz=uplink_mhz, walls=through)
                ul = portable_dbm + rx_gain_dbi + gain(uplink_mhz) - ul_loss.loss_db + path_gain
                best_up = ul if best_up is None else max(best_up, ul)
        assert best is not None
        in_critical = any(inside(pt, area) for area in critical)
        cells.append(Cell(pt[0], pt[1], _round(best[0]), best[1], valid, sigma, in_critical,
                          None if best_up is None else _round(best_up)))  # fmt: skip
    if not cells:
        raise CoverageError("No cell center lies inside the outline; use smaller cells.")
    return Coverage(mhz, cell_mm, model.loss(distance_m=1, mhz=mhz).model, tuple(cells))


@dataclass(frozen=True, slots=True)
class Calibration:
    """The mean of measured minus predicted levels (``offset_db``, to add to the prediction),
    the RMS of what is left after it, and the number of points."""

    offset_db: float
    rms_db: float
    points: int


def calibrate(cov: Coverage, measured) -> Calibration:
    """The offset that best fits the prediction to measured ``(x_mm, y_mm, dbm)`` points, each
    compared with the cell it falls in (the nearest)."""
    pts = list(measured)
    if not pts:
        raise CoverageError("Calibration needs at least one measured point.")
    diffs = [dbm - cov.at(x, y).dbm for x, y, dbm in pts]
    offset = fmean(diffs)
    rms = math.sqrt(fmean([(d - offset) ** 2 for d in diffs]))
    return Calibration(_round(offset), _round(rms), len(pts))
