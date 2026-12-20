import math

import pytest

from ictdesign.network import pon
from ictdesign.network.pon import Odn, PonError
from ictdesign.network.pon.testing import acceptance, otdr_events, power_meter_limits
from ictdesign.optical.components import pon_splitter


@pytest.fixture
def odn():
    return pon.cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)


def test_splitter_steps_from_each_end_by_hand(odn):
    il8 = pon_splitter(8).il_db(1310)[1]
    from_ont = otdr_events(odn, "ont-1", side="ont", wavelength_nm=1310)
    step = {e.node: e.loss_db for e in from_ont.events}
    assert step["s2-1"] == pytest.approx(il8 + 1.0, abs=0.01)  # two connections at 0.5 dB
    from_olt = otdr_events(odn, "ont-1", side="olt", wavelength_nm=1310)
    step = {e.node: e.loss_db for e in from_olt.events}
    assert step["s2-1"] == pytest.approx(il8 + 1.0 - 5 * math.log10(8), abs=0.01)
    assert [e.branches for e in from_olt.events] == [1, 1, 4, 32]
    assert from_olt.events[-1].position_m == from_ont.events[-1].position_m == 2850.0


def test_tap_from_the_olt_sums_its_ports():
    t = Odn()
    t.splitter("tap-1", "olt", ratios=(10, 90), excess_loss_db=0.5, length_m=1000, kind="closure")
    t.ont("ont-1", "tap-1", length_m=200, port=0)
    t.ont("ont-2", "tap-1", length_m=200, port=1)
    ports = t.graph.nodes["tap-1"]["port_loss_db"]
    returned = sum(10 ** (-2 * x / 10) for x in ports)
    e = otdr_events(t, "ont-1", side="olt").events[1]
    assert e.loss_db == pytest.approx(-5 * math.log10(returned) + 1.0, abs=0.01)


def test_dead_zone_merges_close_events(odn):
    t = otdr_events(odn, "ont-1", side="olt", dead_zone_m=100)
    assert t.events[-1].merged_with == "s2-1"
    assert all(e.merged_with is None for e in t.events[:-1])


def test_power_meter_limits_match_the_budget_without_margin(odn):
    limits = power_meter_limits(odn)
    b = pon.ont_budgets(odn.graph, pon_class="gpon-b-plus", margin_db=0.0, write=False)["ont-1"]
    assert limits["ont-1"][1490] == pytest.approx(b.downstream.max_loss_db, abs=0.01)
    assert limits["ont-1"][1310] == pytest.approx(b.upstream.max_loss_db, abs=0.01)
    assert set(limits["ont-1"]) == {1270, 1310, 1490, 1550, 1577}


def test_acceptance(odn):
    ok = {f"ont-{i}": {1310: 22.0} for i in range(1, 33)}
    assert acceptance(odn, ok) == []
    found = acceptance(odn, {"ont-1": {1310: 23.0}, "ont-99": {1310: 1.0}})
    assert [p.kind for p in found] == ["loss", "unknown", "missing"]
    assert found[-1].severity == "warning" and len(found[-1].refs) == 31


def test_refusals(odn):
    with pytest.raises(PonError):
        otdr_events(odn, "ont-1", side="middle")
    with pytest.raises(PonError):
        otdr_events(odn, "ont-1", wavelength_nm=1490)
    with pytest.raises(PonError):
        otdr_events(odn, "nobody")
    with pytest.raises(PonError):
        power_meter_limits(odn, wavelengths=[1650])
