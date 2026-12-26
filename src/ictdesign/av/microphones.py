"""Microphones for A/V rooms: microphone zones over the seats, the seats no microphone picks
up, and whether a sound reinforcement system has the gain it needs before feedback.

A ceiling microphone picks up a cone. At a seated talker's mouth its coverage angle gives a
circle, wider the higher the ceiling. A table, body or hand microphone picks up within its
reach. ``check`` finds the seats outside every pickup zone:

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14)
>>> seats = arrange(room)
>>> array = microphone("ceiling-array")
>>> pickup_radius_mm(PlacedMic("CM-1", (3000, 4000), array), room.ceiling_mm)
2142.2
>>> [str(p) for p in check(room, [PlacedMic("CM-1", (3000, 4000), array)], seats)]
... # doctest: +NORMALIZE_WHITESPACE
['error (mic-coverage): Conference 2.104: 3 seats (L6, R6, E1) outside every microphone
 zone. Add a microphone or move one closer.']
>>> pair = [PlacedMic("CM-1", (3000, 3000), array), PlacedMic("CM-2", (3000, 5500), array)]
>>> check(room, pair, seats)
[]

A system can raise a talker's voice only so far before the loudspeakers feed back into the
microphone. The potential acoustic gain (PAG) of a layout, from the distances between the
talker, the microphone, the nearest loudspeaker and the farthest listener, must exceed the
gain needed (NAG) to bring the talker to the farthest listener as if they stood at the
equivalent acoustic distance (EAD), with a 6 dB margin. A lectern gooseneck 0.3 m from the
talker, with the nearest loudspeaker 4 m from the microphone and 4.5 m from the talker, a
farthest listener 12 m away and an EAD of 2 m:

>>> round(pag_db(d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.3), 1), round(nag_db(d0_m=12, ead_m=2), 1)
(25.0, 15.6)
>>> check_gain("Lectern", d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.3, ead_m=2)
[]

A lavalier twice as far from the mouth gains 6 dB less, and four open microphones cost
another 6 dB:

>>> [str(p) for p in check_gain("Lectern", d0_m=12, d1_m=4, d2_m=4.5, ds_m=0.6, ead_m=2,
...                             nom=4)]  # doctest: +NORMALIZE_WHITESPACE
['error (feedback): Lectern: 12.98 dB of potential acoustic gain with 4 open microphones, under
 the 15.56 dB needed. Move the microphone closer to the talker, the loudspeakers farther from
 the microphone, or open fewer microphones.']

Every value is pending validation (#411).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from math import hypot, log10, radians, tan
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point, bounding_box
from ..precision import EPS, fmt
from .problems import Problem
from .rooms import Room
from .seating import SeatingPlan

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


__all__ = [
    "MicError",
    "Microphone",
    "PlacedMic",
    "check",
    "check_gain",
    "mic_plan",
    "microphone",
    "microphones",
    "nag_db",
    "pag_db",
    "pickup_radius_mm",
]

TABLE_MM = 750.0  # a table microphone's height above the floor, for drawing only


class MicError(ICTDesignError):
    """A microphone or layout the library cannot make sense of."""


@dataclass(frozen=True, slots=True)
class Microphone:
    """A microphone class: its ``mount`` (ceiling, table, body or hand), ``pattern``, and its
    pickup: ``coverage_deg`` for a ceiling microphone, ``reach_mm`` for the others."""

    slug: str
    name: str
    mount: str
    pattern: str
    coverage_deg: float | None
    reach_mm: float | None
    source: str


@cache
def _mics() -> dict[str, Microphone]:
    out = {}
    for r in data.rows("av_microphones", "microphone"):
        cov, reach = r.get("coverage_deg"), r.get("reach_mm")
        out[r["slug"]] = Microphone(
            r["slug"],
            r["name"],
            r["mount"],
            r["pattern"],
            float(cov) if cov is not None else None,
            float(reach) if reach is not None else None,
            r["source"],
        )
    return out


@cache
def _rule() -> dict:
    return data.rows("av_microphones", "rule")[0]


def microphones() -> list[Microphone]:
    """Every microphone class in ``data/av_microphones.toml``."""
    return list(_mics().values())


def microphone(slug: str) -> Microphone:
    """A microphone class by its slug, such as ``"ceiling-array"``."""
    try:
        return _mics()[slug]
    except KeyError:
        raise MicError(f"Unknown microphone “{slug}”; one of {', '.join(_mics())}.") from None


@dataclass(frozen=True, slots=True)
class PlacedMic:
    """A microphone in a room: its ``name``, ``position`` in plan (mm), class and, for a
    ceiling microphone, its ``height_mm`` (None: the room's ceiling)."""

    name: str
    position: Point
    mic: Microphone
    height_mm: float | None = None


def pickup_radius_mm(m: PlacedMic, ceiling_mm: float, *, talker_mm: float | None = None) -> float:
    """How far from the microphone, in plan, it picks up a seated talker: a ceiling
    microphone's cone at mouth height, or another microphone's reach."""
    if m.mic.coverage_deg is not None:
        drop = (m.height_mm if m.height_mm is not None else ceiling_mm) - (
            _rule()["talker_mm"] if talker_mm is None else talker_mm
        )
        if drop <= 0:
            raise MicError(f"{m.name}: a ceiling microphone hangs above the talkers.")
        return round(drop * tan(radians(m.mic.coverage_deg / 2)), 1)
    return float(m.mic.reach_mm or 0.0)


def check(room: Room, mics: Sequence[PlacedMic], seats: SeatingPlan) -> list[Problem]:
    """The seats of a seating plan outside every microphone's pickup zone."""
    out: list[Problem] = []
    zones = [(m, pickup_radius_mm(m, room.ceiling_mm)) for m in mics]
    missed = [
        s.label
        for s in seats.seats
        if not any(
            hypot(s.position[0] - m.position[0], s.position[1] - m.position[1]) <= r + EPS
            for m, r in zones
        )
    ]
    if missed:
        shown = ", ".join(missed[:3]) + ("..." if len(missed) > 3 else "")
        out.append(
            Problem(
                "mic-coverage",
                f"{room.name}: {len(missed)} seats ({shown}) outside every microphone zone. "
                "Add a microphone or move one closer.",
                refs=(room.name, *missed),
                source=zones[0][0].mic.source if zones else "",
            )
        )
    return out


def pag_db(*, d0_m: float, d1_m: float, d2_m: float, ds_m: float, nom: int = 1,
           fsm_db: float | None = None) -> float:  # fmt: skip
    """The potential acoustic gain, in dB: 20 log D1 − 20 log D2 + 20 log D0 − 20 log Ds
    − 10 log NOM − FSM, with D0 talker to farthest listener, D1 microphone to nearest
    loudspeaker, D2 talker to nearest loudspeaker, Ds talker to microphone, NOM the number of
    open microphones and FSM the feedback stability margin."""
    for name, d in (("d0_m", d0_m), ("d1_m", d1_m), ("d2_m", d2_m), ("ds_m", ds_m)):
        if d <= 0:
            raise MicError(f"Give {name} above zero.")
    if nom < 1:
        raise MicError("At least one microphone is open.")
    fsm = _rule()["fsm_db"] if fsm_db is None else fsm_db
    return (20 * log10(d1_m) - 20 * log10(d2_m) + 20 * log10(d0_m) - 20 * log10(ds_m)
            - 10 * log10(nom) - fsm)  # fmt: skip


def nag_db(*, d0_m: float, ead_m: float) -> float:
    """The needed acoustic gain, in dB: 20 log D0 − 20 log EAD, to bring a talker to the
    farthest listener (D0 away) as loud as at the equivalent acoustic distance."""
    if d0_m <= 0 or ead_m <= 0:
        raise MicError("Give distances above zero.")
    return 20 * log10(d0_m) - 20 * log10(ead_m)


def check_gain(name: str, *, d0_m: float, d1_m: float, d2_m: float, ds_m: float, ead_m: float,
               nom: int = 1) -> list[Problem]:  # fmt: skip
    """A feedback problem when the potential acoustic gain falls short of the gain needed."""
    pag = pag_db(d0_m=d0_m, d1_m=d1_m, d2_m=d2_m, ds_m=ds_m, nom=nom)
    nag = nag_db(d0_m=d0_m, ead_m=ead_m)
    if pag >= nag - EPS:
        return []
    mics = "1 open microphone" if nom == 1 else f"{nom} open microphones"
    return [
        Problem(
            "feedback",
            f"{name}: {fmt(pag, 'db')} of potential acoustic gain with {mics}, under the "
            f"{fmt(nag, 'db')} needed. Move the microphone closer to the talker, the loudspeakers "
            "farther from the microphone, or open fewer microphones.",
            refs=(name,),
            source=_rule()["source"],
        )
    ]


COVERED = "#1b64be"
MISSED = "#f18a59"


def mic_plan(room: Room, mics: Sequence[PlacedMic], seats: SeatingPlan) -> "Drawing":
    """The microphone zones in plan, as a fitted ``draw.Drawing`` in mm: the room's walls, each
    seat filled by whether a microphone picks it up, each microphone with its pickup circle and
    name, and a legend."""
    from ..draw import Circle, Drawing, Polygon, Rect, Text

    d = Drawing(units="mm", stroke=20, font=250, title=f"{room.name}: microphone zones")
    zones = [(m, pickup_radius_mm(m, room.ceiling_mm)) for m in mics]
    for m, r in zones:
        d.add(Circle(*m.position, r, stroke=COVERED, width=15, fill="#dbe9fb", dash=True,
                     layer="notes"))  # fmt: skip
    for s in seats.seats:
        hit = any(hypot(s.position[0] - m.position[0], s.position[1] - m.position[1]) <= r + EPS
                  for m, r in zones)  # fmt: skip
        d.add(Rect(s.position[0] - 225, s.position[1] - 225, 450, 450,
                   fill=COVERED if hit else MISSED, stroke="#0b0b0b", width=10))  # fmt: skip
        d.add(Text(*s.position, s.label, 130, color="#ffffff", valign="middle"))
    d.add(Polygon(tuple(room.outline), stroke="#0b0b0b", width=60, fill="none", layer="walls"))
    for m, _ in zones:
        d.add(Circle(*m.position, 120, stroke="#0b0b0b", width=20, fill="#ffffff"))
        d.add(Text(m.position[0], m.position[1] - 220, m.name, 180))
    x0 = bounding_box(room.outline)[0]
    y = (d.bounds() or (0, 0, 0, 0))[3] + 600
    found = check(room, mics, seats)
    missed = len(found[0].refs) - 1 if found else 0
    count = "1 microphone" if len(mics) == 1 else f"{len(mics)} microphones"
    d.add(Text(x0, y, f"{room.name} · {count} · {missed} of "
               f"{len(seats.seats)} seats outside every zone", 220, anchor="start"))  # fmt: skip
    for k, (fill, text) in enumerate(((COVERED, "Seat a microphone picks up"),
                                      (MISSED, "Seat outside every zone"))):  # fmt: skip
        lx = x0 + k * 4200
        d.add(Rect(lx, y + 350, 300, 300, fill=fill, stroke="#0b0b0b", width=10))
        d.add(Text(lx + 400, y + 600, text, 180, anchor="start"))
    d.add(Text(x0, y + 1150, "Dashed circle: each microphone's pickup at a seated talker's "
               "mouth.", 180, anchor="start"))  # fmt: skip
    return d.fit(400)
