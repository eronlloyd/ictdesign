import doctest
import math

import pytest

from ictdesign.errors import ICTDesignError
from ictdesign.network.wireless import rf
from ictdesign.network.wireless.rf import (
    RFError,
    Stage,
    cascade,
    dbd_to_dbi,
    dbi_to_dbd,
    dbm_to_dbmv,
    dbm_to_mw,
    dbm_to_w,
    dbmv_to_dbm,
    eirp_dbm,
    erp_dbm,
    field_strength_dbuv_per_m,
    mw_to_dbm,
    noise_figure_db,
    noise_floor_dbm,
    noise_temperature_k,
    power_sum_dbm,
    received_dbm_from_field_strength,
    sinr_db,
    thermal_noise_dbm,
    w_to_dbm,
    wavelength_m,
)


def test_module_doctests():
    assert doctest.testmod(rf).failed == 0


def test_power_conversions():
    assert dbm_to_mw(0) == 1
    assert dbm_to_w(30) == pytest.approx(1)
    assert w_to_dbm(2) == 33.01  # 10·log10(2000)
    assert mw_to_dbm(1e-3) == -30
    for bad in (0, -1):
        with pytest.raises(RFError):
            mw_to_dbm(bad)
        with pytest.raises(RFError):
            w_to_dbm(bad)


def test_power_sum_adds_milliwatts():
    # 10 dBm (10 mW) + 0 dBm (1 mW) = 11 mW = 10.41 dBm, by hand.
    assert power_sum_dbm([10, 0]) == 10.41
    assert power_sum_dbm([-100] * 4) == -93.98  # four equal powers: +6.02 dB
    with pytest.raises(RFError):
        power_sum_dbm([])


def test_dbmv_across_50_and_75_ohms():
    assert dbm_to_dbmv(0) == 46.99
    assert dbm_to_dbmv(0, impedance_ohm=75) == 48.75
    assert dbmv_to_dbm(dbm_to_dbmv(-20.0)) == -20.0
    with pytest.raises(RFError):
        dbm_to_dbmv(0, impedance_ohm=0)


def test_eirp_and_erp_by_hand():
    # 5 W (36.99 dBm) into 3 dB of cable and a 9 dBi panel: 42.99 dBm EIRP, 40.84 dBm ERP.
    assert eirp_dbm(tx_power_dbm=36.99, loss_db=3, antenna_gain_dbi=9) == 42.99
    assert erp_dbm(tx_power_dbm=36.99, loss_db=3, antenna_gain_dbi=9) == 40.84
    with pytest.raises(RFError):
        eirp_dbm(tx_power_dbm=30, loss_db=-1, antenna_gain_dbi=0)
    assert dbd_to_dbi(0) == 2.15
    assert dbi_to_dbd(dbd_to_dbi(3.0)) == 3.0


def test_ktb_noise_floor():
    # kTB at 290 K in 1 Hz: 1.380649e-23 · 290 = 4.0039e-21 W = -173.98 dBm.
    assert thermal_noise_dbm(bandwidth_hz=1) == -173.98
    # 20 MHz LTE: -173.975 + 73.010 = -100.96 dBm; a 5 dB noise figure gives -95.96.
    assert thermal_noise_dbm(bandwidth_hz=20e6) == -100.96
    assert noise_floor_dbm(bandwidth_hz=20e6, noise_figure_db=5) == -95.96
    for kwargs in ({"bandwidth_hz": 0}, {"bandwidth_hz": 1, "temperature_k": 0}):
        with pytest.raises(RFError):
            thermal_noise_dbm(**kwargs)
    with pytest.raises(RFError):
        noise_floor_dbm(bandwidth_hz=1, noise_figure_db=-1)


def test_noise_temperature_round_trip():
    assert noise_temperature_k(3.0) == 288.6  # 290·(10^0.3 − 1)
    assert noise_figure_db(290.0) == 3.01
    assert noise_figure_db(noise_temperature_k(2.0)) == 2.0
    with pytest.raises(RFError):
        noise_temperature_k(-0.1)
    with pytest.raises(RFError):
        noise_figure_db(-1)


def test_friis_cascade_by_hand():
    # LNA 20 dB / 1 dB NF, then 10 dB of loss, then a 10 dB NF receiver.
    # F = 1.2589 + (10 − 1)/(100 · 0.1) + (10 − 1)/100 = 1.2589 + 0.9 + 0.09 = 2.2489 → 3.52 dB
    c = cascade([Stage("LNA", 20, 1), Stage.loss("coax", 10), Stage("rx", 0, 10)])
    assert c.gain_db == 10
    assert c.noise_figure_db == 3.52
    assert c.noise_temperature_k == noise_temperature_k(3.52)
    # Loss in front adds decibel for decibel.
    front = cascade([Stage.loss("jumper", 2), *c.stages])
    assert front.noise_figure_db == 5.52
    # One stage is itself.
    assert cascade([Stage("amp", 30, 4)]).noise_figure_db == 4


def test_stage_and_cascade_reject_nonsense():
    with pytest.raises(RFError):
        Stage("amp", 10, -1)
    with pytest.raises(RFError):
        Stage.loss("pad", -3)
    with pytest.raises(RFError):
        cascade([])


def test_sinr_sums_noise_and_interference():
    # -90 signal over -100 noise and a -100 interferer: 10 − 3.01 = 6.99 dB.
    assert sinr_db(signal_dbm=-90, noise_dbm=-100, interference_dbm=[-100]) == 6.99
    assert sinr_db(signal_dbm=-90, noise_dbm=-100) == 10


def test_field_strength_matches_the_textbook_constant():
    # E = P + 20·log10(f) + 77.22 − G at 50 Ω; at 1 MHz and 0 dBi the constant itself.
    assert field_strength_dbuv_per_m(0.0, mhz=1.0) == 77.22
    e = field_strength_dbuv_per_m(-95.0, mhz=150.0, gain_dbi=2.15)
    assert e == round(-95 + 20 * math.log10(150) + 77.216 - 2.15, 2)
    assert received_dbm_from_field_strength(e, mhz=150.0, gain_dbi=2.15) == -95.0
    with pytest.raises(RFError):
        wavelength_m(0)


def test_wavelength():
    assert wavelength_m(300) == pytest.approx(0.9993, abs=1e-4)


def test_errors_are_library_errors():
    assert issubclass(RFError, ICTDesignError)


def test_per_channel_and_composite_power():
    # 2 W composite (33.01 dBm) over 16 channels: 33.01 − 12.04 = 20.97 dBm each.
    assert rf.per_channel_dbm(33.01, 16) == 20.97
    assert rf.composite_dbm(20.97, 16) == 33.01
    for f in (rf.per_channel_dbm, rf.composite_dbm):
        with pytest.raises(RFError):
            f(30, 0)


def test_the_reviewers_hand_values():
    """The cases in the CWNE-style review's validation table that step 1 covers."""
    # kTB with k = 1.380649e-23 J/K exactly: -173.975 dBm/Hz, so 20 MHz is -100.96 dBm and
    # 12.5 kHz is -133.01 dBm (the review's -100.99 and -133.03 take kTB as -174 dBm/Hz).
    assert thermal_noise_dbm(bandwidth_hz=20e6) == -100.96
    assert thermal_noise_dbm(bandwidth_hz=12.5e3) == -133.01
    # 5 dB of passive loss in front of a 6 dB noise figure: 11 dB.
    assert cascade([Stage.loss("passives", 5), Stage("BDA", 60, 6)]).noise_figure_db == 11
    assert rf.per_channel_dbm(27, 8) == 17.97
    assert sinr_db(signal_dbm=-65, noise_dbm=-95) == 30
    assert sinr_db(signal_dbm=-65, noise_dbm=-95, interference_dbm=[-75]) == 9.96
    assert (dbm_to_dbmv(0), dbm_to_dbmv(0, impedance_ohm=75)) == (46.99, 48.75)


def test_ip3_cascade_by_hand():
    # LNA 20 dB, IIP3 -10 dBm, then an amplifier with IIP3 +10 dBm:
    # 1/IIP3 = 1/0.1 + 100/10 = 20 /mW, IIP3 = 0.05 mW = -13.01 dBm; OIP3 = -13.01 + 30.
    c = cascade([Stage("LNA", 20, 1, iip3_dbm=-10), Stage("amp", 10, 5, iip3_dbm=10)])
    assert c.iip3_dbm == -13.01
    # A 3 dB pad between them halves the gain in front of the amplifier: 10 + 5 = 15 /mW.
    padded = cascade([c.stages[0], Stage.loss("pad", 3), c.stages[1]])
    assert padded.iip3_dbm == -11.76
    assert c.oip3_dbm == 16.99
    assert cascade([Stage.loss("coax", 3)]).iip3_dbm is None
    assert cascade([Stage.loss("coax", 3)]).oip3_dbm is None
    with pytest.raises(RFError):
        cascade([Stage.loss("coax", 3)]).sfdr_db(1e6)


def test_sfdr_by_hand():
    # IIP3 +20 dBm, NF 10 dB in 1 MHz: floor -173.975 + 60 + 10 = -103.98; SFDR ⅔·123.98 = 82.65.
    c = cascade([Stage("link", 0, 10, iip3_dbm=20)])
    assert c.noise_floor_dbm(1e6) == -103.98
    assert c.sfdr_db(1e6) == 82.65
    assert rf.sfdr_db(iip3_dbm=20, noise_floor_dbm=-103.98) == 82.65
    with pytest.raises(RFError):
        rf.sfdr_db(iip3_dbm=-120, noise_floor_dbm=-100)
