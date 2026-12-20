import doctest
from math import log10

import pytest

from ictdesign.av import loads
from ictdesign.av.loads import (
    Amplifier,
    Load,
    LoadError,
    Zone,
    check,
    line,
    line_loss_db,
    zone_impedance_ohm,
    zone_load_w,
    zone_schedule,
)
from ictdesign.power.conductors import conductor, loop_ohm


def test_module_doctests():
    assert doctest.testmod(loads, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def taps(n, w, **kw):
    return Zone("Z", [Load(f"S{k}", tap_w=w) for k in range(n)], **kw)


def test_impedance_and_loss_by_hand():
    z = taps(10, 5, line="100v", amplifier="A", cable="18 AWG Cu", length_m=100)
    assert zone_load_w(z) == 50.0
    assert zone_impedance_ohm(z) == pytest.approx(100**2 / 50)
    r = loop_ohm(conductor("18 AWG Cu"), 100)
    assert line_loss_db(z) == pytest.approx(20 * log10((200 + r) / 200))
    four = Zone("Z", [Load(f"L{k}", impedance_ohm=8) for k in range(4)], line="low-z")
    assert zone_impedance_ohm(four) == pytest.approx(2.0)
    assert line_loss_db(four) == 0.0
    assert line("70v").voltage_v == 70.7


def test_loads_must_match_their_line():
    with pytest.raises(LoadError):
        Zone("Z", [Load("L", impedance_ohm=8)], line="70v")
    with pytest.raises(LoadError):
        Zone("Z", [Load("S", tap_w=4)], line="low-z")
    with pytest.raises(LoadError):
        Load("S")
    with pytest.raises(LoadError):
        line("140v")


def test_every_check_kind():
    amp = Amplifier("A", power_w=100, channels=2, min_impedance_ohm=4, lines=("70v", "low-z"))

    def kinds(*zones):
        return [p.kind for p in check(zones, [amp])]

    assert kinds(taps(10, 8, amplifier="A")) == []
    assert kinds(taps(11, 8, amplifier="A")) == ["amp-headroom"]
    assert kinds(taps(13, 8, amplifier="A")) == ["amp-overload"]
    assert kinds(taps(2, 8, amplifier="B")) == ["amp-missing"]
    assert kinds(taps(2, 8, amplifier="A", channel=3)) == ["amp-channel"]
    assert kinds(taps(2, 8, amplifier="A"), taps(2, 8, amplifier="A")) == ["amp-channel"]
    assert kinds(taps(2, 8, line="100v", amplifier="A")) == ["line-mismatch"]
    low = Zone("Z", [Load(f"L{k}", impedance_ohm=8) for k in range(3)], line="low-z",
               amplifier="A")  # fmt: skip
    assert kinds(low) == ["low-z-load"]
    far = taps(10, 8, amplifier="A", cable="22 AWG Cu", length_m=150)
    assert kinds(far) == ["line-loss"]


def test_the_schedule():
    amp = Amplifier("A", power_w=60)
    t = zone_schedule([taps(12, 4, amplifier="A", cable="16 AWG Cu", length_m=60)], [amp])
    assert t.rows[0][4] == "48 W"
    assert t.rows[0][6] == "80%"
