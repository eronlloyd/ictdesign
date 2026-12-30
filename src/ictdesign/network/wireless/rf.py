"""RF arithmetic: power in dBm and milliwatts, EIRP, thermal noise, noise figure cascades,
SINR and field strength. Every function here is physics or a definition, so none reads data.

Powers add in milliwatts, not in dB. Two equal carriers are 3 dB above either:

>>> power_sum_dbm([20.0, 20.0])
23.01
>>> dbm_to_mw(30.0), mw_to_dbm(0.5)
(1000.0, -3.01)

What an antenna radiates, toward its strongest direction, is the power fed to it less the
cable and connector loss before it, plus its gain. ERP is the same thing against a half-wave
dipole instead of an isotropic antenna, 2.15 dB lower:

>>> eirp_dbm(tx_power_dbm=15.0, loss_db=4.5, antenna_gain_dbi=3.0)
13.5
>>> erp_dbm(tx_power_dbm=15.0, loss_db=4.5, antenna_gain_dbi=3.0)
11.35

The noise floor is the thermal noise in the receiver's bandwidth (kTB, −174 dBm in one hertz
at 290 K) raised by its noise figure. A 12.5 kHz land mobile channel through a receiver with a
7 dB noise figure:

>>> thermal_noise_dbm(bandwidth_hz=1.0)
-173.98
>>> noise_floor_dbm(bandwidth_hz=12_500, noise_figure_db=7.0)
-126.01

A chain of stages has one noise figure, by Friis's formula: the first stage sets most of it,
and loss in front of an amplifier adds to it decibel for decibel. The same arithmetic gives a
DAS or BDA uplink, or an RF over fiber link (the optical link as one stage with its RF gain
and noise figure):

>>> chain = [Stage.loss("jumper", 1.0), Stage("LNA", gain_db=20.0, noise_figure_db=2.0),
...          Stage.loss("coax and splitters", 15.0), Stage("radio", gain_db=0.0,
...          noise_figure_db=8.0)]
>>> c = cascade(chain)
>>> c.gain_db, c.noise_figure_db
(4.0, 6.53)

Strong signals set the other end of the range. Each active stage's third-order intercept,
referred to the chain's input, sums in milliwatts; with the noise floor it gives the
spurious-free dynamic range, the figure an RF over fiber link is usually chosen by:

>>> link = cascade([Stage("RFoF link", gain_db=0.0, noise_figure_db=30.0, iip3_dbm=25.0)])
>>> link.oip3_dbm, link.sfdr_db(bandwidth_hz=1.0)
(25.0, 112.65)

Signal over noise and interference, with every power summed in milliwatts:

>>> sinr_db(signal_dbm=-85.0, noise_dbm=-110.0, interference_dbm=[-95.0, -98.0])
8.15

A BDA or a passive is rated by its composite power, the sum of every carrier through it, while
coverage is set by the power of each channel. Eight equal channels share a 33 dBm composite:

>>> per_channel_dbm(33.0, 8), composite_dbm(23.97, 8)
(23.97, 33.0)

Public safety and broadcast specifications often give field strength in dBµV/m rather than a
received power in dBm. They convert at a frequency, through the receiving antenna's gain
(isotropic by default), into 50 Ω:

>>> field_strength_dbuv_per_m(received_dbm=-95.0, mhz=800.0)
40.28
>>> received_dbm_from_field_strength(40.28, mhz=800.0)
-95.0
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

from ...errors import ICTDesignError
from ...optical.osnr import OsnrError
from ...optical.osnr import per_channel_dbm as _per_channel_dbm

__all__ = [
    # power
    "dbm_to_mw", "mw_to_dbm", "dbm_to_w", "w_to_dbm", "power_sum_dbm", "per_channel_dbm",
    "composite_dbm", "dbm_to_dbmv", "dbmv_to_dbm",
    # antennas and radiated power
    "DIPOLE_GAIN_DBI", "dbd_to_dbi", "dbi_to_dbd", "eirp_dbm", "erp_dbm", "wavelength_m",
    "field_strength_dbuv_per_m", "received_dbm_from_field_strength",
    # noise
    "BOLTZMANN_J_PER_K", "REFERENCE_TEMPERATURE_K", "thermal_noise_dbm", "noise_floor_dbm",
    "noise_temperature_k", "noise_figure_db", "Stage", "Cascade", "cascade", "sfdr_db",
    "sinr_db",
    # errors
    "RFError", "SPEED_OF_LIGHT_M_PER_S",
]  # fmt: skip

SPEED_OF_LIGHT_M_PER_S = 299_792_458.0
BOLTZMANN_J_PER_K = 1.380649e-23  # exact, SI 2019
REFERENCE_TEMPERATURE_K = 290.0  # the noise figure's reference temperature, T0
DIPOLE_GAIN_DBI = 2.15  # a half-wave dipole's gain over isotropic
_FREE_SPACE_IMPEDANCE_OHM = 4e-7 * math.pi * SPEED_OF_LIGHT_M_PER_S  # 376.73 Ω, μ0·c

PLACES = 2  # results are rounded to 0.01 dB, finer than any part's tolerance


class RFError(ICTDesignError):
    """A power, bandwidth, frequency or stage the RF arithmetic cannot use."""


def _round(x: float) -> float:
    return round(x, PLACES) + 0.0  # + 0.0 turns -0.0 into 0.0


# --- power ------------------------------------------------------------------------------------


def dbm_to_mw(dbm: float) -> float:
    """A power in dBm, in milliwatts (unrounded).

    Parameters
    ----------
    dbm
        The power, in dBm.

    Returns
    -------
    float
        The power, in mW.
    """
    return 10 ** (dbm / 10)


def _dbm(mw: float) -> float:
    if mw <= 0:
        raise RFError(f"A power of {mw:g} mW has no level in dBm; give a power above zero.")
    return 10 * math.log10(mw)


def mw_to_dbm(mw: float) -> float:
    """A power in milliwatts, in dBm. Zero or less has no level in dB.

    Parameters
    ----------
    mw
        The power, in mW.

    Returns
    -------
    float
        The power, in dBm.
    """
    return _round(_dbm(mw))


def dbm_to_w(dbm: float) -> float:
    """A power in dBm, in watts (unrounded).

    Parameters
    ----------
    dbm
        The power, in dBm.

    Returns
    -------
    float
        The power, in W.
    """
    return dbm_to_mw(dbm) / 1000


def w_to_dbm(w: float) -> float:
    """A power in watts, in dBm.

    Parameters
    ----------
    w
        The power, in W.

    Returns
    -------
    float
        The power, in dBm.
    """
    if w <= 0:
        raise RFError(f"A power of {w:g} W has no level in dBm; give a power above zero.")
    return mw_to_dbm(w * 1000)


def power_sum_dbm(levels_dbm: Iterable[float]) -> float:
    """The total of powers that don't add in phase (different carriers, noise, interferers),
    summed in milliwatts.

    Parameters
    ----------
    levels_dbm
        The powers, in dBm.

    Returns
    -------
    float
        The total, in dBm.
    """
    found = list(levels_dbm)
    if not found:
        raise RFError("No powers given to sum.")
    return _round(_dbm(sum(dbm_to_mw(p) for p in found)))


def per_channel_dbm(composite_dbm: float, channels: int) -> float:
    """The power of each of ``channels`` equal carriers sharing ``composite_dbm``: what an
    amplifier's or part's composite rating leaves each channel (``optical.osnr``'s rule).

    Parameters
    ----------
    composite_dbm
        The composite power.
    channels
        How many equal carriers.

    Returns
    -------
    float
        Each carrier's power, in dBm.
    """
    try:
        return _round(_per_channel_dbm(composite_dbm, channels))
    except OsnrError as e:
        raise RFError(str(e)) from None


def composite_dbm(per_channel_dbm: float, channels: int) -> float:
    """The composite power of ``channels`` equal carriers of ``per_channel_dbm`` each: what a
    passive's power rating and a BDA's output rating are checked against.

    Parameters
    ----------
    per_channel_dbm
        Each carrier's power.
    channels
        How many equal carriers.

    Returns
    -------
    float
        The composite power, in dBm.
    """
    if channels < 1:
        raise RFError("Give at least one channel.")
    return _round(per_channel_dbm + 10 * math.log10(channels))


def dbm_to_dbmv(dbm: float, impedance_ohm: float = 50.0) -> float:
    """A power in dBm as a voltage level in dBmV across ``impedance_ohm``: 46.99 dB more at
    50 Ω, 48.75 at 75 Ω (the level ``copper.budget`` works in).

    Parameters
    ----------
    dbm
        The power, in dBm.
    impedance_ohm
        The impedance.

    Returns
    -------
    float
        The level, in dBmV.
    """
    if impedance_ohm <= 0:
        raise RFError("An impedance must be above zero.")
    return _round(dbm + 10 * math.log10(1000 * impedance_ohm))


def dbmv_to_dbm(dbmv: float, impedance_ohm: float = 50.0) -> float:
    """A voltage level in dBmV across ``impedance_ohm``, as a power in dBm.

    Parameters
    ----------
    dbmv
        The level, in dBmV.
    impedance_ohm
        The impedance.

    Returns
    -------
    float
        The power, in dBm.
    """
    if impedance_ohm <= 0:
        raise RFError("An impedance must be above zero.")
    return _round(dbmv - 10 * math.log10(1000 * impedance_ohm))


# --- antennas and radiated power --------------------------------------------------------------


def dbd_to_dbi(dbd: float) -> float:
    """Gain over a half-wave dipole, as gain over isotropic.

    Parameters
    ----------
    dbd
        The gain, in dBd.

    Returns
    -------
    float
        The gain, in dBi.
    """
    return _round(dbd + DIPOLE_GAIN_DBI)


def dbi_to_dbd(dbi: float) -> float:
    """Gain over isotropic, as gain over a half-wave dipole.

    Parameters
    ----------
    dbi
        The gain, in dBi.

    Returns
    -------
    float
        The gain, in dBd.
    """
    return _round(dbi - DIPOLE_GAIN_DBI)


def eirp_dbm(*, tx_power_dbm: float, antenna_gain_dbi: float, loss_db: float = 0.0) -> float:
    """Effective isotropic radiated power: the power at the transmitter, less ``loss_db`` of
    cable, connectors and passives before the antenna, plus the antenna's peak gain.

    Parameters
    ----------
    tx_power_dbm
        The power at the transmitter.
    antenna_gain_dbi
        The antenna's peak gain.
    loss_db
        The loss between them.

    Returns
    -------
    float
        The EIRP, in dBm.
    """
    if loss_db < 0:
        raise RFError("A loss cannot be negative; give a gain as antenna_gain_dbi.")
    return _round(tx_power_dbm - loss_db + antenna_gain_dbi)


def erp_dbm(*, tx_power_dbm: float, antenna_gain_dbi: float, loss_db: float = 0.0) -> float:
    """Effective radiated power, against a half-wave dipole: EIRP less 2.15 dB. FCC Part 90
    limits are often written as ERP.

    Parameters
    ----------
    tx_power_dbm
        The power at the transmitter.
    antenna_gain_dbi
        The antenna's peak gain.
    loss_db
        The loss between them.

    Returns
    -------
    float
        The ERP, in dBm.
    """
    eirp = eirp_dbm(tx_power_dbm=tx_power_dbm, antenna_gain_dbi=antenna_gain_dbi,
                    loss_db=loss_db)  # fmt: skip
    return _round(eirp - DIPOLE_GAIN_DBI)


def _check_mhz(mhz: float) -> None:
    if mhz <= 0:
        raise RFError(f"A frequency of {mhz:g} MHz is not above zero.")


def wavelength_m(mhz: float) -> float:
    """The free space wavelength at ``mhz``, in meters (unrounded).

    Parameters
    ----------
    mhz
        The frequency.

    Returns
    -------
    float
        The wavelength, in meters.
    """
    _check_mhz(mhz)
    return SPEED_OF_LIGHT_M_PER_S / (mhz * 1e6)


def _field_constant_db(mhz: float, gain_dbi: float) -> float:
    """E (dBµV/m) − P (dBm) for a matched antenna of ``gain_dbi``: from P = E²·Ae / Z0 and
    Ae = G·λ² / 4π."""
    lam = wavelength_m(mhz)
    aperture_db = gain_dbi + 10 * math.log10(lam**2 / (4 * math.pi))
    # P(dBW) = 20·log E(V/m) + aperture − 10·log Z0; dBm = dBW + 30, dBµV/m = 20·log E + 120.
    return 120 - 30 + 10 * math.log10(_FREE_SPACE_IMPEDANCE_OHM) - aperture_db


def field_strength_dbuv_per_m(received_dbm: float, *, mhz: float, gain_dbi: float = 0.0) -> float:
    """The field strength, in dBµV/m, that delivers ``received_dbm`` from an antenna of
    ``gain_dbi`` at ``mhz`` (about P + 20·log f + 77.2 − G).

    Parameters
    ----------
    received_dbm
        The received power.
    mhz
        The frequency.
    gain_dbi
        The receiving antenna's gain.

    Returns
    -------
    float
        The field strength, in dBµV/m.
    """
    return _round(received_dbm + _field_constant_db(mhz, gain_dbi))


def received_dbm_from_field_strength(field_dbuv_per_m: float, *, mhz: float,
                                     gain_dbi: float = 0.0) -> float:  # fmt: skip
    """The power, in dBm, an antenna of ``gain_dbi`` takes from a field of
    ``field_dbuv_per_m`` at ``mhz``.

    Parameters
    ----------
    field_dbuv_per_m
        The field strength.
    mhz
        The frequency.
    gain_dbi
        The receiving antenna's gain.

    Returns
    -------
    float
        The received power, in dBm.
    """
    return _round(field_dbuv_per_m - _field_constant_db(mhz, gain_dbi))


# --- noise ------------------------------------------------------------------------------------


def _ktb_dbm(bandwidth_hz: float, temperature_k: float) -> float:
    if bandwidth_hz <= 0:
        raise RFError(f"A bandwidth of {bandwidth_hz:g} Hz is not above zero.")
    if temperature_k <= 0:
        raise RFError(f"A temperature of {temperature_k:g} K is not above absolute zero.")
    return _dbm(BOLTZMANN_J_PER_K * temperature_k * bandwidth_hz * 1000)


def thermal_noise_dbm(*, bandwidth_hz: float,
                      temperature_k: float = REFERENCE_TEMPERATURE_K) -> float:  # fmt: skip
    """kTB: the thermal noise power in ``bandwidth_hz`` at ``temperature_k``, in dBm.

    Parameters
    ----------
    bandwidth_hz
        The bandwidth.
    temperature_k
        The temperature.

    Returns
    -------
    float
        The noise power, in dBm.
    """
    return _round(_ktb_dbm(bandwidth_hz, temperature_k))


def noise_floor_dbm(*, bandwidth_hz: float, noise_figure_db: float,
                    temperature_k: float = REFERENCE_TEMPERATURE_K) -> float:  # fmt: skip
    """A receiver's noise floor: kTB in its bandwidth, raised by its noise figure.

    Parameters
    ----------
    bandwidth_hz
        The receiver's bandwidth.
    noise_figure_db
        Its noise figure.
    temperature_k
        The temperature.

    Returns
    -------
    float
        The noise floor, in dBm.
    """
    if noise_figure_db < 0:
        raise RFError("A noise figure cannot be below 0 dB.")
    return _round(_ktb_dbm(bandwidth_hz, temperature_k) + noise_figure_db)


def noise_temperature_k(noise_figure_db: float) -> float:
    """The equivalent noise temperature of a noise figure, T0·(F − 1), in kelvin.

    Parameters
    ----------
    noise_figure_db
        The noise figure.

    Returns
    -------
    float
        The noise temperature, in kelvin.
    """
    if noise_figure_db < 0:
        raise RFError("A noise figure cannot be below 0 dB.")
    return round(REFERENCE_TEMPERATURE_K * (10 ** (noise_figure_db / 10) - 1), 1)


def noise_figure_db(noise_temperature: float) -> float:
    """The noise figure of an equivalent noise temperature in kelvin, 10·log(1 + T/T0).

    Parameters
    ----------
    noise_temperature
        The noise temperature, in kelvin.

    Returns
    -------
    float
        The noise figure, in dB.
    """
    if noise_temperature < 0:
        raise RFError("A noise temperature cannot be below 0 K.")
    return _round(10 * math.log10(1 + noise_temperature / REFERENCE_TEMPERATURE_K))


@dataclass(frozen=True, slots=True)
class Stage:
    """One stage of a chain: its gain (negative for a loss), noise figure and, for an active
    stage, its input third-order intercept point (``iip3_dbm``; None for a linear part). A
    passive loss at the reference temperature has a noise figure equal to its loss; build one
    with ``Stage.loss``."""

    name: str
    gain_db: float
    noise_figure_db: float
    iip3_dbm: float | None = None

    def __post_init__(self):
        if self.noise_figure_db < 0:
            raise RFError(f"{self.name}: a noise figure cannot be below 0 dB.")

    @classmethod
    def loss(cls, name: str, loss_db: float) -> Stage:
        """A passive part (cable, splitter, coupler, attenuator) of ``loss_db``."""
        if loss_db < 0:
            raise RFError(f"{name}: a loss cannot be negative.")
        return cls(name, -float(loss_db), float(loss_db))


@dataclass(frozen=True, slots=True)
class Cascade:
    """A chain of stages as one: its total gain, noise figure and input third-order intercept
    (None when every stage is linear)."""

    stages: tuple[Stage, ...]
    gain_db: float
    noise_figure_db: float
    iip3_dbm: float | None = None

    @property
    def oip3_dbm(self) -> float | None:
        """The output third-order intercept: the input one plus the chain's gain."""
        return None if self.iip3_dbm is None else _round(self.iip3_dbm + self.gain_db)

    def noise_floor_dbm(self, bandwidth_hz: float) -> float:
        """The chain's input-referred noise floor in ``bandwidth_hz``."""
        return noise_floor_dbm(bandwidth_hz=bandwidth_hz, noise_figure_db=self.noise_figure_db)

    def sfdr_db(self, bandwidth_hz: float) -> float:
        """The chain's spurious-free dynamic range in ``bandwidth_hz`` (see ``sfdr_db``)."""
        if self.iip3_dbm is None:
            raise RFError("A chain of linear stages has no third-order intercept, so no SFDR.")
        return sfdr_db(iip3_dbm=self.iip3_dbm, noise_floor_dbm=self.noise_floor_dbm(bandwidth_hz))

    @property
    def noise_temperature_k(self) -> float:
        """The chain's equivalent noise temperature, in kelvin."""
        return noise_temperature_k(self.noise_figure_db)


def cascade(stages: Iterable[Stage]) -> Cascade:
    """The gain, noise figure and input intercept of ``stages`` in order. Noise by Friis's
    formula, F = F1 + (F2 − 1)/G1 + (F3 − 1)/(G1·G2) + …; the intercept by summing each active
    stage's, referred to the input, in milliwatts: 1/IIP3 = Σ G_before / IIP3_i.

    Parameters
    ----------
    stages
        The stages, in order.

    Returns
    -------
    Cascade
        The cascade's gain, noise figure and intercept.
    """
    found = tuple(stages)
    if not found:
        raise RFError("A cascade needs at least one stage.")
    total_f = 0.0
    inverse_ip3 = 0.0  # 1/mW
    gain = 1.0  # linear gain in front of the stage
    for i, s in enumerate(found):
        f = 10 ** (s.noise_figure_db / 10)
        total_f += f if i == 0 else (f - 1) / gain
        if s.iip3_dbm is not None:
            inverse_ip3 += gain / dbm_to_mw(s.iip3_dbm)
        gain *= 10 ** (s.gain_db / 10)
    gain_db = sum(s.gain_db for s in found)
    iip3 = _round(-10 * math.log10(inverse_ip3)) if inverse_ip3 else None
    return Cascade(found, _round(gain_db), _round(10 * math.log10(total_f)), iip3)


def sfdr_db(*, iip3_dbm: float, noise_floor_dbm: float) -> float:
    """Spurious-free dynamic range: the range of input levels from the noise floor to where
    third-order products reach it, ⅔·(IIP3 − noise floor). Both are input-referred, in the
    same bandwidth. An RF over fiber link is usually limited by it.

    Parameters
    ----------
    iip3_dbm
        The input third-order intercept.
    noise_floor_dbm
        The input-referred noise floor.

    Returns
    -------
    float
        The dynamic range, in dB.
    """
    if iip3_dbm <= noise_floor_dbm:
        raise RFError("The intercept must be above the noise floor.")
    return _round(2 / 3 * (iip3_dbm - noise_floor_dbm))


def sinr_db(*, signal_dbm: float, noise_dbm: float,
            interference_dbm: Iterable[float] = ()) -> float:  # fmt: skip
    """Signal to interference plus noise: the signal over the sum, in milliwatts, of the noise
    and every interferer. With no interferers it is the SNR.

    Parameters
    ----------
    signal_dbm
        The signal.
    noise_dbm
        The noise.
    interference_dbm
        Each interferer.

    Returns
    -------
    float
        The SINR, in dB.
    """
    total_mw = sum(dbm_to_mw(p) for p in [noise_dbm, *interference_dbm])
    return _round(signal_dbm - _dbm(total_mw))
