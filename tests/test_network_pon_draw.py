import pytest

from ictdesign.draw import to_svg
from ictdesign.draw.graph import Graph, topology
from ictdesign.network import pon
from ictdesign.network.pon import (
    Odn,
    PonError,
    budget_charts,
    budget_drawing,
    split_plan,
    stage_losses,
)


def test_stage_losses_by_hand():
    odn = pon.cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
    loss = stage_losses(odn, pon_class="gpon-b-plus")
    one_by_four = 9.7 - (2 * 0.30 + 3 * 0.5 + 2 * 0.1)
    assert one_by_four == pytest.approx(7.4, abs=0.01)  # the G.671 maximum at 1490 nm
    # The ONT matches the budget's own most loss.
    b = pon.ont_budgets(odn.graph, pon_class="gpon-b-plus", write=False)["ont-1"]
    assert loss["ont-1"] == pytest.approx(b.downstream.max_loss_db, abs=0.01)
    assert loss["s1-1"] < loss["s2-1"] < loss["ont-1"]
    up = stage_losses(odn, pon_class="gpon-b-plus", direction="upstream")
    assert up["ont-1"] == pytest.approx(b.upstream.max_loss_db, abs=0.01)
    with pytest.raises(PonError):
        stage_losses(odn, pon_class="gpon-b-plus", direction="sideways")


def test_split_plan_marks_the_worst_ont():
    odn = Odn(site="CO 1")
    odn.splitter("fdh-1", "olt", split="1:8", length_m=3000, kind="fdh", site="FDH 1")
    odn.ont("near", "fdh-1", length_m=100)
    odn.ont("far", "fdh-1", length_m=2500)
    d = split_plan(odn, pon_class="gpon-b-plus")
    assert "worst ONT far" in d.title
    svg = to_svg(d)
    assert "FAR · 2500 m" in svg and "1:8 FDH 1 · 3000 m" in svg
    assert "worst ONT" in svg  # the legend


def test_budget_charts_order_and_limits():
    odn = Odn()
    odn.splitter("fdh-1", "olt", split="1:8", length_m=3000, kind="fdh")
    for i, m in enumerate([120, 2600, 800]):
        odn.ont(f"ont-{i + 1}", "fdh-1", length_m=m)
    loss, down, up = budget_charts(odn, pon_class="xgs-pon-n1")
    assert loss.x == ("ont-2", "ont-3", "ont-1")  # most loss first
    assert loss.series[2].values == (29.0, 29.0, 29.0)
    assert loss.series[3].values == (14.0, 14.0, 14.0)
    assert "1577 nm" in down.title and "1270 nm" in up.title
    assert down.series[3].values[0] == pytest.approx(-27.0)


def test_many_onts_chart_by_position():
    odn = pon.cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
    loss, _, _ = budget_charts(odn, pon_class="gpon-b-plus")
    assert loss.x == tuple(range(1, 33))
    assert loss.notes == ("1 is ont-1; 32 is ont-32.",)
    d = budget_drawing(odn, pon_class="gpon-b-plus")
    assert d.title == "Power budget per ONT, GPON class B+"


def test_topology_keeps_a_kind_attribute():
    g = Graph()
    g.add_node("a", kind="fdh", tier=0)
    g.add_node("b", kind="terminal", tier=1)
    g.add_edge("a", "b", kind="drop", count=2)
    svg = to_svg(topology(g))  # a node or edge attribute named kind no longer clashes
    assert "fdh" in svg
