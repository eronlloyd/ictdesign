"""Intrusion detection: sensors on zones, zones in partitions, a control panel's capacity, the
entry and exit delays, and how much of a room the motion sensors cover.

A ``Sensor`` is one device of a kind in ``[[sensor]]`` of ``data/security_intrusion.toml``, at a
point of the plan (mm, y down the page) and facing a direction (degrees counter-clockwise from
east), for the motion and glass break sensors that cover an area. A ``Zone`` is a numbered
input of the panel with its sensors, the partition it arms with and its type; an entry/exit
zone has the delays that let someone in and out:

>>> office = Partition("Office", entry_delay_s=30, exit_delay_s=60)
>>> zones = [
...     Zone(1, "Front door", (Sensor("door-contact"),), "Office", kind="entry-exit"),
...     Zone(2, "Lobby motion", (Sensor("pir", at=(0, 0), facing_deg=-45),), "Office",
...          kind="interior"),
...     Zone(3, "Storefront glass", (Sensor("glass-break", at=(6000, 300)),), "Office"),
... ]
>>> panel = Panel("IDS-1", zones=8, partitions=2, aux_a=0.5)
>>> check(panel, zones, [office])
[]

``check`` finds zones over the panel's count, numbers used twice, zones in a partition the
panel doesn't have, entry and exit delays outside ANSI/SIA CP-01's limits, and sensors drawing
more than the panel's auxiliary power:

>>> short = Partition("Office", entry_delay_s=15, exit_delay_s=60)
>>> for p in check(Panel("IDS-1", zones=2, partitions=1, aux_a=0.5), zones, [short]):
...     print(p.kind, p.message)
zones IDS-1 has 2 zones; 3 are used.
delay Office: an entry delay of 15 s is outside 30 to 240 s.

``coverage`` samples a room on a grid and gives the share within reach of a motion sensor, in
its range and field of view, with the points left out; a room larger than one sensor covers
needs another:

>>> from ictdesign.spaces.floor import rect
>>> room = rect(0, 0, 8000, 6000)
>>> round(coverage(zones, room).covered_pct, 1)
100.0
>>> round(coverage(zones, rect(0, 0, 16000, 12000)).covered_pct, 1)
58.7

Every sensor range and delay limit is a planning value marked ``needs_validation``: take the
maker's listing and the panel's CP-01 settings.
"""

from dataclasses import KW_ONLY, dataclass, field
from functools import cache
from math import atan2, degrees, hypot

from ..data import rows
from ..geometry.plan import inside
from ..precision import EPS
from ..problems import Problem as BaseProblem
from .doors import DoorError

__all__ = [
    "ZONE_KINDS",
    "SensorKind",
    "Sensor",
    "Zone",
    "Partition",
    "Panel",
    "Problem",
    "Coverage",
    "sensor_kind",
    "check",
    "coverage",
]

ZONE_KINDS = ("entry-exit", "perimeter", "interior", "24-hour")

type Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class SensorKind:
    """A kind of intrusion sensor: the ``range_m`` and ``fov_deg`` it covers (0 for a contact)
    and the ``current_a`` it draws from the panel's auxiliary power."""

    slug: str
    name: str
    range_m: float
    fov_deg: float
    current_a: float
    source: str
    needs_validation: bool = False


@cache
def _kinds() -> dict[str, SensorKind]:
    keys = SensorKind.__slots__
    return {r["slug"]: SensorKind(**{k: v for k, v in r.items() if k in keys})
            for r in rows("security_intrusion", "sensor")}  # fmt: skip


def sensor_kind(slug: str) -> SensorKind:
    """An intrusion sensor kind by slug."""
    try:
        return _kinds()[slug]
    except KeyError:
        raise DoorError(f"No sensor kind {slug!r}; choose from {', '.join(_kinds())}.") from None


@cache
def _delays() -> dict[str, dict]:
    return {r["slug"]: r for r in rows("security_intrusion", "delay")}


@dataclass(frozen=True, slots=True)
class Sensor:
    """One sensor of a ``kind``, ``at`` a point of the plan (mm), facing ``facing_deg``."""

    kind: str
    _: KW_ONLY
    at: Point | None = None
    facing_deg: float = 0.0
    name: str = ""

    def __post_init__(self):
        sensor_kind(self.kind)

    @property
    def info(self) -> SensorKind:
        return sensor_kind(self.kind)

    def covers(self, point: Point) -> bool:
        """Whether ``point`` is in this sensor's range and field of view."""
        k = self.info
        if self.at is None or k.range_m <= 0:
            return False
        dx, dy = point[0] - self.at[0], point[1] - self.at[1]
        if hypot(dx, dy) > k.range_m * 1000:
            return False
        if k.fov_deg >= 360:
            return True
        bearing = degrees(atan2(-dy, dx))  # y down the page, angles counter-clockwise
        off = (bearing - self.facing_deg + 180) % 360 - 180
        return abs(off) <= k.fov_deg / 2


@dataclass(frozen=True, slots=True)
class Zone:
    """A numbered panel input: its ``name``, ``sensors``, the ``partition`` it arms with and
    its ``kind`` (entry-exit, perimeter, interior or 24-hour)."""

    number: int
    name: str
    sensors: tuple[Sensor, ...] = field(default_factory=tuple)
    partition: str = ""
    _: KW_ONLY
    kind: str = "perimeter"

    def __post_init__(self):
        object.__setattr__(self, "sensors", tuple(self.sensors))
        if self.number < 1:
            raise DoorError(f"Zone {self.name!r}: numbers start at 1.")
        if self.kind not in ZONE_KINDS:
            raise DoorError(f"Zone {self.number}: kind is one of {', '.join(ZONE_KINDS)}, "
                            f"not {self.kind!r}.")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Partition:
    """An area armed and disarmed on its own, with its entry and exit delays in seconds."""

    name: str
    entry_delay_s: float = 30.0
    exit_delay_s: float = 60.0


@dataclass(frozen=True, slots=True)
class Panel:
    """An intrusion control panel: the ``zones`` and ``partitions`` it supports (with its
    expanders) and the ``aux_a`` its auxiliary power output gives sensors."""

    name: str
    _: KW_ONLY
    zones: int
    partitions: int = 1
    aux_a: float = 0.0


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A panel, zone or partition that breaks a rule; ``refs`` name it, and ``source`` the row
    the rule rests on."""


def check(
    panel: Panel,
    zones: list[Zone] | tuple[Zone, ...],
    partitions: list[Partition] | tuple[Partition, ...] = (),
) -> list[Problem]:
    """What is wrong with ``zones`` and ``partitions`` on ``panel``."""
    found: list[Problem] = []
    if len(zones) > panel.zones:
        found.append(Problem("zones", f"{panel.name} has {panel.zones} zones; {len(zones)} are "
                             "used.", (panel.name,)))  # fmt: skip
    numbers = [z.number for z in zones]
    for n in sorted({n for n in numbers if numbers.count(n) > 1}):
        found.append(Problem("zone-number", f"Zone {n} is used {numbers.count(n)} times.", (n,)))
    names = [p.name for p in partitions]
    if len(partitions) > panel.partitions:
        found.append(Problem("partitions", f"{panel.name} has {panel.partitions} partitions; "
                             f"{len(partitions)} are used.", (panel.name,)))  # fmt: skip
    for z in zones:
        if partitions and z.partition not in names:
            found.append(Problem("partition", f"Zone {z.number} ({z.name}) arms with partition "
                                 f"{z.partition!r}, which isn't one of {', '.join(names)}.",
                                 (z.number,)))  # fmt: skip
    for p in partitions:
        for slug, value in (("entry", p.entry_delay_s), ("exit", p.exit_delay_s)):
            r = _delays()[slug]
            if not r["min_s"] <= value <= r["max_s"]:
                found.append(Problem("delay", f"{p.name}: an {slug} delay of {value:g} s is "
                                     f"outside {r['min_s']} to {r['max_s']} s.", (p.name, slug),
                                     "error", r["source"]))  # fmt: skip
    draw = round(sum(s.info.current_a for z in zones for s in z.sensors), 3)
    if draw > panel.aux_a + EPS:
        found.append(Problem("aux-power", f"{panel.name}: the sensors draw {draw:g} A; its "
                             f"auxiliary output gives {panel.aux_a:g} A. Add a power supply.",
                             (panel.name,)))  # fmt: skip
    return found


@dataclass(frozen=True, slots=True)
class Coverage:
    """The share of a room's sample points (``covered_pct``) within reach of a motion sensor,
    and the ``missed`` points."""

    covered_pct: float
    missed: tuple[Point, ...]
    step_mm: float


def coverage(
    zones: list[Zone] | tuple[Zone, ...],
    room: list[Point] | tuple[Point, ...],
    *,
    step_mm: float = 500.0,
    kinds: tuple[str, ...] = ("pir", "dual-tech"),
) -> Coverage:
    """How much of ``room`` (a polygon in mm) the zones' sensors of ``kinds`` (motion, by
    default) cover, sampled every ``step_mm``. Walls and furniture don't block a sensor here:
    check those by eye or with a coverage plan."""
    if step_mm <= 0:
        raise DoorError("step_mm must be above 0.")
    sensors = [s for z in zones for s in z.sensors if s.kind in kinds and s.at is not None]
    xs, ys = [p[0] for p in room], [p[1] for p in room]
    points: list[Point] = []
    y = min(ys) + step_mm / 2
    while y < max(ys):
        x = min(xs) + step_mm / 2
        while x < max(xs):
            if inside((x, y), room):
                points.append((x, y))
            x += step_mm
        y += step_mm
    if not points:
        return Coverage(0.0, (), step_mm)
    missed = tuple(p for p in points if not any(s.covers(p) for s in sensors))
    return Coverage(round(100 * (1 - len(missed) / len(points)), 1), missed, step_mm)
