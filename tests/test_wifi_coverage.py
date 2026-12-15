"""Coverage read from placed access points (#571 step 5)."""

import pytest

from ictdesign.cabling.devices import DeviceError
from ictdesign.draw import to_svg
from ictdesign.network.wireless.antennas import AntennaType
from ictdesign.network.wireless.coverage import CoverageError, Source, predict
from ictdesign.network.wireless.heatmap import heat_layer
from ictdesign.network.wireless.materials import Wall
from ictdesign.network.wireless.placement import PlacedAntenna
from ictdesign.network.wireless.wifi import AccessPoint, access_point_type, coverage
from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect


def _layout(*aps: AccessPoint) -> Layout:
    lay = Layout(Floor("Level 2", rect(0, 0, 30000, 15000)))
    lay.devices += list(aps)
    return lay


def test_each_access_point_serves_its_half():
    lay = _layout(AccessPoint("AP-1", 7500, 7500), AccessPoint("AP-2", 22500, 7500))
    c = coverage(lay, "5 GHz", cell_mm=2500)
    assert c.servers() == {"AP-1": 36, "AP-2": 36}
    assert c.at(1000, 1000).server == "AP-1" and c.at(29000, 1000).server == "AP-2"
    assert c.mhz == (5150 + 5895) / 2 and c.model.startswith("3GPP TR 38.901 InH")


def test_only_radios_in_the_band_radiate():
    lay = _layout(AccessPoint("AP-1", 7500, 7500, type="wifi6e-tri-band"),
                  AccessPoint("AP-2", 22500, 7500))  # fmt: skip
    assert coverage(lay, "6 GHz", cell_mm=2500).servers() == {"AP-1": 72}
    with pytest.raises(DeviceError, match="has a"):
        coverage(_layout(AccessPoint("AP-2", 22500, 7500)), "6 GHz")
    with pytest.raises(DeviceError, match="outside"):
        coverage(lay, "5 GHz", mhz=2440)


def test_more_power_or_a_wall_moves_the_level():
    ap = AccessPoint("AP-1", 7500, 7500)
    base = coverage(_layout(ap), "5 GHz", cell_mm=2500).at(27500, 7500).dbm
    wall = Wall((15000, 0), (15000, 15000), "concrete", thickness_m=0.2)
    walled = coverage(_layout(ap), "5 GHz", cell_mm=2500, walls=[wall]).at(27500, 7500).dbm
    assert walled < base
    low = coverage(_layout(ap), "2.4 GHz", cell_mm=2500).at(27500, 7500).dbm
    assert low > base  # less path loss at 2.4 GHz than at 5 GHz


def test_the_height_and_the_ceiling_set_the_antennas_height():
    lay = _layout(AccessPoint("AP-1", 7500, 7500))
    lay.spaces.append(Space("work-area", "Hall", rect(0, 0, 30000, 15000), ceiling_mm=6000))
    high = coverage(lay, "5 GHz", cell_mm=2500).at(7500, 7500).dbm
    lay.devices[0] = AccessPoint("AP-1", 7500, 7500, height_mm=3000)
    assert coverage(lay, "5 GHz", cell_mm=2500).at(7500, 7500).dbm > high


def test_radio_antennas_follow_the_mounting():
    r = access_point_type("wifi6-outdoor").radios[0]
    assert r.antenna("pole").kind == "omni" and r.antenna().kind == "ceiling-omni"
    assert r.antenna().gain_dbi == r.gain_dbi and r.antenna().covers(2440)


def test_predict_refuses_no_sources():
    with pytest.raises(CoverageError, match="Nothing radiates"):
        predict([], mhz=5500, outline=rect(0, 0, 1000, 1000))
    ant = AntennaType("x", "X", "omni", 2.0, (5000, 6000), "test", v_beamwidth_deg=40)
    [cell] = predict([Source("A", ant, PlacedAntenna("A", 500, 500), 10.0)], mhz=5500,
                     outline=rect(0, 0, 1000, 1000))  # fmt: skip
    assert cell.server == "A"


def test_the_heat_map_lays_over_the_plan_with_the_access_points():
    lay = _layout(AccessPoint("AP-1", 7500, 7500), AccessPoint("AP-2", 22500, 7500))
    c = coverage(lay, "5 GHz", cell_mm=2500)
    svg = to_svg(floor_plan(lay, coverage=heat_layer(c, lay.floor.outline, threshold_dbm=-67)))
    assert ">AP</text>" in svg and "dBm" in svg
