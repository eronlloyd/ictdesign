import doctest
import math

import pytest

from ictdesign.copper.media import Coax
from ictdesign.network.wireless import passives, problems
from ictdesign.network.wireless.passives import (
    Attenuator,
    Coupler,
    Load,
    PassiveError,
    RFCable,
    Splitter,
    check,
    coax,
    coaxes,
    coupler,
    couplers,
    hybrid,
    splitter,
    splitters,
)
from ictdesign.network.wireless.problems import Problem, errors, warnings


def test_module_doctests():
    assert doctest.testmod(passives).failed == 0
    assert doctest.testmod(problems).failed == 0


def test_every_coax_is_50_ohm_and_loses_more_as_it_shrinks():
    sizes = coaxes()
    assert [c.nominal_size for c in sizes] == ["3/8 in", "1/2 in", "7/8 in", "1-1/4 in", "1-5/8 in"]
    for c in sizes:
        # The dielectric diameter gives back the impedance: Z = 60/√εr · ln(D/d).
        z = 60 / math.sqrt(c.dielectric_constant) * math.log(c.dielectric_mm / c.inner_mm)
        assert z == pytest.approx(50, abs=0.1)
        assert c.needs_validation
    at_900 = [c.attenuation_db_per_100m(900) for c in sizes if c.cutoff_mhz > 900]
    assert at_900 == sorted(at_900, reverse=True)
    # Bigger cables cut off lower: 1-5/8 in is not used at 3.5 GHz.
    assert coax("1-5/8").cutoff_mhz < 3500 < coax("1/2").cutoff_mhz
    with pytest.raises(PassiveError, match="TE11"):
        coax("1-5/8").attenuation_db_per_100m(3500)


def test_half_inch_attenuation_by_hand():
    # d = 4.8 mm, v = 0.88 (εr = 1.2913), tanδ = 5e-5, copper surfaces, at 900 MHz:
    # D = 4.8·exp(50·2π·√1.2913/376.73) = 12.38 mm; Rs = √(π·9e8·μ0/5.8e7) = 7.83 mΩ;
    # conductor = Rs/(2·331.5)·(1/0.0024 + 1/0.00619)/ln(2.579) = 7.199e-3 Np/m;
    # dielectric = π·9e8·1.1364·5e-5/c = 5.36e-4 Np/m; total 7.735e-3 Np/m = 6.72 dB/100 m.
    c = coax("1/2 in")
    assert c.dielectric_mm == 12.38
    assert c.attenuation_db_per_100m(900) == 6.72
    assert c.insertion_loss_db(900, 50) == 3.36
    # Conductor loss grows as √f: four times the frequency, about twice the loss.
    assert 1.9 < c.attenuation_db_per_100m(1600) / c.attenuation_db_per_100m(400) < 2.2


def test_coax_finds_maker_rows_too():
    rg6 = coax("rg6-ccs")
    assert isinstance(rg6, Coax)
    assert rg6.insertion_loss_db(500, 10) > 0
    with pytest.raises(PassiveError, match="Generic sizes"):
        coax("RG-999")
    with pytest.raises(PassiveError, match="not coaxial"):
        coax("Cat 6A")


def test_cable_rows_that_dont_make_sense_are_refused():
    base = {"slug": "x", "name": "X", "nominal_size": "x", "conductor": "c", "source": "s"}
    with pytest.raises(PassiveError):
        RFCable(**base, inner_mm=0, velocity_pct=88, tan_delta=1e-4)
    with pytest.raises(PassiveError):
        RFCable(**base, inner_mm=1, velocity_pct=100, tan_delta=1e-4)
    with pytest.raises(PassiveError):
        RFCable(**base, inner_mm=1, velocity_pct=88, tan_delta=0.5)
    with pytest.raises(PassiveError):
        coax("1/2").insertion_loss_db(900, -1)


def test_splitter_and_coupler_losses_by_hand():
    # 8 ways: 10·log10(8) = 9.03, plus 0.5 dB excess.
    assert splitter(8).loss_db() == 9.53
    # 6 dB coupler: through = −10·log10(1 − 0.2512) = 1.26, plus 0.1.
    six = coupler(6)
    assert (six.tap_loss_db, six.through_loss_db) == (6.1, 1.36)
    assert six.loss_db("through") == six.through_loss_db
    with pytest.raises(PassiveError):
        six.loss_db("input")
    # Power is conserved: tap and through (without excess) sum to the input.
    for c in couplers():
        ideal_tap = 10 ** (-(c.tap_loss_db - c.excess_db) / 10)
        ideal_through = 10 ** (-(c.through_loss_db - c.excess_db) / 10)
        assert ideal_tap + ideal_through == pytest.approx(1, abs=2e-3)
    assert hybrid("lmr").loss_db() == 3.21


def test_lookup():
    assert [s.ways for s in splitters("lmr")] == [2, 3, 4, 8]
    assert [c.coupling_db for c in couplers()] == [6, 10, 15, 20, 30]
    assert splitter("lmr-splitter-3").ways == 3
    assert coupler("das-coupler-20").coupling_db == 20
    for bad in (lambda: splitter(5), lambda: coupler(12), lambda: splitter("das-coupler-6"),
                lambda: coupler("x"), lambda: splitters("vhf"), lambda: hybrid("x")):  # fmt: skip
        with pytest.raises(PassiveError):
            bad()


def test_parts_that_dont_make_sense_are_refused():
    base = {"slug": "x", "name": "X", "family": "das", "mhz": (350.0, 2700.0), "source": "s"}
    with pytest.raises(PassiveError):
        Splitter(**base, power_w=100, ways=1)
    with pytest.raises(PassiveError):
        Coupler(**base, power_w=100, coupling_db=3)
    with pytest.raises(PassiveError):
        Splitter(**base, power_w=0)
    with pytest.raises(PassiveError):
        Splitter(**base, power_w=100, pim_dbc=10)
    with pytest.raises(PassiveError):
        Splitter(**{**base, "mhz": (900.0, 800.0)}, power_w=100)
    with pytest.raises(PassiveError):
        Splitter(**{**base, "family": "x"}, power_w=100)
    with pytest.raises(PassiveError):
        Attenuator("pad", 0, 10)
    with pytest.raises(PassiveError):
        Load("load", 0)


def test_check_reports_frequency_power_and_pim():
    s = splitter(2)
    assert check(s, mhz=851, composite_dbm=40.0, pim_required_dbc=-150) == []
    # 300 W is 54.77 dBm; 55 dBm is over.
    kinds = [p.kind for p in check(s, mhz=100, composite_dbm=55.0)]
    assert kinds == ["frequency", "power"]
    pad = Attenuator("20 dB pad", 20, 50)
    assert check(pad, mhz=800, pim_required_dbc=-153)[0].message.startswith("20 dB pad has no PIM")
    assert check(Load("50 W load", 50, pim_dbc=-160), mhz=800, pim_required_dbc=-153) == []
    assert s.power_dbm == 54.77


def test_problem_filters():
    found = [Problem("a", "x"), Problem("b", "y", severity="warning")]
    assert [p.kind for p in errors(found)] == ["a"]
    assert [p.kind for p in warnings(found)] == ["b"]
