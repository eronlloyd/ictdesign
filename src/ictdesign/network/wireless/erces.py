"""Emergency responder communication enhancement systems (ERCES, formerly emergency responder
radio coverage systems, ERRCS, and this module's old name ``errcs``): the fire code's profile
for a building, its acceptance test grid on each floor, the grading of predicted or measured
readings against it, and the design checks a plan review makes.

A ``Profile`` is one code edition (``data/erces.toml``): IFC 2021 section 510 or NFPA 1225 (2022)
chapter 18, every value cited by section and marked *needs validation*. An AHJ's amendments
override its fields:

>>> ifc = profile("ifc-2021")
>>> ifc.general_pct, ifc.critical_pct, ifc.downlink_dbm, ifc.grid_cells
(95.0, 99.0, -95.0, 20)
>>> ifc.override(downlink_dbm=-90).downlink_dbm
-90.0

The acceptance test grid divides a floor into about ``grid_cells`` equal areas
(``retest_cells`` on a retest), each read once near its center:

>>> floor = ((0, 0), (50000, 0), (50000, 20000), (0, 20000))
>>> g = acceptance_grid(floor, ifc)
>>> len(g.areas), (g.rows, g.cols), g.areas[0].center, g.areas[0].area_m2
(20, (4, 5), (5000.0, 2500.0), 50.0)

``grade()`` reads each area from a predicted ``Coverage`` (or a dict of measured readings by
area) and applies the code's rule: IFC 2021 fails a floor with more than one failed area, or on
a 40-area retest more than two, or two that touch. A prediction grades signal strength only:
delivered audio quality (DAQ) is graded from measurements, never predicted.

>>> readings = {a.index: -80.0 for a in g.areas} | {7: -97.5}
>>> r = grade(g, readings, ifc)
>>> r.passed, r.failures, r.basis
(True, (7,), 'measured')
>>> grade(g, readings | {12: -99.0}, ifc).passed
False

``check()`` reviews the installation: standby hours, donor isolation, enclosures, pathway
survivability and the supervised conditions:

>>> site = Installation(battery_h=8, donor_isolation_db=95, system_gain_db=80,
...                     booster_nema="4X", battery_nema="3R", pathway_level=2,
...                     monitored=frozenset(ifc.monitoring))
>>> [(p.kind, p.message) for p in check(ifc, site)]
[('battery', 'Standby power runs the system 8 h; IFC 2021 section 510 asks for 12 h.'), \
('isolation', 'Donor isolation of 95 dB is 15 dB over the 80 dB system gain; IFC 2021 section \
510 asks for 20 dB.')]
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from functools import cache
from typing import Any

from ...data import rows
from ...errors import ICTDesignError
from ...geometry.plan import area_and_centroid, clip_to_box
from ...precision import fmt
from .coverage import Coverage
from .das import Tree, uplink
from .placement import inside
from .problems import Problem
from .propagation import free_space_db

__all__ = [
    "Profile", "GridArea", "AcceptanceGrid", "AreaResult", "Grade", "Shares", "Installation",
    "profile", "profiles", "acceptance_grid", "grade", "shares", "check", "ERCESError",
]  # fmt: skip

Point = tuple[float, float]


class ERCESError(ICTDesignError):
    """A profile, grid or grade that can't be worked out as asked."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


@dataclass(frozen=True, slots=True)
class Profile:
    """What a fire code asks of in-building public safety radio coverage (see
    ``data/erces.toml`` for each field)."""

    slug: str
    name: str
    general_pct: float
    critical_pct: float
    daq: float
    battery_h: float
    isolation_margin_db: float
    booster_nema: str
    battery_nema: str
    grid_cells: int
    allowed_failures: int
    source: str
    downlink_dbm: float | None = None
    design_daq: float | None = None
    uplink_cn_db: float | None = None
    pathway_levels: tuple[int, ...] = ()
    retest_cells: int | None = None
    retest_allowed_failures: int | None = None
    grid_min_m: float | None = None
    grid_max_m: float | None = None
    sector_max_m2: float | None = None
    monitoring: tuple[str, ...] = ()
    rx_height_m: float = 1.2
    portable_dbm: float = 30.0
    body_loss_db: float = 3.0
    portable_max_dbm: float = 37.0
    needs_validation: bool = True

    @property
    def portable_eirp_dbm(self) -> float:
        """A portable's transmit power less its body loss, for grading talk-back, where a low
        power is the safe side (``portable_max_dbm`` is for overload, where a high one is)."""
        return _round(self.portable_dbm - self.body_loss_db)

    def override(self, **changes: Any) -> Profile:
        """The profile with an AHJ's amendments, by field name."""
        names = {f.name for f in fields(self)}
        unknown = sorted(set(changes) - names)
        if unknown:
            raise ERCESError(f"A profile has no {', '.join(unknown)}.")
        for key in ("downlink_dbm", "uplink_cn_db", "general_pct", "critical_pct"):
            if changes.get(key) is not None:
                changes[key] = float(changes[key])
        return replace(self, **changes)


_FLOATS = ("general_pct", "critical_pct", "daq", "battery_h", "isolation_margin_db",
           "downlink_dbm", "design_daq", "uplink_cn_db", "grid_min_m", "grid_max_m",
           "sector_max_m2", "rx_height_m", "portable_dbm", "body_loss_db",
           "portable_max_dbm")  # fmt: skip


@cache
def _profiles() -> dict[str, Profile]:
    found = {}
    names = {f.name for f in fields(Profile)}
    for r in rows("erces", "profile"):
        kw = {k: v for k, v in r.items() if k in names}
        for k in _FLOATS:
            if k in kw:
                kw[k] = float(kw[k])
        kw["booster_nema"], kw["battery_nema"] = str(kw["booster_nema"]), str(kw["battery_nema"])
        kw["pathway_levels"] = tuple(kw.get("pathway_levels", ()))
        kw["monitoring"] = tuple(kw.get("monitoring", ()))
        found[r["slug"]] = Profile(**kw)
    return found


def profile(slug: str = "ifc-2021") -> Profile:
    """A profile of ``data/erces.toml`` by slug (``ifc-2021`` by default).

    Parameters
    ----------
    slug
        The profile's slug.

    Returns
    -------
    Profile
        The profile.
    """
    try:
        return _profiles()[slug]
    except KeyError:
        raise ERCESError(
            f"No ERCES profile {slug!r}; there are {', '.join(_profiles())}."
        ) from None


def profiles() -> list[Profile]:
    """Every profile."""
    return list(_profiles().values())


# --- the test grid ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GridArea:
    """One area of a floor's test grid: its number (from 1, row by row from the plan's top
    left), row and column, box (plan mm), the part of the floor in it, the point it is read at
    and its area."""

    index: int
    row: int
    col: int
    box: tuple[float, float, float, float]
    outline: tuple[Point, ...]
    center: Point
    area_m2: float

    def touches(self, other: GridArea) -> bool:
        """Whether two areas share a side (are adjacent in the grid)."""
        return abs(self.row - other.row) + abs(self.col - other.col) == 1


@dataclass(frozen=True, slots=True)
class AcceptanceGrid:
    """A floor's test grid: its areas, rows and columns, whether it is a retest grid, and
    warnings about its areas' size."""

    areas: tuple[GridArea, ...]
    rows: int
    cols: int
    retest: bool = False
    problems: tuple[Problem, ...] = field(default=())

    def area(self, index: int) -> GridArea:
        for a in self.areas:
            if a.index == index:
                return a
        raise ERCESError(f"No test area {index}.")


def _shape(n: int, width: float, height: float) -> tuple[int, int]:
    best = None
    for cols in range(1, n + 1):
        rows_ = max(1, round(n / cols))
        score = (abs(rows_ * cols - n), abs(math.log((width / cols) / (height / rows_))))
        if best is None or score < best[0]:
            best = (score, rows_, cols)
    assert best is not None
    return best[1], best[2]


def acceptance_grid(
    outline: Sequence[Point], profile: Profile, *, retest: bool = False
) -> AcceptanceGrid:
    """The test grid on a floor ``outline`` (plan mm): about ``grid_cells`` (``retest_cells``)
    equal areas over the floor, more where a floor over ``sector_max_m2`` is split into
    sectors. Areas the floor doesn't reach are left out; each is read at its center, or where
    the floor clips it, at the centroid of its part.

    Parameters
    ----------
    outline
        The floor's polygon, in plan mm.
    profile
        The ERCES profile.
    retest
        Whether to lay out the retest grid instead.

    Returns
    -------
    AcceptanceGrid
        The test areas.

    Raises
    ------
    ERCESError
        The outline has fewer than three points, or the profile has no retest grid.
    """
    if len(outline) < 3:
        raise ERCESError("A floor outline has at least three points.")
    n = profile.grid_cells
    if retest:
        if profile.retest_cells is None:
            raise ERCESError(f"{profile.name} has no retest grid.")
        n = profile.retest_cells
    floor_m2, _ = area_and_centroid(list(outline))
    floor_m2 /= 1e6
    if profile.sector_max_m2 and floor_m2 > profile.sector_max_m2:
        n *= math.ceil(floor_m2 / profile.sector_max_m2)
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    rows_, cols = _shape(n, x1 - x0, y1 - y0)
    w, h = (x1 - x0) / cols, (y1 - y0) / rows_
    areas: list[GridArea] = []
    for r in range(rows_):
        for c in range(cols):
            box = (x0 + c * w, y0 + r * h, x0 + (c + 1) * w, y0 + (r + 1) * h)
            part = clip_to_box(outline, box)
            area, centroid = area_and_centroid(part)
            if area < w * h * 1e-6:
                continue
            center = (box[0] + w / 2, box[1] + h / 2)
            if not inside(center, outline):
                center = centroid
            point = (_round(center[0]), _round(center[1]))
            areas.append(GridArea(len(areas) + 1, r, c, box, tuple(part), point,
                                  _round(area / 1e6)))  # fmt: skip
    found = []
    side_m = (w / 1000, h / 1000)
    if profile.grid_min_m and min(side_m) < profile.grid_min_m:
        found.append(Problem("grid", f"Test areas of {side_m[0]:.3g} × {side_m[1]:.3g} m are "
                             f"smaller than {profile.name}'s {profile.grid_min_m:g} m.",
                             severity="warning"))  # fmt: skip
    if profile.grid_max_m and max(side_m) > profile.grid_max_m:
        found.append(Problem("grid", f"Test areas of {side_m[0]:.3g} × {side_m[1]:.3g} m are "
                             f"larger than {profile.name}'s {profile.grid_max_m:g} m.",
                             severity="warning"))  # fmt: skip
    return AcceptanceGrid(tuple(areas), rows_, cols, retest, tuple(found))


# --- grading ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AreaResult:
    """One test area's reading, its margin over the threshold, its DAQ where measured, its
    uplink C/N where graded, and whether it passed."""

    index: int
    dbm: float
    margin_db: float
    passed: bool
    daq: float | None = None
    uplink_cn_db: float | None = None


@dataclass(frozen=True, slots=True)
class Grade:
    """A floor's grade: each area's result, the areas that failed, whether the floor passes the
    code's rule, what the readings were (``predicted`` or ``measured``), the threshold used,
    and notes on what wasn't graded."""

    areas: tuple[AreaResult, ...]
    failures: tuple[int, ...]
    passed: bool
    basis: str
    threshold_dbm: float
    problems: tuple[Problem, ...] = ()


def grade(grid: AcceptanceGrid, readings: Coverage | Mapping, profile: Profile, *,
          threshold_dbm: float | None = None, uplink_bandwidth_hz: float | None = None,
          reliability: float | None = None) -> Grade:  # fmt: skip
    """Grade a floor: each test area read from a predicted ``Coverage`` at its center, or from
    measured readings by area number (dBm, or ``(dBm, DAQ)``), against ``threshold_dbm`` (the
    profile's ``downlink_dbm`` unless given; NFPA 1225 gives none, so the AHJ's is needed). A
    prediction may take a fade margin for ``reliability``; with ``uplink_bandwidth_hz`` and the
    profile's ``uplink_cn_db``, a predicted area must also clear the uplink.

    Parameters
    ----------
    grid
        The test areas.
    readings
        A predicted coverage, or measured readings by area number.
    profile
        The ERCES profile.
    threshold_dbm
        The downlink threshold; the profile's by default.
    uplink_bandwidth_hz
        The uplink channel bandwidth, to grade the uplink too.
    reliability
        The probability a prediction must reach, for a fade margin.

    Returns
    -------
    Grade
        Each area's result and the floor's.
    """
    threshold = profile.downlink_dbm if threshold_dbm is None else float(threshold_dbm)
    if threshold is None:
        raise ERCESError(
            f"{profile.name} grades delivered audio quality, not dBm; give the AHJ's "
            "threshold_dbm to grade signal strength."
        )
    notes: list[Problem] = []
    results = []
    predicted = isinstance(readings, Coverage)
    if predicted:
        assert isinstance(readings, Coverage)
        cov = readings
        graded_up = uplink_bandwidth_hz is not None
        if graded_up and profile.uplink_cn_db is None:
            raise ERCESError(
                "Grading the uplink needs the C/N at the BDA that gives DAQ 3.0 for the radio "
                "system's modulation (TIA TSB-88): set the profile's uplink_cn_db from the radio "
                "system owner's or the AHJ's value."
            )
        if not graded_up:
            msg = (
                "The uplink wasn't graded: give uplink_bandwidth_hz and the profile's uplink_cn_db."
            )
            notes.append(Problem("uplink", msg, severity="warning"))
        notes.append(Problem("daq", "A prediction grades signal strength only; DAQ is graded "
                             "from measurements.", severity="warning"))  # fmt: skip
        for a in grid.areas:
            cell = cov.at(*a.center)
            margin = cov.margin_db(cell, threshold, reliability)
            ok = margin >= 0
            cn = None
            if graded_up:
                assert uplink_bandwidth_hz is not None and profile.uplink_cn_db is not None
                cn = cov.uplink_cn_db(cell, bandwidth_hz=uplink_bandwidth_hz)
                ok = ok and cn >= profile.uplink_cn_db
            results.append(AreaResult(a.index, cell.dbm, margin, ok, None, cn))
    else:
        assert isinstance(readings, Mapping)
        missing = [a.index for a in grid.areas if a.index not in readings]
        if missing:
            raise ERCESError(f"No reading for test areas {', '.join(map(str, missing))}.")
        for a in grid.areas:
            value = readings[a.index]
            dbm, daq = value if isinstance(value, tuple) else (value, None)
            margin = _round(float(dbm) - threshold)
            ok = margin >= 0 and (daq is None or daq >= profile.daq)
            results.append(AreaResult(a.index, float(dbm), margin, ok, daq))
    failures = tuple(r.index for r in results if not r.passed)
    allowed = profile.allowed_failures
    if grid.retest:
        allowed = profile.retest_allowed_failures if profile.retest_allowed_failures is not None \
            else allowed  # fmt: skip
    passed = len(failures) <= allowed
    if grid.retest and passed:
        failed = [grid.area(i) for i in failures]
        passed = not any(x.touches(y) for i, x in enumerate(failed) for y in failed[i + 1 :])
    return Grade(tuple(results), failures, passed, "predicted" if predicted else "measured",
                 threshold, tuple(notes))  # fmt: skip


@dataclass(frozen=True, slots=True)
class Shares:
    """A floor's predicted shares against a profile: of its area and of its critical areas'
    (None without any), and whether each meets the profile."""

    general: float
    critical: float | None
    general_ok: bool
    critical_ok: bool | None


def shares(cov: Coverage, profile: Profile, *, threshold_dbm: float | None = None,
           reliability: float | None = None) -> Shares:  # fmt: skip
    """The predicted share of the floor, and of its critical areas, at or above the threshold,
    against the profile's ``general_pct`` and ``critical_pct``.

    Parameters
    ----------
    cov
        The predicted coverage.
    profile
        The ERCES profile.
    threshold_dbm
        The downlink threshold; the profile's by default.
    reliability
        The probability a prediction must reach, for a fade margin.

    Returns
    -------
    Shares
        The shares and whether they pass.
    """
    threshold = profile.downlink_dbm if threshold_dbm is None else threshold_dbm
    if threshold is None:
        raise ERCESError(f"{profile.name} gives no dBm; give the AHJ's threshold_dbm.")
    general = cov.share(threshold, reliability=reliability)
    critical = None
    if any(c.critical for c in cov.cells):
        critical = cov.share(threshold, critical=True, reliability=reliability)
    return Shares(general, critical, general * 100 >= profile.general_pct,
                  None if critical is None else critical * 100 >= profile.critical_pct)  # fmt: skip


# --- design checks ----------------------------------------------------------------------------

_NEMA = {"1": 1, "2": 2, "3": 3, "3R": 3.1, "3S": 3.2, "3X": 3.3, "3RX": 3.4, "4": 4, "4X": 4.1,
         "6": 6, "6P": 6.1}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Installation:
    """What a plan review checks of the installation: standby hours at full load, the measured
    or designed donor to inside antenna isolation and the system's gain, the booster and
    battery enclosures' NEMA ratings, the backbone's NFPA 72 pathway survivability level, the
    conditions the fire alarm system supervises, and the most composite power the BDA's uplink
    input takes (with ``uplink_mhz``, to check a portable close to an antenna)."""

    battery_h: float
    donor_isolation_db: float
    system_gain_db: float
    booster_nema: str
    battery_nema: str
    pathway_level: int
    monitored: frozenset[str] = frozenset()
    bda_max_input_dbm: float | None = None
    uplink_mhz: float | None = None


def _nema(rating: str) -> float:
    try:
        return _NEMA[rating.upper()]
    except KeyError:
        raise ERCESError(f"Unknown NEMA rating {rating!r}.") from None


def check(profile: Profile, site: Installation, tree: Tree | None = None, *,
          nearest_m: float = 1.0) -> list[Problem]:  # fmt: skip
    """What a plan review finds against ``profile``: standby hours, isolation margin,
    enclosures, pathway survivability, unsupervised conditions, and, with the ``tree`` and the
    site's BDA input limit, the uplink overload from a portable at ``portable_max_dbm`` (no
    body loss) ``nearest_m`` from an antenna.

    Parameters
    ----------
    profile
        The ERCES profile.
    site
        The installation.
    tree
        The DAS tree, to check the uplink overload.
    nearest_m
        The distance from the portable to the nearest antenna.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    found = []
    name = profile.name
    if site.battery_h < profile.battery_h:
        found.append(Problem("battery", f"Standby power runs the system {site.battery_h:g} h; "
                             f"{name} asks for {profile.battery_h:g} h."))  # fmt: skip
    margin = _round(site.donor_isolation_db - site.system_gain_db)
    if margin < profile.isolation_margin_db:
        found.append(Problem("isolation", f"Donor isolation of {site.donor_isolation_db:g} dB is "
                             f"{margin:g} dB over the {site.system_gain_db:g} dB system gain; "
                             f"{name} asks for {profile.isolation_margin_db:g} dB."))  # fmt: skip
    for part, have, need in (("booster", site.booster_nema, profile.booster_nema),
                             ("battery", site.battery_nema, profile.battery_nema)):  # fmt: skip
        if _nema(have) < _nema(need):
            found.append(Problem("enclosure", f"The {part} enclosure is NEMA {have}; {name} asks "
                                 f"for NEMA {need} or better.", (part,)))  # fmt: skip
    if profile.pathway_levels and site.pathway_level not in profile.pathway_levels:
        levels = " or ".join(map(str, profile.pathway_levels))
        found.append(Problem("pathway", f"The backbone's pathway survivability is level "
                             f"{site.pathway_level}; {name} asks for level {levels}."))  # fmt: skip
    missing = [m for m in profile.monitoring if m not in site.monitored]
    if missing:
        found.append(Problem("monitoring", f"The fire alarm system doesn't supervise "
                             f"{', '.join(missing)}, as {name} asks.", tuple(missing)))  # fmt: skip
    if tree is not None and site.bda_max_input_dbm is not None:
        if site.uplink_mhz is None:
            raise ERCESError("Give the installation's uplink_mhz to check uplink overload.")
        ul = uplink(tree, mhz=site.uplink_mhz, bda_noise_figure_db=0.0)
        loss = free_space_db(nearest_m, site.uplink_mhz)
        worst = None
        for ant in tree.antennas():
            gain = ant.antenna.peak_gain_dbi(site.uplink_mhz)
            level = profile.portable_max_dbm + gain - loss + ul.antenna(ant.name).path_gain_db
            if worst is None or level > worst[0]:
                worst = (level, ant.name)
        if worst is not None and worst[0] > site.bda_max_input_dbm:
            found.append(Problem("overload", f"A portable {nearest_m:g} m from {worst[1]} puts "
                                 f"{fmt(worst[0], 'dbm')} into the BDA's uplink, over its "
                                 f"{site.bda_max_input_dbm:g} dBm input limit.",
                                 (worst[1],)))  # fmt: skip
    return found
