"""Streets and parcels, routing along street centerlines, and a neighborhood FTTH design."""

import ipaddress
import itertools
import json
import math
from collections import Counter

import pytest

from ictdesign import serialize
from ictdesign.network.pon import Odn, PonError, ont_budgets
from ictdesign.network.pon.ftth import (
    FIBER_COUNTS,
    SPLITTER_HEADER,
    bom,
    bom_table,
    design,
    splitter_schedule,
    usable,
)
from ictdesign.network.pon.ftth_views import loss_chart, pon_tree, route_plan
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.streets import Stop, build
from ictdesign.spaces.site import Site
from ictdesign.spaces.streets import Street, StreetError, frontage, neighborhood


@pytest.fixture(scope="module")
def town():
    return design(neighborhood(1000))


# --- spaces.streets ----------------------------------------------------------------------------


def test_the_same_seed_gives_the_same_neighborhood():
    a, b = neighborhood(300, seed=4), neighborhood(300, seed=4)
    assert a.parcels == b.parcels and a.streets == b.streets
    assert neighborhood(300, seed=5).parcels != a.parcels


def test_a_neighborhood_has_exactly_the_parcels_asked_for_and_none_overlap():
    site = neighborhood(1000)
    assert len(site.parcels) == 1000
    assert len({p.id for p in site.parcels}) == 1000
    assert len({p.address for p in site.parcels}) == 1000
    names = {s.name for s in site.streets}
    assert all(p.street in names for p in site.parcels)
    boxes = [(min(x for x, _ in p.outline), min(y for _, y in p.outline),
              max(x for x, _ in p.outline), max(y for _, y in p.outline))
             for p in site.parcels]  # fmt: skip
    for (a0, b0, a1, b1), (c0, d0, c1, d1) in itertools.combinations(boxes, 2):
        assert a1 <= c0 or c1 <= a0 or b1 <= d0 or d1 <= b0


def test_a_parcel_is_served_from_its_own_street_square_to_it():
    site = neighborhood(50, seed=2)
    for p in site.parcels:
        f = frontage(site, p)
        street = next(s for s in site.streets if s.name == p.street)
        assert f[1] == street.points[0][1]  # east-west streets: the frontage is due north or south
        assert f[0] == pytest.approx(p.centroid[0])


def test_a_lot_by_hand():
    from ictdesign.spaces.streets import Parcel

    p = Parcel("P-1", ((0, 0), (20000, 0), (20000, 40000), (0, 40000)), "Oak St", 112)
    assert p.centroid == (10000, 20000) and p.area_m2 == 800 and p.address == "112 Oak St"


def test_bad_neighborhoods_are_refused():
    with pytest.raises(StreetError):
        neighborhood(0)
    with pytest.raises(StreetError):
        neighborhood(10, frontage_m=(30, 20))
    with pytest.raises(StreetError):
        Street("Lone", ((0, 0),))


# --- routing.streets ---------------------------------------------------------------------------


def grid() -> Site:
    return Site("Grid", streets=[
        Street("Oak St", ((0, 0), (300000, 0))),
        Street("Elm St", ((0, 100000), (300000, 100000))),
        Street("1st Ave", ((0, 0), (0, 100000))),
        Street("2nd Ave", ((300000, 0), (300000, 100000)))])  # fmt: skip


def test_streets_meet_at_junctions_and_stops_tap_in():
    g = build(grid(), [Stop("A", (100000, 0)), Stop("B", (200000, 30000), "Oak St")])
    kinds = Counter(n.split(":")[0] for n in g.graph.nodes)
    assert kinds == {"junction": 4, "tap": 1, "stop": 2}
    assert g.nodes["A"] == g.taps["A"] == "stop:A"  # on the centerline: no lateral
    lateral = next(e for e in g.graph.edges if e.key == "lateral:B")
    assert lateral.length_mm == 30000
    assert all(n.kind == "structure" for n in g.graph.nodes.values())


def test_a_route_by_hand():
    g = build(grid(), [Stop("CO", (-20000, 0)), Stop("House", (150000, 120000), "Elm St")])
    r = g.route("CO", "House")
    assert r.length_mm == 20000 + 100000 + 150000 + 20000
    assert g.route("House", "CO").length_mm == r.length_mm


def test_the_tree_agrees_with_the_engine_everywhere():
    site = neighborhood(80, seed=3)
    stops = [Stop(p.id, p.centroid, p.street) for p in site.parcels]
    g = build(site, stops)
    tree = g.tree(stops[0].name)
    for s in stops[1:]:
        assert tree[g.nodes[s.name]][0] == g.route(stops[0].name, s.name).length_mm
        assert sum(e.length_mm for e in g.path(stops[0].name, tree, s.name)) == tree[
            g.nodes[s.name]][0]  # fmt: skip


def test_the_street_graph_is_stamped_by_what_it_was_built_from():
    a = build(grid(), [Stop("A", (1, 1))]).graph
    assert a.stamp == build(grid(), [Stop("A", (1, 1))]).graph.stamp
    assert a.stamp != build(grid(), [Stop("A", (2, 1))]).graph.stamp


def test_bad_street_graphs_are_refused():
    with pytest.raises(RoutingError):
        build(Site("Empty"), [])
    with pytest.raises(RoutingError):
        build(grid(), [Stop("A", (0, 0)), Stop("A", (1, 0))])
    with pytest.raises(RoutingError):
        build(grid(), [Stop("A", (0, 0), "Nowhere Rd")])
    with pytest.raises(RoutingError):
        build(grid(), []).route("A", "B")


# --- network.pon.odn: a leg's own splices and connectors ---------------------------------------


def test_a_leg_carries_its_own_splices_and_connectors():
    plain, counted = Odn(), Odn()
    for odn, kw in ((plain, {}), (counted, {"splices": 5, "connectors": 1})):
        odn.splitter("s", "olt", split="1:32", length_m=1000)
        odn.ont("o", "s", length_m=100, **kw)
    a = ont_budgets(plain.graph, pon_class="xgs-pon-n1")["o"].downstream.max_loss
    b = ont_budgets(counted.graph, pon_class="xgs-pon-n1")["o"].downstream.max_loss
    assert b.inp.splice_count == a.inp.splice_count + 3  # 5 in place of the default 2
    assert b.inp.connector_count == a.inp.connector_count + 1
    data = counted.to_dict()
    assert data["legs"][1]["splices"] == 5 and data["legs"][1]["connectors"] == 1
    assert serialize.from_dict(json.loads(counted.to_json())) == counted


def test_an_attenuator_on_a_leg_adds_to_both_least_and_most_loss():
    plain, padded = Odn(), Odn()
    for odn, db in ((plain, 0.0), (padded, 3.0)):
        odn.splitter("s", "olt", split="1:32", length_m=1000, attenuation_db=db)
        odn.ont("o", "s", length_m=100)
    a = ont_budgets(plain.graph, pon_class="xgs-pon-n1")["o"]
    b = ont_budgets(padded.graph, pon_class="xgs-pon-n1")["o"]
    assert math.isclose(b.min_loss_db - a.min_loss_db, 3)
    assert math.isclose(b.max_loss_db - a.max_loss_db, 3)
    assert padded.to_dict()["legs"][0]["attenuation_db"] == 3
    assert serialize.from_dict(json.loads(padded.to_json())) == padded
    with pytest.raises(PonError):
        Odn().splitter("s", "olt", split="1:32", length_m=1, attenuation_db=-1)


# --- network.pon.ftth --------------------------------------------------------------------------


def test_usable_shares():
    assert (usable(8, 15), usable(32, 15), usable(16, 15), usable(288, 15)) == (6, 27, 13, 244)
    assert usable(8, 0) == 8


def test_every_parcel_gets_one_ont_and_one_drop(town):
    parcels = {p.id for p in town.site.parcels}
    assert sorted(o.parcel for o in town.onts) == sorted(parcels)
    drops = [c for c in town.cables if c.level == "drop"]
    assert sorted(c.b for c in drops) == sorted(parcels)
    assert town.problems == []


def test_every_stage_keeps_its_spare_share(town):
    assert max(len(f.parcels) for f in town.fats) <= usable(8, 15)
    assert max(len(s.onts) for s in town.splitters) <= usable(32, 15)
    olts = Counter(s.olt_port.split("/")[0] for s in town.splitters)
    assert max(olts.values()) <= usable(16, 15) and len(olts) == town.olts
    for h in town.fdhs:
        assert 8 * len(h.fats) <= usable(288, 15) and len(h.splitters) <= usable(9, 15)
    for c in town.cables:
        if c.level != "drop":
            assert c.fibers in FIBER_COUNTS and c.working <= usable(c.fibers, 15)
            smaller = [n for n in FIBER_COUNTS if n < c.fibers]
            assert not smaller or c.working > usable(smaller[-1], 15)  # the smallest that fits


def test_feeders_carry_what_they_feed(town):
    by = {c.name: c for c in town.cables}
    for sc in town.splice_cases:
        f1 = next(c for c in town.cables if c.level == "F1" and c.b == sc.name)
        f2s = [c for c in town.cables if c.level == "F2" and c.a == sc.name]
        assert f1.working == sum(c.working for c in f2s)
        assert sorted(c.b for c in f2s) == sorted(sc.fdhs)
    for h in town.fdhs:
        assert by[f"F2-{h.name.split('-')[1]}"].working == len(h.splitters)


def test_distribution_cables_reach_every_fat_and_branch_from_their_parent(town):
    dist = [c for c in town.cables if c.level == "distribution"]
    assert sorted(f for c in dist for f in c.fats) == sorted(f.name for f in town.fats)
    names = {c.name for c in dist} | {h.name for h in town.fdhs}
    assert all(c.a in names for c in dist)
    kids = {c.name: [x for x in dist if x.parent == c.name] for c in dist}

    def fats(c) -> int:
        return len(c.fats) + sum(fats(x) for x in kids[c.name])

    for c in dist:
        assert c.working == 8 * fats(c)  # every port of every FAT on it or spliced on beyond
        assert all(math.dist(p, q) > 0 for p, q in itertools.pairwise(c.points))


def test_routes_are_the_engines_shortest(town):
    g = town.graph
    for o in town.onts[::37]:
        assert o.drop_m == pytest.approx(g.route(o.fat, o.parcel).length_mm / 1000 * 1.05,
                                         abs=0.06)  # fmt: skip
        assert o.distribution_m == pytest.approx(g.route(o.fdh, o.fat).length_mm / 1000 * 1.05,
                                                 abs=0.06)  # fmt: skip


def test_one_ont_by_hand(town):
    o = town.onts[0]
    b = town.budgets()[o.name].downstream.max_loss
    # OLT and ONT, the ODF, the splitter's two and the FAT port; CO, splice case and hub in,
    # then the hub's output, each branch closure and the FAT on the way out
    assert b.inp.connector_count == 2 + 1 + 2 + 1
    assert b.inp.splice_count == 3 + o.distribution_splices
    assert b.inp.length_km == pytest.approx(o.length_m / 1000, abs=1e-3)
    assert b.inp.wavelength_nm == 1577


def test_the_ip_plan_gives_each_output_its_own_address(town):
    ips = [ipaddress.ip_address(o.ip) for o in town.onts]
    assert len(set(ips)) == len(ips)
    nets = {s.name.split()[0]: ipaddress.ip_network(s.network) for s in town.ip.subnets}
    for o in town.onts:
        olt, port = o.olt_port.split("/")
        net = nets[olt]
        assert ipaddress.ip_address(o.ip) in net
        offset = 2 + (int(port) - 1) * 32 + o.output - 1  # the gateway, then output by output
        assert int(ipaddress.ip_address(o.ip)) == int(net.network_address) + offset
    assert [s.vlan for s in town.ip.subnets] == [100, 101, 102, 103]


def test_losses_and_their_problems(town):
    b = town.budgets()
    assert all(x.downstream.sensitivity_margin_db > 0 for x in b.values())
    assert all(x.upstream.sensitivity_margin_db > 0 for x in b.values())
    # every port gets the attenuator that lifts its least loss over the N1 floor of 14 dB
    assert all(x.min_loss_db >= 14 for x in b.values())
    assert town.check() == []


def test_each_port_gets_the_smallest_attenuator_that_closes_it(town):
    # a 1:32 can lose as little as G.671's minimum (13.3 dB), under the N1 floor of 14 dB
    bare = design(town.site, attenuators=())
    assert Counter(p.kind for p in bare.check()) == {"attenuator": 1000}
    assert all(s.attenuator_db == 0 for s in bare.splitters)
    least = {o: x.min_loss_db for o, x in bare.budgets().items()}
    for s in town.splitters:  # 1 dB is the smallest pad that lifts 13.3 dB over 14 dB
        assert 13 < min(least[o] for o in s.onts) < 14
        assert s.attenuator_db == 1
    i = SPLITTER_HEADER.index("Attenuator (dB)")
    assert {r[i] for r in splitter_schedule(town)} == {splitter_schedule(town)[0][i]}
    # with only a 15 dB pad on hand, it would sink the farthest ONT: every port is a problem
    big = design(town.site, attenuators=(15,))
    assert Counter(p.kind for p in big.problems) == {"budget": len(big.splitters)}
    assert all(s.attenuator_db == 0 for s in big.splitters)


def test_the_bill_of_materials_counts_the_design(town):
    by_item = Counter()
    for item, _, quantity, _ in bom(town):
        by_item[item] += quantity
    assert by_item["OLT"] == town.olts == 4
    assert by_item["ONT"] == len(town.onts) == 1000
    assert by_item["FDH"] == len(town.fdhs)
    assert by_item["Splitter"] == len(town.splitters)
    assert by_item["FAT"] == len(town.fats)
    assert by_item["Splice case"] == len(town.splice_cases)
    assert by_item["Attenuator"] == sum(s.attenuator_db > 0 for s in town.splitters)
    cable = sum(c.length_m for c in town.cables if c.level != "drop")
    listed = sum(r[2] for r in bom(town) if r[3] == "m" and r[0] != "Drop cable")
    assert abs(listed - cable) <= len(town.cables)  # each length rounds to a meter
    assert all(r[2] > 0 for r in bom(town))
    t = bom_table(town)
    assert t.height() > 0


def test_the_design_is_deterministic():
    a, b = design(neighborhood(150, seed=9)), design(neighborhood(150, seed=9))
    assert [(c.name, c.fibers, c.length_m, c.nodes) for c in a.cables] == [
        (c.name, c.fibers, c.length_m, c.nodes) for c in b.cables]  # fmt: skip
    assert a.onts == b.onts


def test_bad_designs_are_refused():
    site = neighborhood(20, seed=1)
    with pytest.raises(PonError):
        design(site, co="Nowhere")
    with pytest.raises(PonError):
        design(site, spare_pct=100)
    with pytest.raises(PonError):
        design(Site("Empty"))
    with pytest.raises(PonError):
        design(site, spare_pct=90)


def test_the_drawings(town):
    b = town.budgets()
    plan = route_plan(town)
    layers = {layer for _, _, layer in plan.walk()}
    assert {"parcels", "streets", "cables/f1", "cables/f2", "cables/distribution",
            "cables/drops", "equipment/fdhs", "legend"} <= layers  # fmt: skip
    texts = [it.text for it, _, _ in plan.walk() if hasattr(it, "text")]
    assert any("ictdesign.dev" in t and "CC BY 4.0" in t for t in texts)
    zoom = route_plan(town, hub="FDH-4", scale=2000)
    assert zoom.title == "Route plan: FDH-4" and zoom.view[2] < plan.view[2] * 2.5
    tree = pon_tree(town, b)
    assert tree.title == "PON tree: 42 splitters on 4 OLTs"
    assert loss_chart(town, b).title.startswith("Worst-case loss of 1000 ONTs")
    with pytest.raises(PonError):
        route_plan(town, hub="FDH-99")
