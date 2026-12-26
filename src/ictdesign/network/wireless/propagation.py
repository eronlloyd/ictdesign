"""Indoor path loss: free space (ITU-R P.525), the site-general indoor model of ITU-R P.1238,
log-distance with a chosen exponent, and multi-wall (free space plus each wall crossed).

Free space is the floor every model starts from:

>>> free_space_db(10, 770)
50.18

P.1238's site-general model (``data/rf_propagation.toml``) gives the median loss on one floor
from fitted coefficients, and says over what frequencies and distances they hold. A result
outside them is still worked out, flagged, so a coverage grid can mark the cells it can't vouch
for:

>>> p1238_db(15, 770, environment="office")
PathLoss(loss_db=55.51, model='ITU-R P.1238 site-general, office NLoS', valid=True, \
notes=('ITU-R P.1238 table 2 is fitted mostly above 1 GHz and predicts little more than free \
space here; prefer log-distance or multi-wall.',), sigma_db=5.01)
>>> p1238_db(2, 770).notes
('ITU-R P.1238 table 2 fits office NLoS from 4 to 30 m, not 2 m.',)
>>> p1238_floors_db(2, 860, environment="office")
19.0

Fitted mostly above 1 GHz, though, P.1238 predicts little more than free space at 770 MHz, and
too little loss is the unsafe error for public safety coverage. 3GPP TR 38.901's indoor office
model and a log-distance exponent of 3 give more:

>>> inh_db(15, 770).loss_db, log_distance_db(15, 770, exponent=3.0)
(59.52, 65.46)
>>> default_model(770, walls=False)
PathModel(kind='log-distance', environment='office', los=False, exponent=3.0, floors_db=0.0, \
sigma_db=None)

P.1238's distance coefficients already include the walls on the floor, so P.1238 and explicit walls
never stack. A ``PathModel`` is one or the other, and refuses walls where they would count
twice:

>>> from ictdesign.network.wireless.materials import Wall
>>> wall = Wall((5, 0), (5, 10), loss_db=8.0)
>>> PathModel("multi-wall").loss(distance_m=10, mhz=770, walls=[wall]).loss_db
58.18
>>> PathModel("p1238").loss(distance_m=10, mhz=770, walls=[wall])
Traceback (most recent call last):
    ...
ictdesign.network.wireless.propagation.PropagationError: The p1238 model already counts the \
walls on the floor in its distance coefficient; use 'multi-wall' to count walls one by one.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Literal

from ...data import rows
from ...errors import ICTDesignError
from .materials import MaterialError, Wall

__all__ = [
    "PathLoss", "PathModel", "SiteGeneral", "free_space_db", "p1238_db", "p1238_floors_db",
    "inh_db", "log_distance_db", "multi_wall_db", "site_general", "default_model",
    "PLANNING_SIGMA_DB", "PropagationError",
]  # fmt: skip

_SPEED_OF_LIGHT_M_S = 299_792_458.0


class PropagationError(ICTDesignError):
    """A path loss that can't be worked out as asked."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


def _check(distance_m: float, mhz: float) -> None:
    if distance_m <= 0:
        raise PropagationError("A path's distance must be positive.")
    if mhz <= 0:
        raise PropagationError("A frequency must be positive.")


def _free_space(distance_m: float, mhz: float) -> float:
    return 20 * math.log10(4 * math.pi * distance_m * mhz * 1e6 / _SPEED_OF_LIGHT_M_S)


def free_space_db(distance_m: float, mhz: float) -> float:
    """The free-space basic transmission loss over ``distance_m`` at ``mhz``: 20·log10(4πd/λ)
    (ITU-R P.525-5, equation (6), in meters and hertz).

    Parameters
    ----------
    distance_m
        The distance.
    mhz
        The frequency.

    Returns
    -------
    float
        The loss, in dB.
    """
    _check(distance_m, mhz)
    return _round(_free_space(distance_m, mhz))


@dataclass(frozen=True, slots=True)
class PathLoss:
    """A predicted median loss, the model behind it, whether it lies inside the model's fitted
    range (``valid``; ``notes`` say why not, or what to bear in mind), and the log-normal spread
    about the median (``sigma_db``), from which a fade margin for a location reliability
    follows."""

    loss_db: float
    model: str
    valid: bool = True
    notes: tuple[str, ...] = ()
    sigma_db: float = 0.0


@dataclass(frozen=True, slots=True)
class SiteGeneral:
    """A row of ITU-R P.1238 table 2."""

    environment: str
    los: bool
    ghz: tuple[float, float]
    distance_m: tuple[float, float]
    alpha: float
    beta: float
    gamma: float
    sigma_db: float
    source: str

    @property
    def label(self) -> str:
        return f"{self.environment} {'LoS' if self.los else 'NLoS'}"


def _fit(r: dict, environment: str) -> SiteGeneral:
    (f_lo, f_hi), (d_lo, d_hi) = r["ghz"], r["distance_m"]
    return SiteGeneral(environment, bool(r["los"]), (float(f_lo), float(f_hi)),
                       (float(d_lo), float(d_hi)), float(r["alpha"]), float(r["beta"]),
                       float(r["gamma"]), float(r["sigma_db"]), r["source"])  # fmt: skip


def _fitted_db(row: SiteGeneral, distance_m: float, mhz: float) -> float:
    return (10 * row.alpha * math.log10(distance_m) + row.beta
            + 10 * row.gamma * math.log10(mhz / 1000))  # fmt: skip


def _range_notes(row: SiteGeneral, name: str, distance_m: float, mhz: float) -> list[str]:
    notes = []
    lo, hi = row.ghz
    if not lo <= mhz / 1000 <= hi:
        notes.append(f"{name} fits {row.label} from {lo * 1000:g} MHz to {hi:g} GHz, "
                     f"not {mhz:g} MHz.")  # fmt: skip
    lo, hi = row.distance_m
    if not lo <= distance_m <= hi:
        notes.append(f"{name} fits {row.label} from {lo:g} to {hi:g} m, not {distance_m:g} m.")
    return notes


@cache
def _site_general() -> dict[tuple[str, bool], SiteGeneral]:
    found = {}
    for r in rows("rf_propagation", "site_general"):
        row = _fit(r, r["environment"])
        found[(row.environment, row.los)] = row
    return found


def site_general(environment: str = "office", *, los: bool = False) -> SiteGeneral:
    """The P.1238 table 2 coefficients for an environment (office, corridor, industrial or
    conference) and line of sight.

    Parameters
    ----------
    environment
        ``office``, ``corridor``, ``industrial`` or ``conference``.
    los
        Whether there is line of sight.

    Returns
    -------
    SiteGeneral
        The coefficients.
    """
    try:
        return _site_general()[(environment, los)]
    except KeyError:
        known = sorted({e for e, _ in _site_general()})
        raise PropagationError(
            f"ITU-R P.1238 table 2 has no {environment!r}; it has {', '.join(known)}."
        ) from None


def p1238_db(distance_m: float, mhz: float, *, environment: str = "office",
             los: bool = False) -> PathLoss:  # fmt: skip
    """The median loss on one floor, 10α·log10(d) + β + 10γ·log10(f) (ITU-R P.1238-13,
    equation (1)), flagged where ``distance_m`` or ``mhz`` falls outside the fitted range.

    Parameters
    ----------
    distance_m
        The distance.
    mhz
        The frequency.
    environment
        ``office``, ``corridor``, ``industrial`` or ``conference``.
    los
        Whether there is line of sight.

    Returns
    -------
    PathLoss
        The loss, flagged outside the fitted range.
    """
    _check(distance_m, mhz)
    row = site_general(environment, los=los)
    notes = _range_notes(row, "ITU-R P.1238 table 2", distance_m, mhz)
    valid = not notes
    if valid and mhz < 1000:
        notes.append("ITU-R P.1238 table 2 is fitted mostly above 1 GHz and predicts little "
                     "more than free space here; prefer log-distance or multi-wall.")  # fmt: skip
    model = f"ITU-R P.1238 site-general, {row.label}"
    return PathLoss(_round(_fitted_db(row, distance_m, mhz)), model, valid, tuple(notes),
                    row.sigma_db)  # fmt: skip


@cache
def _inh() -> dict[bool, SiteGeneral]:
    return {bool(r["los"]): _fit(r, "InH office") for r in rows("rf_propagation", "inh")}


def inh_db(distance_m: float, mhz: float, *, los: bool = False) -> PathLoss:
    """The indoor hotspot (office) path loss of 3GPP TR 38.901, table 7.4.1-1, over the 3D
    distance ``distance_m``; NLoS is the larger of the NLoS and LoS formulas. Flagged outside
    0.5 to 100 GHz and 1 to 150 m.

    Parameters
    ----------
    distance_m
        The 3D distance.
    mhz
        The frequency.
    los
        Whether there is line of sight.

    Returns
    -------
    PathLoss
        The loss, flagged outside the model's range.
    """
    _check(distance_m, mhz)
    rows_ = _inh()
    row = rows_[los]
    loss = _fitted_db(row, distance_m, mhz)
    if not los:
        loss = max(loss, _fitted_db(rows_[True], distance_m, mhz))
    notes = _range_notes(row, "3GPP TR 38.901", distance_m, mhz)
    model = f"3GPP TR 38.901 InH, office {'LoS' if los else 'NLoS'}"
    return PathLoss(_round(loss), model, not notes, tuple(notes), row.sigma_db)


def p1238_floors_db(floors: int, mhz: float, *, environment: str = "office") -> float:
    """The floor penetration loss factor L_f for ``floors`` floors between the stations
    (ITU-R P.1238-13, table 5). Where the table has no value (700 MHz, a fourth floor at
    900 MHz), it refuses: use a measured floor loss.

    Parameters
    ----------
    floors
        The floors between the stations.
    mhz
        The frequency.
    environment
        The environment.

    Returns
    -------
    float
        The floor penetration loss, in dB.
    """
    if floors < 0:
        raise PropagationError("The number of floors cannot be negative.")
    if floors == 0:
        return 0.0
    for r in rows("rf_propagation", "floor_loss"):
        lo, hi = r["ghz"]
        if r["environment"] != environment or not lo <= mhz / 1000 <= hi:
            continue
        if "losses_db" in r:
            if floors <= len(r["losses_db"]):
                return float(r["losses_db"][floors - 1])
            break
        return float(r["first_db"] + r["each_more_db"] * (floors - 1))
    raise PropagationError(
        f"ITU-R P.1238 table 5 has no floor loss for {floors} floors of {environment} at "
        f"{mhz:g} MHz; give a measured floor loss."
    )


def log_distance_db(distance_m: float, mhz: float, *, exponent: float,
                    reference_m: float = 1.0) -> float:  # fmt: skip
    """Free space to ``reference_m``, then 10·n·log10(d/d0) beyond it (the form of ITU-R
    P.1238-13, equation (2), with N = 10n). Closer than the reference, free space.

    Parameters
    ----------
    distance_m
        The distance.
    mhz
        The frequency.
    exponent
        The path loss exponent n.
    reference_m
        The free-space reference distance.

    Returns
    -------
    float
        The loss, in dB.
    """
    _check(distance_m, mhz)
    if exponent <= 0 or reference_m <= 0:
        raise PropagationError("The exponent and the reference distance must be positive.")
    if distance_m <= reference_m:
        return _round(_free_space(distance_m, mhz))
    return _round(_free_space(reference_m, mhz)
                  + 10 * exponent * math.log10(distance_m / reference_m))  # fmt: skip


def multi_wall_db(
    distance_m: float, mhz: float, *, walls_db: Iterable[float] = (), floors_db: float = 0.0
) -> float:
    """Free space plus the loss of each wall and floor the path crosses: the multi-wall model,
    for a plan whose walls are drawn.

    Parameters
    ----------
    distance_m
        The distance.
    mhz
        The frequency.
    walls_db
        The loss of each wall the path crosses.
    floors_db
        The loss of the floors it crosses.

    Returns
    -------
    float
        The loss, in dB.
    """
    _check(distance_m, mhz)
    return _round(_free_space(distance_m, mhz) + sum(walls_db) + floors_db)


Kind = Literal["free-space", "p1238", "inh", "log-distance", "multi-wall"]
_KINDS = ("free-space", "p1238", "inh", "log-distance", "multi-wall")

#: The log-normal spread assumed for log-distance and multi-wall predictions, in dB: a planning
#: allowance in the range in-building measurements report (about 7 to 8 dB), to be validated.
PLANNING_SIGMA_DB = 8.0


@dataclass(frozen=True, slots=True)
class PathModel:
    """One way of predicting a path's loss, chosen once for a floor: ``free-space``, ``p1238``
    (with an ``environment`` and ``los``), ``inh`` (3GPP TR 38.901 indoor office, with ``los``),
    ``log-distance`` (with an ``exponent``) or ``multi-wall``. Only multi-wall takes walls; the
    others count them in their coefficients. ``floors_db`` is added to every path, for coverage
    from the floor above or below. ``sigma_db`` overrides the model's own spread (a fitted
    model's, or ``PLANNING_SIGMA_DB`` for log-distance and multi-wall)."""

    kind: Kind
    environment: str = "office"
    los: bool = False
    exponent: float = 3.0
    floors_db: float = 0.0
    sigma_db: float | None = None

    def __post_init__(self):
        if self.kind not in _KINDS:
            raise PropagationError(f"No path model {self.kind!r}; there are {', '.join(_KINDS)}.")
        if self.kind == "p1238":
            site_general(self.environment, los=self.los)

    def loss(
        self, *, distance_m: float, mhz: float, walls: Sequence[Wall | tuple[Wall, float]] = ()
    ) -> PathLoss:
        """The loss over ``distance_m`` at ``mhz`` through ``walls`` (``Wall`` objects, or
        ``(Wall, angle_deg)`` pairs as ``materials.crossed`` gives them; each is counted at
        normal incidence)."""
        if walls and self.kind != "multi-wall":
            raise PropagationError(
                f"The {self.kind} model already counts the walls on the floor in its distance "
                "coefficient; use 'multi-wall' to count walls one by one."
            )
        if self.kind in ("p1238", "inh"):
            if self.kind == "p1238":
                p = p1238_db(distance_m, mhz, environment=self.environment, los=self.los)
            else:
                p = inh_db(distance_m, mhz, los=self.los)
            sigma = p.sigma_db if self.sigma_db is None else self.sigma_db
            return PathLoss(_round(p.loss_db + self.floors_db), p.model, p.valid, p.notes, sigma)
        sigma = PLANNING_SIGMA_DB if self.sigma_db is None else self.sigma_db
        if self.kind == "log-distance":
            loss = log_distance_db(distance_m, mhz, exponent=self.exponent)
            model = f"log-distance, n = {self.exponent:g}"
        elif self.kind == "free-space":
            loss, model = free_space_db(distance_m, mhz), "ITU-R P.525 free space"
            sigma = 0.0 if self.sigma_db is None else self.sigma_db
        else:
            each = []
            for w in walls:
                wall = w[0] if isinstance(w, tuple) else w
                if not isinstance(wall, Wall):
                    raise PropagationError("Walls are Wall objects or (Wall, angle) pairs.")
                try:
                    each.append(wall.loss_db_at(mhz))
                except MaterialError as e:
                    raise PropagationError(str(e)) from None
            loss = multi_wall_db(distance_m, mhz, walls_db=each)
            model = "multi-wall (ITU-R P.525 plus ITU-R P.2040 walls)"
        return PathLoss(_round(loss + self.floors_db), model, sigma_db=sigma)


def default_model(mhz: float, *, walls: bool) -> PathModel:
    """The model the library starts a floor with at ``mhz``: multi-wall where the plan's walls
    are drawn (below 1 GHz they need measured losses); otherwise, below 1 GHz, log-distance
    with n = 3.0 from a 1 m free-space reference (offices measure about 2.8 to 3.3 at 900 MHz;
    use up to 3.5 for dense or concrete floors), and from 1 GHz, 3GPP TR 38.901 InH office NLoS.
    P.1238 site-general is never the default: below 1 GHz it predicts little more than free
    space, and an optimistic loss is the unsafe error for public safety coverage.

    Parameters
    ----------
    mhz
        The frequency.
    walls
        Whether the plan's walls are drawn.

    Returns
    -------
    PathModel
        The model.
    """
    if mhz <= 0:
        raise PropagationError("A frequency must be positive.")
    if walls:
        return PathModel("multi-wall")
    if mhz < 1000:
        return PathModel("log-distance", exponent=3.0)
    return PathModel("inh")
