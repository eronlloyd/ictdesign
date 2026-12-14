import doctest
import math
from pathlib import Path

import pytest

from ictdesign.network.wireless import antennas as mod
from ictdesign.network.wireless.antennas import (
    AntennaError,
    AntennaType,
    Pattern,
    antenna,
    antennas,
    parabolic_cut_db,
    read_msi,
    write_msi,
)


def test_module_doctests():
    assert doctest.testmod(mod).failed == 0


def test_every_row_loads_and_peaks_at_its_gain():
    for a in antennas():
        assert a.needs_validation or a.slug == "dipole"
        peak_el = -a.downtilt_deg
        assert a.gain_toward_dbi(az_deg=0, el_deg=peak_el) == a.gain_dbi
        assert min(a.pattern.horizontal) == 0
    assert {a.kind for a in antennas()} >= {"ceiling-omni", "panel", "sector", "yagi", "dipole"}
    assert [a.slug for a in antennas("ceiling-omni")] == ["ceiling-omni", "ceiling-omni-ps"]
    with pytest.raises(AntennaError):
        antennas("horn")
    with pytest.raises(AntennaError, match="Known"):
        antenna("leaky feeder")


def test_parabolic_cut_by_hand():
    # 3 dB at half the beamwidth; 12 dB at the full beamwidth; capped at the floor.
    assert parabolic_cut_db(32.5, beamwidth_deg=65, floor_db=30) == pytest.approx(3)
    assert parabolic_cut_db(65, beamwidth_deg=65, floor_db=30) == pytest.approx(12)
    assert parabolic_cut_db(180, beamwidth_deg=65, floor_db=30) == 30
    assert parabolic_cut_db(-32.5, beamwidth_deg=65, floor_db=30) == parabolic_cut_db(
        327.5, beamwidth_deg=65, floor_db=30
    )
    with pytest.raises(AntennaError):
        parabolic_cut_db(0, beamwidth_deg=0, floor_db=30)
    with pytest.raises(TypeError):
        parabolic_cut_db(0, 65, 30)  # type: ignore[misc]


def test_gains_add_both_cuts_capped_at_the_floor():
    s = antenna("sector-panel")
    # 32.5° off in azimuth (3 dB) and 5° up (3 dB): 15 − 6 = 9 dBi.
    assert s.gain_toward_dbi(az_deg=32.5, el_deg=5) == pytest.approx(9, abs=0.05)
    # Behind and far off in elevation: the 30 dB floor, not more.
    assert s.gain_toward_dbi(az_deg=180, el_deg=60) == -15
    assert s.gain_dbd == 12.85


def test_gain_at_a_point_follows_plan_angles():
    p = antenna("wall-panel")
    # Facing north (90°): a point due north is on boresight, one due east is 90° off.
    assert p.gain_at_dbi(dx_m=0, dy_m=5, dz_m=0, facing_deg=90) == 7
    east = p.gain_at_dbi(dx_m=5, dy_m=0, dz_m=0, facing_deg=90)
    assert east == round(7 - parabolic_cut_db(90, beamwidth_deg=70, floor_db=25), 2)
    # A ceiling omni straight below: 90° down, 50° past its 40° peak.
    o = antenna("ceiling-omni")
    below = o.gain_at_dbi(dx_m=0, dy_m=0, dz_m=-3)
    assert below == round(3 - parabolic_cut_db(50, beamwidth_deg=70, floor_db=15), 2)
    with pytest.raises(AntennaError):
        o.gain_at_dbi(dx_m=0, dy_m=0, dz_m=0)


def test_types_that_dont_make_sense_are_refused():
    base = {"slug": "x", "name": "X", "gain_dbi": 5.0, "mhz": (700.0, 900.0), "source": "s"}
    with pytest.raises(AntennaError):
        AntennaType(**base, kind="horn", v_beamwidth_deg=30)
    with pytest.raises(AntennaError):
        AntennaType(**base, kind="panel", v_beamwidth_deg=30)  # no horizontal beamwidth
    with pytest.raises(AntennaError):
        AntennaType(**base, kind="omni", v_beamwidth_deg=30, h_beamwidth_deg=60)
    with pytest.raises(AntennaError):
        AntennaType(**{**base, "mhz": (900.0, 700.0)}, kind="omni", v_beamwidth_deg=30)
    with pytest.raises(AntennaError):
        AntennaType(**base, kind="omni")
    with pytest.raises(AntennaError):
        Pattern((0.0,) * 10, (0.0,) * 360)
    with pytest.raises(AntennaError):
        Pattern((-1.0,) * 360, (0.0,) * 360)
    assert antenna("dipole").covers(450) and not antenna("donor-yagi").covers(450)


def test_msi_round_trip_and_dbd_default(tmp_path):
    src = antenna("donor-yagi")
    text = write_msi(src, frequency_mhz=851)
    back = read_msi(text)
    assert back.kind == "user" and back.gain_dbi == src.gain_dbi
    assert back.pattern.horizontal == src.pattern.horizontal
    assert back.mhz == (808.4, 893.6)
    for az, el in ((0, 0), (17, -8), (200, 30)):
        assert back.gain_toward_dbi(az_deg=az, el_deg=el) == src.gain_toward_dbi(
            az_deg=az, el_deg=el
        )
    # A GAIN with no unit is dBd: 9.85 dBd is 12 dBi.
    dbd = text.replace("GAIN 12 dBi", "GAIN 9.85")
    assert read_msi(dbd).gain_dbi == 12.0
    path = Path(tmp_path, "yagi.msi")
    path.write_text(text)
    assert read_msi(path, mhz=(700.0, 900.0)).mhz == (700.0, 900.0)


def test_msi_with_fewer_points_is_interpolated():
    lines = ["NAME Test", "FREQUENCY 900", "GAIN 8 dBi", "HORIZONTAL 4",
             "0 0", "90 10", "180 20", "270 10", "VERTICAL 2", "0 0", "180 20"]  # fmt: skip
    a = read_msi("\n".join(lines))
    assert a.pattern.horizontal[45] == 5 and a.pattern.horizontal[315] == 5
    assert a.pattern.vertical[90] == 10


@pytest.mark.parametrize(
    "text",
    [
        "NAME x\nGAIN 3\nHORIZONTAL 360\n",  # cut too short and no vertical
        "NAME x\nFREQUENCY 900\nHORIZONTAL 1\n0 0\nVERTICAL 1\n0 0\n",  # no gain
        "NAME x\nGAIN 3 dBz\nFREQUENCY 900\nHORIZONTAL 1\n0 0\nVERTICAL 1\n0 0\n",
        "NAME x\nGAIN 3\nHORIZONTAL 1\n0 0\nVERTICAL 1\n0 0\n",  # no frequency
        "NAME x\nGAIN 3\nFREQUENCY 900\nHORIZONTAL 2\n0 0\n0 1\nVERTICAL 1\n0 0\n",
        "NAME x\nGAIN 3\nFREQUENCY 900\nHORIZONTAL 1\n0\nVERTICAL 1\n0 0\n",
    ],
)
def test_bad_msi_files_are_refused(text):
    with pytest.raises((AntennaError, ValueError)):
        read_msi(text)


def test_pattern_interpolates_between_degrees():
    p = antenna("wall-panel").pattern
    mid = p.attenuation_db(az_deg=10.5, el_deg=0)
    assert p.horizontal[10] < mid < p.horizontal[11] or math.isclose(mid, p.horizontal[10])


def test_band_gains_keep_vhf_from_being_overpredicted():
    ps = antenna("ceiling-omni-ps")
    assert ps.peak_gain_dbi() == 1.0
    assert (ps.peak_gain_dbi(155), ps.peak_gain_dbi(460), ps.peak_gain_dbi(851)) == (-4, -1, 1)
    peak = ps.gain_toward_dbi(az_deg=0, el_deg=-30, mhz=155)
    assert peak == -4
    with pytest.raises(AntennaError, match="no gain at 300"):
        ps.peak_gain_dbi(300)
    base = {"slug": "x", "name": "X", "kind": "omni", "gain_dbi": 2.0, "mhz": (100.0, 900.0),
            "source": "s", "v_beamwidth_deg": 60}  # fmt: skip
    with pytest.raises(AntennaError):
        AntennaType(**base, band_gains=((50.0, 200.0, 0.0),))
    with pytest.raises(AntennaError):
        AntennaType(**base, band_gains=((100.0, 200.0, 3.0),))


def test_yagi_front_to_back_is_not_overstated():
    # Donor isolation depends on it, so the generic Yagi errs low.
    y = antenna("donor-yagi")
    assert y.front_to_back_db == 18
    assert y.gain_toward_dbi(az_deg=180, el_deg=0) == 12 - 18


def test_mechanical_tilt_rotates_the_vertical_cut():
    s = antenna("sector-panel")
    # Tipped down 6°, the peak moves 6° below the horizon.
    assert s.gain_toward_dbi(az_deg=0, el_deg=-6, mechanical_tilt_deg=6) == 15
    assert s.gain_toward_dbi(az_deg=0, el_deg=0, mechanical_tilt_deg=6) == s.gain_toward_dbi(
        az_deg=0, el_deg=6
    )
    at = s.gain_at_dbi(dx_m=10, dy_m=0, dz_m=-1.051, mechanical_tilt_deg=6)
    assert at == pytest.approx(15, abs=0.05)


def test_msi_horizontal_direction_on_an_asymmetric_cut():
    # A lobe 3 dB down at 30° on one side and 20 dB down on the other.
    h = [0.0] * 360
    h[30], h[330] = 3.0, 20.0
    lines = ["NAME Lopsided", "FREQUENCY 850", "GAIN 10 dBi", "HORIZONTAL 360"]
    lines += [f"{a} {h[a]:g}" for a in range(360)]
    lines += ["VERTICAL 360"] + [f"{a} 0" for a in range(360)]
    text = "\n".join(lines)
    cw = read_msi(text)
    ccw = read_msi(text, horizontal="counterclockwise")
    # Clockwise: 30° in the file is 30° clockwise; counterclockwise reads it as 30° the other way.
    assert cw.gain_toward_dbi(az_deg=30, el_deg=0) == 7
    assert ccw.gain_toward_dbi(az_deg=30, el_deg=0) == -10
    assert ccw.gain_toward_dbi(az_deg=330, el_deg=0) == 7
    with pytest.raises(AntennaError):
        read_msi(text, horizontal="up")
