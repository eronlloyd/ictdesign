"""The three phases of a rack: which phase each power supply's outlet loads, how even the
phases come out, and what each carries when the other feed fails (#925, step 4).

A rack PDU on a three-phase feed gives its outlets power between two *legs*: a phase and
neutral (a *wye* PDU: ``A``, ``B``, ``C``) or two phases (a *delta* PDU: ``AB``, ``BC``,
``CA``). The breaker acts on each line's current, so a rack under its feed's total power can
still trip one phase. ``balance`` works out the line currents:

>>> from ictdesign.power.circuits import Feed
>>> a = Feed("PDU-A", voltage_v=415, amperage_a=60, phase="three-phase")
>>> r = balance(a, [Outlet("GPU-1", 10000, ("A",)), Outlet("GPU-2", 10000, ("B",))])
>>> r.line_a, r.neutral_a, r.limit_a, r.passes
({'A': 41.74, 'B': 41.74, 'C': 0.0}, 41.74, 48.0, True)

A supply plugged between two phases adds to both lines, and three equal loads on the three
pairs draw √3 times one of them, not twice:

>>> d = Feed("PDU-A", voltage_v=208, amperage_a=60, phase="three-phase")
>>> even = [Outlet(f"S{i}", 4160, (leg,)) for i, leg in enumerate(DELTA)]
>>> balance(d, even[:1]).line_a, balance(d, even).line_a
({'A': 20.0, 'B': 20.0, 'C': 0.0}, {'A': 34.64, 'B': 34.64, 'C': 34.64})

``assign`` picks the legs, largest load first onto the emptiest leg, and ``failover`` checks
a rack fed twice: with both feeds up each carries half, and with one down the other carries
it all, on the legs its own cords are plugged into.

>>> loads = [Supply(f"GPU-{i}", 8000) for i in range(1, 4)]
>>> b = Feed("PDU-B", voltage_v=415, amperage_a=60, phase="three-phase", kind="redundant")
>>> f = failover(a, b, assign(loads, WYE))
>>> f.normal[0].line_a["A"], f.a_down.line_a["A"], f.passes
(16.69, 33.39, True)

Every supply is taken to have the feed's power factor and to draw evenly from its legs. A
supply with harmonic currents loads the neutral more than this says.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from ..precision import fmt, within
from ..problems import Problem
from .circuits import CircuitError, Feed

__all__ = ["WYE", "DELTA", "PhaseError", "Outlet", "Supply", "PhaseResult", "Failover",
           "balance", "check_banks", "assign", "failover"]  # fmt: skip

LINES = ("A", "B", "C")
WYE = ("A", "B", "C")
DELTA = ("AB", "BC", "CA")
_MAX_IMBALANCE_PCT = 10.0  # this library's advice; no code sets one for a rack PDU


class PhaseError(CircuitError):
    """A load or feed whose phases can't be worked out."""


@dataclass(frozen=True, slots=True)
class Outlet:
    """What one device draws from one PDU, and the ``legs`` it draws it from, evenly: one leg
    for one cord, three for a shelf or a device with a supply on each. ``bank`` names the
    PDU's outlet group it is in, for ``check_banks``."""

    name: str
    draw_w: float
    legs: tuple[str, ...]
    bank: str = ""

    def __post_init__(self):
        if self.draw_w < 0:
            raise PhaseError(f"{self.name}: a draw can't be negative.")
        if not self.legs or not (set(self.legs) <= set(WYE) or set(self.legs) <= set(DELTA)):
            raise PhaseError(f"{self.name}: legs are {', '.join(WYE)} on a wye PDU or "
                             f"{', '.join(DELTA)} on a delta one, not mixed.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Supply:
    """A device fed from both PDUs: its whole draw, and its legs on each (``legs_b`` is
    ``legs_a`` when left out)."""

    name: str
    draw_w: float
    legs_a: tuple[str, ...] = ()
    legs_b: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PhaseResult:
    """One PDU's phases: the draw on each leg, each line's current and the neutral's, the most
    a line may carry, and any problems."""

    feed: Feed
    leg_w: dict[str, float]
    line_a: dict[str, float]
    neutral_a: float  # 0 on a delta PDU, which has none
    limit_a: float
    imbalance_pct: float  # the line farthest from the mean, as a share of the mean
    problems: tuple[Problem, ...]

    @property
    def load_w(self) -> float:
        """The PDU's whole load."""
        return sum(self.leg_w.values())

    @property
    def passes(self) -> bool:
        """Whether nothing is an error; an uneven rack is only a warning."""
        return not any(p.is_error for p in self.problems)


@dataclass(frozen=True, slots=True)
class Failover:
    """A rack fed twice: ``normal``, feeds A and B sharing the load; ``a_down``, what B then
    carries; and ``b_down``, what A then carries."""

    normal: tuple[PhaseResult, PhaseResult]
    a_down: PhaseResult
    b_down: PhaseResult

    @property
    def problems(self) -> tuple[Problem, ...]:
        """Every state's problems, each named once."""
        found = (*self.normal[0].problems, *self.normal[1].problems, *self.a_down.problems,
                 *self.b_down.problems)  # fmt: skip
        return tuple(dict.fromkeys(found))

    @property
    def passes(self) -> bool:
        """Whether every state carries its load."""
        return not any(p.is_error for p in self.problems)


def _lines(amps: dict[str, float], delta: bool) -> tuple[dict[str, float], float]:
    """The three line currents and the neutral's, from the legs' (as phasors 120° apart)."""

    def between(x: float, y: float) -> float:
        return math.sqrt(x * x + y * y + x * y)

    if delta:
        ab, bc, ca = (amps[k] for k in DELTA)
        return {"A": between(ab, ca), "B": between(ab, bc), "C": between(bc, ca)}, 0.0
    a, b, c = (amps[k] for k in WYE)
    return dict(amps), math.sqrt(max(a * a + b * b + c * c - a * b - b * c - c * a, 0.0))


def balance(feed: Feed, outlets: Sequence[Outlet], *,
            max_imbalance_pct: float = _MAX_IMBALANCE_PCT) -> PhaseResult:  # fmt: skip
    """The line currents of the PDU on ``feed`` with ``outlets``.

    Parameters
    ----------
    feed
        The three-phase feed; its voltage is line to line.
    outlets
        What each device draws, and from which legs.
    max_imbalance_pct
        How far a line may be from the mean before it is worth moving a cord.

    Returns
    -------
    PhaseResult
        The currents, and problems of kind ``"phase over"`` (a line over the feed's share of
        its rating, an error) or ``"imbalance"`` (advice).

    Raises
    ------
    PhaseError
        The feed isn't three-phase, or the outlets mix wye and delta legs.
    """
    if not feed.three_phase:
        raise PhaseError(f"{feed.name} is single-phase: there are no phases to balance.")
    delta = any(leg in DELTA for o in outlets for leg in o.legs)
    legs = DELTA if delta else WYE
    if any(leg not in legs for o in outlets for leg in o.legs):
        raise PhaseError(f"{feed.name}: a PDU's outlets are all wye or all delta.")
    leg_w = dict.fromkeys(legs, 0.0)
    for o in outlets:
        for leg in o.legs:
            leg_w[leg] += o.draw_w / len(o.legs)
    leg_v = feed.voltage_v if delta else feed.voltage_v / math.sqrt(3)
    amps = {k: w / (leg_v * feed.power_factor) for k, w in leg_w.items()}
    line, neutral = _lines(amps, delta)
    limit = feed.amperage_a * feed.max_utilization_pct / 100
    mean = sum(line.values()) / 3
    off = max((abs(a - mean) for a in line.values()), default=0.0)
    imbalance = off / mean * 100 if mean else 0.0

    problems = [Problem("phase over",
                        f"{feed.name} phase {k} carries {fmt(a, 'current_a', places=1)}, over "
                        f"the {limit:g} A it may "
                        f"({feed.max_utilization_pct:g} % of {feed.amperage_a:g} A).",
                        (feed.name, k))
                for k, a in line.items() if not within(a, limit)]  # fmt: skip
    if not within(imbalance, max_imbalance_pct):
        most, least = max(line, key=line.__getitem__), min(line, key=line.__getitem__)
        problems.append(Problem("imbalance",
                                f"{feed.name} is {fmt(imbalance, 'share_pct', places=0)} out of "
                                f"balance: move load "
                                f"from phase {most} to phase {least}.",
                                (feed.name, most, least), "warning"))  # fmt: skip
    return PhaseResult(feed, {k: round(w, 1) for k, w in leg_w.items()},
                       {k: round(a, 2) for k, a in line.items()}, round(neutral, 2), limit,
                       round(imbalance, 1), tuple(problems))  # fmt: skip


def check_banks(feed: Feed, outlets: Sequence[Outlet], bank_a: float) -> list[Problem]:
    """Each bank of outlets against its own breaker, which is often smaller than the feed's.

    Parameters
    ----------
    feed
        The feed: a bank may carry the same share of its breaker as the feed does.
    outlets
        What each device draws, with its ``bank``. A bank is on one leg.
    bank_a
        The rating of each bank's breaker.

    Returns
    -------
    list[Problem]
        An error of kind ``"bank over"`` for each bank over its share, by name.

    Raises
    ------
    PhaseError
        An outlet names no bank, or a bank is on more than one leg.

    Examples
    --------
    >>> a = Feed("PDU-A", voltage_v=415, amperage_a=60, phase="three-phase")
    >>> two = [Outlet("GPU-1", 3000, ("A",), "A1"), Outlet("GPU-2", 3000, ("A",), "A1")]
    >>> print(check_banks(a, two, 20)[0].message)
    PDU-A bank A1 carries 25.0 A, over the 16 A it may (80 % of 20 A).
    """
    banks: dict[str, list[Outlet]] = {}
    for o in outlets:
        if not o.bank:
            raise PhaseError(f"{o.name} names no bank.")
        banks.setdefault(o.bank, []).append(o)
    limit = bank_a * feed.max_utilization_pct / 100
    out: list[Problem] = []
    for name, here in sorted(banks.items()):
        legs = {leg for o in here for leg in o.legs}
        if len(legs) > 1:
            raise PhaseError(f"Bank {name} is on one leg, not {', '.join(sorted(legs))}.")
        leg_v = feed.voltage_v if legs <= set(DELTA) else feed.voltage_v / math.sqrt(3)
        amps = sum(o.draw_w for o in here) / (leg_v * feed.power_factor)
        if not within(amps, limit):
            out.append(Problem("bank over", f"{feed.name} bank {name} carries "
                                            f"{fmt(amps, 'current_a', places=1)}, over "
                               f"the {limit:g} A it may ({feed.max_utilization_pct:g} % of "
                               f"{bank_a:g} A).", (feed.name, name)))  # fmt: skip
    return out


def assign(supplies: Sequence[Supply], legs: tuple[str, ...] = WYE, *,
           cords: int = 1) -> list[Supply]:  # fmt: skip
    """``supplies`` in the same order, each plugged into legs that even the phases out: the
    largest first, onto the emptiest legs, and into the same legs on both PDUs so a failover
    keeps the balance. A supply that already names its legs keeps them.

    Parameters
    ----------
    supplies
        The devices.
    legs
        ``WYE`` or ``DELTA``.
    cords
        How many legs each device uses on a PDU: 3 for one with a supply on each phase.

    Returns
    -------
    list[Supply]
        The devices with their legs.

    Raises
    ------
    PhaseError
        ``cords`` isn't 1 to 3.

    Examples
    --------
    >>> [s.legs_a for s in assign([Supply("a", 1000), Supply("b", 3000), Supply("c", 2000),
    ...                            Supply("d", 500)])]
    [('C',), ('A',), ('B',), ('C',)]
    """
    if not 1 <= cords <= len(legs):
        raise PhaseError(f"A device uses 1 to {len(legs)} legs, not {cords}.")
    total = dict.fromkeys(legs, 0.0)
    out = list(supplies)
    for s in out:
        for leg in s.legs_a:
            total[leg] = total.get(leg, 0.0) + s.draw_w / len(s.legs_a)
    order = sorted(range(len(out)), key=lambda i: (-out[i].draw_w, i))
    for i in order:
        s = out[i]
        if s.legs_a:
            continue
        chosen = tuple(sorted(sorted(legs, key=lambda k: (round(total[k], 6), legs.index(k)))
                              [:cords], key=legs.index))  # fmt: skip
        for leg in chosen:
            total[leg] += s.draw_w / cords
        out[i] = Supply(s.name, s.draw_w, chosen, s.legs_b or chosen)
    return out


def failover(a: Feed, b: Feed, supplies: Sequence[Supply], *,
             max_imbalance_pct: float = _MAX_IMBALANCE_PCT) -> Failover:  # fmt: skip
    """A rack's two PDUs with both feeds up and with either one down.

    Parameters
    ----------
    a, b
        The two feeds.
    supplies
        The devices, each with a supply or more on both PDUs.
    max_imbalance_pct
        As for ``balance``.

    Returns
    -------
    Failover
        The three states.

    Raises
    ------
    PhaseError
        A device has no legs (use ``assign``), or a feed isn't three-phase.
    """
    for s in supplies:
        if not s.legs_a:
            raise PhaseError(f"{s.name} has no legs: name them, or use assign().")

    def side(feed: Feed, legs: str, share: float) -> PhaseResult:
        outlets = [Outlet(s.name, s.draw_w * share,
                          s.legs_a if legs == "a" else s.legs_b or s.legs_a)
                   for s in supplies]  # fmt: skip
        return balance(feed, outlets, max_imbalance_pct=max_imbalance_pct)

    return Failover((side(a, "a", 0.5), side(b, "b", 0.5)), side(b, "b", 1.0),
                    side(a, "a", 1.0))  # fmt: skip
