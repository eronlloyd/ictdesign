"""Tests for ictdesign.spaces.rack_cooling: a fitted rack's coolant flow, limits and units."""

import pytest

from ictdesign.cabling.rack_catalog import rack_sheets
from ictdesign.draw import to_svg
from ictdesign.spaces.cooling import CoolingError, Fluid
from ictdesign.spaces.fitted_racks import FittedRack, Placed, fitted_rack
from ictdesign.spaces.rack_cooling import (
    cdus_needed,
    coupling_drop_kpa,
    manifold_drop_kpa,
    rack_loop,
)
from ictdesign.spaces.rack_equipment import equipment
from ictdesign.spaces.rack_products import rack_product


@pytest.fixture(scope="module")
def mgx():
    return fitted_rack("mgx-1.2-example")


def _rack(load_w, frame="mgx"):
    return FittedRack(rack_product(frame), (Placed(10, equipment("mgx-compute-tray"), load_w),))


def test_the_flow_of_one_tray_by_hand():
    """20 kW with 85 % to PG25: 17 kW / (1.025 kg/L x 3.95 kJ/kgK x 10 K) x 60 = 25.2 L/min."""
    loop = rack_loop(_rack(20000))
    assert (loop.heat_kw, loop.liquid_kw, loop.air_kw) == (20, 17, 3)
    assert loop.flow_lpm == loop.branches[0].flow_lpm == pytest.approx(25.2, abs=0.05)
    # 25.2 / 17.79 x 10 K = 14.2 K brings it within a size 08 coupling.
    assert loop.least_rise_c == pytest.approx(14.2, abs=0.05)
    assert [(p.kind, p.severity, p.refs) for p in loop.check()] == [("coupling", "warning", (10,))]
    assert not rack_loop(_rack(20000), rise_c=loop.least_rise_c).check()


def test_the_trays_share_the_rack_s_heat(mgx):
    loop = rack_loop(mgx)
    assert len(loop.branches) == 27
    assert sum(b.liquid_kw for b in loop.branches) == pytest.approx(loop.liquid_kw, abs=0.2)
    assert sum(b.flow_lpm for b in loop.branches) == pytest.approx(loop.flow_lpm, abs=1)
    assert rack_loop(mgx, coolant="water").flow_lpm < loop.flow_lpm  # water carries more heat


def test_the_example_rack_is_over_its_loop(mgx):
    assert [p.kind for p in rack_loop(mgx).check()] == ["heat", "flow", "coupling", "air"]
    least = rack_loop(mgx).least_rise_c
    assert [p.kind for p in rack_loop(mgx, rise_c=least).check()] == ["heat", "air"]
    assert [p.kind for p in rack_loop(mgx, rise_c=least, rear_door_kw=60).check()] == ["heat"]


def test_a_return_over_what_a_coupling_works_at(mgx):
    assert rack_loop(mgx, supply_c=45, rise_c=20).return_c == 65
    assert "temperature" not in {p.kind for p in rack_loop(mgx, supply_c=45, rise_c=20).check()}
    assert "temperature" in {p.kind for p in rack_loop(mgx, supply_c=46, rise_c=20).check()}


def test_what_can_not_be_worked_out(mgx):
    with pytest.raises(CoolingError, match="No liquid cooled tray"):
        rack_loop(_rack(None))
    with pytest.raises(CoolingError, match="from 0 to 1"):
        rack_loop(mgx, liquid_fraction=85)
    with pytest.raises(CoolingError, match="No liquid share"):
        rack_loop(_rack(1000, "orv3"))
    with pytest.raises(CoolingError, match="lower liquid_fraction"):
        rack_loop(mgx, liquid_fraction=1)
    with pytest.raises(CoolingError, match="No flow factor"):
        coupling_drop_kpa("mqd-02", 1)
    with pytest.raises(CoolingError, match="No pressure drop"):
        manifold_drop_kpa(10, "x")
    with pytest.raises(CoolingError, match="ask its maker"):
        manifold_drop_kpa(81)
    with pytest.raises(CoolingError, match="not known"):
        cdus_needed([], "rear-door-hx")
    with pytest.raises(CoolingError, match="one rack or more"):
        cdus_needed([])


def test_a_tray_with_no_load_is_named():
    rack = FittedRack(rack_product("mgx"), (Placed(10, equipment("mgx-compute-tray"), 9000),
                                            Placed(18, equipment("mgx-switch-tray"))))  # fmt: skip
    (p,) = rack_loop(rack).check()
    assert p.kind == "load" and "Interconnect switch tray" in p.message


def test_pressure_drops_by_hand():
    """At Cv 3.6, 3.6 gal/min (13.63 L/min) of water drops 1 psi, 6.9 kPa."""
    assert coupling_drop_kpa("uqd-08", 3.6 * 3.785411784, "water") == 6.9
    heavy = Fluid("x", "Heavy", 1994, 1.0)
    assert coupling_drop_kpa("uqd-08", 3.6 * 3.785411784, heavy) == 13.8
    # The published curve gives about 0.9 psi at 40 L/min and 3.4 psi at 80.
    assert manifold_drop_kpa(40) == pytest.approx(0.91 * 6.895, rel=0.03)
    assert manifold_drop_kpa(80) == pytest.approx(3.44 * 6.895, rel=0.03)


def test_units_are_counted_by_flow_or_heat_whichever_is_more(mgx):
    at_10, at_20 = rack_loop(mgx, rise_c=10), rack_loop(mgx, rise_c=20)
    assert cdus_needed([at_10] * 4) == 2  # 2,472 L/min, 1,668 kW: 1,893 L/min each
    assert cdus_needed([at_20] * 5) == 2  # 1,545 L/min, 2,086 kW: 2,000 kW each
    assert cdus_needed([at_20], spare=1) == 2


def test_the_rack_sheet_shows_the_flow(mgx):
    assert ">Liquid cooling<" in to_svg(rack_sheets(mgx)[0])
    dry = FittedRack(rack_product("two-post-45u"), (Placed(1, equipment("management-switch-1ru"),
                                                          100),))  # fmt: skip
    assert "Liquid cooling" not in to_svg(rack_sheets(dry)[0])
