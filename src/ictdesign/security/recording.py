"""Recording storage and network load for video surveillance: how much disk each camera's
stream fills over its retention, what a recorder's disks hold after RAID, and the bandwidth the
streams put on a link.

A ``Stream`` is a camera's recorded stream: its bit rate (from the camera's data sheet at the
resolution, frame rate and codec chosen), how many hours a day it is recorded and the share of
them it records (1 for continuous, less for motion recording), and how many days it is kept:

>>> s = Stream("C1", mbps=4.0, retention_days=30)
>>> s.gb_per_day, s.storage_tb
(43.2, 1.296)
>>> Stream("C2", mbps=4.0, duty=0.25, retention_days=30).storage_tb
0.324

A ``Recorder`` is its disks and RAID level; ``check`` compares the streams recorded on it with
what its disks hold, keeping ``headroom_pct`` free, and the streams on each uplink with its
speed:

>>> nvr = Recorder("NVR-1", disks=4, disk_tb=8, raid="raid5")
>>> nvr.usable_tb
24.0
>>> streams = [Stream(f"C{i}", mbps=6.0, retention_days=30) for i in range(1, 13)]
>>> round(total_tb(streams), 2), round(total_mbps(streams), 1)
(23.33, 72.0)
>>> (p,) = check(nvr, streams)
>>> p.kind, p.refs
('storage', ('NVR-1',))
>>> print(p.message.split("; ")[1])
its 4 disks hold 24 TB as raid5, 19.2 TB less 20 % headroom.

Power for each camera comes from its switch port: ``power.poe.budget`` works the switch's PoE
budget with each camera as a ``copper.poe.Port``.

The headroom and link load defaults are planning choices, not values from a standard: set them
per project.
"""

from collections.abc import Iterable, Sequence
from dataclasses import KW_ONLY, dataclass

from ..errors import ICTDesignError
from ..precision import within
from ..problems import Problem as BaseProblem

__all__ = [
    "RAID",
    "Problem",
    "Recorder",
    "RecordingError",
    "Stream",
    "check",
    "total_mbps",
    "total_tb",
]

# Disks given to redundancy, and the fewest disks, for each RAID level.
RAID: dict[str, tuple[str, int]] = {
    "raid0": ("none", 1),
    "raid1": ("half", 2),
    "raid5": ("one", 3),
    "raid6": ("two", 4),
    "raid10": ("half", 4),
}


class RecordingError(ICTDesignError):
    """A stream or recorder that cannot be."""


class Problem(BaseProblem):
    """A recorder or link that can't carry its streams: ``refs`` name the recorder or link."""


@dataclass(frozen=True, slots=True)
class Stream:
    """A camera's recorded stream: its ``camera`` name, bit rate ``mbps``, the ``hours_per_day``
    it is recorded, the share of them it records (``duty``: 1 continuous, less for motion) and
    the ``retention_days`` it is kept."""

    camera: str
    _: KW_ONLY
    mbps: float
    hours_per_day: float = 24.0
    duty: float = 1.0
    retention_days: float = 30.0

    def __post_init__(self):
        if self.mbps <= 0:
            raise RecordingError(f"{self.camera}: give a bit rate above zero.")
        if not 0 < self.hours_per_day <= 24:
            raise RecordingError(f"{self.camera}: hours_per_day must be above 0 and at most 24.")
        if not 0 < self.duty <= 1:
            raise RecordingError(f"{self.camera}: duty must be above 0 and at most 1.")
        if self.retention_days <= 0:
            raise RecordingError(f"{self.camera}: give a retention above zero days.")

    @property
    def gb_per_day(self) -> float:
        """What it records in a day, in GB (10⁹ bytes)."""
        return round(self.mbps * 1e6 / 8 * 3600 * self.hours_per_day * self.duty / 1e9, 6)

    @property
    def storage_tb(self) -> float:
        """What it fills over its retention, in TB (10¹² bytes)."""
        return round(self.gb_per_day * self.retention_days / 1000, 6)


def total_tb(streams: Iterable[Stream]) -> float:
    """The storage the streams fill over their retention, in TB."""
    return sum(s.storage_tb for s in streams)


def total_mbps(streams: Iterable[Stream]) -> float:
    """The streams' bit rate together, in Mb/s."""
    return sum(s.mbps for s in streams)


@dataclass(frozen=True, slots=True)
class Recorder:
    """A recorder (NVR or video server): its ``name``, its ``disks`` of ``disk_tb`` each, the
    ``raid`` level they are set in, and the ``uplink_mbps`` it receives its streams on."""

    name: str
    _: KW_ONLY
    disks: int
    disk_tb: float
    raid: str = "raid5"
    uplink_mbps: float = 1000.0

    def __post_init__(self):
        if self.raid not in RAID:
            raise RecordingError(f"{self.name}: raid must be one of {', '.join(RAID)}.")
        if self.disk_tb <= 0:
            raise RecordingError(f"{self.name}: give a disk size above zero.")
        fewest = RAID[self.raid][1]
        if self.disks < fewest or (self.raid in ("raid1", "raid10") and self.disks % 2):
            pair = " and an even number" if self.raid in ("raid1", "raid10") else ""
            raise RecordingError(f"{self.name}: {self.raid} needs {fewest} disks or more{pair}.")
        if self.uplink_mbps <= 0:
            raise RecordingError(f"{self.name}: give an uplink speed above zero.")

    @property
    def usable_tb(self) -> float:
        """What the disks hold after RAID, in TB."""
        spare = RAID[self.raid][0]
        data = {"none": self.disks, "half": self.disks // 2, "one": self.disks - 1,
                "two": self.disks - 2}[spare]  # fmt: skip
        return round(float(data * self.disk_tb), 6)


def check(
    recorder: Recorder,
    streams: Sequence[Stream],
    *,
    headroom_pct: float = 20.0,
    max_link_pct: float = 70.0,
) -> list[Problem]:
    """What the recorder can't carry: storage for the streams' retention past its usable
    capacity less ``headroom_pct``, and their bit rate past ``max_link_pct`` of its uplink."""
    streams = list(streams)
    found: list[Problem] = []
    need, have = total_tb(streams), recorder.usable_tb * (1 - headroom_pct / 100)
    if not within(need, have):
        found.append(Problem(
            "storage",
            f"{recorder.name}: the streams need {need:.2f} TB for their retention; its "
            f"{recorder.disks} disks hold {recorder.usable_tb:g} TB as {recorder.raid}, "
            f"{have:.3g} TB less {headroom_pct:g} % headroom.",
            (recorder.name,),
        ))  # fmt: skip
    load, limit = total_mbps(streams), recorder.uplink_mbps * max_link_pct / 100
    if not within(load, limit):
        found.append(Problem(
            "bandwidth",
            f"{recorder.name}: the streams send {load:.1f} Mb/s; its {recorder.uplink_mbps:g} "
            f"Mb/s uplink should carry at most {max_link_pct:g} % ({limit:.1f} Mb/s).",
            (recorder.name,),
        ))  # fmt: skip
    return found
