"""Optical component grades and limits, from ``data/components.toml``.

* Connector **attenuation grades** (IEC 61753-1 / IEC 61755): the most a randomly mated
  connection may lose, on average and for 97 % of connections.
* Connector **return loss grades**: the least return loss a mated connection may have.
* **Splitter** limits (ITU-T G.671 branching components): insertion loss per path by split,
  with reflectance, directivity and uniformity; and the tighter limits G.671 sets for **PON
  splitters** (clause 6.6), 1 or 2 inputs to 64 outputs, by wavelength range and reach.
* **Loss allowances** per mated pair and per splice: the ANSI/TIA-568.3 maxima
  (``TIA_568_3_MAX_CONNECTION_DB``, ``TIA_568_3_MAX_SPLICE_DB``), which structured-cabling
  channels budget with, and the library's own planning values (``PLANNING_CONNECTION_DB``,
  ``PLANNING_SPLICE_DB``), which link and transceiver budgets use.

>>> grade("C").max_db, grade("C").mean_db
(0.5, 0.25)
>>> return_loss_grade("1").min_db
60
>>> s = splitter(32)
>>> s.max_il_db, s.uniformity_db
(18.6, 5.0)
>>> p = pon_splitter(32)
>>> p.il_db(1577), p.il_db(1650), p.il_db(1490, reach="extended")
((13.3, 17.5), (12.8, 18.1), (13.6, 17.1))
>>> p.reflectance_db, p.uniformity_db(1310)
(-55.0, 1.8)
>>> round(combined_return_loss_db([45, 45]), 2)
41.99
>>> TIA_568_3_MAX_CONNECTION_DB, PLANNING_CONNECTION_DB
(0.75, 0.5)
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from typing import Literal

from ..data import by_slug, rows
from ..errors import ICTDesignError

_SPLITTER_REFLECTANCE_DB = -40.0  # G.671 clause 6.5: maximum, for every split
_SPLITTER_DIRECTIVITY_DB = 50.0  # minimum
_SPLITTER_UNIFORMITY_DB_PER_LOG2 = 1.0  # maximum uniformity is this × log2(outputs)
PON_SPLITTER_REFLECTANCE_DB = -55.0  # G.671 clause 6.6: maximum, for every split
_PON_SPLITTER_DIRECTIVITY_DB = 55.0  # minimum
# G.671 clause 6.6 wavelength ranges, nm: WR1 and WR2 share the 1310 nm window; WR2 takes the
# 1550 nm window up to 1660 nm, for a maintenance wavelength.
_PON_WR1_NM = ((1260, 1360), (1480, 1625))
_PON_WR2_NM = ((1260, 1360), (1480, 1660))
Reach = Literal["normal", "extended"]


class ComponentError(ICTDesignError):
    """An unknown grade or split."""


@dataclass(frozen=True, slots=True)
class AttenuationGrade:
    """An IEC 61753-1 connector attenuation grade: its letter, single-mode or multimode, the most
    the mean may be and the most at least 97 % of connections may lose, and its source."""

    grade: str
    mode: Literal["single", "multi"]
    mean_db: float  # the most the mean may be
    max_db: float  # the most at least 97 % of connections may lose
    source: str


@dataclass(frozen=True, slots=True)
class ReturnLossGrade:
    """An IEC 61753-1 return loss grade: its number, mode, the least return loss mated (and
    unmated), and its source."""

    grade: str
    mode: str
    min_db: float
    source: str
    unmated_min_db: float = 0.0

    @property
    def reflectance_db(self) -> float:
        """The same limit as a reflectance: the most a mated connection may reflect."""
        return -self.min_db


@dataclass(frozen=True, slots=True)
class Splitter:
    """A passive optical splitter: its inputs and outputs, the least and most insertion loss of
    a path, and its source."""

    inputs: int
    outputs: int
    min_il_db: float
    max_il_db: float
    source: str

    @property
    def slug(self) -> str:
        return f"{self.inputs}x{self.outputs}"

    @property
    def uniformity_db(self) -> float:
        """The most the loss may differ between output paths."""
        return _SPLITTER_UNIFORMITY_DB_PER_LOG2 * math.log2(self.outputs)

    @property
    def reflectance_db(self) -> float:
        return _SPLITTER_REFLECTANCE_DB

    @property
    def directivity_db(self) -> float:
        return _SPLITTER_DIRECTIVITY_DB

    @property
    def ideal_loss_db(self) -> float:
        """The loss of an even split with no excess loss, from any input to one output:
        10·log10(outputs)."""
        return 10 * math.log10(self.outputs)


@dataclass(frozen=True, slots=True)
class PonSplitter:
    """G.671 clause 6.6 limits for a PON splitter: insertion loss per path and uniformity by
    reach (``normal``, ``extended``) and wavelength range, with its PDL."""

    inputs: int
    outputs: int
    il: dict  # reach -> range ("wr1", "wr2") -> (min, max) dB
    uniformity: dict  # reach -> range -> max dB
    pdl_max_db: float
    source: str

    @property
    def slug(self) -> str:
        return f"{self.inputs}x{self.outputs}"

    @property
    def reflectance_db(self) -> float:
        return PON_SPLITTER_REFLECTANCE_DB

    @property
    def directivity_db(self) -> float:
        return _PON_SPLITTER_DIRECTIVITY_DB

    @property
    def ideal_loss_db(self) -> float:
        """The loss of an even split with no excess loss: 10·log10(outputs)."""
        return 10 * math.log10(self.outputs)

    def il_db(self, wavelength_nm: float, *, reach: Reach = "normal") -> tuple[float, float]:
        """The (minimum, maximum) insertion loss per path at ``wavelength_nm``: WR1's limits
        inside WR1, WR2's above 1625 nm."""
        return self.il[_reach(reach)][_range(wavelength_nm)]

    def uniformity_db(self, wavelength_nm: float, *, reach: Reach = "normal") -> float:
        """The most the loss may differ between output paths at ``wavelength_nm``."""
        return self.uniformity[_reach(reach)][_range(wavelength_nm)]


def _reach(reach: str) -> str:
    if reach not in ("normal", "extended"):
        raise ComponentError(f"“{reach}” is not a reach (use normal or extended).")
    return reach


def _range(nm: float) -> str:
    if any(lo <= nm <= hi for lo, hi in _PON_WR1_NM):
        return "wr1"
    if any(lo <= nm <= hi for lo, hi in _PON_WR2_NM):
        return "wr2"
    raise ComponentError(f"G.671 sets no PON splitter limits at {nm:g} nm (it covers 1260 to "
                         "1360 nm and 1480 to 1660 nm).")  # fmt: skip


@cache
def _grades() -> dict[str, AttenuationGrade]:
    return {r["slug"].lower(): AttenuationGrade(r["slug"], r["mode"], r["mean_db"], r["max_db"],
                                                r["source"])
            for r in rows("components", "attenuation_grade")}  # fmt: skip


@cache
def _rl_grades() -> dict[str, ReturnLossGrade]:
    return {r["slug"].lower(): ReturnLossGrade(r["slug"], r["mode"], r["min_db"], r["source"],
                                               r.get("unmated_min_db", 0.0))
            for r in rows("components", "return_loss_grade")}  # fmt: skip


@cache
def _splitters() -> dict[tuple[int, int], Splitter]:
    return {(r["inputs"], r["outputs"]): Splitter(r["inputs"], r["outputs"], r["min_il_db"],
                                                  r["max_il_db"], r["source"])
            for r in rows("components", "splitter")}  # fmt: skip


def grade(name: str) -> AttenuationGrade:
    """An attenuation grade: B, C or D for single-mode, Bm or Cm for multimode.

    Parameters
    ----------
    name
        ``B``, ``C``, ``D``, ``Bm`` or ``Cm``.

    Returns
    -------
    AttenuationGrade
        The grade.

    Raises
    ------
    ComponentError
        The name is not a defined grade.
    """
    found = _grades().get(name.strip().lower())
    if found is None:
        known = ", ".join(g.grade for g in _grades().values())
        raise ComponentError(f"“{name}” is not a defined attenuation grade (use {known}).")
    return found


def grades(mode: str = "") -> tuple[AttenuationGrade, ...]:
    """The connector attenuation grades.

    Parameters
    ----------
    mode
        ``single`` or ``multi`` for one mode's grades; empty for all.

    Returns
    -------
    tuple of AttenuationGrade
    """
    return tuple(g for g in _grades().values() if not mode or g.mode == mode)


def return_loss_grade(name: str) -> ReturnLossGrade:
    """A return loss grade: 1 to 4 for single-mode, 2m for multimode.

    Parameters
    ----------
    name
        ``1`` to ``4``, or ``2m``.

    Returns
    -------
    ReturnLossGrade
        The grade.

    Raises
    ------
    ComponentError
        The name is not a defined grade.
    """
    found = _rl_grades().get(str(name).strip().lower())
    if found is None:
        known = ", ".join(g.grade for g in _rl_grades().values())
        raise ComponentError(f"“{name}” is not a defined return loss grade (use {known}).")
    return found


def splitter(outputs: int, inputs: int = 1) -> Splitter:
    """The G.671 limits for an ``inputs`` × ``outputs`` splitter.

    Parameters
    ----------
    outputs
        The outputs.
    inputs
        The inputs.

    Returns
    -------
    Splitter
        The limits.

    Raises
    ------
    ComponentError
        G.671 sets no limits for that splitter.
    """
    found = _splitters().get((inputs, outputs))
    if found is None:
        known = ", ".join(s.slug for s in _splitters().values())
        raise ComponentError(f"G.671 sets no limits for a {inputs}x{outputs} splitter "
                             f"(it covers {known}).")  # fmt: skip
    return found


def splitters() -> tuple[Splitter, ...]:
    """Every splitter G.671 clause 6.5 sets limits for.

    Returns
    -------
    tuple of Splitter
    """
    return tuple(_splitters().values())


@cache
def _pon_splitters() -> dict[tuple[int, int], PonSplitter]:
    out = {}
    for r in rows("components", "pon_splitter"):
        il = {reach: {wr: (float(lo), float(hi)) for wr, (lo, hi) in v.items()}
              for reach, v in r["il_db"].items()}  # fmt: skip
        uni = {reach: {wr: float(x) for wr, x in v.items()}
               for reach, v in r["uniformity_db"].items()}  # fmt: skip
        key = r["inputs"], r["outputs"]
        out[key] = PonSplitter(*key, il, uni, float(r["pdl_max_db"]), r["source"])
    return out


def pon_splitter(outputs: int, *, inputs: int = 1) -> PonSplitter:
    """The G.671 clause 6.6 limits for an ``inputs`` × ``outputs`` PON splitter."""
    found = _pon_splitters().get((inputs, outputs))
    if found is None:
        known = ", ".join(s.slug for s in _pon_splitters().values())
        raise ComponentError(f"G.671 sets no PON limits for a {inputs}x{outputs} splitter "
                             f"(it covers {known}); give its data sheet loss.")  # fmt: skip
    return found


def pon_splitters() -> tuple[PonSplitter, ...]:
    """Every PON splitter G.671 clause 6.6 sets limits for."""
    return tuple(_pon_splitters().values())


@cache
def _allowances() -> dict[str, dict]:
    return by_slug("components", "loss_allowance")


def loss_allowance(slug: str) -> tuple[float, float]:
    """The loss allowed per mated pair and per splice, dB: ``tia-568-3-max`` or ``planning``.

    Parameters
    ----------
    slug
        ``tia-568-3-max`` or ``planning``.

    Returns
    -------
    tuple[float, float]
        (per mated pair, per splice), in dB.

    Raises
    ------
    ComponentError
        The slug is not one of those.
    """
    found = _allowances().get(slug)
    if found is None:
        raise ComponentError(f"“{slug}” is not a loss allowance (use "
                             f"{', '.join(_allowances())}).")  # fmt: skip
    return found["connection_db"], found["splice_db"]


TIA_568_3_MAX_CONNECTION_DB, TIA_568_3_MAX_SPLICE_DB = loss_allowance("tia-568-3-max")
PLANNING_CONNECTION_DB, PLANNING_SPLICE_DB = loss_allowance("planning")


def combined_return_loss_db(return_losses_db: Iterable[float]) -> float:
    """The return loss of several reflections seen together, adding their powers and ignoring
    the loss between them (the worst case): ``-10·log10(Σ 10^(-RL/10))``.

    Parameters
    ----------
    return_losses_db
        Each reflection's return loss.

    Returns
    -------
    float
        The combined return loss, in dB.

    Raises
    ------
    ComponentError
        No return loss is given.
    """
    total = sum(10 ** (-rl / 10) for rl in return_losses_db)
    if total == 0:
        raise ComponentError("Give at least one return loss.")
    return -10 * math.log10(total)
