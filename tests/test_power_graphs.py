import pytest

from ictdesign.planning.graphs import (
    dc_failure,
    dc_graph,
    dc_n_minus_1,
    single_points_of_failure,
    ups_failure,
    ups_graph,
    ups_n_minus_1,
)
from ictdesign.power.batteries import Battery, DischargeTable
from ictdesign.power.conductors import conductor
from ictdesign.power.dc import Load, Plant, feed
from ictdesign.power.ups import Ups

TABLE = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)


def _ups(**kw):
    return Ups("UPS-1", module_kw=50, module_kva=50, modules=3, redundancy="N+1", **kw)


def test_ups_graph_by_mode():
    g = ups_graph(_ups(battery=Battery("B", cells=40, table=TABLE)))
    assert {"battery", "static-bypass", "maintenance-bypass"} <= set(g.nodes)
    assert [e for e in g.edges if e[1] == "output" and e[2]["conditioned"]]
    standby = ups_graph(_ups(mode="standby"), maintenance_bypass=False)
    assert "line" in standby.nodes and "static-bypass" not in standby.nodes
    assert not any(a["kind"] == "rectifier" for a in standby.nodes.values())


def test_ups_failures():
    u = _ups(battery=Battery("B", cells=40, table=TABLE))
    assert ups_failure(u, ["inverter:1"], 90_000).problems == ()
    on_battery = ups_failure(u, ["input"], 90_000)
    assert on_battery.carried and "on battery" in on_battery.problems[0].message
    assert on_battery.problems[0].warning
    bypass = ups_failure(u, ["inverter:1", "inverter:2"], 90_000)
    assert bypass.carried and "static bypass" in bypass.problems[0].message
    maint = ups_failure(u, ["inverter:1", "inverter:2", "static-bypass"], 90_000)
    assert "maintenance bypass" in maint.problems[0].message
    lost = ups_failure(u, ["inverter:1", "inverter:2", "static-bypass",
                           "maintenance-bypass"], 90_000)  # fmt: skip
    assert not lost.carried and lost.lost == ("output",)
    assert not ups_failure(u, ["output"], 90_000).carried
    with pytest.raises(KeyError, match="No node"):
        ups_failure(u, ["nope"], 1)


def test_ups_without_battery_loses_its_output_with_its_input():
    results = {f.failed: f for f in ups_n_minus_1(_ups(), 90_000)}
    assert not results[("input",)].carried
    assert all(f.carried for k, f in results.items() if k != ("input",))
    assert single_points_of_failure(ups_graph(_ups()), ["input"], ["output"]) == ["input"]


def test_standby_ups_runs_on_its_line_path():
    u = _ups(mode="standby", battery=Battery("B", cells=40, table=TABLE))
    assert ups_failure(u, ["inverter:1", "inverter:2", "inverter:3"], 90_000).problems == ()
    assert "on battery" in ups_failure(u, ["input"], 90_000).problems[0].message


def _plant():
    p = Plant("PL-1", rectifiers=3, rectifier_a=50)
    return p, [
        feed(p, "F-12", 100, conductor("1/0 AWG Cu"), 10, [Load("OLT-1", 3000)]),
        feed(p, "F-14", 40, conductor("6 AWG Cu"), 10, [Load("OLT-2", 600)]),
    ]


def test_dc_graph_and_failures():
    p, feeds = _plant()
    g = dc_graph(p, feeds)
    assert g.nodes["feed:F-12"]["load_a"] == feeds[0].current_a
    one = dc_failure(p, feeds, ["rectifier:1"])
    assert one.problems == () and one.available_kw == round(100 * p.min_v / 1000, 2)
    lost = dc_failure(p, feeds, ["feed:F-14"])
    assert not lost.carried and lost.lost == ("OLT-2",)
    ac = dc_failure(p, feeds, ["ac"])
    assert ac.carried and ac.problems[0].warning and "on battery" in ac.problems[0].message
    dead = dc_failure(p, feeds, ["ac", "battery"])
    assert not dead.carried and set(dead.lost) == {"OLT-1", "OLT-2"}


def test_dc_n_minus_1_names_the_single_points():
    p, feeds = _plant()
    failed = sorted(f.failed[0] for f in dc_n_minus_1(p, feeds) if not f.carried)
    assert failed == ["bdfb", "bus", "feed:F-12", "feed:F-14"]
