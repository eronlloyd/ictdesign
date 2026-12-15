import doctest

import pytest

from ictdesign.security import recording
from ictdesign.security.recording import (
    RAID,
    Recorder,
    RecordingError,
    Stream,
    check,
    total_mbps,
    total_tb,
)


def test_module_doctests():
    assert doctest.testmod(recording).failed == 0


def test_storage_scales_with_rate_hours_duty_and_retention():
    base = Stream("C", mbps=8.0, retention_days=10)
    assert base.gb_per_day == pytest.approx(8e6 / 8 * 86400 / 1e9)
    assert Stream("C", mbps=8.0, hours_per_day=12, retention_days=10).storage_tb == pytest.approx(
        base.storage_tb / 2
    )
    assert Stream("C", mbps=8.0, duty=0.5, retention_days=20).storage_tb == pytest.approx(
        base.storage_tb
    )


@pytest.mark.parametrize(
    "kwargs", [{"mbps": 0}, {"hours_per_day": 25}, {"duty": 0}, {"retention_days": 0}]
)
def test_bad_streams_are_refused(kwargs):
    with pytest.raises(RecordingError):
        Stream("C", **({"mbps": 4.0} | kwargs))


@pytest.mark.parametrize(
    ("raid", "disks", "usable"),
    [("raid0", 4, 32), ("raid1", 2, 8), ("raid5", 4, 24), ("raid6", 6, 32), ("raid10", 8, 32)],
)
def test_usable_capacity_by_raid_level(raid, disks, usable):
    assert Recorder("R", disks=disks, disk_tb=8, raid=raid).usable_tb == usable


@pytest.mark.parametrize(
    "kwargs",
    [{"raid": "raid7"}, {"raid": "raid6", "disks": 3}, {"raid": "raid10", "disks": 5},
     {"disk_tb": 0}, {"uplink_mbps": 0}],
)  # fmt: skip
def test_bad_recorders_are_refused(kwargs):
    with pytest.raises(RecordingError):
        Recorder("R", **({"disks": 4, "disk_tb": 8} | kwargs))
    assert set(RAID) == {"raid0", "raid1", "raid5", "raid6", "raid10"}


def test_check_passes_within_limits_and_names_bandwidth():
    nvr = Recorder("NVR", disks=6, disk_tb=16, raid="raid6", uplink_mbps=1000)
    few = [Stream(f"C{i}", mbps=4.0, retention_days=30) for i in range(10)]
    assert check(nvr, few) == []
    busy = [Stream(f"C{i}", mbps=12.0, duty=0.05, retention_days=7) for i in range(60)]
    (p,) = check(nvr, busy)
    assert p.kind == "bandwidth" and p.refs == ("NVR",)
    assert total_mbps(busy) == 720.0
    # The limits are the caller's to set.
    assert check(nvr, busy, max_link_pct=80) == []
    assert total_tb([]) == 0
