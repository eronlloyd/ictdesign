"""Whether an opening's hardware fits it, reaches accessible heights, and matches the plan: a
mortise lock on a door too thin for it, a pair with nothing to hold its inactive leaf, operable
hardware outside the accessible height band, a manual release outside its band, a leaf too
narrow for an accessible clear width, and a door whose scheduled size, leaves or hand differ from
the wall opening the plan draws. Limits come from ``[[fit_rule]]`` in
``data/security_hardware.toml``, every one marked ``needs_validation``.

The plan's ``spaces.walls.WallOpening`` says which end of the opening the hinges are at and
whether the door swings into or out of the room whose wall it is in; ``plan_handing`` turns that
into the hand seen from the door's outside. A door in the west wall of a room, hinged toward the
wall's end (north) and swinging into the room, is ``RHR`` from inside the room:

>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.walls import WallOpening, walls
>>> wall = walls(rect(0, 0, 6000, 4500))[3]
>>> door = WallOpening(4, 915, 2134, tag="104", hinge="end", swing="in")
>>> plan_handing(door, wall, outside="room"), plan_handing(door, wall, outside="other")
('RHR', 'LH')

``check`` compares the schedule's opening with it when given, naming the room the wall belongs
to, so it knows which side is the door's outside:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> o = Opening("104", width_mm=915, height_mm=2134, handing="RH", from_space="Corridor",
...             to_space="Office 104")
>>> s = HardwareSet("01", (Hardware("hinge", quantity=3),
...                        Hardware("mortise-lock", function="office", height_mm=1016)))
>>> [p.kind for p in check(o, s, plan=(door, wall, "Office 104"))]
['handing']
"""

from dataclasses import dataclass
from functools import cache
from typing import Literal

from ..data import LENGTH_MM, required, rows
from ..problems import Problem
from ..spaces.walls import Wall, WallOpening
from .doors import DoorError, HardwareSet, Opening, handing, other_side

__all__ = ["FitProblem", "limit_mm", "plan_handing", "check"]

_OPERABLE = {"bored-lock", "mortise-lock", "electrified-lock", "exit-device", "push-pull"}


@dataclass(frozen=True, slots=True)
class FitProblem(Problem):
    """Hardware that doesn't fit its opening, or a schedule entry that disagrees with the plan;
    ``refs`` are the opening tag and set name, or the tag alone."""


@cache
def _limits() -> dict[str, tuple[float, str]]:
    return {r["slug"]: (required(r, "value", LENGTH_MM), r["source"])
            for r in rows("security_hardware", "fit_rule")}  # fmt: skip


def limit_mm(slug: str) -> float:
    """A fit limit in mm, by slug (``operable-max-height`` is 48 in, 1219.2 mm)."""
    try:
        return round(_limits()[slug][0], 3)
    except KeyError:
        raise DoorError(f"No fit rule {slug!r}; choose from {', '.join(_limits())}.") from None


def plan_handing(
    opening: WallOpening, wall: Wall, *, outside: Literal["room", "other"] = "room"
) -> str:
    """The hand of a door drawn in ``wall``, seen from its outside: the room the wall belongs to
    (``outside="room"``) or the space on the wall's other side (``"other"``)."""
    if opening.kind != "door" or opening.hinge is None or opening.swing is None:
        raise DoorError(f"{opening.label}: a door in the plan needs its hinge and swing.")
    if outside not in ("room", "other"):
        raise DoorError(f"outside must be 'room' or 'other', not {outside!r}.")
    (x1, y1), (x2, y2) = wall.start, wall.end
    ux, uy = x2 - x1, y2 - y1  # along the wall, start to end
    nx, ny = _outward(wall)
    rx, ry = -ny, nx  # the right hand of someone in the room facing out (y down the page)
    toward_end = ux * rx + uy * ry > 0
    hinge_right = toward_end if opening.hinge == "end" else not toward_end
    # From inside the room facing out, a door swinging into the room swings toward the viewer.
    seen = handing(
        "right" if hinge_right else "left", "toward" if opening.swing == "in" else "away"
    )
    return seen if outside == "room" else other_side(seen)


def _outward(wall: Wall) -> tuple[float, float]:
    return {"north": (0, -1), "south": (0, 1), "east": (1, 0), "west": (-1, 0)}[wall.side]


def check(
    opening: Opening,
    hardware: HardwareSet,
    *,
    plan: tuple[WallOpening, Wall, str] | None = None,
) -> list[FitProblem]:
    """What doesn't fit ``opening`` with its ``hardware`` set. ``plan`` is the wall opening the
    plan draws it as, its wall, and the name of the room that wall belongs to."""
    found: list[FitProblem] = []
    refs = (opening.tag, hardware.name)

    def add(kind, message, slug="", severity="error", where=refs):
        src = _limits()[slug][1] if slug else ""
        found.append(FitProblem(kind, f"Opening {opening.tag}: {message}", where, severity, src))

    cats = {h.category for h in hardware.items}
    least_mm = limit_mm("mortise-min-thickness")
    if "mortise-lock" in cats and opening.thickness_mm < least_mm - 0.5:
        add("thickness", f"a mortise lock needs a door {least_mm:g} mm thick or more; this one "
            f"is {opening.thickness_mm:g} mm.", "mortise-min-thickness")  # fmt: skip
    if opening.leaves == 2:
        devices = sum(h.quantity for h in hardware.locks)
        if devices < 2 and "flush-bolt" not in cats:
            add("pair", "a pair needs flush bolts or a device on its inactive leaf too.",
                severity="warning")  # fmt: skip
    leaf_mm = opening.width_mm / opening.leaves
    clear_mm = leaf_mm - limit_mm("clear-width-allowance")
    if clear_mm < limit_mm("min-clear-width") - 0.5:
        add("clear-width", f"a {leaf_mm:g} mm leaf gives about {clear_mm:.0f} mm clear; an "
            f"accessible door needs {limit_mm('min-clear-width'):g} mm.", "min-clear-width",
            "warning")  # fmt: skip

    lo, hi = limit_mm("operable-min-height"), limit_mm("operable-max-height")
    rlo, rhi = limit_mm("manual-release-min-height"), limit_mm("manual-release-max-height")
    for h in hardware.items:
        if h.height_mm is None:
            continue
        if h.category in _OPERABLE and not lo - 0.5 <= h.height_mm <= hi + 0.5:
            add("height", f"the {h.kind.name.lower()} is {h.height_mm:g} mm up; operable hardware "
                f"goes {lo:g} to {hi:g} mm above the floor.", "operable-max-height")  # fmt: skip
        if h.category == "manual-release" and not rlo - 0.5 <= h.height_mm <= rhi + 0.5:
            add("height", f"the manual release is {h.height_mm:g} mm up; it goes {rlo:g} to "
                f"{rhi:g} mm above the floor.", "manual-release-max-height")  # fmt: skip

    if plan is not None:
        drawn, wall, room = plan
        tag = (opening.tag,)
        if drawn.tag and drawn.tag != opening.tag:
            raise DoorError(f"The plan's opening is tagged {drawn.tag}, not {opening.tag}.")
        if abs(drawn.width_mm - opening.width_mm) > 0.5:
            add("plan-size", f"the schedule says {opening.width_mm:g} mm wide, the plan "
                f"{drawn.width_mm:g} mm.", where=tag)  # fmt: skip
        if drawn.leaves != opening.leaves:
            add("plan-size", f"the schedule says {opening.leaves} leaves, the plan "
                f"{drawn.leaves}.", where=tag)  # fmt: skip
        side: Literal["room", "other"]
        if room == opening.from_space:
            side = "room"
        elif room == opening.to_space:
            side = "other"
        else:
            raise DoorError(f"Opening {opening.tag} runs from {opening.from_space or '?'} to "
                            f"{opening.to_space or '?'}, not {room}.")  # fmt: skip
        drawn_hand = plan_handing(drawn, wall, outside=side)
        if drawn_hand != opening.handing:
            seen_from = opening.from_space or "its outside"
            add("handing", f"the schedule says {opening.handing}; the plan draws {drawn_hand} "
                f"(seen from {seen_from}).", where=tag)  # fmt: skip
    return found
