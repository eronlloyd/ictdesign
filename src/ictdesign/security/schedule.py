"""A project's door schedule: its openings and the hardware sets they take, and the checks that
the two agree.

A ``Schedule`` holds ``security.doors`` openings and hardware sets. Each opening names its set,
so one set serves many openings:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> office = HardwareSet("01", (
...     Hardware("hinge", quantity=3, grade=1, finish="652"),
...     Hardware("bored-lock", function="office", grade=2, finish="626"),
...     Hardware("stop"),
... ))
>>> stair = HardwareSet("02", (
...     Hardware("hinge", quantity=3, grade=1),
...     Hardware("exit-device", function="exit-only", grade=1),
...     Hardware("closer", grade=1),
... ))
>>> s = Schedule(
...     openings=(Opening("101", width_mm=915, height_mm=2134, hardware_set="01"),
...               Opening("102", width_mm=915, height_mm=2134, hardware_set="01"),
...               Opening("S1", width_mm=1067, height_mm=2134, fire_rating_min=90,
...                       hardware_set="02")),
...     sets=(office, stair),
... )
>>> [o.tag for o in s.openings_for("01")]
['101', '102']
>>> check(s)
[]

``check`` finds where the schedule and its sets disagree, and sets that are incomplete: an
opening with no set or a set that doesn't exist, a set no opening uses, one set on openings of
different fire ratings, too few hinges for a leaf's height, an electrified item with no power
supply or no way across the hinge edge, and items below the grade an owner's standard asks for:

>>> s.openings += (Opening("103", width_mm=915, height_mm=2438, hardware_set="01"),
...                Opening("104", width_mm=915, height_mm=2134, hardware_set="07"))
>>> for p in check(s, min_grade=1):
...     print(p.kind, p.refs)
hinges ('103', '01')
unknown-set ('104',)
grade ('01', 'bored-lock')

Every rule is a planning value marked ``needs_validation`` in its source.
"""

from collections import Counter
from dataclasses import dataclass
from functools import cache
from math import ceil

from ..data import LENGTH_MM, required, rows
from ..precision import EPS, within
from ..problems import Problem as BaseProblem
from .doors import DoorError, HardwareSet, Opening

__all__ = ["KINDS", "Schedule", "Problem", "hinges_for", "check"]

KINDS = (
    "duplicate-tag",
    "duplicate-set",
    "no-set",
    "unknown-set",
    "unused-set",
    "mixed-ratings",
    "hinges",
    "no-power-supply",
    "no-power-transfer",
    "grade",
)
_PRACTICE = "Door hardware practice (DHI guidance, by reference); needs validation"


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A problem with a door schedule: ``refs`` are opening tags and set names."""


@dataclass
class Schedule:
    """The openings of a project and the hardware sets they name."""

    openings: tuple[Opening, ...] = ()
    sets: tuple[HardwareSet, ...] = ()
    name: str = ""

    def __post_init__(self):
        self.openings = tuple(self.openings)
        self.sets = tuple(self.sets)

    def hardware_set(self, name: str) -> HardwareSet:
        """The set called ``name``."""
        for s in self.sets:
            if s.name == name:
                return s
        raise DoorError(f"No hardware set {name!r}; the schedule has {_names(self.sets)}.")

    def openings_for(self, name: str) -> tuple[Opening, ...]:
        """The openings that take the set called ``name``."""
        return tuple(o for o in self.openings if o.hardware_set == name)


def _names(sets) -> str:
    return ", ".join(s.name for s in sets) or "none"


@cache
def _hinge_rules() -> tuple[tuple[float, int, str], ...]:
    found = [
        (required(r, "max_height", LENGTH_MM), r["hinges"], r["source"])
        for r in rows("security_hardware", "hinge_rule")
    ]
    return tuple(sorted(found))


def hinges_for(height_mm: float) -> int:
    """How many hinges a leaf of ``height_mm`` takes: one for each 30 in of height or part of
    it, at least two."""
    for max_mm, hinges, _ in _hinge_rules():
        if within(height_mm, max_mm):
            return hinges
    return max(2, ceil(height_mm / LENGTH_MM["in"] / 30 - EPS))


def check(schedule: Schedule, *, min_grade: int | None = None) -> list[Problem]:
    """What is wrong with a schedule and its sets. ``min_grade`` (1 to 3) is the BHMA grade an
    owner's standard asks of every graded item; ``None`` checks no grade."""
    if min_grade is not None and min_grade not in (1, 2, 3):
        raise DoorError(f"min_grade must be 1, 2 or 3, not {min_grade}.")
    found: list[Problem] = []

    def add(kind, message, refs, severity="error", source=""):
        found.append(Problem(kind, message, tuple(refs), severity, source))

    for tag, n in Counter(o.tag for o in schedule.openings).items():
        if n > 1:
            add("duplicate-tag", f"Opening {tag} is in the schedule {n} times.", (tag,))
    for name, n in Counter(s.name for s in schedule.sets).items():
        if n > 1:
            add("duplicate-set", f"Hardware set {name} is defined {n} times.", (name,))

    sets = {s.name: s for s in schedule.sets}
    for o in schedule.openings:
        if not o.hardware_set:
            add("no-set", f"Opening {o.tag} names no hardware set.", (o.tag,), "warning")
            continue
        hs = sets.get(o.hardware_set)
        if hs is None:
            add("unknown-set", f"Opening {o.tag} takes set {o.hardware_set}, which the schedule "
                f"doesn't define (it has {_names(schedule.sets)}).", (o.tag,))  # fmt: skip
            continue
        hung = [h for h in hs.items if h.category == "hinge"]
        continuous = any(h.category == "continuous-hinge" for h in hs.items)
        if hung and not continuous:
            per_leaf = sum(h.quantity for h in hung) / o.leaves
            need = hinges_for(o.height_mm)
            if per_leaf < need:
                add("hinges", f"Opening {o.tag}: a {o.height_mm:g} mm leaf takes {need} hinges; "
                    f"set {hs.name} gives {per_leaf:g} a leaf.", (o.tag, hs.name),
                    source=_hinge_rules()[0][2] + "; needs validation")  # fmt: skip

    for hs in schedule.sets:
        used = schedule.openings_for(hs.name)
        if not used:
            add("unused-set", f"Hardware set {hs.name} is used by no opening.", (hs.name,),
                "warning")  # fmt: skip
        ratings = sorted({o.fire_rating_min for o in used})
        if len(ratings) > 1 and ratings[0] == 0:
            add("mixed-ratings", f"Set {hs.name} serves rated and unrated openings "
                f"({', '.join(f'{r} min' for r in ratings)}); give rated openings a set of "
                "their own, so every item on them can be listed.", (hs.name,), "warning",
                _PRACTICE)  # fmt: skip
        _check_power(hs, add)
        if min_grade is not None:
            for h in hs.ordered:
                if h.kind.graded and h.grade is not None and h.grade > min_grade:
                    add("grade", f"Set {hs.name}: the {h.kind.name.lower()} is grade "
                        f"{h.grade}; the standard asks for grade {min_grade} or better.",
                        (hs.name, h.category), source=h.kind.source)  # fmt: skip
    return found


def _check_power(hs: HardwareSet, add) -> None:
    """An electrified set needs a power supply, and an electrified item on the leaf needs a way
    for its wires across the hinge edge."""
    powered = [h for h in hs.items if h.kind.electrified and h.category != "power-supply"]
    if not powered:
        return
    cats = {h.category for h in hs.items}
    if "power-supply" not in cats and any(h.category in _NEEDS_POWER for h in powered):
        add("no-power-supply", f"Set {hs.name} has electrified hardware but no power supply.",
            (hs.name,), "warning", "Set completeness")  # fmt: skip
    on_leaf = [h.category for h in powered if h.category in _ON_LEAF]
    if on_leaf and "power-transfer" not in cats:
        add("no-power-transfer", f"Set {hs.name}: the {', '.join(on_leaf)} on the leaf needs a "
            "power transfer (electric hinge or power transfer device) across the hinge edge.",
            (hs.name,), source="Set completeness")  # fmt: skip


# Electrified items that draw power from a supply, and those mounted on the leaf (whose wires
# must cross the hinge edge). Strikes, magnetic locks and holders are on the frame or wall;
# door position switches and request-to-exit sensors are wired to the controller.
_NEEDS_POWER = {"electrified-lock", "electric-strike", "electromagnetic-lock", "operator",
                "magnetic-holder"}  # fmt: skip
_ON_LEAF = {"electrified-lock"}
