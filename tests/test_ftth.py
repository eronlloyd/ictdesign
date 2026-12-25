"""Streets and parcels, routing along street centerlines, and a neighborhood FTTH design."""

import ipaddress
import itertools
import json
import math
from collections import Counter

import pytest

from ictdesign import serialize
from ictdesign.draw.shapes import Text
from ictdesign.network.pon import Odn, PonError, ont_budgets
from ictdesign.network.pon.ftth import (
    FIBER_COUNTS,
    SPLITTER_HEADER,
    address_schedule,
    address_table,
    bom,
    bom_table,
    design,
    splitter_schedule,
    usable,
)
from ictdesign.network.pon.ftth_views import (
    loss_chart,
    page_anchor,
    pon_tree,
    report,
    report_pdf,
    route_plan,
    splitter_sheet,
)
from ictdesign.routing.graph import RoutingError
from ictdesign.routing.streets import Stop, along, build
from ictdesign.spaces import towns
from ictdesign.spaces.site import Site
from ictdesign.spaces.streets import ROUTED, Parcel, Street, StreetError, frontage, neighborhood


@pytest.fixture(scope="module")
def town():
    return design(towns.town(1000))


# --- spaces.streets ----------------------------------------------------------------------------


def test_the_same_seed_gives_the_same_neighborhood():
    a, b = neighborhood(300, seed=4), neighborhood(300, seed=4)
    assert a.parcels == b.parcels and a.streets == b.streets
    assert neighborhood(300, seed=5).parcels != a.parcels


def _inside(p, outline) -> bool:
    """Whether point p is inside a polygon (ray casting; on an edge counts as outside)."""
    x, y = p
    hit = False
    for (x0, y0), (x1, y1) in zip(outline, outline[1:] + outline[:1], strict=True):
        dx, dy = x1 - x0, y1 - y0
        t = max(0, min(1, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
        if math.dist(p, (x0 + t * dx, y0 + t * dy)) < 1:  # on its edge, to the mm
            return False
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def _box(outline):
    xs, ys = zip(*outline, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def test_a_neighborhood_has_exactly_the_parcels_asked_for_and_none_overlap():
    site = neighborhood(1000)
    served = [p for p in site.parcels if p.use != "central office"]
    assert len(served) == 1000 and len(site.parcels) == 1001
    assert len({p.id for p in site.parcels}) == 1001
    assert len({p.address for p in site.parcels}) == 1001
    names = {s.name for s in site.streets}
    assert all(p.street in names for p in site.parcels)
    boxes = [_box(p.outline) for p in site.parcels]
    for i, j in itertools.combinations(range(len(boxes)), 2):
        (a0, b0, a1, b1), (c0, d0, c1, d1) = boxes[i], boxes[j]
        if a1 <= c0 or c1 <= a0 or b1 <= d0 or d1 <= b0:
            continue  # neighbors at most share an edge: no corner or centroid of one in the other
        p, q = site.parcels[i], site.parcels[j]
        assert not any(_inside(v, q.outline) for v in (*p.outline, p.centroid))
        assert not any(_inside(v, p.outline) for v in (*q.outline, q.centroid))


def test_lots_are_zoned_and_the_central_office_stands_on_its_own():
    site = neighborhood(1000)
    uses = Counter(p.use for p in site.parcels)
    assert uses["central office"] == 1 and uses["commercial"] > 0 and uses["industrial"] > 0
    mean = {u: sum(p.area_m2 for p in site.parcels if p.use == u) / n for u, n in uses.items()}
    assert mean["residential"] < mean["commercial"] < mean["industrial"]
    lot = next(p for p in site.parcels if p.use == "central office")
    co = next(b for b in site.buildings if b.name == "CO")
    assert all(_inside(v, lot.outline) for v in co.footprint)  # in the map, on its lot
    assert lot.street == next(s.name for s in site.streets if s.kind == "collector")
    flat = neighborhood(200, seed=3, curve_m=0, commercial_pct=0, industrial_pct=0)
    assert {p.use for p in flat.parcels} == {"residential", "central office"}
    for s in flat.streets:  # straight: every street a line due east or due south
        assert len({q[1] for q in s.points}) == 1 or len({q[0] for q in s.points}) == 1


def test_a_parcel_is_served_from_its_own_street_square_to_it():
    site = neighborhood(50, seed=2)
    for p in site.parcels:
        f = frontage(site, p)
        street = next(s for s in site.streets if s.name == p.street)
        q = along(street.points, p.centroid)[1]
        assert math.dist(f, q) < 1  # the nearest point of its own street, to the mm
        assert math.dist(f, p.centroid) < (110 if p.use == "industrial" else 40) * 1000


def test_a_lot_by_hand():
    p = Parcel("P-1", ((0, 0), (20000, 0), (20000, 40000), (0, 40000)), "Oak St", 112)
    assert p.centroid == (10000, 20000) and p.area_m2 == 800 and p.address == "112 Oak St"


def test_bad_neighborhoods_are_refused():
    with pytest.raises(StreetError):
        neighborhood(0)
    with pytest.raises(StreetError):
        neighborhood(10, frontage_m=(30, 20))
    with pytest.raises(StreetError):
        Street("Lone", ((0, 0),))
    with pytest.raises(StreetError):
        neighborhood(10, curve_m=70)
    with pytest.raises(StreetError):
        neighborhood(10, commercial_pct=-1)
    with pytest.raises(StreetError):
        Parcel("P-1", ((0, 0), (1, 0), (1, 1)), "Oak St", use="farm")


# --- spaces.towns ------------------------------------------------------------------------------


def _no_overlaps(parcels):
    boxes = [_box(p.outline) for p in parcels]
    for i, j in itertools.combinations(range(len(boxes)), 2):
        (a0, b0, a1, b1), (c0, d0, c1, d1) = boxes[i], boxes[j]
        if a1 <= c0 or c1 <= a0 or b1 <= d0 or d1 <= b0:
            continue
        p, q = parcels[i], parcels[j]
        assert not any(_inside(v, q.outline) for v in (*p.outline, p.centroid)), (p.id, q.id)
        assert not any(_inside(v, p.outline) for v in (*q.outline, q.centroid)), (p.id, q.id)


@pytest.fixture(scope="module")
def mapped():
    return towns.town(1000)


def test_a_town_has_exactly_the_parcels_asked_for_and_none_overlap(mapped):
    served = [p for p in mapped.parcels if p.use != "central office"]
    assert len(served) == 1000 and len(mapped.parcels) == 1001
    assert len({p.id for p in mapped.parcels}) == 1001
    assert len({p.address for p in mapped.parcels}) == 1001
    _no_overlaps(mapped.parcels)


def test_a_town_keeps_its_lots_off_the_streets_rail_and_creek(mapped):
    boxes = [(_box(p.outline), p) for p in mapped.parcels]
    for s in mapped.streets:
        for a, b in itertools.pairwise(s.points):
            for k in range(4):  # points along each piece of the centerline
                t = k / 4
                q = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
                for (x0, y0, x1, y1), p in boxes:
                    if x0 < q[0] < x1 and y0 < q[1] < y1:
                        assert not _inside(q, p.outline), (s.name, p.id)


def test_a_town_grows_in_layers(mapped):
    kinds = Counter(s.kind for s in mapped.streets)
    assert set(kinds) == {"arterial", "collector", "local", "alley", "rail", "creek"}
    assert kinds["rail"] == kinds["creek"] == kinds["arterial"] == 1 and kinds["alley"] > 2
    names = {s.name for s in mapped.streets}
    assert {"Main St", "Old Pike", "Railroad Ave", "1st St"} <= names
    assert any(n.endswith(" Ct") for n in names)  # cul-de-sacs off the suburban collectors
    assert all(p.street in names for p in mapped.parcels)
    routed = {s.name for s in mapped.streets if s.kind in ROUTED}
    assert all(p.street in routed for p in mapped.parcels)  # every lot fronts a street
    uses = Counter(p.use for p in mapped.parcels)
    assert uses["central office"] == 1 and uses["commercial"] > 0 and uses["industrial"] > 0
    area = {u: sum(p.area_m2 for p in mapped.parcels if p.use == u) / n for u, n in uses.items()}
    assert area["residential"] < area["commercial"] < area["industrial"]
    main = [p for p in mapped.parcels if p.street == "Main St"]
    rowhouses = [p for p in main if p.use == "residential"]
    suburban = [p for p in mapped.parcels if p.street.endswith((" Ct", " Ln", " Dr", " Cir"))]
    mean = lambda ps: sum(p.area_m2 for p in ps) / len(ps)  # noqa: E731 (local shorthand)
    assert mean(rowhouses) < mean(suburban) / 2  # narrow rowhouses in the core, wider lots out


def test_a_bent_grid_is_not_a_town(mapped):
    # the convention from the 2026-12-18 review: a base map grows like a real town
    assert towns.check(mapped) == []
    found = towns.check(neighborhood(300, curve_m=30))
    assert [p.refs[0] for p in found] == ["alleys", "arterial", "barrier", "dead-ends", "loops"]
    assert all(p.kind == "pattern" and p.warning and "convention" in p.source for p in found)
    lost = Site("Lost", streets=mapped.streets, parcels=[Parcel("X", ((0, 0), (1, 0), (1, 1)),
                                                                "Rail line")])  # fmt: skip
    assert [(p.kind, p.refs) for p in towns.check(lost)] == [("frontage", ("X",))]


def test_the_central_office_stands_on_main_street(mapped):
    lot = mapped.parcels[-1]
    assert (lot.id, lot.use, lot.street) == ("P-CO", "central office", "Main St")
    co = next(b for b in mapped.buildings if b.name == "CO")
    assert all(_inside(v, lot.outline) for v in co.footprint)


def test_the_same_seed_gives_the_same_town():
    a, b = towns.town(300, seed=4), towns.town(300, seed=4)
    assert a.parcels == b.parcels and a.streets == b.streets
    assert towns.town(300, seed=5).parcels != a.parcels
    small = towns.town(40, seed=2)
    assert len(small.parcels) == 41
    _no_overlaps(small.parcels)


def test_cables_never_run_along_the_rail_line_or_creek(town):
    banned = {s.name for s in town.site.streets if s.kind not in ROUTED}
    assert banned and not any(e.pathway in banned for c in town.cables for e in c.edges)


def test_bad_towns_are_refused():
    with pytest.raises(StreetError, match="one parcel or more"):
        towns.town(0)
    with pytest.raises(StreetError, match="vacant share"):
        towns.town(10, vacant_pct=60)
    with pytest.raises(StreetError, match="at most 5000"):
        towns.town(towns.MAX_PARCELS + 1)
    with pytest.raises(StreetError, match="vacant share"):
        towns.town(10, vacant_pct=-1)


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


def test_a_loop_street_meets_its_collector_at_two_junctions():
    # Loop Ln leaves Main St at x = 0 and comes back to it at x = 100 m
    site = Site("Loop", streets=[
        Street("Main St", ((-50000, 0), (150000, 0)), "collector"),
        Street("Loop Ln", ((0, 0), (0, 80000), (100000, 80000), (100000, 0)))])  # fmt: skip
    g = build(site, [Stop("A", (-50000, 0)), Stop("B", (150000, 0))])
    junctions = sorted(n for n in g.graph.nodes if n.startswith("junction:"))
    assert junctions == ["junction:Loop Ln/Main St", "junction:Loop Ln/Main St#2"]
    assert g.route("A", "B").length_mm == 200000  # along Main St, never through the loop
    assert g.tree("A")[g.nodes["B"]][0] == 200000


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
    parcels = {p.id for p in town.site.parcels if p.use != "central office"}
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


def test_every_fat_stands_on_its_street(town):
    # a FAT off the centerline, even by a millimeter, would be a branch of its own
    assert all(town.graph.nodes[f.name] == town.graph.taps[f.name] for f in town.fats)
    assert (
        sum(1 for c in town.cables if c.level == "distribution" and c.parent) < len(town.fats) / 2
    )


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
    for field in ("ip", "ip6", "wan", "wan6", "prefix"):
        values = [getattr(o, field) for o in town.onts]
        assert len(set(values)) == len(values) == 1000
    v4 = {s.name: ipaddress.ip_network(s.network) for s in town.ip.subnets}
    v6 = {s.name: ipaddress.ip_network(s.network) for s in town.ip6.subnets}
    for o in town.onts:
        olt, port = o.olt_port.split("/")
        n = (int(port) - 1) * 32 + o.output - 1  # the gateway, then output by output
        for plan, addr, name in (
            (v4, o.ip, "ONT management"),
            (v4, o.wan, "subscribers"),
            (v6, o.ip6, "ONT management"),
            (v6, o.wan6, "subscribers"),
        ):
            net = plan[f"{olt} {name}"]
            assert int(ipaddress.ip_address(addr)) == int(net.network_address) + 2 + n
        pd = ipaddress.ip_network(o.prefix)
        assert pd.prefixlen == 56 and pd.subnet_of(v6[f"{olt} delegated prefixes"])
    assert [s.vlan for s in town.ip.subnets if "ONT" in s.name] == [100, 101, 102, 103]
    assert [s.vlan for s in town.ip.subnets if "subscribers" in s.name] == [200, 201, 202, 203]


def test_the_ip_plan_counts_every_host(town):
    for plan in (town.ip, town.ip6):
        names = {s.name for s in plan.subnets}
        assert "CO management" in names
        assert {f"OLT-{i} uplink" for i in range(1, 5)} <= names
        co = plan.subnet("CO management")
        assert co.hosts == town.olts + 1 <= co.capacity  # the OLTs and the aggregation switch
        for i in range(1, 5):  # every splitter output an OLT feeds, spares included
            outputs = 32 * sum(s.olt_port.startswith(f"OLT-{i}/") for s in town.splitters)
            for name in ("ONT management", "subscribers"):
                s = plan.subnet(f"OLT-{i} {name}")
                assert s.hosts == outputs <= s.capacity
    assert {s.prefixlen for s in town.ip6.subnets if "management" in s.name} == {64}
    rows = address_schedule(town)
    assert rows[0] == ("ONT-P-0001", f"{town.onts[0].olt_port}/{town.onts[0].output}",
                       rows[0][2], town.onts[0].ip, town.onts[0].ip6, rows[0][5],
                       town.onts[0].wan, town.onts[0].wan6, town.onts[0].prefix)  # fmt: skip
    assert len(address_table(town, rows=10).rows) == 10
    with pytest.raises(PonError):
        design(town.site, block6="10.0.0.0/8")
    with pytest.raises(PonError):
        design(town.site, block="10.64.0.0/26")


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
    assert tree.title == "PON tree: 41 splitters on 4 OLTs"
    assert loss_chart(town, b).title.startswith("Worst-case loss of 1000 ONTs")
    with pytest.raises(PonError):
        route_plan(town, hub="FDH-99")


def test_each_splice_case_feeds_consecutive_olt_ports(town):
    cases = [next(h.splice_case for h in town.fdhs if h.name == s.fdh) for s in town.splitters]
    runs = [c for i, c in enumerate(cases) if i == 0 or c != cases[i - 1]]
    assert len(runs) == len(set(runs)) == len(town.splice_cases)
    ports = [s.olt_port for s in town.splitters]
    assert ports == sorted(ports, key=lambda p: [int(v) for v in p[4:].split("/")])


def test_the_route_plan_puts_each_cabling_level_on_its_own_layer(town):
    from ictdesign.draw.pdf import pdf_file

    plan = route_plan(town)
    labels = {plan.layers[n].label for n in plan.layers if n.startswith("cables/")}
    assert labels == {"F1 feeder", "F2 feeder", "Distribution", "Drops"}
    pdf = pdf_file(plan)
    for label in labels:
        assert f"/Name ({label})".encode() in pdf  # an optional content group a level


def test_the_report_links_its_pages(town):
    import re

    pages = report(town)
    anchors = [p.anchor for p in pages]
    assert len(anchors) == len(set(anchors)) == 6 + len(town.fdhs) + len(town.splitters)
    assert anchors[:6] == ["route-plan", "pon-tree", "losses", "ip-v4", "ip-v6", "bom"]

    def hrefs(items):
        for it in items:
            if getattr(it, "meta", None) is not None and it.meta.href:
                yield it.meta.href
            yield from hrefs(getattr(it, "items", ()))

    for p in pages:  # every link goes to a page of the report
        assert {h[1:] for h in hrefs(p.items)} <= set(anchors)
    tree = pages[1]
    assert {h[1:] for h in hrefs(tree.items)} >= {page_anchor(s.name) for s in town.splitters}
    pdf = report_pdf(town, invariant=True)
    assert pdf.startswith(b"%PDF") and len(re.findall(rb"/Subtype /Link", pdf)) > 200


def test_a_splitter_sheet_lists_every_output(town):
    s = town.splitters[0]
    sheet = splitter_sheet(town, s.name)
    assert sheet.anchor == page_anchor(s.name) == s.name.replace("/", "-")
    texts = [it.text for it in sheet.items if isinstance(it, Text)]
    onts = {o.name: o for o in town.onts}
    first = onts[s.onts[0]]
    assert first.address in str(sheet.items) and first.ip6 in str(sheet.items)
    assert any(t.startswith("Splitter") for t in texts)
    with pytest.raises(PonError):
        splitter_sheet(town, "FDH-99/S1")


# --- pathways.pole_lines and the design on them -------------------------------------------------


@pytest.fixture(scope="module")
def poled(mapped):
    from ictdesign.pathways.pole_lines import pole_lines

    return pole_lines(mapped)


@pytest.fixture(scope="module")
def aerial(poled):
    return design(poled, guide="aerial")


def test_pole_lines_run_in_the_right_of_way_and_never_in_a_lot(poled):
    from ictdesign.pathways.pole_lines import SPAN_M

    spans = [w for w in poled.pathways if w.kind == "aerial"]
    assert spans and all(w.length_m <= SPAN_M for w in spans)
    routed = [s for s in poled.streets if s.kind in ROUTED]
    for p in poled.poles:
        q = (p.x_mm, p.y_mm)
        gap = min(along(s.points, q)[1] and math.dist(along(s.points, q)[1], q) for s in routed)
        assert gap <= 10000  # within the widest half right of way, 10 m
        assert not any(_inside(q, lot.outline) for lot in poled.parcels), p.tag
    tags = {p.tag for p in poled.poles}
    assert all(w.a in tags and w.b in tags for w in spans)


def test_every_pole_line_joins_the_rest(poled):
    from ictdesign.routing.site import build as site_graph

    g = site_graph(poled)
    adj: dict[str, set[str]] = {}
    for e in g.edges:
        adj.setdefault(e.a, set()).add(e.b)
        adj.setdefault(e.b, set()).add(e.a)
    seen, todo = set(), [next(iter(adj))]
    while todo:
        n = todo.pop()
        if n not in seen:
            seen.add(n)
            todo += adj[n]
    assert seen == set(adj) and len(seen) == len(poled.poles)


def test_rowhouse_streets_keep_their_poles_in_the_alleys(mapped, poled):
    from ictdesign.pathways.pole_lines import lines, pole_lines

    names = {s.name for s in poled.systems}
    assert "Main Alley pole line" in names and "Main St pole line" not in names
    assert "1st St pole line" in names  # a cross street of the core joins the alleys
    plain = [s.name for s in lines(mapped, alleys=False)]
    assert "Main St" in plain and not any("Alley" in n for n in plain)
    assert pole_lines(mapped, alleys=False, guy_angle_deg=-1).poles[0].guys == ()


def test_spans_record_what_they_cross_and_clear_the_rails(poled):
    from ictdesign.pathways.pole_lines import RAIL_HEIGHT_M, RAIL_POLE_LENGTH_M

    over = [w for w in poled.pathways if any(c.surface == "railroad" for c in w.crossings)]
    assert over and all(w.heights_m == (RAIL_HEIGHT_M, RAIL_HEIGHT_M) for w in over)
    tall = {p.tag: p.length_m for p in poled.poles}
    assert all(tall[w.a] == tall[w.b] == RAIL_POLE_LENGTH_M for w in over)
    roads = [c for w in poled.pathways for c in w.crossings if c.surface == "road"]
    assert roads and all(c.label for c in roads)


def test_dead_ends_are_guyed_away_from_their_span(poled):
    ends = Counter(t for w in poled.pathways for t in (w.a, w.b))
    pole = {p.tag: p for p in poled.poles}
    for tag, n in ends.items():
        if n == 1:
            p, w = pole[tag], next(x for x in poled.pathways if tag in (x.a, x.b))
            other = w.points[1] if w.a == tag else w.points[0]
            gx, gy = p.guys[0].direction
            assert gx * (other[0] - p.x_mm) + gy * (other[1] - p.y_mm) < 0  # pulls back


def test_lines_that_only_cross_never_meet_unless_asked():
    site = Site("X", streets=[Street("A St", ((0, 0), (100000, 0))),
                              Street("B St", ((50000, -50000), (50000, 50000)))])  # fmt: skip
    joined = [n for n in build(site).graph.nodes if n.startswith("junction:")]
    assert joined == ["junction:A St/B St"]
    assert not [n for n in build(site, crossings=False).graph.nodes if n.startswith("junction:")]


def test_the_aerial_design_runs_on_the_spans(aerial, poled):
    assert aerial.guide == "aerial" and aerial.check() == []
    assert len(aerial.onts) == 1000
    address = {p.id: p.address for p in poled.parcels}
    assert all(o.address == address[o.parcel] for o in aerial.onts)  # its own street address
    lines = {s.name for s in poled.systems}
    kept = [c for c in aerial.cables if c.level != "drop"]
    assert all(e.pathway in lines for c in kept for e in c.edges if e.key.startswith("street:"))
    fat_lines = {f.street for f in aerial.fats}
    assert {"Main Alley pole line", "North Alley pole line"} <= fat_lines  # rowhouses from the rear


def test_cables_are_lashed_and_the_strand_and_poles_hold(aerial):
    from ictdesign.network.pon.ftth import lashed
    from ictdesign.pathways import aerial as strand_checks
    from ictdesign.pathways import pole_loading

    site = lashed(aerial)
    spans = [w for w in site.pathways if w.kind == "aerial"]
    carried = {x.label for w in spans for x in w.cables}
    assert carried == {c.name for c in aerial.cables if c.level != "drop"}
    for group in strand_checks.sections(site).values():  # one bundle a section
        assert len({tuple(x.label for x in w.cables) for w in group}) == 1
    assert strand_checks.check(site) == []
    over = {x.pole for x in pole_loading.loads(site) if not x.guyed and x.ratio and x.ratio > 0.5}
    guyed = pole_loading.guy(site)
    added = {p.tag for p, q in zip(site.poles, guyed.poles, strict=True) if p.guys != q.guys}
    assert over and added == over  # only the unguyed poles past half their capacity
    assert pole_loading.check(guyed) == []
    with pytest.raises(PonError, match="pole lines"):
        lashed(design(neighborhood(60, seed=2)))


def test_the_aerial_route_plan_draws_the_pole_lines(aerial):
    plan = route_plan(aerial, scale=7500)
    layers = Counter(layer for _, _, layer in plan.walk())
    assert layers["pathways/spans"] == sum(1 for w in aerial.site.pathways if w.kind == "aerial")
    assert layers["pathways/poles"] == len(aerial.site.poles)
    texts = [it.text for it, _, _ in plan.walk() if hasattr(it, "text")]
    assert "Pole" in texts and any(t.startswith("Routes run pole to pole") for t in texts)


def test_bad_aerial_designs_are_refused(mapped):
    with pytest.raises(PonError, match="not 'buried'"):
        design(mapped, guide="buried")
    with pytest.raises(PonError, match="no pole lines"):
        design(mapped, guide="aerial")


def test_the_tree_draws_its_labels_over_the_boxes_they_name():
    tree = pon_tree(design(neighborhood(60, seed=2)))
    order = [node.name for node in tree.layer_tree()]
    assert order[-1] == "labels"
