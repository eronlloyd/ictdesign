"""Optical signal-to-noise ratio (OSNR) along a chain of amplified spans.

Every optical amplifier adds amplified spontaneous emission (ASE). At an amplifier's input the
signal, per channel, meets noise of about ``NF · h·ν · B`` (NF its noise figure, h·ν the photon
energy, B the reference bandwidth), so the OSNR one amplifier leaves is

    OSNR = P_in − NF − 10·log10(h·ν·B / 1 mW)            (dB, P_in in dBm per channel)

which is the familiar ``58 + P_in − NF`` at 1550 nm in 0.1 nm (12.5 GHz). Noise from a chain
adds in linear terms: ``1/OSNR_total = Σ 1/OSNR_i`` (with a transmitter's own OSNR, when given,
as one more term). Each ``Stage`` is a span loss followed by an amplifier; by default the
amplifier's gain makes up that loss, so the channel power returns to the launch level.

>>> stages = [Stage(22, Amplifier(5.5))] * 4
>>> r = link_osnr(1.0, stages)
>>> round(r.osnr_db, 1)
25.4
>>> round(ase_reference_dbm(1550), 2)
-57.95
>>> r = check("400zr", 1.0, stages)
>>> r.passes, round(r.margin_db, 1)
(False, -0.6)
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .._compat import keywords
from ..errors import ICTDesignError
from ..precision import at_least, fmt, within
from .interfaces import Interface, interface

_PLANCK = 6.62607015e-34  # J·s
LIGHT = 299_792_458.0  # m/s
_REFERENCE_BANDWIDTH_GHZ = 12.5  # 0.1 nm at 1550 nm, the usual OSNR reference


class OsnrError(ICTDesignError):
    """A stage or chain that cannot be worked out."""


@dataclass(frozen=True, slots=True)
class Amplifier:
    """An optical amplifier: its noise figure, and its gain (None: make up the span loss before
    it). ``max_output_dbm`` is its total output power limit, if known."""

    nf_db: float
    gain_db: float | None = None
    max_output_dbm: float | None = None
    name: str = ""

    def __post_init__(self):
        if not 3.0 <= self.nf_db <= 20.0:  # 3 dB is the quantum limit for a high-gain amplifier
            raise OsnrError(f"A noise figure of {self.nf_db:g} dB is outside 3 to 20 dB.")


@dataclass(frozen=True, slots=True)
class Stage:
    """``loss_db`` of span (fiber, connections, any passive parts) and the amplifier after it."""

    loss_db: float
    amplifier: Amplifier

    def __post_init__(self):
        if self.loss_db < 0:
            raise OsnrError("A span loss cannot be negative.")


@dataclass(frozen=True, slots=True)
class StageResult:
    """One amplifier's stage of an OSNR cascade: the power per channel at its input and output,
    its own OSNR, and the OSNR so far."""

    input_dbm: float  # per channel, at the amplifier's input
    output_dbm: float  # per channel, at its output
    osnr_db: float  # this amplifier's own contribution
    cumulative_osnr_db: float


@dataclass(frozen=True, slots=True)
class OsnrResult:
    """The OSNR of an amplified link: the launch power per channel, a result for each
    amplifier, the OSNR at the end, and the wavelength and reference bandwidth it is given in."""

    launch_dbm: float
    stages: tuple[StageResult, ...]
    osnr_db: float
    wavelength_nm: float
    bandwidth_ghz: float


@dataclass(frozen=True, slots=True)
class OsnrCheck:
    """An OSNR result against an interface's requirement, and the margin left."""

    interface: Interface
    result: OsnrResult
    required_db: float
    margin_db: float

    @property
    def passes(self) -> bool:
        return at_least(self.margin_db, 0.0)


def ase_reference_dbm(wavelength_nm: float = 1550.0,
                      bandwidth_ghz: float = _REFERENCE_BANDWIDTH_GHZ) -> float:  # fmt: skip
    """10·log10(h·ν·B / 1 mW): the noise one photon per second per hertz of reference band
    carries, the constant in the OSNR equation.

    Parameters
    ----------
    wavelength_nm
        The wavelength.
    bandwidth_ghz
        The reference bandwidth.

    Returns
    -------
    float
        The constant, in dBm.
    """
    nu = LIGHT / (wavelength_nm * 1e-9)
    return 10 * math.log10(_PLANCK * nu * bandwidth_ghz * 1e9 / 1e-3)


def per_channel_dbm(total_dbm: float, channels: int) -> float:
    """The power per channel when ``channels`` share ``total_dbm`` equally.

    Parameters
    ----------
    total_dbm
        The total power.
    channels
        How many channels share it.

    Returns
    -------
    float
        The power per channel, in dBm.
    """
    if channels < 1:
        raise OsnrError("Give at least one channel.")
    return total_dbm - 10 * math.log10(channels)


def _add(osnr_dbs) -> float:
    inv = sum(10 ** (-o / 10) for o in osnr_dbs)
    return math.inf if inv == 0 else -10 * math.log10(inv)


@keywords("wavelength_nm", "bandwidth_ghz", "transmitter_osnr_db", "channels")
def link_osnr(
    launch_dbm: float,
    stages: Sequence[Stage],
    *,
    wavelength_nm: float = 1550.0,
    bandwidth_ghz: float = _REFERENCE_BANDWIDTH_GHZ,
    transmitter_osnr_db: float | None = None,
    channels: int = 1,
) -> OsnrResult:
    """The OSNR after a chain of ``stages``, launching ``launch_dbm`` per channel. With
    ``channels``, an amplifier's ``max_output_dbm`` is checked against their total.

    Parameters
    ----------
    launch_dbm
        The launch power per channel.
    stages
        The chain's stages, in order.
    wavelength_nm
        The wavelength.
    bandwidth_ghz
        The reference bandwidth.
    transmitter_osnr_db
        The transmitter's own OSNR.
    channels
        How many channels share the amplifiers.

    Returns
    -------
    OsnrResult
        The result.
    """
    stages = list(stages)
    if not stages:
        raise OsnrError("Give at least one amplified stage.")
    ref = ase_reference_dbm(wavelength_nm, bandwidth_ghz)
    terms = [] if transmitter_osnr_db is None else [transmitter_osnr_db]
    power = launch_dbm
    out = []
    for s in stages:
        a = s.amplifier
        p_in = power - s.loss_db
        gain = s.loss_db if a.gain_db is None else a.gain_db
        p_out = p_in + gain
        if a.max_output_dbm is not None:
            total = p_out + 10 * math.log10(channels)
            if not within(total, a.max_output_dbm):
                raise OsnrError(f"{a.name or 'An amplifier'} would put out {fmt(total, 'dbm')}, "
                                f"over its {a.max_output_dbm:g} dBm limit.")  # fmt: skip
        own = p_in - a.nf_db - ref
        terms.append(own)
        out.append(StageResult(p_in, p_out, own, _add(terms)))
        power = p_out
    return OsnrResult(launch_dbm, tuple(out), _add(terms), wavelength_nm, bandwidth_ghz)


@keywords("margin_db")
def check(
    iface: str | Interface,
    launch_dbm: float,
    stages: Sequence[Stage],
    *,
    margin_db: float = 0.0,
    **kwargs: Any,
) -> OsnrCheck:
    """Whether the chain's OSNR meets an amplified interface's requirement plus ``margin_db``
    (for aging, nonlinear effects and filtering, which this does not model).

    Parameters
    ----------
    iface
        The interface, or its slug.
    launch_dbm
        The launch power per channel.
    stages
        The chain's stages, in order.
    margin_db
        The margin over the requirement.
    **kwargs
        Arguments of ``link_osnr``; the wavelength defaults to the interface's.

    Returns
    -------
    OsnrCheck
        The result.
    """
    i = iface if isinstance(iface, Interface) else interface(iface)
    if i.osnr_db is None:
        raise OsnrError(f"{i.name} has no required OSNR: it is not an amplified interface.")
    kwargs.setdefault("wavelength_nm", sum(i.nm) / 2)
    r = link_osnr(launch_dbm, stages, **kwargs)
    return OsnrCheck(i, r, i.osnr_db + margin_db, r.osnr_db - i.osnr_db - margin_db)
