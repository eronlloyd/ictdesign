"""Wi-Fi channels and the first channel plan of a floor."""

import itertools
import math

import pytest

from ictdesign.cabling.devices import DeviceError
from ictdesign.network.wireless.wifi import AccessPoint, assign_channels, channels
from ictdesign.spaces.floor import Floor, Layout, rect


def _floor(n_x: int, n_y: int, pitch_mm: int = 12_000) -> Layout:
    lay = Layout(Floor("Level 1", rect(0, 0, pitch_mm * n_x, pitch_mm * n_y)))
    for i, (x, y) in enumerate(itertools.product(range(n_x), range(n_y)), 1):
        lay.devices.append(AccessPoint(f"AP-{i:02}", pitch_mm * (x + 0.5), pitch_mm * (y + 0.5),
                                       type="wifi6e-tri-band"))  # fmt: skip
    return lay


@pytest.mark.parametrize(
    ("band", "width_mhz", "numbers"),
    [
        ("2.4 GHz", 20, [1, 6, 11]),
        ("5 GHz", 80, [42, 58, 106, 122, 138, 155]),
        ("5 GHz", 160, [50, 114]),
        ("6 GHz", 160, [15, 47, 79, 111, 143, 175, 207]),
        ("6 GHz", 320, [31, 95, 159]),
        ("2.4 GHz", 40, []),
    ],
)
def test_channel_numbers(band, width_mhz, numbers):
    assert [c.number for c in channels(band, width_mhz)] == numbers


def test_channels_stay_in_the_band_and_apart():
    for band, width in itertools.product(("5 GHz", "6 GHz"), (20, 40, 80, 160)):
        found = channels(band, width, exclude=())
        for a, b in itertools.pairwise(found):
            assert a.edges_mhz[1] <= b.edges_mhz[0]
        assert all(c.segments for c in found)
    assert channels("5 GHz", 20, exclude=())[-1].edges_mhz == (5875.0, 5895.0)


def test_radar_channels_are_marked_and_left_out():
    assert [c.number for c in channels("5 GHz", 20) if not c.dfs] == [
        36, 40, 44, 48, 149, 153, 157, 161, 165]  # fmt: skip
    assert [c.number for c in channels("5 GHz", 80, dfs=False)] == [42, 155]


def test_one_channel_each_while_they_last():
    plan = assign_channels(_floor(3, 4), "5 GHz", 40)
    assert len(plan.used) == 12
    assert plan.reuse_m == {}
    assert plan.closest_m is None


def test_neighbors_never_share_when_there_is_a_choice():
    lay = _floor(4, 3)
    plan = assign_channels(lay, "5 GHz", 80)
    assert len(plan.used) == 6
    assert plan.closest_m > 12.0
    at = {d.tag: (d.x_mm, d.y_mm) for d in lay.devices}
    by_hand = min(math.dist(at[a], at[b]) for a, b in itertools.combinations(at, 2)
                  if plan.channels[a] == plan.channels[b]) / 1000  # fmt: skip
    assert plan.closest_m == pytest.approx(by_hand, abs=0.05)


def test_what_cannot_be_planned():
    with pytest.raises(DeviceError, match="wide"):
        channels("5 GHz", 30)
    with pytest.raises(DeviceError, match="not a Wi-Fi band"):
        channels("n48")
    with pytest.raises(DeviceError, match="no 160 MHz channels"):
        assign_channels(_floor(1, 1), "5 GHz", 160, dfs=False)
    lay = Layout(Floor("Level 1", rect(0, 0, 9000, 9000)))
    with pytest.raises(DeviceError, match="No access point"):
        assign_channels(lay, "5 GHz")
