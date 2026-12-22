import math

import pytest

from ictdesign.network.wireless import rfof
from ictdesign.network.wireless.das import Amp, Ant, Source, Tree, downlink
from ictdesign.network.wireless.rf import Stage, cascade
from ictdesign.network.wireless.rfof import RfofError, check, link, noise_rise_db


def kinds(found):
    return [p.kind for p in found]


def test_every_class_has_a_source_and_is_marked_typical():
    for c in (*rfof.transmitters(), *rfof.receivers()):
        assert c.source and c.needs_validation


def test_gain_and_noise_by_hand():
    k = link("dfb-1310", length_km=2.0, mhz=850.0)
    # Optical loss: 2 km at 0.40 dB/km and two connectors at 0.5 dB.
    assert k.optical_loss_db == pytest.approx(1.8)
    t = 10 ** (-1.8 / 10)
    r = 0.8 * 1310 / 1239.841984  # responsivity, A/W
    g = (0.15 * r * t) ** 2 / 4
    assert k.intrinsic_gain_db == pytest.approx(10 * math.log10(g), abs=0.01)
    i_d = r * 10 ** (3.0 / 10) / 1000 * t  # 3 dBm launch
    assert k.photocurrent_ma == pytest.approx(i_d * 1000, abs=0.01)
    kt = 1.380649e-23 * 290
    n_out = kt * (1 + g) + (2 * 1.602176634e-19 * i_d + 1e-15 * i_d**2) * 50 / 4
    assert k.intrinsic_noise_figure_db == pytest.approx(10 * math.log10(n_out / (kt * g)),
                                                        abs=0.01)  # fmt: skip


def test_optical_loss_counts_twice_in_rf():
    a = link("dfb-1310", length_km=2.0, mhz=850.0)
    b = link("dfb-1310", length_km=2.0, mhz=850.0, other_loss_db=3.0)
    assert a.intrinsic_gain_db - b.intrinsic_gain_db == pytest.approx(6.0, abs=0.01)


def test_amplifiers_cascade_like_any_chain():
    lna = Stage("LNA", gain_db=30.0, noise_figure_db=2.0, iip3_dbm=10.0)
    k = link("dfb-1310", length_km=2.0, mhz=850.0, input_stage=lna)
    c = cascade([lna, k.as_stage()])
    assert (k.gain_db, k.noise_figure_db, k.iip3_dbm) == (c.gain_db, c.noise_figure_db,
                                                          c.iip3_dbm)  # fmt: skip
    assert k.noise_figure_db < k.intrinsic_noise_figure_db


def test_link_is_one_amp_in_a_das_tree():
    k = link("dfb-1310", length_km=2.0, mhz=850.0,
             output_stage=Stage("driver", gain_db=30.0, noise_figure_db=5.0))  # fmt: skip
    amp = k.as_amp(Ant("ceiling-omni", "A1"))
    assert isinstance(amp, Amp) and amp.gain_db == k.gain_db and amp.iip3_dbm == k.iip3_dbm
    d = downlink(Tree(Source("BDA", 0.0), amp), mhz=850.0)
    assert d.inputs_dbm["1"] == 0.0 and d.antennas[0].name == "A1"


def test_external_modulator_intercept_from_v_pi():
    t = rfof.transmitter("mzm-1550")
    expected = 10 * math.log10(4 * 16 / (math.pi**2 * 50) * 1000)
    assert t.input_iip3_dbm == pytest.approx(expected, abs=0.01)


def test_fading_null_of_an_external_link():
    k = link("mzm-1550", length_km=10.0, mhz=3500.0)
    d = k.dispersion_ps_per_nm * 1e-3
    theta = math.pi * (1550e-9) ** 2 * d * 3.5e9**2 / 299_792_458
    assert k.fading_db == pytest.approx(-20 * math.log10(math.cos(theta)), abs=0.01)
    assert link("dfb-1310", length_km=10.0, mhz=3500.0).fading_db == 0.0


def test_modulation_and_clipping():
    k = link("dfb-1310", mhz=850.0)
    m = k.modulation([-10.0])
    # -10 dBm is 0.1 mW: peak current √(2P/R) = 2 mA; ΔP = 0.15 W/A · 2 mA over 3.98 mW.
    assert m.per_carrier[0] == pytest.approx(0.15 * 2e-3 / (10**0.3 / 1000), abs=0.01)
    assert not m.clips
    assert "clipping" in kinds(check(k, carriers_dbm=[0.0] * 8))


def test_length_limits_and_reasons():
    assert link("dfb-1550", mhz=850.0).max_length_km().reason == "dispersion"
    noisy = link("dfb-1310", mhz=850.0).max_length_km(max_noise_figure_db=50.0)
    assert noisy.reason == "noise" and 0 < noisy.length_km < 100
    k = link("dfb-1310", mhz=850.0, length_km=noisy.length_km)
    assert k.noise_figure_db <= 50.0
    assert link("dfb-1310", mhz=850.0).max_length_km().reason == "search"


def test_checks():
    assert check(link("dfb-1310", length_km=2.0, mhz=850.0)) == []
    assert kinds(check(link("dfb-1310", mhz=8000.0))) == ["band"]
    assert "wavelength" not in kinds(check(link("fp-1310", mhz=850.0)))
    hot = link("dfb-1550", mhz=850.0, connectors=0)
    assert kinds(check(hot)) == ["overload"]
    upc = check(link("dfb-1310", length_km=2.0, mhz=850.0, rl_grade="2"))
    assert [(p.kind, p.severity) for p in upc] == [("reflection", "warning")]
    flat = check(link("dfb-1310", length_km=2.0, mhz=850.0, rl_grade="4", connectors=8))
    assert ("reflection", "error") in [(p.kind, p.severity) for p in flat]
    need = check(link("dfb-1310", length_km=2.0, mhz=850.0), max_noise_figure_db=20,
                 min_gain_db=0, min_sfdr_db=120)  # fmt: skip
    assert kinds(need) == ["noise", "dynamic range", "gain"]


def test_cwdm_takes_a_channel():
    k = link("dfb-cwdm", mhz=850.0, wavelength_nm=1551, length_km=5.0)
    assert k.wavelength_nm == 1551
    with pytest.raises(RfofError):
        link("dfb-cwdm", mhz=850.0)
    with pytest.raises(RfofError):
        link("dfb-1310", mhz=850.0, wavelength_nm=1550)
    with pytest.raises(RfofError, match="db_per_km"):
        link("dfb-cwdm", mhz=850.0, wavelength_nm=1271, length_km=1.0)
    assert link("dfb-cwdm", mhz=850.0, wavelength_nm=1271, db_per_km=0.45).db_per_km == 0.45


def test_noise_rise():
    assert noise_rise_db(8) == pytest.approx(9.03)
    assert noise_rise_db([-100.0, -100.0]) == pytest.approx(3.01)
    with pytest.raises(RfofError):
        noise_rise_db(0)


def test_unknown_classes():
    with pytest.raises(RfofError):
        rfof.transmitter("laser")
    with pytest.raises(RfofError):
        rfof.receiver("apd")


def test_level_chart_follows_the_carrier_and_noise():
    lna = Stage("LNA", gain_db=30.0, noise_figure_db=2.0)
    k = link("dfb-1310", length_km=2.0, mhz=850.0, input_stage=lna)
    c = rfof.level_chart(k, carrier_dbm=-40.0, bandwidth_hz=1e6)
    assert c.x == ("RF in", "LNA", "Laser", "Photodiode", "O/E out")
    rf_level, noise, optical = (s.values for s in c.series)
    assert rf_level[0] == -40.0 and rf_level[-1] == pytest.approx(-40.0 + k.gain_db, abs=0.01)
    ktb = 10 * math.log10(1.380649e-23 * 290 * 1e6 * 1000)
    assert noise[0] == pytest.approx(ktb, abs=0.01)
    assert noise[-1] == pytest.approx(ktb + k.noise_figure_db + k.gain_db, abs=0.02)
    assert optical[2:4] == (3.0, k.rx_optical_dbm)
