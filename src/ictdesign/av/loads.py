"""Amplifier loads for A/V rooms: constant-voltage (25, 70.7 and 100 V) and low-impedance
loudspeaker zones, the power and impedance each zone puts on its amplifier channel, the power
its cable loses, a zone schedule, and the checks that catch an overloaded amplifier.

On a constant-voltage line every loudspeaker has a transformer tapped at the power it draws at
the line's rated voltage, so a zone's load is the sum of its taps, and the impedance the
amplifier sees is the line voltage squared over that load. On a low-impedance zone the
loudspeakers connect straight to the channel, and in parallel their impedances fall:

>>> ceiling = Zone("Z1 Lobby", [Load(f"S{k}", tap_w=4) for k in range(1, 13)], line="70v",
...                amplifier="AMP-1", channel=1, cable="16 AWG Cu", length_m=60)
>>> zone_load_w(ceiling), round(zone_impedance_ohm(ceiling), 1), round(line_loss_db(ceiling), 2)
(48.0, 104.1, 0.13)
>>> stage = Zone("Z2 Stage", [Load("L", impedance_ohm=8), Load("R", impedance_ohm=8)],
...              line="low-z", amplifier="AMP-1", channel=2, cable="12 AWG Cu", length_m=15)
>>> zone_impedance_ohm(stage)
4.0

``check`` measures the zones against their amplifiers: taps over the channel's rating, or over
80 % of it (too little headroom), a low-impedance zone under the channel's least load, a line
the amplifier can't drive, and a cable that loses too much:

>>> amp = Amplifier("AMP-1", power_w=60, channels=2, min_impedance_ohm=4)
>>> check([ceiling, stage], [amp])
[]
>>> busy = Zone("Z3 Hall", [Load(f"H{k}", tap_w=8) for k in range(1, 9)], line="70v",
...             amplifier="AMP-1", channel=1)
>>> [str(p) for p in check([busy], [amp])]  # doctest: +NORMALIZE_WHITESPACE
['error (amp-overload): Z3 Hall: 64 W of taps on AMP-1 channel 1, over its 60 W rating.
 Move loudspeakers to another channel, lower their taps or use a larger amplifier.']

Every value is pending validation (#411).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from math import log10
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..power.conductors import Conductor, conductor, loop_ohm
from ..precision import EPS, fmt
from .problems import Problem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table


__all__ = [
    "Amplifier",
    "Line",
    "Load",
    "LoadError",
    "Zone",
    "check",
    "line",
    "line_loss_db",
    "lines",
    "zone_impedance_ohm",
    "zone_load_w",
    "zone_schedule",
]


class LoadError(ICTDesignError):
    """A zone, load or amplifier the library cannot make sense of."""


@dataclass(frozen=True, slots=True)
class Line:
    """A distribution line: its rated ``voltage_v`` (0 for low impedance)."""

    slug: str
    name: str
    voltage_v: float
    source: str


@cache
def _lines() -> dict[str, Line]:
    return {
        r["slug"]: Line(r["slug"], r["name"], float(r.get("voltage_v", 0.0)), r["source"])
        for r in data.rows("av_amplifiers", "line")
    }


@cache
def _rule() -> dict:
    return data.rows("av_amplifiers", "rule")[0]


def lines() -> list[Line]:
    """Every line in ``data/av_amplifiers.toml``: 25 V, 70.7 V, 100 V and low impedance."""
    return list(_lines().values())


def line(slug: str) -> Line:
    """A line by its slug: ``25v``, ``70v``, ``100v`` or ``low-z``."""
    try:
        return _lines()[slug]
    except KeyError:
        raise LoadError(f"Unknown line “{slug}”; one of {', '.join(_lines())}.") from None


@dataclass(frozen=True, slots=True)
class Load:
    """A loudspeaker on a zone: its ``name`` and its ``tap_w`` on a constant-voltage line, or
    its ``impedance_ohm`` on a low-impedance one."""

    name: str
    tap_w: float | None = None
    impedance_ohm: float | None = None

    def __post_init__(self):
        if (self.tap_w is None) == (self.impedance_ohm is None):
            raise LoadError(f"{self.name}: give a tap in watts or an impedance in ohms.")
        if (self.tap_w or self.impedance_ohm or 0) <= 0:
            raise LoadError(f"{self.name}: a tap or an impedance is above zero.")


@dataclass(frozen=True, slots=True)
class Amplifier:
    """An amplifier: its ``name``, the rated ``power_w`` of each of its ``channels``, the least
    impedance a channel drives on a low-impedance zone and the ``lines`` it can drive."""

    name: str
    power_w: float
    channels: int = 1
    min_impedance_ohm: float = 4.0
    lines: tuple[str, ...] = ("70v", "100v", "low-z")

    def __post_init__(self):
        if self.power_w <= 0 or self.channels < 1:
            raise LoadError(f"{self.name}: give a power above zero and one channel or more.")


@dataclass(frozen=True, slots=True)
class Zone:
    """A zone of loudspeakers on one amplifier channel: its ``name``, ``loads``, ``line``
    slug, the ``amplifier`` and ``channel`` (from 1) it is on, and its ``cable`` (a conductor,
    as ``power.conductors`` reads one) and ``length_m``, from the amplifier to the farthest
    loudspeaker. A zone without a cable has no line loss worked out."""

    name: str
    loads: tuple[Load, ...]
    line: str = "70v"
    amplifier: str = ""
    channel: int = 1
    cable: str | Conductor | None = None
    length_m: float = 0.0

    def __post_init__(self):
        object.__setattr__(self, "loads", tuple(self.loads))  # a list is fine too
        kind = line(self.line)
        for ld in self.loads:
            if kind.voltage_v and ld.tap_w is None:
                raise LoadError(f"{self.name}: {ld.name} needs a tap on a {kind.name}.")
            if not kind.voltage_v and ld.impedance_ohm is None:
                raise LoadError(f"{self.name}: {ld.name} needs an impedance on a low-Z zone.")


def zone_load_w(z: Zone) -> float:
    """A constant-voltage zone's load: the sum of its taps (0 for a low-impedance zone)."""
    return round(float(sum(ld.tap_w or 0.0 for ld in z.loads)), 3)


def zone_impedance_ohm(z: Zone) -> float:
    """The impedance the zone puts on its channel: the line voltage squared over the taps, or
    the loudspeakers' impedances in parallel."""
    if not z.loads:
        raise LoadError(f"{z.name}: a zone needs at least one loudspeaker.")
    v = line(z.line).voltage_v
    if v:
        return v**2 / zone_load_w(z)
    return 1 / sum(1 / (ld.impedance_ohm or 1.0) for ld in z.loads)


def line_loss_db(z: Zone) -> float:
    """The power the zone's cable loses on the way to its loudspeakers, in dB: the cable's
    loop resistance R in series with the zone's impedance Z, 20 log((Z + R) / Z). Worked to the
    farthest loudspeaker, so the worst case."""
    if z.cable is None or z.length_m <= 0:
        return 0.0
    c = z.cable if isinstance(z.cable, Conductor) else conductor(z.cable)
    r = loop_ohm(c, z.length_m)
    zz = zone_impedance_ohm(z)
    return 20 * log10((zz + r) / zz)


def check(zones: Sequence[Zone], amplifiers: Sequence[Amplifier]) -> list[Problem]:
    """What is wrong with the zones on their amplifiers: a zone on no amplifier or a channel
    it hasn't, a line the amplifier can't drive, taps over the channel's rating (an error) or
    over the headroom rule (a warning), a low-impedance zone under the channel's least load, two
    zones on one channel, and a cable that loses more than the rule allows."""
    rule = _rule()
    amps = {a.name: a for a in amplifiers}
    out: list[Problem] = []
    used: dict[tuple[str, int], str] = {}
    for z in zones:
        amp = amps.get(z.amplifier)
        if amp is None:
            out.append(
                Problem(
                    "amp-missing",
                    f"{z.name}: on no amplifier of the design ({z.amplifier or 'none given'}).",
                    refs=(z.name,),
                )
            )
            continue
        where = f"{amp.name} channel {z.channel}"
        if not 1 <= z.channel <= amp.channels:
            out.append(
                Problem(
                    "amp-channel",
                    f"{z.name}: {amp.name} has channels 1 to {amp.channels}, not {z.channel}.",
                    refs=(z.name, amp.name),
                )
            )
            continue
        if (amp.name, z.channel) in used:
            out.append(
                Problem(
                    "amp-channel",
                    f"{z.name}: {where} already drives {used[(amp.name, z.channel)]}.",
                    refs=(z.name, amp.name),
                )
            )
        used[(amp.name, z.channel)] = z.name
        kind = line(z.line)
        if z.line not in amp.lines:
            out.append(
                Problem(
                    "line-mismatch",
                    f"{z.name}: {amp.name} doesn't drive a {kind.name}.",
                    refs=(z.name, amp.name),
                    source=kind.source,
                )
            )
            continue
        if kind.voltage_v:
            load = zone_load_w(z)
            if load > amp.power_w + EPS:
                out.append(
                    Problem(
                        "amp-overload",
                        f"{z.name}: {load:g} W of taps on {where}, over its {amp.power_w:g} W "
                        "rating. Move loudspeakers to another channel, lower their taps or use a "
                        "larger amplifier.",
                        refs=(z.name, amp.name),
                        source=kind.source,
                    )
                )
            elif load > amp.power_w * rule["max_load_fraction"] + EPS:
                out.append(
                    Problem(
                        "amp-headroom",
                        f"{z.name}: {load:g} W of taps is {load / amp.power_w:.0%} of {where}'s "
                        f"{amp.power_w:g} W, over the {rule['max_load_fraction']:.0%} that leaves "
                        "headroom.",
                        refs=(z.name, amp.name),
                        severity="warning",
                        source=rule["source"],
                    )
                )
        else:
            zz = zone_impedance_ohm(z)
            if zz < amp.min_impedance_ohm - EPS:
                out.append(
                    Problem(
                        "low-z-load",
                        f"{z.name}: {len(z.loads)} loudspeakers in parallel are {zz:.2g} ohm, "
                        f"under the {amp.min_impedance_ohm:g} ohm {where} drives.",
                        refs=(z.name, amp.name),
                        source=kind.source,
                    )
                )
        loss = line_loss_db(z)
        if loss > rule["max_line_loss_db"] + EPS:
            out.append(
                Problem(
                    "line-loss",
                    f"{z.name}: its cable loses {fmt(loss, 'db')} over {z.length_m:g} m, over the "
                    f"{rule['max_line_loss_db']:g} dB the design allows. Use a larger conductor.",
                    refs=(z.name,),
                    severity="warning",
                    source=rule["source"],
                )
            )
    return out


def zone_schedule(zones: Sequence[Zone], amplifiers: Sequence[Amplifier]) -> "Table":
    """The zone schedule as a ``draw.sheets.Table``: each zone with its amplifier and channel,
    line, loudspeakers, taps or impedance, share of the channel's rating, cable and the power
    its cable loses."""
    from ..draw.sheets import Column, Table

    amps = {a.name: a for a in amplifiers}
    rows = []
    for z in zones:
        amp = amps.get(z.amplifier)
        kind = line(z.line)
        if kind.voltage_v:
            load = f"{zone_load_w(z):g} W"
            share = f"{zone_load_w(z) / amp.power_w:.0%}" if amp else ""
        else:
            load = f"{zone_impedance_ohm(z):.2g} Ω"
            share = ""
        cable = z.cable.text if isinstance(z.cable, Conductor) else (z.cable or "")
        rows.append(
            (
                z.name,
                f"{z.amplifier} ch {z.channel}",
                kind.name,
                f"{len(z.loads)}",
                load,
                f"{amp.power_w:g} W" if amp else "",
                share,
                str(cable),
                f"{z.length_m:g}" if z.length_m else "",
                f"{line_loss_db(z):.2f}",
            )
        )
    cols = [
        Column("Zone", 34),
        Column("Amplifier", 26),
        Column("Line", 28),
        Column("Speakers", 20, "end"),
        Column("Load", 18, "end"),
        Column("Channel", 18, "end"),
        Column("Share", 14, "end"),
        Column("Cable", 26),
        Column("Length", 16, "end", unit="m"),
        Column("Loss", 14, "end", unit="dB"),
    ]
    return Table("Loudspeaker zone schedule", cols, rows, size=3.2)
