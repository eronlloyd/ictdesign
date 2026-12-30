"""Egress and fire door rules for locked openings, from ``[[egress_rule]]`` in
``data/security_hardware.toml``: free egress, panic hardware, sensor release, delayed egress,
magnetic locks, stair re-entry and fire door latching, each citing its edition and clause (IBC
2021 and NFPA 80 2022 for now, every rule marked ``needs_validation``).

The rules need to know how an opening is used, which the door schedule doesn't say: whether it
is on a means of egress, the occupancy group and occupant load it serves, whether it is a stair
door, and whether the building has sprinklers. ``Use`` carries that:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> hall = Use(occupancy="A", occupant_load=120)
>>> door = Opening("110", width_mm=915, height_mm=2134, hardware_set="05")
>>> lever = HardwareSet("05", (Hardware("hinge", quantity=3),
...                            Hardware("bored-lock", function="classroom")))
>>> [(p.kind, p.source) for p in check(door, lever, hall)]
[('panic-hardware', 'IBC 2021 1010.2.9')]

A magnetic lock on an egress door released by a motion sensor needs a manual release and a fire
alarm release too:

>>> maglock = HardwareSet("06", (Hardware("hinge", quantity=3),
...                              Hardware("electromagnetic-lock", fail="safe"),
...                              Hardware("request-to-exit"), Hardware("power-supply")))
>>> [p.kind for p in check(door, maglock, Use(occupancy="B"))]
['sensor-release', 'sensor-release']
>>> rule("sensor-release").clause
'1010.2.11'

Every problem is an error unless the code offers exceptions a designer may claim, which are
warnings that name the exception to check.
"""

from dataclasses import dataclass
from functools import cache

from .._frozen import read_only
from ..data import rows
from ..problems import Problem as BaseProblem
from .doors import DoorError, HardwareSet, Opening, lock_function

__all__ = ["OCCUPANCIES", "Rule", "Use", "Problem", "rule", "rules", "check"]

OCCUPANCIES = ("A", "B", "E", "F", "H", "I", "M", "R", "S", "U")  # IBC 2021 chapter 3 groups
_DELAYED_OK = ("B", "F", "I", "M", "R", "S", "U")  # IBC 2021 1010.2.12; needs validation


@dataclass(frozen=True, slots=True)
class Rule:
    """An egress rule: the ``edition`` and ``clause`` it rests on and a summary in our words."""

    slug: str
    edition: str
    clause: str
    summary: str
    source: str
    needs_validation: bool = False

    @property
    def cite(self) -> str:
        return f"{self.edition} {self.clause}"


@cache
@read_only
def rules() -> dict[str, Rule]:
    """Every egress rule, by slug."""
    keys = Rule.__slots__
    return {r["slug"]: Rule(**{k: v for k, v in r.items() if k in keys})
            for r in rows("security_hardware", "egress_rule")}  # fmt: skip


def rule(slug: str) -> Rule:
    """An egress rule by slug."""
    try:
        return rules()[slug]
    except KeyError:
        raise DoorError(f"No egress rule {slug!r}; choose from {', '.join(rules())}.") from None


@dataclass(frozen=True, slots=True)
class Use:
    """How an opening is used: on a means of ``egress`` or not, the IBC ``occupancy`` group and
    ``occupant_load`` it serves, a ``stair`` door (locked from the stair side), and whether the
    building has automatic ``sprinklers`` or fire detection."""

    occupancy: str = "B"
    occupant_load: int = 0
    egress: bool = True
    stair: bool = False
    sprinklers: bool = True

    def __post_init__(self):
        if self.occupancy not in OCCUPANCIES:
            raise DoorError(f"occupancy must be one of {', '.join(OCCUPANCIES)}, "
                            f"not {self.occupancy!r}.")  # fmt: skip
        if self.occupant_load < 0:
            raise DoorError("occupant_load can't be negative.")


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A broken egress or fire door rule; ``refs`` are the opening tag and set name, and
    ``source`` the edition and clause."""


def check(opening: Opening, hardware: HardwareSet, use: Use = Use()) -> list[Problem]:
    """The egress and fire door rules ``opening``, with its ``hardware`` set, breaks in ``use``."""
    found: list[Problem] = []
    refs = (opening.tag, hardware.name)
    cats = {h.category for h in hardware.items}

    def add(slug, message, severity="error"):
        found.append(Problem(slug, f"Opening {opening.tag}: {message}", refs, severity,
                                   rule(slug).cite))  # fmt: skip

    if opening.fire_rated:
        latches = [h for h in hardware.locks if h.category != "electromagnetic-lock"]
        if "closer" not in cats and "operator" not in cats:
            add("fire-door-latching", f"a {opening.fire_rating_min} min fire door takes a closer.")
        if not latches:
            add("fire-door-latching", "a fire door takes an active latch (a lock or exit "
                "device); a magnetic lock alone doesn't latch it.")  # fmt: skip
        for h in hardware.items:
            if h.category == "electric-strike" and h.fail != "secure":
                add("fire-door-latching", "an electric strike on a fire door must be fail-secure, "
                    "so the door stays latched without power.")  # fmt: skip

    if not use.egress:
        return found

    for h in hardware.locks:
        if h.function and not lock_function(h.function).inside_free:
            add("free-egress", f"the {h.kind.name.lower()} ({h.function}) needs a key to leave; "
                "egress doors open without one. Check whether a code exception applies.",
                "warning")  # fmt: skip

    latching = [h for h in hardware.locks if h.category != "electromagnetic-lock"]
    needs_panic = use.occupancy == "H" or (use.occupancy in ("A", "E") and use.occupant_load >= 50)
    if needs_panic and any(h.category != "exit-device" for h in latching):
        add("panic-hardware", f"a door with a latch serving Group {use.occupancy} "
            f"({use.occupant_load} people) takes panic hardware (an exit device), or fire exit "
            "hardware on a fire door.")  # fmt: skip

    if "electromagnetic-lock" in cats:
        if "request-to-exit" in cats:
            if "manual-release" not in cats:
                add("sensor-release", "a sensor-released magnetic lock also needs a manual release "
                    "(push to exit) on the egress side.")  # fmt: skip
            if not hardware.fire_alarm_release:
                add("sensor-release", "a sensor-released lock must release on fire alarm or "
                    "sprinkler activation.")  # fmt: skip
        elif not latching and "delayed-egress" not in cats:
            add("electromagnetic-lock", "a magnetic lock needs a release: a sensor with a manual "
                "release, or door-mounted hardware that unlocks it.")  # fmt: skip
        for h in hardware.items:
            if h.category == "electromagnetic-lock" and h.fail == "secure":
                add("sensor-release", "a magnetic lock on an egress door must unlock on loss of "
                    "power (fail-safe).")  # fmt: skip

    if "delayed-egress" in cats:
        if use.occupancy not in _DELAYED_OK:
            add("delayed-egress", f"delayed egress isn't allowed in Group {use.occupancy}.")
        if not use.sprinklers:
            add("delayed-egress", "delayed egress needs a building with automatic sprinklers or "
                "fire detection.")  # fmt: skip
        if not hardware.fire_alarm_release:
            add("delayed-egress", "delayed egress must release on fire alarm or sprinkler "
                "activation.")  # fmt: skip

    if use.stair:
        for h in hardware.locks:
            if not h.function:
                continue
            outside = lock_function(h.function).outside
            unlocks = outside == "electric" and h.fail == "safe" and hardware.fire_alarm_release
            if outside != "free" and not unlocks:
                add("stair-reentry", f"a stair door locked from the stair side ({h.function}) "
                    "must unlock on fire alarm for re-entry: use a fail-safe electrified lock "
                    "released by the fire alarm, or check whether a code exception applies.",
                    "warning")  # fmt: skip
    return found
