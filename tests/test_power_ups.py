import doctest

import pytest

from ictdesign.power import batteries, ups
from ictdesign.power.batteries import (
    Battery,
    BatteryError,
    DischargeTable,
    aging_factor,
    design_margin,
    energy_runtime_min,
    runtime_min,
    strings_for,
    temperature_factor,
)
from ictdesign.power.ups import Ups, UpsError, calculate, load_w, mode, modes

TABLE = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)


def test_the_module_examples_run():
    for module in (batteries, ups):
        assert doctest.testmod(module).failed == 0


def test_tables_read_between_rows_and_never_outside():
    assert TABLE.watts_at(15) == pytest.approx(225)
    assert TABLE.minutes_at(225) == pytest.approx(15)
    assert TABLE.minutes_at(TABLE.watts_at(22)) == pytest.approx(22)
    with pytest.raises(BatteryError, match="outside the table"):
        TABLE.watts_at(90)
    with pytest.raises(BatteryError, match="outside the table"):
        TABLE.minutes_at(500)


@pytest.mark.parametrize(
    ("minutes", "watts", "match"),
    [((5,), (100,), "two or more"), ((5, 10), (100, 200), "rise"), ((10, 5), (200, 100), "rise"),
     ((0, 5), (200, 100), "more than 0")],
)  # fmt: skip
def test_bad_tables_are_refused(minutes, watts, match):
    with pytest.raises(BatteryError, match=match):
        DischargeTable(minutes, watts, 1.75)


def test_factors_come_from_the_data():
    assert aging_factor() == 1.25 and design_margin() == 1.10
    assert temperature_factor(25) == 1.0 and temperature_factor(35) == 1.0
    assert temperature_factor(15.6) == pytest.approx(1.11)
    assert temperature_factor(20) == pytest.approx(1.04 + (1.08 - 1.04) * (21.1 - 20) / 2.8)
    with pytest.raises(BatteryError, match="below 10"):
        temperature_factor(5)


def test_runtime_and_strings():
    b = Battery("B", cells=40, table=TABLE)
    new, aged = (
        runtime_min(b, 8000, efficiency=0.94),
        runtime_min(b, 8000, efficiency=0.94, aged=True),
    )
    assert aged < new
    two = Battery("B2", cells=40, table=TABLE, strings=2)
    assert runtime_min(two, 8000, efficiency=0.94) > new
    n = strings_for(8000, 15, cells=40, table=TABLE, efficiency=0.94, temperature_c=18.3)
    sized = Battery("S", cells=40, table=TABLE, strings=n)
    assert runtime_min(sized, 8000, efficiency=0.94, temperature_c=18.3, aged=True) >= 15
    assert strings_for(8000, 15, 40, TABLE, efficiency=0.94, aging=False, margin=False) == 1
    with pytest.raises(BatteryError, match="more than 0 W"):
        runtime_min(b, 0)
    with pytest.raises(BatteryError, match="between 0 and 1"):
        runtime_min(b, 100, efficiency=1.5)
    with pytest.raises(BatteryError, match="one cell"):
        Battery("X", cells=0, table=TABLE)
    assert energy_runtime_min(1000, 1000) == 60.0
    with pytest.raises(BatteryError, match="usable fraction"):
        energy_runtime_min(1000, 1000, usable_fraction=0)


def test_modes_and_their_iec_classes():
    assert {m.slug: m.iec_class for m in modes()} == {
        "standby": "VFD",
        "line-interactive": "VI",
        "double-conversion": "VFI",
        "eco": "VFD",
    }
    assert not mode("standby").static_bypass
    with pytest.raises(UpsError, match="not a UPS mode"):
        mode("flywheel")


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [({"redundancy": "3N"}, "not a redundancy"), ({"module_kva": 5}, "kVA at least"),
     ({"modules": 1, "redundancy": "N+1"}, "none usable"), ({"mode": "x"}, "not a UPS mode"),
     ({"efficiency": ((0.5, 0.9), (0.25, 0.9))}, "load rising"),
     ({"efficiency": ((0.5, 1.2),)}, "load rising")],
)  # fmt: skip
def test_bad_upses_are_refused(kwargs, match):
    with pytest.raises(UpsError, match=match):
        Ups("U", **{"module_kw": 10, "module_kva": 10, **kwargs})


@pytest.mark.parametrize(
    ("modules", "redundancy", "usable"),
    [(3, "N", 3), (4, "N+1", 3), (5, "N+2", 3), (6, "2N", 3), (7, "2N+1", 3)],
)
def test_usable_modules_by_redundancy(modules, redundancy, usable):
    assert Ups("U", 100, 100, modules=modules, redundancy=redundancy).usable_modules == usable


def test_a_ups_against_its_loads():
    u = Ups("U", 10, 10, efficiency=((0.25, 0.9), (1.0, 0.96)))
    r = calculate(u, [5000])
    assert r.efficiency == pytest.approx(0.9 + 0.06 * (0.5 - 0.25) / 0.75)
    assert r.heat_w == pytest.approx(r.input_w - 5000)
    assert r.failed_module_pct is None and r.runtime_min is None
    assert calculate(Ups("V", 10, 10), [5000]).input_w is None
    kva = calculate(Ups("K", 10, 10), [9800], power_factor=0.9)
    assert "kVA" in kva.failures[0]
    nobatt = calculate(u, [5000], runtime_target_min=5)
    assert "no battery" in nobatt.failures[0]
    short = Ups("S", 10, 10, battery=Battery("BAT", cells=40, table=TABLE))
    assert "at end of life" in calculate(short, [9000], runtime_target_min=15).failures[0]
    with pytest.raises(UpsError, match="power factor"):
        calculate(u, [1], power_factor=0)


def test_loads_from_the_librarys_results():
    from ictdesign.copper.poe import Port, Switch
    from ictdesign.power.circuits import Circuit, Feed, Load
    from ictdesign.power.conductors import conductor
    from ictdesign.power.poe import budget
    from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

    rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01")
    rack.devices.append(Device(device_type("server-1u"), 10, name="s"))
    b = budget(Switch("SW", budget_w=400, base_w=60), [Port("AP", pd_class=4)])
    c = Circuit(Feed("F", 208, 20), conductor("12 AWG"), 10, [Load("X", 1000)]).calculate()
    assert load_w(rack) == 400 and load_w(b) == b.ac_input_w and load_w(c) == 1000
    assert calculate(Ups("U", 10, 10), [rack, b, c, 100]).load_w == round(
        400 + b.ac_input_w + 1100, 2
    )
    for bad in (True, -1, "1 kW"):
        with pytest.raises(UpsError):
            load_w(bad)
