"""Analog RF over fiber (RFoF) links: the optical leg of an active DAS, or a remoted donor,
GNSS or rooftop antenna, as one RF two-port with its gain, noise figure and intercept.

An RFoF link turns RF into light at a transmitter (a directly modulated laser, or a CW laser
into a Mach-Zehnder modulator), sends it down the fiber and turns it back at a PIN
photodiode. ``link`` works out, from the transmitter and receiver classes of
``data/rfof.toml`` (or rows of your own) and the fiber between them:

* **The optical budget:** the fiber's attenuation at the link's wavelength (``optical.media``),
  the connectors and splices at their planning loss, and any WDM filter, to the mean power at
  the photodiode and its photocurrent.
* **The RF gain:** the intrinsic link gain, (s·r·T)²/4 with resistive matching at both ends,
  where s is the transmitter's slope efficiency, r the photodiode's responsivity and T the
  optical transmission. The optical loss counts twice: 1 dB more in the fiber costs 2 dB of
  RF gain.
* **The noise figure:** thermal noise at both ends, the photodiode's shot noise and the
  laser's relative intensity noise (RIN), against the input thermal noise through the gain.
* **The intercept and SFDR:** the transmitter's input third-order intercept (a Mach-Zehnder
  modulator's from its half-wave voltage), and with the noise floor the spurious-free dynamic
  range in any bandwidth (``rf.sfdr_db``).
* **Modulation depth:** the optical modulation index (OMI) of each carrier and the RMS
  composite of a multi-band, multi-operator load, against a clipping limit.
* **Length limits:** chromatic dispersion from the fiber category (``optical.dispersion``)
  against a chirped laser's tolerance, RF power fading of an externally modulated (double
  sideband) link, and the longest fiber each requirement allows, with the reason.
* **Reflections:** the link's optical return loss from its connectors' grade and fiber
  backscatter, against what the laser wants to see.

Input and output amplifiers join the link as ``rf.Stage``\\s, and the optical link becomes one
stage (``as_stage``) for ``rf.cascade``, or the whole link one ``das.Amp`` in a DAS tree
(``as_amp``).

A 1310 nm DFB link over 2 km of G.652.D fiber, two connectors and no amplifiers:

>>> k = link("dfb-1310", length_km=2.0, mhz=850.0)
>>> k.optical_loss_db, k.rx_optical_dbm, k.photocurrent_ma
(1.8, 1.2, 1.11)
>>> k.intrinsic_gain_db, k.noise_figure_db
(-27.56, 35.34)

Its output noise by source, in dBm/Hz: the laser's RIN sets it, then shot noise:

>>> k.noise_dbm_per_hz()
{'thermal': -173.97, 'shot': -173.5, 'rin': -168.09}

On its own the link loses RF and is noisy; an amplifier in front sets the noise figure, as in
any chain (Friis), and one after it makes up the gain:

>>> from ictdesign.network.wireless.rf import Stage
>>> k = link("dfb-1310", length_km=2.0, mhz=850.0,
...          input_stage=Stage("LNA", gain_db=30.0, noise_figure_db=2.0, iip3_dbm=10.0),
...          output_stage=Stage("driver", gain_db=10.0, noise_figure_db=5.0))
>>> k.gain_db, k.noise_figure_db, k.iip3_dbm
(12.44, 7.95, -5.14)
>>> k.sfdr_db(bandwidth_hz=5e6)
62.6

Each 1 dB more of optical loss costs 2 dB of RF gain:

>>> link("dfb-1310", length_km=2.0, mhz=850.0, other_loss_db=1.0).intrinsic_gain_db
-29.56

Four carriers at -40 dBm reach the laser at -10 dBm each through the LNA; at -30 dBm they
would drive it past the clipping limit:

>>> m = k.modulation([-40.0] * 4)
>>> m.per_carrier[0], m.rms_fraction, m.clips
(0.15, 0.21, False)
>>> k.modulation([-30.0] * 4).clips
True

A directly modulated 1550 nm laser is chirped, so dispersion sets its longest fiber; every
check comes back as the library's ``Problem`` type:

>>> long = link("dfb-1550", length_km=30.0, mhz=850.0)
>>> long.max_length_km()
LengthLimit(length_km=18.28, reason='dispersion')
>>> [p.kind for p in check(long)]
['dispersion']
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from ...data import rows
from ...optical.components import (
    PLANNING_CONNECTION_DB,
    PLANNING_SPLICE_DB,
    ComponentError,
    return_loss_grade,
)
from ...optical.grid import GridError, cwdm_channel
from ...optical.media import FiberError, fiber
from ...precision import EPS, at_least, within
from .problems import Problem

if TYPE_CHECKING:
    from ...draw.chart import LineChart
    from .das import Amp, Element
from .rf import (
    BOLTZMANN_J_PER_K,
    REFERENCE_TEMPERATURE_K,
    SPEED_OF_LIGHT_M_PER_S,
    Cascade,
    RFError,
    Stage,
    cascade,
    dbm_to_mw,
    mw_to_dbm,
)

ELECTRON_CHARGE_C = 1.602176634 * 10.0**-19  # exact, SI 2019
_PHOTON_NM_V = 1239.841984  # h·c/q, the photon energy in eV times the wavelength in nm
_KT_W_PER_HZ = BOLTZMANN_J_PER_K * REFERENCE_TEMPERATURE_K  # thermal noise, 290 K
_IMPEDANCE_OHM = 50.0
DEFAULT_MAX_OMI_FRACTION = 0.25  # a planning clipping limit for the composite load
DEFAULT_BACKSCATTER_DB = -32.0  # long single-mode fiber, as in network.pon.orl; needs validation
_ANGLED_GRADE = "1"  # IEC 61753-1 return loss grade 1, angled physical contact
MAX_LENGTH_KM = 100.0  # the longest fiber max_length_km searches
PLACES = 2

__all__ = [
    "DEFAULT_MAX_OMI_FRACTION",
    "ELECTRON_CHARGE_C",
    "KINDS",
    "LengthLimit",
    "Link",
    "Modulation",
    "Receiver",
    "RfofError",
    "Transmitter",
    "check",
    "level_chart",
    "link",
    "noise_rise_db",
    "receiver",
    "receivers",
    "transmitter",
    "transmitters",
]

KINDS = ("band", "wavelength", "overload", "clipping", "noise", "dynamic range", "gain",
         "dispersion", "fading", "reflection")  # fmt: skip


class RfofError(RFError):
    """An RF over fiber link that cannot be worked out."""


def _r(x: float) -> float:
    return round(x, PLACES) + 0.0


def _db(ratio: float) -> float:
    return 10 * math.log10(ratio)


@dataclass(frozen=True, slots=True)
class Transmitter:
    """An electrical to optical converter class: ``kind`` ``direct`` (a laser, by its
    ``slope_w_per_a``) or ``external`` (a Mach-Zehnder modulator, by its ``v_pi_v``), its mean
    launched ``power_dbm``, RIN, input intercept, chirp tolerance, the least return loss it
    wants to see and its RF range. ``wavelength_nm`` 0 takes the link's CWDM channel."""

    slug: str
    name: str
    kind: str
    wavelength_nm: int
    power_dbm: float
    rin_db_per_hz: float
    min_orl_db: float
    mhz: tuple[float, float]
    source: str
    slope_w_per_a: float | None = None
    v_pi_v: float | None = None
    iip3_dbm: float | None = None
    max_dispersion_ps_per_nm: float | None = None
    wide_spectrum: bool = False  # a Fabry-Perot laser's many longitudinal modes
    needs_validation: bool = False

    def __post_init__(self):
        if self.kind not in ("direct", "external"):
            raise RfofError(f"{self.slug}: “{self.kind}” is not a kind (use direct or external).")
        if self.kind == "direct" and not (self.slope_w_per_a and self.slope_w_per_a > 0):
            raise RfofError(f"{self.slug}: a directly modulated laser needs its slope efficiency.")
        if self.kind == "external" and not (self.v_pi_v and self.v_pi_v > 0):
            raise RfofError(f"{self.slug}: an external modulator needs its half-wave voltage.")

    @property
    def mean_power_w(self) -> float:
        return dbm_to_mw(self.power_dbm) / 1000

    @property
    def slope(self) -> float:
        """The slope efficiency, W/A: a laser's own, or a modulator's at quadrature,
        π·P·R/Vπ."""
        if self.kind == "direct":
            return float(self.slope_w_per_a or 0.0)
        return math.pi * self.mean_power_w * _IMPEDANCE_OHM / float(self.v_pi_v or 1.0)

    @property
    def input_iip3_dbm(self) -> float | None:
        """The input third-order intercept: a laser's row, or a modulator's 4·Vπ²/(π²·R)."""
        if self.kind == "external":
            v = float(self.v_pi_v or 0.0)
            return mw_to_dbm(4 * v * v / (math.pi**2 * _IMPEDANCE_OHM) * 1000)
        return self.iip3_dbm


@dataclass(frozen=True, slots=True)
class Receiver:
    """An optical to electrical converter class: a PIN photodiode by its quantum efficiency,
    the most mean optical power it takes and its RF range."""

    slug: str
    name: str
    quantum_efficiency: float
    overload_dbm: float
    mhz: tuple[float, float]
    source: str
    needs_validation: bool = False

    def responsivity_a_per_w(self, wavelength_nm: float) -> float:
        """The photodiode's responsivity at ``wavelength_nm``: η·λ/1239.84 A/W."""
        return self.quantum_efficiency * wavelength_nm / _PHOTON_NM_V


def _transmitter(row: dict) -> Transmitter:
    return Transmitter(row["slug"], row["name"], row["kind"], int(row["wavelength_nm"]),
                       float(row["power_dbm"]), float(row["rin_db_per_hz"]),
                       float(row["min_orl_db"]), (float(row["mhz"][0]), float(row["mhz"][1])),
                       row["source"], row.get("slope_w_per_a"), row.get("v_pi_v"),
                       row.get("iip3_dbm"), row.get("max_dispersion_ps_per_nm"),
                       bool(row.get("wide_spectrum", False)),
                       bool(row.get("needs_validation", False)))  # fmt: skip


@cache
def _tables() -> tuple[dict[str, Transmitter], dict[str, Receiver]]:
    tx = {r["slug"]: _transmitter(r) for r in rows("rfof", "transmitter")}
    rx = {r["slug"]: Receiver(r["slug"], r["name"], float(r["quantum_efficiency"]),
                              float(r["overload_dbm"]), (float(r["mhz"][0]), float(r["mhz"][1])),
                              r["source"], bool(r.get("needs_validation", False)))
          for r in rows("rfof", "receiver")}  # fmt: skip
    return tx, rx


def transmitters() -> tuple[Transmitter, ...]:
    """Every transmitter class of ``data/rfof.toml``.

    Returns
    -------
    tuple[Transmitter, ...]
        The transmitter classes.
    """
    return tuple(_tables()[0].values())


def transmitter(slug: str) -> Transmitter:
    """A transmitter class of ``data/rfof.toml`` by slug (``dfb-1310``, ``mzm-1550`` …).

    Parameters
    ----------
    slug
        The class's slug.

    Returns
    -------
    Transmitter
        The class.

    Raises
    ------
    RfofError
        No class has that slug.
    """
    try:
        return _tables()[0][slug]
    except KeyError:
        raise RfofError(f"“{slug}” is not an RFoF transmitter (use "
                        f"{', '.join(_tables()[0])}).") from None  # fmt: skip


def receivers() -> tuple[Receiver, ...]:
    """Every receiver class of ``data/rfof.toml``.

    Returns
    -------
    tuple[Receiver, ...]
        The receiver classes.
    """
    return tuple(_tables()[1].values())


def receiver(slug: str) -> Receiver:
    """A receiver class of ``data/rfof.toml`` by slug (``pin-ingaas``).

    Parameters
    ----------
    slug
        The class's slug.

    Returns
    -------
    Receiver
        The class.

    Raises
    ------
    RfofError
        No class has that slug.
    """
    try:
        return _tables()[1][slug]
    except KeyError:
        raise RfofError(f"“{slug}” is not an RFoF receiver (use "
                        f"{', '.join(_tables()[1])}).") from None  # fmt: skip


@dataclass(frozen=True, slots=True)
class Modulation:
    """The optical modulation index of each carrier and the RMS composite of the load,
    against ``limit_fraction``, the most RMS OMI before clipping."""

    per_carrier: tuple[float, ...]
    rms_fraction: float
    limit_fraction: float

    @property
    def clips(self) -> bool:
        return not within(self.rms_fraction, self.limit_fraction)


@dataclass(frozen=True, slots=True)
class LengthLimit:
    """The longest fiber a link allows and what sets it (``loss``, ``noise``, ``dynamic
    range``, ``dispersion``, ``fading``, or ``search`` when nothing binds within
    ``MAX_LENGTH_KM``)."""

    length_km: float
    reason: str


@dataclass(frozen=True, slots=True)
class Link:
    """One RF over fiber link: its transmitter and receiver, the fiber between them and the
    amplifiers on either side, at RF ``mhz``. Every figure is worked out from these."""

    transmitter: Transmitter
    receiver: Receiver
    mhz: float
    wavelength_nm: int
    length_km: float
    fiber: str
    db_per_km: float
    connectors: int
    splices: int
    other_loss_db: float
    rl_grade: str
    backscatter_db: float | None
    input_stage: Stage | None
    output_stage: Stage | None

    # --- optical ---------------------------------------------------------------------------

    @property
    def optical_loss_db(self) -> float:
        """The one-way optical loss: fiber, connectors and splices at their planning loss, and
        any other loss (WDM filters, a patch panel)."""
        return _r(self.length_km * self.db_per_km + self.connectors * PLANNING_CONNECTION_DB
                  + self.splices * PLANNING_SPLICE_DB + self.other_loss_db)  # fmt: skip

    @property
    def _transmission(self) -> float:
        return 10 ** (-self.optical_loss_db / 10)

    @property
    def rx_optical_dbm(self) -> float:
        """The mean optical power at the photodiode."""
        return _r(self.transmitter.power_dbm - self.optical_loss_db)

    @property
    def _photocurrent_a(self) -> float:
        p_w = self.transmitter.mean_power_w * self._transmission
        return self.receiver.responsivity_a_per_w(self.wavelength_nm) * p_w

    @property
    def photocurrent_ma(self) -> float:
        return _r(self._photocurrent_a * 1000)

    @property
    def dispersion_ps_per_nm(self) -> float:
        """The accumulated chromatic dispersion at the link's wavelength, its worst case."""
        found = fiber(self.fiber).dispersion_ps_per_nm_km(self.wavelength_nm)
        if found is None:
            return 0.0
        return _r(max(abs(found[0]), abs(found[1])) * self.length_km)

    @property
    def fading_db(self) -> float:
        """The RF power lost to fading in an externally modulated, double sideband link: the
        two sidebands arrive out of phase by π·λ²·D·L·f²/c. A directly modulated link reports
        0 here; its chirp limit is ``max_dispersion_ps_per_nm``."""
        if self.transmitter.kind != "external":
            return 0.0
        lam_m = self.wavelength_nm / 1e9
        dl_s_per_m = self.dispersion_ps_per_nm / 1000  # ps/nm to s/m
        theta = math.pi * lam_m**2 * dl_s_per_m * (self.mhz * 1e6) ** 2 / SPEED_OF_LIGHT_M_PER_S
        c = abs(math.cos(theta))
        return math.inf if c < EPS else _r(-20 * math.log10(c))

    @property
    def orl_db(self) -> float:
        """The optical return loss the transmitter sees: every connector at its grade's least
        return loss, unattenuated (the safe case), and the fiber's backscatter."""
        mated = 10 ** (-return_loss_grade(self.rl_grade).min_db / 10)
        total = self.connectors * mated
        if self.backscatter_db is not None and self.length_km > 0:
            total += 10 ** (self.backscatter_db / 10)
        return math.inf if total == 0 else _r(-_db(total))

    # --- RF --------------------------------------------------------------------------------

    @property
    def _gain(self) -> float:
        r = self.receiver.responsivity_a_per_w(self.wavelength_nm)
        return (self.transmitter.slope * r * self._transmission) ** 2 / 4

    @property
    def intrinsic_gain_db(self) -> float:
        """The optical link's own RF gain, (s·r·T)²/4 with resistive matching at both ends."""
        return _r(_db(self._gain))

    def noise_dbm_per_hz(self) -> dict[str, float]:
        """The link's output noise by source, dBm/Hz into its load: ``thermal`` (the input's,
        through the gain, and the output's), ``shot`` and ``rin``."""
        i_d = self._photocurrent_a
        shot = 2 * ELECTRON_CHARGE_C * i_d * _IMPEDANCE_OHM / 4
        rin = 10 ** (self.transmitter.rin_db_per_hz / 10) * i_d**2 * _IMPEDANCE_OHM / 4
        thermal = _KT_W_PER_HZ * (1 + self._gain)
        return {k: _r(_db(v * 1000)) for k, v in
                (("thermal", thermal), ("shot", shot), ("rin", rin))}  # fmt: skip

    @property
    def intrinsic_noise_figure_db(self) -> float:
        """The optical link's own noise figure: its output noise over the input's thermal
        noise through its gain."""
        i_d = self._photocurrent_a
        n_out = (_KT_W_PER_HZ * (1 + self._gain)
                 + (2 * ELECTRON_CHARGE_C * i_d
                    + 10 ** (self.transmitter.rin_db_per_hz / 10) * i_d**2)
                 * _IMPEDANCE_OHM / 4)  # fmt: skip
        return _r(_db(n_out / (_KT_W_PER_HZ * self._gain)))

    def as_stage(self, name: str = "RFoF link") -> Stage:
        """The optical link alone (without its amplifiers) as one ``rf.Stage``."""
        return Stage(name, self.intrinsic_gain_db, self.intrinsic_noise_figure_db,
                     self.transmitter.input_iip3_dbm)  # fmt: skip

    def as_amp(self, next_element: Element, *, max_output_dbm: float | None = None) -> Amp:
        """The whole link, amplifiers included, as the ``das.Amp`` two-port of a DAS tree,
        feeding ``next_element``."""
        from .das import Amp

        c = self.cascade
        return Amp(c.gain_db, c.noise_figure_db, next_element, max_output_dbm, c.iip3_dbm)

    @property
    def cascade(self) -> Cascade:
        """The whole link, amplifiers included, as an ``rf.Cascade``."""
        stages = [s for s in (self.input_stage, self.as_stage(), self.output_stage) if s]
        return cascade(stages)

    @property
    def gain_db(self) -> float:
        return self.cascade.gain_db

    @property
    def noise_figure_db(self) -> float:
        return self.cascade.noise_figure_db

    @property
    def iip3_dbm(self) -> float | None:
        return self.cascade.iip3_dbm

    def sfdr_db(self, bandwidth_hz: float) -> float:
        """The link's spurious-free dynamic range in ``bandwidth_hz``."""
        return self.cascade.sfdr_db(bandwidth_hz)

    def modulation(self, carriers_dbm: Sequence[float], *,
                   max_omi_fraction: float = DEFAULT_MAX_OMI_FRACTION) -> Modulation:  # fmt: skip
        """The optical modulation index of each carrier, given its power in dBm at the link's
        RF input (before any input amplifier), and the RMS composite of the load, √(Σm²/2),
        against ``max_omi_fraction``. A carrier of available power P drives the
        transmitter with a peak current √(2P/R), so its OMI is s·√(2P/R)/P̄ for slope s and
        mean optical power P̄."""
        pre = self.input_stage.gain_db if self.input_stage else 0.0
        m = []
        for p in carriers_dbm:
            watts = dbm_to_mw(p + pre) / 1000
            i_peak = math.sqrt(2 * watts / _IMPEDANCE_OHM)
            m.append(self.transmitter.slope * i_peak / self.transmitter.mean_power_w)
        rms = math.sqrt(sum(x * x for x in m) / 2)
        return Modulation(tuple(_r(x) for x in m), _r(rms), max_omi_fraction)

    def with_length(self, length_km: float) -> Link:
        """The same link over ``length_km`` of fiber."""
        return _replace(self, length_km=length_km)

    def max_length_km(self, *, max_noise_figure_db: float | None = None,
                      min_sfdr_db: float | None = None, bandwidth_hz: float = 1.0,
                      min_gain_db: float | None = None,
                      max_fading_db: float = 1.0) -> LengthLimit:  # fmt: skip
        """The longest fiber that still meets every requirement given, and the one that binds
        first: ``min_gain_db`` (``loss``), ``max_noise_figure_db`` (``noise``),
        ``min_sfdr_db`` in ``bandwidth_hz`` (``dynamic range``), the transmitter's chirp
        tolerance (``dispersion``) and ``max_fading_db`` (``fading``)."""
        tests = {
            "loss": None if min_gain_db is None else
            (lambda k: at_least(k.gain_db, min_gain_db)),
            "noise": None if max_noise_figure_db is None else
            (lambda k: within(k.noise_figure_db, max_noise_figure_db)),
            "dynamic range": None if min_sfdr_db is None else
            (lambda k: at_least(k.sfdr_db(bandwidth_hz), min_sfdr_db)),
            "dispersion": None if self.transmitter.max_dispersion_ps_per_nm is None else
            (lambda k: within(k.dispersion_ps_per_nm,
                              float(self.transmitter.max_dispersion_ps_per_nm or 0))),
            "fading": (lambda k: within(k.fading_db, max_fading_db))
            if self.transmitter.kind == "external" else None,
        }  # fmt: skip
        best = LengthLimit(MAX_LENGTH_KM, "search")
        for reason, ok in tests.items():
            if ok is None or ok(self.with_length(MAX_LENGTH_KM)):
                continue
            if not ok(self.with_length(0.0)):
                return LengthLimit(0.0, reason)
            lo, hi = 0.0, MAX_LENGTH_KM
            while hi - lo > 0.005:
                mid = (lo + hi) / 2
                lo, hi = (mid, hi) if ok(self.with_length(mid)) else (lo, mid)
            if lo < best.length_km:
                best = LengthLimit(round(lo, 2), reason)
        return best


def _replace(k: Link, **changes) -> Link:
    from dataclasses import replace

    return replace(k, **changes)


def link(tx: str | Transmitter, rx: str | Receiver = "pin-ingaas", *, mhz: float,
         length_km: float = 0.0, fiber_category: str = "g652d",
         wavelength_nm: int | None = None, db_per_km: float | None = None,
         connectors: int = 2, splices: int = 0, other_loss_db: float = 0.0,
         rl_grade: str = "1", backscatter_db: float | None = DEFAULT_BACKSCATTER_DB,
         input_stage: Stage | None = None, output_stage: Stage | None = None) -> Link:  # fmt: skip
    """An RF over fiber link from transmitter ``tx`` to receiver ``rx`` (slugs of
    ``data/rfof.toml``, or classes of your own) carrying RF at ``mhz``.

    Parameters
    ----------
    tx
        The transmitter class.
    rx
        The receiver class.
    mhz
        The RF frequency the link is worked out at.
    length_km
        The fiber's length.
    fiber_category
        The fiber category of ``optical.media`` (``g652d``, ``g657a1`` …).
    wavelength_nm
        The optical wavelength: the transmitter's own, or the CWDM channel of a CWDM class.
    db_per_km
        The fiber's attenuation coefficient; by default the category's maximum at the
        wavelength.
    connectors
        Mated connectors on the link, each at the planning loss.
    splices
        Fusion splices, each at the planning loss.
    other_loss_db
        Any other optical loss: WDM filters, a patch panel.
    rl_grade
        The connectors' IEC 61753-1 return loss grade (``1``, angled, by default).
    backscatter_db
        The fiber's backscatter in the return loss; ``None`` leaves it out.
    input_stage
        An amplifier (or loss) in front of the transmitter.
    output_stage
        An amplifier (or loss) after the receiver.

    Returns
    -------
    Link
        The link.

    Raises
    ------
    RfofError
        A class, wavelength, fiber or value that does not fit.
    """
    t = transmitter(tx) if isinstance(tx, str) else tx
    r = receiver(rx) if isinstance(rx, str) else rx
    if t.wavelength_nm:
        if wavelength_nm not in (None, t.wavelength_nm):
            raise RfofError(f"{t.name} works at {t.wavelength_nm} nm, not {wavelength_nm} nm.")
        nm = t.wavelength_nm
    else:
        if wavelength_nm is None:
            raise RfofError(f"{t.name} takes a CWDM channel: give wavelength_nm.")
        try:
            nm = cwdm_channel(wavelength_nm)
        except GridError as e:
            raise RfofError(str(e)) from None
    if mhz <= 0:
        raise RfofError("A frequency is above 0 MHz.")
    if length_km < 0 or other_loss_db < 0 or connectors < 0 or splices < 0:
        raise RfofError("Lengths, losses and counts are not negative.")
    try:
        cat = fiber(fiber_category)
        coefficient = cat.attenuation_db_per_km(nm) if db_per_km is None else float(db_per_km)
        return_loss_grade(rl_grade)
    except FiberError as e:
        raise RfofError(f"{e} Give db_per_km.") from None
    except ComponentError as e:
        raise RfofError(str(e)) from None
    return Link(t, r, float(mhz), nm, float(length_km), cat.slug, coefficient, connectors,
                splices, float(other_loss_db), rl_grade, backscatter_db, input_stage,
                output_stage)  # fmt: skip


def level_chart(k: Link, *, carrier_dbm: float, bandwidth_hz: float,
                title: str = "") -> LineChart:  # fmt: skip
    """The link's level diagram: one carrier's RF level and the noise floor in
    ``bandwidth_hz`` at each point from the RF input to the RF output, and the mean optical
    power from the laser to the photodiode, all in dBm on one axis.

    Parameters
    ----------
    k
        The link.
    carrier_dbm
        The carrier's power at the RF input.
    bandwidth_hz
        The channel bandwidth of the noise floor.
    title
        The chart's title; by default the transmitter and length.

    Returns
    -------
    LineChart
        The chart (``drawing()`` draws it).
    """
    from ...draw.chart import Axis, LineChart, Series

    ktb = mw_to_dbm(_KT_W_PER_HZ * bandwidth_hz * 1000)
    points: list[tuple[str, float | None, float | None, float | None]] = []
    chain: list[Stage] = []

    def at(name: str) -> None:
        c = cascade(chain) if chain else None
        gain = c.gain_db if c else 0.0
        nf = c.noise_figure_db if c else 0.0
        points.append((name, _r(carrier_dbm + gain), _r(ktb + nf + gain), None))

    at("RF in")
    if k.input_stage:
        chain.append(k.input_stage)
        at(k.input_stage.name)
    points.append(("Laser", None, None, k.transmitter.power_dbm))
    points.append(("Photodiode", None, None, k.rx_optical_dbm))
    chain.append(k.as_stage())
    at("O/E out")
    if k.output_stage:
        chain.append(k.output_stage)
        at(k.output_stage.name)
    # The optical leg joins the RF points either side of it, so its line reads across.
    x = tuple(p[0] for p in points)
    return LineChart(x, (
        Series("RF level per carrier", tuple(p[1] for p in points), color="#1971c2"),
        Series(f"Noise floor in {bandwidth_hz / 1e6:g} MHz", tuple(p[2] for p in points),
               color="#c92a2a", dash=True),
        Series("Optical power (mean)", tuple(p[3] for p in points), color="#2f9e44"),
    ), title=title or f"{k.transmitter.name}, {k.length_km:g} km at {k.mhz:g} MHz",
        y_axis=Axis("Level (dBm)"))  # fmt: skip


def noise_rise_db(remotes: int | Sequence[float]) -> float:
    """How much the uplink noise floor at the head-end rises when remotes are combined: their
    noise powers add, so ``n`` equal remotes raise it by 10·log10(n). Give a count, or each
    remote's uplink noise in dBm to rise over the loudest.

    Parameters
    ----------
    remotes
        The number of equal remotes, or each one's noise in dBm.

    Returns
    -------
    float
        The rise, in dB.

    Raises
    ------
    RfofError
        No remotes.
    """
    if isinstance(remotes, int):
        if remotes < 1:
            raise RfofError("Combine at least one remote.")
        return _r(_db(remotes))
    levels = list(remotes)
    if not levels:
        raise RfofError("Combine at least one remote.")
    total = sum(dbm_to_mw(x) for x in levels)
    return _r(mw_to_dbm(total) - max(levels))


def check(k: Link, *, carriers_dbm: Sequence[float] = (),
          max_omi_fraction: float = DEFAULT_MAX_OMI_FRACTION,
          max_noise_figure_db: float | None = None, min_sfdr_db: float | None = None,
          bandwidth_hz: float = 1.0, min_gain_db: float | None = None,
          max_fading_db: float = 1.0) -> list[Problem]:  # fmt: skip
    """What a review of the link would find: RF outside the transmitter's or receiver's range
    (``band``), a Fabry-Perot laser at 1550 nm (``wavelength``), the photodiode overloaded
    (``overload``), the carriers clipping the laser (``clipping``), a noise figure, SFDR or gain
    short of what is asked (``noise``, ``dynamic range``, ``gain``), more dispersion than the
    laser's chirp tolerates (``dispersion``), RF fading over ``max_fading_db`` (``fading``),
    and less return loss than the laser wants, or connectors that are not angled (a warning),
    (``reflection``).

    Parameters
    ----------
    k
        The link.
    carriers_dbm
        Each carrier's power at the link's RF input, for the clipping check.
    max_omi_fraction
        The most RMS composite OMI.
    max_noise_figure_db
        The most noise figure, amplifiers included.
    min_sfdr_db
        The least SFDR in ``bandwidth_hz``.
    bandwidth_hz
        The bandwidth of the SFDR requirement.
    min_gain_db
        The least gain, amplifiers included.
    max_fading_db
        The most RF fading.

    Returns
    -------
    list[Problem]
        The problems.
    """
    t, r = k.transmitter, k.receiver
    ref = (t.slug,)
    out: list[Problem] = []
    for part in (t, r):
        lo, hi = part.mhz
        if not lo <= k.mhz <= hi:
            out.append(Problem("band", f"{part.name} is specified from {lo:g} to {hi:g} MHz, "
                               f"not at {k.mhz:g} MHz.", (part.slug,)))  # fmt: skip
    if t.wide_spectrum and k.wavelength_nm > 1400:
        out.append(Problem("wavelength", f"{t.name}: a Fabry-Perot laser's spectrum is too wide "
                           "for 1550 nm over fiber; use a DFB.", ref))  # fmt: skip
    if not within(k.rx_optical_dbm, r.overload_dbm):
        out.append(Problem("overload", f"The photodiode sees {k.rx_optical_dbm:g} dBm, over its "
                           f"overload of {r.overload_dbm:g} dBm: add an attenuator.",
                           (r.slug,)))  # fmt: skip
    if carriers_dbm:
        m = k.modulation(carriers_dbm, max_omi_fraction=max_omi_fraction)
        if m.clips:
            out.append(Problem("clipping", f"The carriers drive the laser to an RMS OMI of "
                               f"{m.rms_fraction:.0%}, over {max_omi_fraction:.0%}: lower the RF "
                               "input.", ref))  # fmt: skip
    if max_noise_figure_db is not None and not within(k.noise_figure_db, max_noise_figure_db):
        out.append(Problem("noise", f"The link's noise figure is {k.noise_figure_db:g} dB, over "
                           f"{max_noise_figure_db:g} dB.", ref))  # fmt: skip
    if min_sfdr_db is not None and k.iip3_dbm is not None:
        sfdr = k.sfdr_db(bandwidth_hz)
        if not at_least(sfdr, min_sfdr_db):
            out.append(Problem("dynamic range", f"The link's SFDR is {sfdr:g} dB in "
                               f"{bandwidth_hz:g} Hz, under {min_sfdr_db:g} dB.", ref))  # fmt: skip
    if min_gain_db is not None and not at_least(k.gain_db, min_gain_db):
        out.append(Problem("gain", f"The link's gain is {k.gain_db:g} dB, under "
                           f"{min_gain_db:g} dB.", ref))  # fmt: skip
    if t.max_dispersion_ps_per_nm is not None and not within(
        k.dispersion_ps_per_nm, t.max_dispersion_ps_per_nm
    ):
        out.append(Problem("dispersion", f"{k.length_km:g} km of fiber gives up to "
                           f"{k.dispersion_ps_per_nm:g} ps/nm at {k.wavelength_nm} nm, more than "
                           f"{t.name} tolerates ({t.max_dispersion_ps_per_nm:g} ps/nm); use "
                           "1310 nm or an external modulator.", ref))  # fmt: skip
    if not within(k.fading_db, max_fading_db):
        out.append(Problem("fading", f"The sidebands fade the RF by {k.fading_db:g} dB at "
                           f"{k.mhz:g} MHz over {k.length_km:g} km.", ref))  # fmt: skip
    if not at_least(k.orl_db, t.min_orl_db):
        out.append(Problem("reflection", f"The laser sees {k.orl_db:g} dB of return loss, under "
                           f"the {t.min_orl_db:g} dB it wants: use angled (APC) connectors.",
                           ref))  # fmt: skip
    elif k.connectors and k.rl_grade != _ANGLED_GRADE:
        out.append(Problem("reflection", f"Grade {k.rl_grade} connectors are not angled: "
                           "reflections between them add interferometric noise to an analog "
                           "link; use angled (APC) connectors.", ref,
                           severity="warning"))  # fmt: skip
    return out
