"""Brackets of strut on a wall or a column: an arm, with or without a brace under it.

An arm carries what lies on it out from the wall, and the wall feels it as a weight and a pull on
the top bolt. ``analyze_bracket`` checks the arm and gives both:

>>> from ictdesign.supports.checks import Load
>>> b = Bracket("B1", arm_mm=600, z_mm=2700)
>>> r = analyze_bracket(b, [Load("arm", 60, 80, 530, "Tray")])
>>> r.problems
()
>>> for f in r.fixings:
...     print(f.name, f.down_kg, f.pull_kg)
top bolt 30.8 209.0
bottom bolt 30.8 0.0

A brace from under the arm back to the wall takes the bending out of it, for a longer or heavier
one:

>>> braced = Bracket("B2", arm_mm=900, z_mm=2700, brace_mm=700)
>>> r = analyze_bracket(braced, [Load("arm", 250, 80, 830, "Tray")])
>>> r.problems
()
>>> [(c.part, c.kind, c.used_pct) for c in r.checks if c.used_pct > 20]
[('arm', 'bending', 37.9), ('arm', 'sag', 29.4)]

Its own weight is in every load. A maker's own bracket has its maker's rating, by the width of the
tray on it: ``pathways.tray_supports`` has those. This is for one made of channel on site, or for
what isn't a tray. Not checked: what holds the bolts in the wall, which ``fixings`` gives the pull
and weight for, and the plate at the arm's end. The structural engineer chooses both.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..parts.assembly import Line, PartType
from ..precision import fmt, within
from ..problems import Problem
from .checks import NOT_CHECKED, Check, Load, _over, _same_beam
from .frames import _channel, _nut
from .strut import (
    G_N_PER_KG,
    Profile,
    SupportError,
    column_load_kg,
    hole_factor,
    lateral_factor,
    nut,
    profile,
    sag_ratio_default,
)

__all__ = ["Bracket", "BracketResult", "Fixing", "analyze_bracket"]

PLATE_MM = 90.0  # between the two bolts of an arm's plate, one over the other
_UNCHECKED = (
    "what holds the bolts in the wall or column",
    "the plate at the arm's end, and its weld",
    "the wall or column",
)


@dataclass(frozen=True, slots=True)
class Bracket:
    """An arm of channel ``arm_mm`` long, level, with its top at ``z_mm``. With ``brace_mm`` a
    brace meets its underside that far out, and the wall ``drop_mm`` lower: as far down as it is
    out when left at 0. ``on`` is what it is fixed to, a ``wall`` or a ``column``, by a plate with
    bolts ``plate_mm`` apart, one over the other. The brace is held to the arm by ``nuts`` channel
    nuts of a ``size``. ``braced`` says that what lies on the arm holds it sideways."""

    name: str
    arm_mm: float
    z_mm: float
    profile: str = "41x41-12ga"
    hole: str = "slotted"
    brace_mm: float = 0.0
    drop_mm: float = 0.0
    plate_mm: float = PLATE_MM
    on: str = "wall"
    braced: bool = False
    nuts: int = 2
    size: str = "1/2"
    kind: str = field(default="strut-bracket", init=False)

    def __post_init__(self) -> None:
        hole_factor(self.hole)
        nut(self.size, self.section.gauge)
        if self.on not in ("wall", "column"):
            raise SupportError(f"{self.name}: it is fixed to a wall or a column, not {self.on}.")
        if min(self.arm_mm, self.plate_mm) <= 0 or min(self.brace_mm, self.drop_mm) < 0:
            raise SupportError(f"{self.name}: give its arm and its plate a size.")
        if self.brace_mm > self.arm_mm:
            raise SupportError(f"{self.name}: its brace meets the arm past the arm's end.")
        if self.nuts < 1:
            raise SupportError(f"{self.name}: its brace needs at least one nut.")

    @property
    def section(self) -> Profile:
        """The channel of its arm and its brace."""
        return profile(self.profile)

    @property
    def length_mm(self) -> float:
        """The arm's cut length."""
        return self.arm_mm

    @property
    def underside_mm(self) -> float:
        """The height of the arm's underside."""
        return self.z_mm - self.section.height_mm

    @property
    def brace_drop_mm(self) -> float:
        """How far under the arm its brace meets the wall; 0 with no brace."""
        return (self.drop_mm or self.brace_mm) if self.brace_mm else 0.0

    @property
    def brace_length_mm(self) -> float:
        """The brace's length, from the arm's underside to the wall; 0 with no brace."""
        return math.hypot(self.brace_mm, self.brace_drop_mm)

    def parts(self) -> tuple[Line, ...]:
        """Its channel by length, the plate the arm is welded to, and its brace's fittings and
        bolts. What fixes it to the wall is not in it."""
        meters = (self.arm_mm + self.brace_length_mm) / 1000
        out = [Line(_channel(self), round(meters, 4)),
               Line(PartType("generic:strut-arm-plate", "Wall plate, welded to a strut arm",
                             "arm-plate", "accessory"), 1)]  # fmt: skip
        if self.brace_mm:
            out += [Line(PartType("generic:strut-angle-fitting", "Hinged angle fitting for strut",
                                  "angle-fitting", "accessory"), 2),
                    Line(_nut(self.size), 2 * self.nuts),
                    Line(PartType(f"generic:strut-bolt-{self.size.replace('/', '-')}",
                                  f"Hex bolt, {self.size} in", "strut-bolt", "hardware"),
                         2 * self.nuts)]  # fmt: skip
        return tuple(out)


@dataclass(frozen=True, slots=True)
class Fixing:
    """What one fixing in the wall holds: its height, the weight on it, and how hard it is pulled
    out. 0 for one that is pushed in."""

    name: str
    z_mm: float
    down_kg: float
    pull_kg: float


@dataclass(frozen=True, slots=True)
class BracketResult:
    """A bracket's loads worked out: every ``Check``, the ``Fixing``s in the wall, the problems and
    what was left ``unchecked``."""

    bracket: str
    checks: tuple[Check, ...]
    fixings: tuple[Fixing, ...]
    problems: tuple[Problem, ...]
    unchecked: tuple[str, ...] = (*NOT_CHECKED[:3], *_UNCHECKED)


def analyze_bracket(bracket: Bracket, loads: Iterable[Load], *,
                    sag_ratio: float | None = None) -> BracketResult:  # fmt: skip
    """The loads on a bracket, its own weight included, and what is over.

    Parameters
    ----------
    bracket
        The bracket.
    loads
        What lies on its arm, each a ``Load`` on ``arm``, measured from the wall.
    sag_ratio
        Twice how far the arm reaches past what holds it, over the most its end may sag; 240 when
        left out.

    Returns
    -------
    BracketResult
        The checks, what each fixing holds, and the problems.
    """
    b, s = bracket, bracket.section
    ratio = sag_ratio_default() if sag_ratio is None else sag_ratio
    if ratio <= 0:
        raise SupportError("The sag ratio must be more than 0.")
    points: list[tuple[float, float]] = []
    spreads = [(0.0, b.arm_mm, s.weight_kg_per_m / 1000 * G_N_PER_KG)]
    for ld in loads:
        end = ld.start_mm if ld.end_mm is None else ld.end_mm
        if ld.member != "arm":
            raise SupportError(f"{b.name}: a bracket has an arm to load, and no {ld.member}.")
        if ld.start_mm < 0 or not within(end, b.arm_mm):
            raise SupportError(f"{ld.name or 'A load'} is off the end of {b.name}'s arm.")
        if ld.end_mm is None:
            points.append((ld.start_mm, ld.kg * G_N_PER_KG))
        else:
            spreads.append((ld.start_mm, end, ld.kg * G_N_PER_KG / (end - ld.start_mm)))
    checks: list[Check] = []
    problems: list[Problem] = []
    if b.brace_mm:
        fixings = _on_a_brace(b, points, spreads, ratio, checks, problems)
    else:
        fixings = _alone(b, points, spreads, ratio, checks, problems)
    return BracketResult(b.name, tuple(checks), fixings, tuple(problems))


def _bending(b: Bracket, moment_nmm: float, free_mm: float, checks: list[Check],
             problems: list[Problem]) -> None:  # fmt: skip
    s = b.section
    share = hole_factor(b.hole)
    if not b.braced:
        try:
            share *= lateral_factor(s, free_mm)
        except SupportError as e:
            problems.append(Problem("unbraced", str(e), (b.name,), "error", s.source))
    _over(checks, problems, Check("arm", "bending", round(moment_nmm / 1000, 1),
                                  round(s.moment_n_m * share, 1), "N·m"),
          f"{b.name}: its arm's bending reaches", s.source)  # fmt: skip


def _sag(b: Bracket, sag_mm: float, limit_mm: float, ratio: float, checks: list[Check],
         problems: list[Problem]) -> None:  # fmt: skip
    c = Check("arm", "sag", round(sag_mm, 2), round(limit_mm, 3), "mm")
    checks.append(c)
    if not within(c.value, c.limit):
        problems.append(Problem(
            "sag", f"{b.name}: its arm sags {fmt(c.value, 'sag_mm', places=1)}, over the "
            f"{fmt(c.limit, 'sag_mm', places=1)} limit of span/{ratio:g}.", (b.name,), "warning",
            b.section.source))  # fmt: skip


def _alone(b: Bracket, points: list[tuple[float, float]],
           spreads: list[tuple[float, float, float]], ratio: float, checks: list[Check],
           problems: list[Problem]) -> tuple[Fixing, ...]:  # fmt: skip
    """An arm held at the wall alone, which takes all its bending there."""
    down = sum(n for _, n in points) + sum(q * (e - st) for st, e, q in spreads)
    moment = sum(n * at for at, n in points) + sum(q * (e**2 - st**2) / 2 for st, e, q in spreads)
    _bending(b, moment, b.arm_mm, checks, problems)
    # How far the end goes down for a load n at a: n a^2 (3 L - a) / 6 E I, added up along a spread.
    long = b.arm_mm
    bends = sum(n * at**2 * (3 * long - at) for at, n in points)
    bends += sum(q * (long * (e**3 - st**3) - (e**4 - st**4) / 4) for st, e, q in spreads)
    _sag(b, bends / (6 * b.section.modulus_mpa * b.section.inertia_mm4), 2 * long / ratio, ratio,
         checks, problems)  # fmt: skip
    each = round(down / 2 / G_N_PER_KG, 1)
    mid = b.z_mm - b.section.height_mm / 2
    return (Fixing("top bolt", round(mid + b.plate_mm / 2, 1), each,
                   round(moment / b.plate_mm / G_N_PER_KG, 1)),
            Fixing("bottom bolt", round(mid - b.plate_mm / 2, 1), each, 0.0))  # fmt: skip


def _on_a_brace(b: Bracket, points: list[tuple[float, float]],
                spreads: list[tuple[float, float, float]], ratio: float, checks: list[Check],
                problems: list[Problem]) -> tuple[Fixing, ...]:  # fmt: skip
    """An arm pinned at the wall, with its brace pushing up under it. The brace's push out along
    the arm is the pull on the wall."""
    s = b.section
    beam = _same_beam(b.arm_mm, s.modulus_mpa * s.inertia_mm4, (0.0, b.brace_mm), tuple(points),
                      tuple(spreads))  # fmt: skip
    past = b.arm_mm - b.brace_mm
    _bending(b, max(beam.moment_nmm), max(b.brace_mm, past), checks, problems)
    sags = [(max(abs(d) for x, d in zip(beam.x_mm, beam.sag_mm, strict=True)
                 if lo - 0.01 <= x <= hi + 0.01), times * (hi - lo) / ratio)
            for lo, hi, times in ((0.0, b.brace_mm, 1), (b.brace_mm, b.arm_mm, 2))
            if hi - lo > 1]  # fmt: skip
    _sag(b, *max(sags, key=lambda v: v[0] / v[1]), ratio, checks, problems)
    at_wall, up = beam.reactions_n
    out = up * b.brace_mm / b.brace_drop_mm
    weight = s.weight_kg_per_m * b.brace_length_mm / 1000
    push = math.hypot(up, out) / G_N_PER_KG + weight
    rated = nut(b.size, s.gauge)
    _over(checks, problems, Check("brace", "nut-slip", round(out / G_N_PER_KG, 1),
                                  round(rated.slip_kg * b.nuts, 1), "kg"),
          f"{b.name}: its brace's channel nuts hold", rated.source)  # fmt: skip
    try:
        most = round(column_load_kg(s, b.brace_length_mm) * hole_factor(b.hole), 1)
    except SupportError as e:
        problems.append(Problem("post-height", f"{b.name}: its brace: {e}", (b.name,), "error",
                                s.source))  # fmt: skip
    else:
        _over(checks, problems, Check("brace", "post", round(push, 1), most, "kg"),
              f"{b.name}: its brace holds", s.source)  # fmt: skip
    return (Fixing("arm", round(b.z_mm - s.height_mm / 2, 1), round(at_wall / G_N_PER_KG, 1),
                   round(out / G_N_PER_KG, 1)),
            Fixing("brace", round(b.underside_mm - b.brace_drop_mm, 1),
                   round(up / G_N_PER_KG + weight, 1), 0.0))  # fmt: skip
