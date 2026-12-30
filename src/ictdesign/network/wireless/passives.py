"""Passive RF parts and 50 Ω coax, from ``data/rf_passives.toml`` and ``data/rf_cables.toml``:
the parts a passive DAS is built from, each with its loss at a frequency and the ratings a
design is checked against.

The coax rows are generic, one per nominal size, with the attenuation computed from the
coaxial line formulas (conductor loss growing as √f, dielectric loss as f):

>>> c = coax("1/2 in")
>>> c.name, c.impedance_ohm
('1/2 in foam coax, 50 Ω (generic)', 50.0)
>>> c.attenuation_db_per_100m(900), c.attenuation_db_per_100m(2000)
(6.72, 10.36)
>>> c.insertion_loss_db(800, 45.0), c.delay_ns(45.0)
(2.84, 170.57)

Above its first higher mode (TE11) a cable is not used, so it refuses frequencies past it:

>>> c.cutoff_mhz
9776.0

It is used up to 90 % of that, as makers rate their largest sizes below cutoff:

>>> coax("1-5/8").max_mhz, coax("1/4 superflex").attenuation_db_per_100m(900)
(2488.0, 20.77)

A ``[[coax]]`` row of ``copper_cables.toml``, a maker's data, is found by its slug too, and
answers the same ``insertion_loss_db``.

A splitter divides power equally, a coupler taps off its coupling value and passes the rest,
and each adds its excess loss on every path:

>>> splitter(4).loss_db(), splitter(4, family="lmr").loss_db()
(6.32, 6.32)
>>> t = coupler(10)
>>> t.tap_loss_db, t.through_loss_db
(10.1, 0.56)
>>> t.tap_loss_range_db
(9.6, 10.6)
>>> hybrid().loss_db()
3.21

One family of parts covers public safety from VHF to 900 MHz on one coax, another reaches
4000 MHz for CBRS and C-band:

>>> splitter(2, family="ps").mhz, coupler(7, family="wide").mhz
((136.0, 960.0), (617.0, 4000.0))

Every part carries the ratings a design is checked against: the band it is specified over, the
average composite power it takes, and its PIM:

>>> [p.kind for p in check(coupler(10), mhz=851, composite_dbm=56.0, pim_required_dbc=-155)]
['power', 'pim']
>>> check(coupler(10), mhz=170)[0].message
'10 dB coupler, DAS (350 to 2700 MHz) is specified from 350 to 2700 MHz, not at 170 MHz.'

A hybrid used as a 2 × 1 combiner sends half its input into the load on its unused output:

>>> check(hybrid(), mhz=851, composite_dbm=50.0, load=Load("25 W load", 25))[0].message
'25 W load takes 25 W; the hybrid sends it half its input, 50 W. Use a load rated higher.'

What PIM matters is in dBm, at the uplink receiver against its noise floor. A rating of
−153 dBc at two 43 dBm tones is −110 dBm there, and falls 3 dB for each dB the tones drop:

>>> pim_dbm(-153, 43.0), pim_dbm(-153, 33.0)
(-110.0, -140.0)

The generic rows stand in for a maker's: every one says so.

>>> splitter(2).needs_validation, coax("7/8").needs_validation
(True, True)
"""

import math
import re
from dataclasses import dataclass
from functools import cache

from ...copper.media import CableError, Coax, cable
from ...data import DataError, rows
from ...errors import ICTDesignError
from .problems import Problem
from .rf import SPEED_OF_LIGHT_M_PER_S, dbm_to_w, w_to_dbm

__all__ = [
    # cable
    "RFCable", "coax", "coaxes",
    # parts
    "Splitter", "Coupler", "Hybrid", "Attenuator", "Load", "Part", "splitter", "coupler",
    "hybrid", "splitters", "couplers", "FAMILIES",
    # checks
    "check", "pim_dbm", "PassiveError",
]  # fmt: skip

FAMILIES = ("lmr", "ps", "das", "wide")
USABLE_CUTOFF_FRACTION = 0.9  # coax is used up to this share of its TE11 cutoff
_PIM_TONE_DBM = 43.0  # IEC 62037-1 test tones, two at this power
_PIM_SLOPE_DB_PER_DB = 3.0  # third-order products rise 3 dB per dB of tone power, ideally
_COPPER_S_PER_M = 5.8e7  # annealed copper, IACS 100 %: the conductors' surface at RF
_MU0_H_PER_M = 4e-7 * math.pi
_ETA0_OHM = _MU0_H_PER_M * SPEED_OF_LIGHT_M_PER_S
_NP_TO_DB = 20 / math.log(10)  # 8.686 dB per neper


class PassiveError(ICTDesignError):
    """An unknown part or cable, or one whose values don't make sense."""


def _round(x: float, places: int = 2) -> float:
    return round(x, places) + 0.0


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9/.-]", "", name.lower())


# --- coax -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RFCable:
    """A generic coaxial cable of one nominal size: its inner conductor, velocity of
    propagation and dielectric loss tangent, from which the line formulas give the rest."""

    slug: str
    name: str
    nominal_size: str
    inner_mm: float
    velocity_pct: float
    tan_delta: float
    conductor: str
    source: str
    impedance_ohm: float = 50.0
    conductor_factor: float = 1.0
    aliases: tuple[str, ...] = ()
    needs_validation: bool = False

    def __post_init__(self):
        if self.conductor_factor < 1:
            raise PassiveError(f"{self.slug}: conductor_factor is 1 or more (a smooth line is 1).")
        if self.inner_mm <= 0 or not 50 <= self.velocity_pct < 100:
            raise PassiveError(f"{self.slug}: give inner_mm above 0 and velocity_pct 50 to 99.")
        if not 0 <= self.tan_delta < 0.01 or self.impedance_ohm <= 0:
            raise PassiveError(f"{self.slug}: tan_delta must be 0 to 0.01, impedance above 0.")

    @property
    def dielectric_constant(self) -> float:
        """The relative permittivity the velocity of propagation implies, 1 / v²."""
        return 1 / (self.velocity_pct / 100) ** 2

    @property
    def dielectric_mm(self) -> float:
        """The dielectric's diameter (the outer conductor's inside) that gives the impedance:
        Z = (η0 / 2π√εr)·ln(D/d)."""
        ratio = math.exp(
            self.impedance_ohm * 2 * math.pi * math.sqrt(self.dielectric_constant) / _ETA0_OHM
        )
        return _round(self.inner_mm * ratio)

    @property
    def cutoff_mhz(self) -> float:
        """The TE11 cutoff, c / (π·(d + D)/2·√εr), above which the cable carries more than one
        mode."""
        mean_radius_m = (self.inner_mm + self.dielectric_mm) / 4 / 1000
        fc = SPEED_OF_LIGHT_M_PER_S / (
            2 * math.pi * mean_radius_m * math.sqrt(self.dielectric_constant)
        )
        return round(fc / 1e6, 0)

    @property
    def max_mhz(self) -> float:
        """The highest frequency the cable is used at: 90 % of its TE11 cutoff."""
        return round(self.cutoff_mhz * USABLE_CUTOFF_FRACTION, 0)

    def attenuation_db_per_100m(self, mhz: float) -> float:
        """Conductor loss, Rs/(2η)·(1/a + 1/b)/ln(b/a) times ``conductor_factor``, plus
        dielectric loss, π·f·√εr·tanδ/c, in dB per 100 m at ``mhz``."""
        if not 0 < mhz <= self.max_mhz:
            raise PassiveError(
                f"{self.name} is used up to {self.max_mhz:g} MHz, 90 % of its TE11 cutoff "
                f"({self.cutoff_mhz:g} MHz)."
            )
        f = mhz * 1e6
        er = self.dielectric_constant
        a = self.inner_mm / 2000
        b = self.dielectric_mm / 2000
        rs = math.sqrt(math.pi * f * _MU0_H_PER_M / _COPPER_S_PER_M)
        conductor = (
            self.conductor_factor
            * rs
            / (2 * _ETA0_OHM / math.sqrt(er))
            * (1 / a + 1 / b)
            / math.log(b / a)
        )
        dielectric = math.pi * f * math.sqrt(er) * self.tan_delta / SPEED_OF_LIGHT_M_PER_S
        return _round((conductor + dielectric) * _NP_TO_DB * 100)

    def insertion_loss_db(self, mhz: float, length_m: float = 100.0) -> float:
        """The cable's loss over ``length_m`` at ``mhz``."""
        if length_m < 0:
            raise PassiveError("A length cannot be negative.")
        return _round(self.attenuation_db_per_100m(mhz) * length_m / 100)

    def delay_ns(self, length_m: float) -> float:
        """The propagation delay over ``length_m``."""
        return _round(length_m / (SPEED_OF_LIGHT_M_PER_S * 1e-9 * self.velocity_pct / 100))


@cache
def _cables() -> dict[str, RFCable]:
    out = {}
    for row in rows("rf_cables", "cable"):
        r = dict(row)
        r["aliases"] = tuple(r.get("aliases", ()))
        c = RFCable(**r)
        out[c.slug] = c
    return out


@cache
def _cable_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for c in _cables().values():
        for name in (c.slug, c.name, c.nominal_size, *c.aliases):
            index.setdefault(_key(name), c.slug)
    return index


def coaxes() -> tuple[RFCable, ...]:
    """Every generic coax size, smallest first."""
    return tuple(_cables().values())


def coax(name: str) -> RFCable | Coax:
    """A coaxial cable: a generic size (``1/2 in``, ``7/8``, ``coax-1-1/4``), or a maker's
    ``[[coax]]`` row of ``copper_cables.toml`` by its slug. Either answers
    ``insertion_loss_db(mhz, length_m)``.

    Parameters
    ----------
    name
        A generic size, or a maker row's slug.

    Returns
    -------
    RFCable or Coax
        The cable.
    """
    found = _cable_index().get(_key(name))
    if found is not None:
        return _cables()[found]
    try:
        maker = cable(name)
    except CableError:
        sizes = ", ".join(c.nominal_size for c in coaxes())
        raise PassiveError(
            f"No coax {name!r}. Generic sizes: {sizes}; or a [[coax]] slug of copper_cables.toml."
        ) from None
    if not isinstance(maker, Coax):
        raise PassiveError(f"{maker.name} is not coaxial cable.")
    return maker


# --- parts ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Ratings:
    """What every passive part is rated for."""

    slug: str
    name: str
    family: str
    mhz: tuple[float, float]
    power_w: float
    source: str
    excess_db: float = 0.0
    pim_dbc: float | None = None
    needs_validation: bool = False

    def _check_ratings(self):
        if self.family not in (*FAMILIES, "user"):
            raise PassiveError(f"{self.slug}: family must be one of {', '.join(FAMILIES)}.")
        lo, hi = self.mhz
        if not 0 < lo < hi:
            raise PassiveError(f"{self.slug}: mhz must run from low to high, above 0.")
        if self.power_w <= 0 or self.excess_db < 0:
            raise PassiveError(f"{self.slug}: power_w must be above 0 and excess_db 0 or more.")
        if self.pim_dbc is not None and self.pim_dbc >= 0:
            raise PassiveError(f"{self.slug}: pim_dbc is below the carriers, so negative.")

    @property
    def power_dbm(self) -> float:
        """The power rating in dBm."""
        return w_to_dbm(self.power_w)


@dataclass(frozen=True, slots=True)
class Splitter(_Ratings):
    """An equal power divider of ``ways`` outputs."""

    ways: int = 2

    def __post_init__(self):
        self._check_ratings()
        if self.ways < 2:
            raise PassiveError(f"{self.slug}: a splitter has at least 2 ways.")

    def loss_db(self) -> float:
        """The loss from the input to any output: 10·log10(ways) plus the excess."""
        return _round(10 * math.log10(self.ways) + self.excess_db)


@dataclass(frozen=True, slots=True)
class Coupler(_Ratings):
    """A directional coupler (a tapper): the tap takes ``coupling_db`` below the input, the
    through port the rest."""

    coupling_db: float = 10.0
    tolerance_db: float = 0.0

    def __post_init__(self):
        self._check_ratings()
        if self.coupling_db <= 3:
            raise PassiveError(f"{self.slug}: a coupler couples more than 3 dB; use a splitter.")
        if not 0 <= self.tolerance_db < self.coupling_db - 3:
            raise PassiveError(
                f"{self.slug}: tolerance_db must be 0 or more, and keep it a coupler."
            )

    @property
    def tap_loss_range_db(self) -> tuple[float, float]:
        """The least and most tap loss within the coupling tolerance."""
        return (_round(self.tap_loss_db - self.tolerance_db),
                _round(self.tap_loss_db + self.tolerance_db))  # fmt: skip

    @property
    def tap_loss_db(self) -> float:
        """The loss from the input to the tap: the coupling plus the excess."""
        return _round(self.coupling_db + self.excess_db)

    @property
    def through_loss_db(self) -> float:
        """The loss from the input to the through port: what the tap leaves, plus the excess."""
        left = 1 - 10 ** (-self.coupling_db / 10)
        return _round(-10 * math.log10(left) + self.excess_db)

    def loss_db(self, port: str = "tap") -> float:
        """The loss to ``port``, ``tap`` or ``through``."""
        if port not in ("tap", "through"):
            raise PassiveError("A coupler's ports are tap and through.")
        return self.tap_loss_db if port == "tap" else self.through_loss_db


@dataclass(frozen=True, slots=True)
class Hybrid(_Ratings):
    """A 3 dB hybrid combiner: each of two inputs reaches each of two outputs at half power;
    an output left unused goes to a load, which then takes half the power."""

    inputs: int = 2
    outputs: int = 2
    isolation_db: float = 25.0

    def __post_init__(self):
        self._check_ratings()
        if (self.inputs, self.outputs) != (2, 2):
            raise PassiveError(f"{self.slug}: this library models 2 × 2 hybrids.")

    def loss_db(self) -> float:
        """The loss from either input to either output: 3.01 dB plus the excess."""
        return _round(10 * math.log10(2) + self.excess_db)


@dataclass(frozen=True, slots=True)
class Attenuator:
    """A fixed attenuator of ``loss_db``, rated for ``power_w``."""

    name: str
    loss_db: float
    power_w: float
    mhz: tuple[float, float] = (0.0, 6000.0)
    pim_dbc: float | None = None

    def __post_init__(self):
        if self.loss_db <= 0 or self.power_w <= 0:
            raise PassiveError(f"{self.name}: loss_db and power_w must be above 0.")

    @property
    def slug(self) -> str:
        return self.name


@dataclass(frozen=True, slots=True)
class Load:
    """A termination rated for ``power_w``: an unused coupler or hybrid port ends in one."""

    name: str
    power_w: float
    mhz: tuple[float, float] = (0.0, 6000.0)
    pim_dbc: float | None = None

    def __post_init__(self):
        if self.power_w <= 0:
            raise PassiveError(f"{self.name}: power_w must be above 0.")

    @property
    def slug(self) -> str:
        return self.name


Part = Splitter | Coupler | Hybrid | Attenuator | Load


def _ratings(r: dict) -> dict:
    out = dict(r)
    out["mhz"] = tuple(float(x) for x in out["mhz"])
    return out


@cache
def _parts() -> dict[str, Splitter | Coupler | Hybrid]:
    out: dict[str, Splitter | Coupler | Hybrid] = {}
    for table, cls in (("splitter", Splitter), ("coupler", Coupler), ("hybrid", Hybrid)):
        for row in rows("rf_passives", table):
            try:
                part = cls(**_ratings(row))
            except TypeError as e:
                raise DataError(f"rf_passives.toml: [[{table}]] {row.get('slug')}: {e}") from None
            out[part.slug] = part
    return out


def _family(family: str) -> str:
    if family not in FAMILIES:
        raise PassiveError(f"No family {family!r}; use one of {', '.join(FAMILIES)}.")
    return family


def splitters(family: str = "das") -> tuple[Splitter, ...]:
    """The generic splitters of a ``family``, fewest ways first.

    Parameters
    ----------
    family
        The family.

    Returns
    -------
    tuple[Splitter, ...]
        The splitters.
    """
    _family(family)
    return tuple(p for p in _parts().values() if isinstance(p, Splitter) and p.family == family)


def couplers(family: str = "das") -> tuple[Coupler, ...]:
    """The generic couplers of a ``family``, tightest coupling first.

    Parameters
    ----------
    family
        The family.

    Returns
    -------
    tuple[Coupler, ...]
        The couplers.
    """
    _family(family)
    return tuple(p for p in _parts().values() if isinstance(p, Coupler) and p.family == family)


def splitter(ways: int | str, family: str = "das") -> Splitter:
    """The generic splitter of ``ways`` outputs in a ``family``, or a row by its slug.

    Parameters
    ----------
    ways
        The outputs, or a row's slug.
    family
        The family.

    Returns
    -------
    Splitter
        The splitter.
    """
    if isinstance(ways, str):
        found = _parts().get(ways)
        if not isinstance(found, Splitter):
            raise PassiveError(f"No splitter {ways!r}.")
        return found
    for s in splitters(family):
        if s.ways == ways:
            return s
    known = ", ".join(str(s.ways) for s in splitters(family))
    raise PassiveError(f"No {ways}-way {family} splitter; the library has {known}-way.")


def coupler(coupling_db: float | str, family: str = "das") -> Coupler:
    """The generic coupler of ``coupling_db`` in a ``family``, or a row by its slug.

    Parameters
    ----------
    coupling_db
        The coupling, or a row's slug.
    family
        The family.

    Returns
    -------
    Coupler
        The coupler.
    """
    if isinstance(coupling_db, str):
        found = _parts().get(coupling_db)
        if not isinstance(found, Coupler):
            raise PassiveError(f"No coupler {coupling_db!r}.")
        return found
    for c in couplers(family):
        if c.coupling_db == coupling_db:
            return c
    known = ", ".join(f"{c.coupling_db:g}" for c in couplers(family))
    raise PassiveError(f"No {coupling_db:g} dB {family} coupler; the library has {known} dB.")


def hybrid(family: str = "das") -> Hybrid:
    """The generic 2 × 2 hybrid combiner of a ``family``.

    Parameters
    ----------
    family
        The family.

    Returns
    -------
    Hybrid
        The hybrid combiner.
    """
    return next(
        p for p in _parts().values() if isinstance(p, Hybrid) and p.family == _family(family)
    )


# --- checks -----------------------------------------------------------------------------------


def pim_dbm(pim_dbc: float, tone_dbm: float, *, rated_tone_dbm: float = _PIM_TONE_DBM,
            slope_db_per_db: float = _PIM_SLOPE_DB_PER_DB) -> float:  # fmt: skip
    """The third-order PIM product, in dBm, of a part rated ``pim_dbc`` (with two tones of
    ``rated_tone_dbm``) when its tones are ``tone_dbm`` each. At the rated tones it is the
    tone plus the rating (−153 dBc at 43 dBm is −110 dBm); it falls ``slope_db_per_db`` for
    every dB the tones drop (3 in theory; measured parts often show 2.5 to 3). Compare it,
    referred to the uplink receiver, with that receiver's noise floor.

    Parameters
    ----------
    pim_dbc
        The part's PIM rating.
    tone_dbm
        The level of each of its tones.
    rated_tone_dbm
        The tone level of the rating.
    slope_db_per_db
        How far the product falls for every dB the tones drop.

    Returns
    -------
    float
        The product's level, in dBm.
    """
    if pim_dbc >= 0:
        raise PassiveError("A PIM rating is below the carriers, so negative.")
    if not 1 <= slope_db_per_db <= 3:
        raise PassiveError("A PIM slope is between 1 and 3 dB per dB.")
    rated = rated_tone_dbm + pim_dbc
    return _round(rated + slope_db_per_db * (tone_dbm - rated_tone_dbm))


def check(part: Part, *, mhz: float, composite_dbm: float | None = None,
          pim_required_dbc: float | None = None,
          load: Load | None = None) -> list[Problem]:  # fmt: skip
    """What is wrong with using ``part`` at ``mhz``, fed ``composite_dbm`` (the sum of every
    carrier at its input), where the design needs PIM of ``pim_required_dbc`` or better:
    a frequency outside its range, more power than its rating, PIM worse than required or not
    rated at all. A hybrid used as a 2 × 1 combiner sends half of what it is fed into the
    ``load`` on its unused output, so that load's rating is checked against the half.

    Parameters
    ----------
    part
        The passive part.
    mhz
        The frequency.
    composite_dbm
        The sum of every carrier at its input.
    pim_required_dbc
        The PIM the design needs.
    load
        The load on a hybrid's unused output.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    found = []
    ref = (part.slug,)
    lo, hi = part.mhz
    if not lo <= mhz <= hi:
        msg = f"{part.name} is specified from {lo:g} to {hi:g} MHz, not at {mhz:g} MHz."
        found.append(Problem("frequency", msg, ref))
    if composite_dbm is not None and dbm_to_w(composite_dbm) > part.power_w:
        fed_w = dbm_to_w(composite_dbm)
        msg = (f"{part.name} takes {part.power_w:g} W; {fed_w:.3g} W ({composite_dbm:g} dBm) "
               "is fed to it. Use a part rated higher or feed it less.")  # fmt: skip
        found.append(Problem("power", msg, ref))
    if load is not None:
        if not isinstance(part, Hybrid):
            raise PassiveError("Only a hybrid's unused output ends in a load.")
        if composite_dbm is not None and dbm_to_w(composite_dbm) / 2 > load.power_w:
            half_w = dbm_to_w(composite_dbm) / 2
            msg = (f"{load.name} takes {load.power_w:g} W; the hybrid sends it half its input, "
                   f"{half_w:.3g} W. Use a load rated higher.")  # fmt: skip
            found.append(Problem("power", msg, (part.slug, load.slug)))
    if pim_required_dbc is not None:
        if part.pim_dbc is None:
            msg = f"{part.name} has no PIM rating; the design needs {pim_required_dbc:g} dBc."
            found.append(Problem("pim", msg, ref))
        elif part.pim_dbc > pim_required_dbc:
            msg = (f"{part.name} is rated {part.pim_dbc:g} dBc; the design needs "
                   f"{pim_required_dbc:g} dBc or better.")  # fmt: skip
            found.append(Problem("pim", msg, ref))
    return found
