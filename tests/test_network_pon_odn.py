import math

import pytest

from ictdesign.network import pon
from ictdesign.network.pon import Odn, PonError
from ictdesign.optical.components import pon_splitter


def test_cascaded_matches_gpon():
    a = pon.cascaded([8, 4], 2000, distribution_m=[400], drop_m=60)
    b = pon.gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
    la = pon.ont_losses(a.graph, write=False)
    lb = pon.ont_losses(b, write=False)
    assert set(la) == set(lb)
    assert all(la[n].loss.total_db == pytest.approx(lb[n].loss.total_db) for n in la)
    assert a.graph.nodes["s1-1"]["kind"] == "cabinet"
    assert a.graph.nodes["s2-1"]["kind"] == "terminal"
    assert a.spare_legs() == {}


def test_spare_legs_and_partial_fill():
    c = pon.centralized(32, 3000, distribution_m=400, drop_m=50, onts=20)
    assert c.spare_legs() == {"fdh-1": 12}
    k = pon.cascaded([4, 8], 1000, onts=10)
    assert k.spare_legs() == {"s2-2": 6, "s2-3": 8, "s2-4": 8}
    with pytest.raises(PonError):
        pon.centralized(8, 100, onts=9)


def test_tap_loss_by_hand():
    # A 20/80 tap with 0.4 dB excess loss: the drop loses 10·log10(5) + 0.4, the through leg
    # 10·log10(1.25) + 0.4. The ONT behind the drop and a 1:4 sees that plus the 1:4's G.671
    # maximum at 1490 nm.
    o = Odn()
    o.splitter("tap", "olt", ratios=(20, 80), excess_loss_db=0.4, length_m=1000, kind="closure")
    o.splitter("t1", "tap", split="1:4", port=0, length_m=0, kind="terminal")
    o.splitter("t2", "tap", split="1:4", port=1, length_m=500, kind="terminal")
    o.ont("a", "t1", length_m=50)
    o.ont("b", "t2", length_m=50)
    drop, through = 10 * math.log10(5) + 0.4, 10 * math.log10(1.25) + 0.4
    assert o.graph.nodes["tap"]["port_loss_db"] == pytest.approx([drop, through])
    loss = pon.ont_losses(o.graph, write=False)
    four = pon_splitter(4).il_db(1490)[1]
    a, b = loss["a"].loss, loss["b"].loss
    assert sum(i.loss_db for i in a.items if i.key == "other") == pytest.approx(drop + four)
    assert sum(i.loss_db for i in b.items if i.key == "other") == pytest.approx(through + four)
    # The least loss takes the port loss too, with the 1:4's G.671 minimum.
    least = pon.ont_budgets(o.graph, write=False)["a"].downstream.min_loss_db
    assert least == pytest.approx(drop + pon_splitter(4).il_db(1490)[0])
    assert o.spare_legs() == {"t1": 3, "t2": 3}


def test_port_losses_from_the_data_sheet_and_their_minimum():
    o = Odn()
    o.splitter("u", "olt", ratios=(30, 70), port_loss_db=(5.6, 1.9), length_m=100)
    o.ont("x", "u", port=1, length_m=10)
    o.graph.nodes["u"]["port_min_loss_db"] = [5.1, 1.5]
    b = pon.ont_budgets(o.graph, write=False)["x"]
    assert sum(i.loss_db for i in b.downstream.max_loss.items if i.key == "other") == 1.9
    assert b.downstream.min_loss_db == pytest.approx(1.5)


def test_return_loss_sees_each_output_of_a_tap():
    o = Odn()
    o.splitter("tap", "olt", ratios=(10, 90), excess_loss_db=0.5, length_m=1000)
    o.ont("a", "tap", port=0, length_m=50)
    o.ont("b", "tap", port=1, length_m=50)
    r = pon.odn_return_loss(o.graph, rl_grade="2", backscatter_db=None, write=False)
    mated, refl = 10**-4.5, 10**-5.5
    ports = o.graph.nodes["tap"]["port_loss_db"]

    def seen(x, loss):
        return x * 10 ** (-2 * loss / 10)

    total = mated + seen(mated + refl, 0.3)
    for p in ports:
        total += seen(mated, 0.3 + p) + seen(mated, 0.3 + p + 0.015)
    assert r.from_olt_db == pytest.approx(-10 * math.log10(total))


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda o: o.splitter("s", "olt", length_m=1), "not both"),
        (lambda o: o.splitter("s", "olt", split="1:32", ratios=(50, 50), length_m=1), "not both"),
        (lambda o: o.splitter("s", "olt", split="1x8", length_m=1), "not a ratio"),
        (lambda o: o.splitter("s", "olt", split="1:128", length_m=1), "G.671 sets no PON"),
        (lambda o: o.splitter("s", "olt", ratios=(10, 90), length_m=1), "data sheet"),
        (lambda o: o.splitter("s", "olt", ratios=(10, 80), excess_loss_db=0.5, length_m=1), "100"),
        (lambda o: o.splitter("s", "olt", ratios=(50, 50), excess_loss_db=9, length_m=1), "range"),
        (lambda o: o.splitter("s", "olt", ratios=(50, 50), port_loss_db=(3,), length_m=1), "one"),
        (lambda o: o.splitter("s", "olt", split="1:8", reach="far", length_m=1), "reach"),
        (lambda o: o.splitter("s", "olt", split="1:8", length_m=1, kind="hut"), "kind of site"),
        (lambda o: o.ont("x", "nowhere", length_m=1), "not the OLT"),
        (lambda o: o.ont("x", "olt", length_m=-1), "out of range"),
        (lambda o: (o.ont("x", "olt", length_m=1), o.ont("y", "olt", length_m=1)), "no output"),
        (lambda o: (o.ont("x", "olt", length_m=1), o.ont("x", "olt", length_m=1)), "already"),
    ],
)
def test_builder_errors(build, message):
    with pytest.raises(PonError, match=message):
        build(Odn())


def test_unbalanced_needs_a_port():
    o = Odn()
    o.splitter("u", "olt", ratios=(50, 50), excess_loss_db=0.3, length_m=1)
    with pytest.raises(PonError, match="Name the output"):
        o.ont("x", "u", length_m=1)
    o.ont("x", "u", port=0, length_m=1)
    with pytest.raises(PonError, match="already in use"):
        o.ont("y", "u", port=0, length_m=1)
    # A graph whose unbalanced edge lost its port is refused when analyzed.
    for e in o.graph.edges:
        e.attrs.pop("port", None)
    with pytest.raises(PonError, match="names no port"):
        pon.ont_losses(o.graph)


def test_tapped_builder():
    t = pon.tapped([10, 20], 8, feeder_m=1000, spacing_m=300, excess_loss_db=0.5)
    onts = [n for n, a in t.graph.nodes.items() if a["role"] == "ont"]
    assert len(onts) == 24
    assert t.graph.nodes["tap-2"]["site"] == "CLOSURE 2"
    # A 10 % tap and a 1:8 leave B+ less than the 3 dB to keep; C+ has room.
    assert pon.port_reach(t.graph, pon_class="gpon-b-plus", write=False).passes
    tight = pon.port_reach(t.graph, pon_class="gpon-b-plus", margin_db=3, write=False)
    assert tight.onts["ont-1"].limit == "power budget" and not tight.onts["ont-1"].passes
    assert pon.port_reach(t.graph, pon_class="gpon-c-plus", write=False).passes
    with pytest.raises(PonError):
        pon.tapped([], 4, feeder_m=1, spacing_m=1, excess_loss_db=0.5)
    with pytest.raises(PonError):
        pon.tapped([100], 4, feeder_m=1, spacing_m=1, excess_loss_db=0.5)
