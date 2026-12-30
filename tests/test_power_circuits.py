import doctest
import math

import pytest

from ictdesign.power import circuits, dc
from ictdesign.power.circuits import (
    Circuit,
    CircuitError,
    Feed,
    Load,
    protection_for,
    rack_feeds,
    standard_ratings,
)
from ictdesign.power.conductors import conductor, loop_ohm
from ictdesign.power.dc import Plant, feed, plant_check, window


def test_the_module_examples_run():
    for module in (circuits, dc):
        assert doctest.testmod(module).failed == 0


def test_standard_ratings_by_edition():
    assert standard_ratings("2023")[:3] == (10, 15, 20)
    assert standard_ratings("2020")[:2] == (15, 20)
    assert standard_ratings("2023", fuse=True)[:4] == (1, 3, 6, 10)
    assert 601 in standard_ratings("2020", fuse=True) and 10 in standard_ratings("2020", True)
    assert standard_ratings()[-1] == 6000
    assert standard_ratings("2026") == standard_ratings("2023")
    with pytest.raises(CircuitError, match="No ratings"):
        standard_ratings("2017")


def test_protection_is_125_percent_of_a_continuous_load_rounded_up():
    assert protection_for(16) == 20
    assert protection_for(16.5) == 25
    assert protection_for(16, continuous=False) == 20
    assert protection_for(7, edition="2023") == 10 and protection_for(7, edition="2020") == 15
    assert protection_for(0.5, fuse=True) == 1
    with pytest.raises(CircuitError, match="largest"):
        protection_for(6000)
    with pytest.raises(CircuitError, match="negative"):
        protection_for(-1)


def test_available_power_is_netboxs():
    # NetBox: abs(voltage) × amperage × max_utilization / 100, × 1.732 for three-phase, rounded
    f = Feed("F", voltage_v=208, amperage_a=30, max_utilization_pct=80)
    assert f.available_w == round(208 * 30 * 0.8)
    t = Feed("T", voltage_v=415, amperage_a=32, phase="three-phase")
    assert t.available_w == round(415 * 32 * 0.8 * 1.732)
    d = Feed("D", voltage_v=-48, amperage_a=40, supply="dc")
    assert d.available_w == round(48 * 40 * 0.8)
    assert d.to_netbox() == {"name": "D", "power_panel": {"name": ""}, "status": "planned",
                             "type": "primary", "supply": "dc", "phase": "single-phase",
                             "voltage": -48, "amperage": 40, "max_utilization": 80,
                             "available_power": 1536}  # fmt: skip


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [({"phase": "two-phase"}, "not a phase"), ({"supply": "rf"}, "not a supply"),
     ({"kind": "backup"}, "not a type"), ({"status": "on"}, "not a status"),
     ({"voltage_v": 0}, "above 0"), ({"amperage_a": 0}, "above 0"),
     ({"voltage_v": -120}, "cannot be negative"), ({"max_utilization_pct": 120}, "1 to 100"),
     ({"power_factor": 0}, "power factor"),
     ({"supply": "dc", "phase": "three-phase"}, "no phases")],
)  # fmt: skip
def test_feeds_refuse_what_netbox_refuses(kwargs, match):
    with pytest.raises(CircuitError, match=match):
        Feed("F", **{"voltage_v": 120, "amperage_a": 20, **kwargs})


def test_current_by_phase_and_power_factor():
    single = Feed("S", voltage_v=208, amperage_a=30, power_factor=0.95)
    assert single.current_a(4000) == pytest.approx(4000 / (208 * 0.95))
    three = Feed("T", voltage_v=208, amperage_a=30, phase="three-phase")
    assert three.current_a(10000) == pytest.approx(10000 / (math.sqrt(3) * 208))


def test_a_circuits_drop_and_its_problems():
    f = Feed("PP-1A-12", voltage_v=208, amperage_a=30)
    c = conductor("10 AWG Cu")
    r = Circuit(f, c, 30, [Load("A01", 2000), Load("A02", 2200)]).calculate()
    assert r.load_w == 4200 and r.passes
    assert r.drop_v == round(4200 / 208 * loop_ohm(c, 30), 2)
    three = Circuit(Feed("T", 208, 30, phase="three-phase"), c, 30, [Load("X", 9000)]).calculate()
    i = 9000 / (math.sqrt(3) * 208)
    assert three.drop_v == round(math.sqrt(3) * i * loop_ohm(c, 30) / 2, 2)
    odd = Circuit(Feed("O", 120, 27), c, 10, [Load("X", 100)]).calculate()
    assert "not a standard rating" in odd.failures[0]
    tight = Circuit(f, c, 30, [Load("A01", 1000)], max_drop_pct=0.1).calculate()
    assert "the design allows at most 0.1 %" in tight.failures[0]
    with pytest.raises(CircuitError, match="negative"):
        Load("X", -1)


def test_a_circuit_checks_its_conductors_ampacity():
    f = Feed("PP-1A-12", voltage_v=208, amperage_a=30)
    ok = Circuit(f, conductor("10 AWG Cu"), 10, [Load("A01", 4000)]).calculate()
    assert ok.passes and ok.ampacity is not None and ok.ampacity.allowable_a == 30
    hot = Circuit(f, conductor("10 AWG Cu"), 10, [Load("A01", 4000)], ambient_c=50,
                  current_carrying=9).calculate()  # fmt: skip
    assert any("NEC 240.4)" in p for p in hot.failures)
    small = Circuit(Feed("S", 120, 20), conductor("14 AWG Cu"), 10, [Load("X", 100)]).calculate()
    assert any("240.4(D)" in p for p in small.failures)
    full = Circuit(
        Feed("F", 120, 20, max_utilization_pct=100), conductor("12 AWG Cu"), 5, [Load("X", 2000)]
    ).calculate()
    assert any("210.19(A)" in p for p in full.failures)
    assert Circuit(Feed("F", 120, 20, max_utilization_pct=100), conductor("12 AWG Cu"), 5,
                   [Load("X", 2000)],
                   continuous=False).calculate().passes  # fmt: skip
    metric = Circuit(f, conductor("4 mm² Cu"), 10, [Load("A01", 4000)]).calculate()
    assert metric.ampacity is None


def test_rack_feeds_carry_the_whole_rack_when_redundant():
    from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

    rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01")
    rack.devices += [Device(device_type("server-1u"), u, name=f"s{u}") for u in range(1, 21)]
    a = Feed("A", voltage_v=208, amperage_a=20)
    b = Feed("B", voltage_v=208, amperage_a=20, kind="redundant")
    both = rack_feeds(rack, [a, b])
    assert [f.load_w for f in both] == [8000, 8000] and not both[0].passes
    assert "over its 3328 W available" in both[0].problems[0]
    shared = rack_feeds(rack, [a, Feed("B", 208, 20)])
    assert [f.load_w for f in shared] == [4000, 4000]
    with pytest.raises(CircuitError, match="at least one feed"):
        rack_feeds(rack, [])


def test_the_48v_window_is_etsis():
    w = window("-48 V")
    assert (w.nominal_v, w.min_v, w.max_v, w.abnormal_max_v) == (48, 40.5, 57.0, 60.0)
    with pytest.raises(CircuitError, match="not a DC system"):
        window("24v")


def test_a_plant_and_its_feeds():
    p = Plant("PL-1", rectifiers=3, rectifier_a=50, redundancy="N+1")
    assert (p.capacity_a, p.min_v, p.max_v) == (100, 42.0, 54.0)
    ok = feed(p, "F-1", 40, conductor("2 AWG Cu"), 25, [dc.Load("OLT", 1200)])
    assert ok.passes and ok.end_v >= 40.5
    picky = feed(p, "F-2", 40, conductor("2 AWG Cu"), 25, [dc.Load("OLT", 1200, min_v=-42)])
    assert "needs at least 42 V" in picky.failures[0]
    hot = feed(p, "F-3", 30, conductor("2 AWG Cu"), 5, [dc.Load("BIG", 1200)])
    assert "over its 1152 W available" in hot.failures[0]
    many = [feed(p, f"F-{n}", 40, conductor("2 AWG Cu"), 5, [dc.Load("X", 1200)])
            for n in range(4)]  # fmt: skip
    assert "carries 114.28 A" in plant_check(p, many).failures[-1]
    high = Plant("PL-2", 2, 50, cells=26)
    assert "over the -48 V DC window's 57 V" in plant_check(high, []).failures[0]


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [({"redundancy": "2N"}, "not a redundancy"), ({"rectifiers": 1}, "more rectifiers"),
     ({"eod_v_per_cell": 2.5}, "end-of-discharge"), ({"system": "24v"}, "not a DC system")],
)  # fmt: skip
def test_plants_refuse_what_cannot_be(kwargs, match):
    with pytest.raises(CircuitError, match=match):
        Plant("P", **{"rectifiers": 2, "rectifier_a": 50, **kwargs})
