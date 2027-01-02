"""Demand from the fabric, bundles, stock lengths and the bill of materials (#605, R11)."""

import pytest

from ictdesign.errors import ICTDesignError
from ictdesign.network.rail import rail_optimized
from ictdesign.network.topology import Device, NetLink, Topology
from ictdesign.routing import build
from ictdesign.routing.catalog import hall
from ictdesign.routing.demand import demand, part_for, parts, plan, stock
from ictdesign.routing.verify import verify_assignment

RACKS = {"SU1-R01": "rack:R000", "SU1-R02": "rack:R001", "SU1-NET": "rack:R002",
         "SU1-R03": "rack:R003", "SU1-R04": "rack:R004", "SPINE": "rack:R100"}  # fmt: skip


def _fabric():
    return rail_optimized(16, nodes_per_su=16, rails=8, optic="ndr-400g-sr4", nodes_per_rack=4)


def test_every_part_has_stock_lengths_in_order_and_a_source():
    for slug, row in parts().items():
        assert row["lengths_m"] == sorted(row["lengths_m"]) and row["lengths_m"], slug
        assert row["od_mm"] > 0 and row["min_bend_radius_mm"] > 0 and row["source"], slug


def test_parts_are_matched_by_optic_then_media():
    assert part_for("ndr-400g-sr4") == "mpo12-mmf"
    assert part_for("ndr-400g-dr4") == "mpo12-smf"
    assert part_for("800gbase-dr8") == "mpo16-smf"
    assert part_for(media="cat6a") == "cat6a-patch"
    with pytest.raises(ICTDesignError, match="no optic"):
        part_for(media="rg6")


def test_a_rail_fabric_becomes_one_bundle_per_rack_pair_and_part():
    t = _fabric()
    d = demand(t, racks=RACKS)
    got = {(b.a, b.b): b.count for b in d.bundles}
    # 4 node racks of 4 nodes x 8 rails to the SU's leaves, and the leaves' uplinks to the spines
    assert got == {("rack:R000", "rack:R002"): 32, ("rack:R001", "rack:R002"): 32,
                   ("rack:R002", "rack:R003"): 32, ("rack:R002", "rack:R004"): 32,
                   ("rack:R002", "rack:R100"): 128}  # fmt: skip
    assert sum(got.values()) == sum(k.connectors for k in t.links)
    assert all(b.part == "mpo12-mmf" and b.reach_mm == 50_000 for b in d.bundles)
    assert [b.name for b in d.bundles] == sorted(b.name for b in d.bundles)


def test_links_inside_one_rack_are_counted_apart():
    both = [Device("a", "leaf", location="R1"), Device("b", "leaf", location="R1")]
    t = Topology("F", devices=both, links=[NetLink("a", "b", 100, count=4, media="cat6a")])
    d = demand(t)
    assert d.bundles == () and d.local == (("cat6a-patch", 4),)


def test_a_plan_cuts_every_bundle_to_stock_and_bills_it():
    lay = hall(2, 5)
    g = build(lay)
    p = plan(g, lay, demand(_fabric(), racks=RACKS), slack_mm=1000)
    assert p.unplaced == () and p.split == 0
    for c in p.cuts:
        assert c.stock_m == stock(c.part, c.routed_mm)
        assert c.spare_mm == round(c.stock_m * 1000) - c.routed_mm >= 0
        shorter = [m for m in parts()[c.part]["lengths_m"] if m < c.stock_m]
        assert all(m * 1000 < c.routed_mm for m in shorter)  # the shortest that holds it
    assert sum(n for _, _, n in p.bill) == 256
    assert p.bill == (("mpo12-mmf", 5, 128), ("mpo12-mmf", 10, 128))
    assert verify_assignment(p.assignment, lay) == []


def test_reach_and_stock_limit_the_search():
    lay = hall(1, 30)  # 21 m between the ends of the row
    t = Topology("F", devices=[Device("a", "leaf", location="R000"),
                               Device("b", "leaf", location="R029"),
                               Device("c", "leaf", location="R005")],
                 links=[NetLink("a", "b", 10, media="cat6a"),
                        NetLink("a", "c", 10, media="cat6a")])  # fmt: skip
    p = plan(build(lay), lay, demand(t))
    assert [c.name for c in p.cuts] == ["R000~R005~cat6a-patch"]
    ((name, n, why),) = p.unplaced
    assert (name, n) == ("R000~R029~cat6a-patch", 1) and "15 m or shorter" in why


def test_a_bundle_with_no_room_whole_is_split():
    lay = hall(1, 6)
    ends = [
        Device(n, "leaf", location=f"R00{k}") for n, k in zip("abcd", (0, 5, 1, 4), strict=True)
    ]
    t = Topology("F", devices=ends,
                 links=[NetLink("a", "b", 400, count=300, optic="ndr-400g-sr4"),
                        NetLink("c", "d", 400, count=300, optic="ndr-400g-sr4")])  # fmt: skip
    g = build(lay)
    roomy = plan(g, lay, demand(t), fill_limit_pct=20)
    assert roomy.split == 0 and roomy.unplaced == ()
    tight = plan(g, lay, demand(t), fill_limit_pct=10)
    placed = sum(c.count for c in tight.cuts)
    assert tight.split > 0 and 300 < placed < 600
    assert sum(n for _, n, _ in tight.unplaced) == 600 - placed
    assert any("/" in c.name for c in tight.cuts)
    assert plan(g, lay, demand(t), fill_limit_pct=10) == tight  # deterministic


def test_flows_told_apart_by_tier_keep_bundles_of_their_own():
    lay = hall(2, 5)
    d = demand(_fabric(), racks=RACKS, by="tier")
    assert {b.flow for b in d.bundles} == {"server to leaf", "leaf to spine"}
    assert sum(b.count for b in d.bundles) == sum(
        b.count for b in demand(_fabric(), racks=RACKS).bundles)  # fmt: skip
    p = plan(build(lay), lay, d)
    tree = p.branches(lay, "R002")
    got = {}
    for b in tree.branches:
        for x in b.exits:
            for s in x.shares if x.branch is None else ():
                got[s.flow] = got.get(s.flow, 0) + s.count
    assert got == {"server to leaf": 128, "leaf to spine": 128}
    parts_only = plan(build(lay), lay, demand(_fabric(), racks=RACKS))
    assert parts_only.flows == {} and len(parts_only.branches(lay, "R002").flows) == 1


def test_flows_by_plane_and_optic_and_your_own():
    t = rail_optimized(4, nodes_per_su=4, rails=2, planes=2, optic="ndr-400g-sr4",
                       nodes_per_rack=4)  # fmt: skip
    assert {b.flow for b in demand(t, by="plane").bundles} == {"Plane 1", "Plane 2"}
    assert {b.flow for b in demand(t, by="optic").bundles} == {"ndr-400g-sr4"}
    assert {b.flow for b in demand(t, by=lambda k: f"{k.gbps:g}G").bundles} == {"400G"}
    with pytest.raises(ICTDesignError, match="part, optic, plane, tier"):
        demand(t, by="color")
