"""Devices in an A/V room: room scheduling panels, control panels, wall backboxes and floor
boxes, as the room plan and the elevation of a wall draw them.

A ``Device`` names its ``kind`` (a slug from ``kinds``, read from ``data/av_devices.toml``) and
where it is: a wall device by its ``wall`` number and ``offset_mm`` along the wall from its
start, at a mounting height (``top_mm``, the device's top above the floor, the kind's default
when None); a floor box by its plan ``position``. A scheduling panel sits outside the room,
beside its door, so it names the wall and ``outside=True``:

>>> panel = Device("SP-1", "scheduler", wall=3, offset_mm=1500, outside=True)
>>> panel.top, panel.kind_info.symbol
(1220.0, 'SP')
>>> box = Device("FB-1", "floor-box", position=(3000, 2250))
>>> box.kind_info.mount
'floor'

``check`` finds what is wrong with a room's devices: a wall device on a wall the room doesn't
have or off its ends, a floor box outside the room, and the operable part of a panel above the
high forward reach (``reach``, an error) or below the low one:

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Conf 101", rect(0, 0, 6000, 4500))
>>> high = Device("CP-1", "control", wall=1, offset_mm=500, top_mm=1500)
>>> [p.kind for p in check(room, [panel, box, high])]
['reach']

Every value from practice or a standard is pending validation (#411).
"""

from collections.abc import Sequence
from dataclasses import dataclass, fields
from functools import cache

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point, inside
from .problems import Problem
from .rooms import Room

__all__ = ["Device", "DeviceError", "DeviceKind", "check", "kind", "kinds"]

# The high and low forward reach to an operable part (2010 ADA Standards 308.2.1, ICC
# A117.1-2017 308.2.1): 48 in and 15 in. Pending validation (#411).
REACH_HIGH_MM = 1220.0
REACH_LOW_MM = 380.0
_REACH_SOURCE = "2010 ADA Standards 308.2.1 (ICC A117.1-2017 308.2.1); needs validation (#411)"


class DeviceError(ICTDesignError):
    """A device the library cannot place."""


@dataclass(frozen=True, slots=True)
class DeviceKind:
    """A kind of device from ``data/av_devices.toml``."""

    slug: str
    name: str
    mount: str
    width_mm: float
    depth_mm: float
    height_mm: float
    top_mm: float
    symbol: str
    source: str


@cache
def _kinds() -> dict[str, DeviceKind]:
    names = [f.name for f in fields(DeviceKind)]
    return {
        r["slug"]: DeviceKind(**{n: r[n] for n in names}) for r in data.rows("av_devices", "device")
    }


def kinds() -> list[DeviceKind]:
    """Every kind of device, in file order."""
    return list(_kinds().values())


def kind(slug: str) -> DeviceKind:
    """A kind of device by its slug."""
    try:
        return _kinds()[slug]
    except KeyError:
        raise DeviceError(f"Unknown device kind “{slug}”; one of {', '.join(_kinds())}.") from None


@dataclass(frozen=True, slots=True)
class Device:
    """A device in a room: its ``name`` (its tag), ``kind`` slug, and either the ``wall`` it
    is on with its center ``offset_mm`` along the wall from the wall's start and its ``top_mm``
    (None: the kind's default), on the room side or ``outside``, or its plan ``position``."""

    name: str
    kind: str
    wall: int | None = None
    offset_mm: float = 0.0
    top_mm: float | None = None
    outside: bool = False
    position: Point | None = None

    def __post_init__(self):
        k = kind(self.kind)
        if k.mount == "wall" and self.wall is None:
            raise DeviceError(f"{self.name}: a {k.name.lower()} goes on a wall; give its wall.")
        if k.mount == "floor" and self.position is None:
            raise DeviceError(f"{self.name}: a {k.name.lower()} needs its plan position.")

    @property
    def kind_info(self) -> DeviceKind:
        return kind(self.kind)

    @property
    def top(self) -> float:
        """The device's top above the floor, mm."""
        return float(self.kind_info.top_mm if self.top_mm is None else self.top_mm)

    @property
    def bottom(self) -> float:
        return self.top - self.kind_info.height_mm


def check(room: Room, devices: Sequence[Device]) -> list[Problem]:
    """What is wrong with a room's devices: a wall device on a wall the room doesn't have or
    off its ends (``placement``), a floor box outside the room (``placement``), and a panel's
    top above the high forward reach or a device's bottom below the low one (``reach``)."""
    out: list[Problem] = []
    numbers = {w.number: w for w in room.walls}
    for dev in devices:
        k = dev.kind_info
        if k.mount == "floor":
            if dev.position is not None and not inside(dev.position, room.outline):
                out.append(Problem("placement", f"{room.name}: {dev.name} is outside the room.",
                                   refs=(room.name, dev.name), source=k.source))  # fmt: skip
            continue
        wall = numbers.get(dev.wall or 0)
        if wall is None:
            out.append(Problem("placement", f"{room.name}: {dev.name} is on wall {dev.wall}, "
                               "which the room doesn't have.", refs=(room.name, dev.name),
                               source=k.source))  # fmt: skip
            continue
        half = k.width_mm / 2
        if dev.offset_mm - half < 0 or dev.offset_mm + half > wall.length_mm:
            out.append(Problem("placement", f"{room.name}: {dev.name} runs off wall {dev.wall} "
                               f"({wall.length_mm:g} mm long).", refs=(room.name, dev.name),
                               source=k.source))  # fmt: skip
        if dev.kind in ("scheduler", "control") and dev.top > REACH_HIGH_MM:
            out.append(Problem("reach", f"{room.name}: the top of {dev.name} is {dev.top:g} mm "
                               f"above the floor, over the {REACH_HIGH_MM:g} mm high forward "
                               "reach.", refs=(room.name, dev.name),
                               source=_REACH_SOURCE))  # fmt: skip
        if dev.bottom < REACH_LOW_MM:
            out.append(Problem("reach", f"{room.name}: the bottom of {dev.name} is "
                               f"{dev.bottom:g} mm above the floor, under the "
                               f"{REACH_LOW_MM:g} mm low forward reach.",
                               refs=(room.name, dev.name), severity="warning",
                               source=_REACH_SOURCE))  # fmt: skip
    return out
