"""Is a link healthy, and if not, what to check first: bit error rate, error correction and a
module's own readings (#925, step 5). Data from ``data/linkhealth.toml``.

**Bit errors.** A link is held to a bit error rate (BER). The fewer errors allowed, the longer
a clean test must run to prove it: ``clean_seconds`` gives how long a link must run with no
error to show, with 95 % confidence, that it meets the rate:

>>> clean = [clean_seconds(max_ber(rate), 400) for rate in ("infiniband", "factory")]
>>> round(clean[0], 1), round(clean[1] / 3600, 1)
(7.5, 2.1)

**Forward error correction.** Fast links run with errors all the time, and correct them. A
Reed-Solomon code fixes a codeword with up to ``corrects`` bad symbols and loses it with one
more, so the rate before correction decides whether any get through:

>>> rs = fec("rs-544")
>>> rs.corrects, [round(rs.codeword_loss(ber), 4) for ber in (0.01, 0.003, 0.001)]
(15, [1.0, 0.5449, 0.0002])

**Diagnosis.** ``diagnose`` takes what a switch reports and lists what it points to, the
cheapest check first:

>>> for p in diagnose(Reading(up=False, tx_mw=0.9, rx_mw=0.0001)):
...     print(p.message)
No light arrives. Check the far end sends, then the polarity, then the fiber.
>>> diagnose(Reading(up=True, tx_mw=0.9, rx_mw=0.5, ber=0))
[]

The readings point to a cause; they don't prove it. Change one thing at a time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import within
from ..problems import Problem

__all__ = ["LinkHealthError", "Fec", "Cause", "Reading", "fec", "fecs", "causes", "max_ber",
           "clean_seconds", "expected_errors", "diagnose"]  # fmt: skip


class LinkHealthError(ICTDesignError):
    """A rate, code or reading that can't be worked with."""


@dataclass(frozen=True, slots=True)
class Fec:
    """A Reed-Solomon forward error correction code: ``n`` symbols to a codeword, ``k`` of them
    data, each of ``symbol_bits``."""

    slug: str
    name: str
    n: int
    k: int
    symbol_bits: int
    used_for: str
    source: str = ""

    @property
    def corrects(self) -> int:
        """The most bad symbols in a codeword it can put right."""
        return (self.n - self.k) // 2

    @property
    def overhead_pct(self) -> float:
        """The extra bits sent for the correction, over the data's."""
        return round((self.n / self.k - 1) * 100, 2)

    def codeword_loss(self, ber: float) -> float:
        """The share of codewords that can't be put right at a bit error rate of ``ber``
        before correction, for errors that fall at random. Real errors come in bursts, so a
        real link loses more.

        Raises
        ------
        LinkHealthError
            ``ber`` isn't from 0 to 1.
        """
        _rate(ber, zero=True)
        if ber in (0, 1):
            return float(ber)
        p = -math.expm1(self.symbol_bits * math.log1p(-ber))
        if p >= 1:
            return 1.0
        logs = [math.log(math.comb(self.n, i)) + i * math.log(p) + (self.n - i) * math.log1p(-p)
                for i in range(self.corrects + 1, self.n + 1)]  # fmt: skip
        return min(math.fsum(math.exp(x) for x in logs), 1.0)


@dataclass(frozen=True, slots=True)
class Cause:
    """A cause of a link's trouble: the ``state`` it shows as (``"down"`` or ``"errors"``) and
    what to do about it."""

    slug: str
    state: str
    title: str
    action: str
    source: str = ""


@dataclass(frozen=True, slots=True)
class Reading:
    """What a switch and its module report about one end of a link; leave out what you don't
    have. ``ber`` is after error correction. ``optical`` is False for a copper cable, which
    has no light to read."""

    up: bool
    enabled: bool = True
    module_seen: bool = True
    tx_mw: float | None = None
    rx_mw: float | None = None
    ber: float | None = None
    case_c: float | None = None
    gbps: tuple[float, float] | None = None  # this end's and the far end's
    fec: tuple[str, str] | None = None  # this end's and the far end's
    optical: bool = True


@cache
@read_only
def fecs() -> dict[str, Fec]:
    """The forward error correction codes, by slug."""
    return {k: Fec(**r) for k, r in by_slug("linkhealth", "fec").items()}


def fec(slug: str) -> Fec:
    """The code ``slug``.

    Raises
    ------
    LinkHealthError
        There is no such code.
    """
    found = fecs().get(slug)
    if found is None:
        raise LinkHealthError(f"No FEC {slug!r} (use {', '.join(fecs())}).")
    return found


@cache
@read_only
def causes() -> dict[str, Cause]:
    """The causes of a link's trouble, by slug, the cheapest to check first."""
    return {k: Cause(**r) for k, r in by_slug("linkhealth", "cause").items()}


def max_ber(slug: str = "infiniband") -> float:
    """The bit error rate a link is held to: ``"infiniband"``, or ``"factory"``, what NVIDIA
    tests its cables to.

    Raises
    ------
    LinkHealthError
        There is no such rate.

    Examples
    --------
    >>> f"one error in {1 / max_ber():,.0f} bits"
    'one error in 1,000,000,000,000 bits'
    """
    found = by_slug("linkhealth", "ber").get(slug)
    if found is None:
        raise LinkHealthError(f"No bit error rate {slug!r}.")
    return found["max_ber"]


def _rate(ber: float, *, zero: bool = False) -> None:
    if not (0 <= ber <= 1 if zero else 0 < ber < 1):
        raise LinkHealthError(f"A bit error rate is a share of the bits sent, not {ber:g}.")


def expected_errors(ber: float, gbps: float, seconds: float) -> float:
    """The errors a link at ``gbps`` makes in ``seconds`` at a bit error rate of ``ber``.

    >>> round(expected_errors(max_ber(), 400, 60), 6)
    24.0
    """
    _rate(ber, zero=True)
    return ber * gbps * 1e9 * seconds


def clean_seconds(ber: float, gbps: float, *, confidence_pct: float = 95.0) -> float:
    """How long a link must run with no error to show it is better than ``ber``.

    Parameters
    ----------
    ber
        The bit error rate to prove.
    gbps
        The link's speed.
    confidence_pct
        How sure to be.

    Returns
    -------
    float
        The seconds: -ln(1 - confidence) errors' worth of bits.

    Raises
    ------
    LinkHealthError
        The rate, speed or confidence is out of range.
    """
    _rate(ber)
    if gbps <= 0 or not 0 < confidence_pct < 100:
        raise LinkHealthError("Give a speed above 0 and a confidence between 0 and 100 %.")
    return -math.log(1 - confidence_pct / 100) / (ber * gbps * 1e9)


def diagnose(reading: Reading, *, ber: float | None = None) -> list[Problem]:
    """What ``reading`` points to, in the order worth checking.

    Parameters
    ----------
    reading
        One end's reading.
    ber
        The bit error rate to hold the link to; the InfiniBand specification's by default.

    Returns
    -------
    list[Problem]
        Each cause (its slug is the problem's ``kind``) with what to do; empty for a healthy
        link. A link that is down with nothing else wrong gives every cause that the reading
        doesn't rule out.
    """
    r, limit = reading, {k: v["value"] for k, v in by_slug("linkhealth", "limit").items()}
    dark = limit["no-light-mw"]
    tx_dark = r.optical and r.tx_mw is not None and within(r.tx_mw, dark)
    rx_dark = r.optical and r.rx_mw is not None and within(r.rx_mw, dark)
    rx_low = (r.optical and r.rx_mw is not None and not rx_dark
              and r.rx_mw < limit["receive-low-mw"])  # fmt: skip
    errors = r.ber is not None and not within(r.ber, ber if ber is not None else max_ber(), 0)
    hot = r.case_c is not None and r.case_c > limit["case-hot-c"]
    found = {
        "admin-down": not r.enabled,
        "no-module": not r.module_seen,
        "speed": r.gbps is not None and r.gbps[0] != r.gbps[1],
        "fec": r.fec is not None and r.fec[0] != r.fec[1],
        "laser-off": tx_dark,
        "no-light": rx_dark,
        "dirty": rx_low or (errors and r.optical),
        "bend": errors,
        "hot": hot,
        "worn": errors,
    }
    if not r.up and not any(found.values()):
        # Down with no clue: everything the reading leaves open.
        found |= {"speed": r.gbps is None, "fec": r.fec is None, "no-module": True,
                  "laser-off": r.optical and r.tx_mw is None,
                  "no-light": r.optical and r.rx_mw is None, "worn": True}  # fmt: skip
    return [Problem(c.slug, f"{c.title}. {c.action}",
                    severity="error" if not r.up or errors else "warning", source=c.source)
            for c in causes().values() if found[c.slug]]  # fmt: skip
