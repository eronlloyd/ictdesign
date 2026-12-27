"""Passive optical LAN on a floor plan, and the switched LAN it replaces (#374 steps 21, 22)."""

import pytest

from ictdesign.cabling.horizontal import Jack, Outlet
from ictdesign.network.pon import PonError, ont_budgets, pol
from ictdesign.planning.sweep import pareto, rank, table
from ictdesign.spaces.floor import Floor, Layout, Space, rect


def floor(rooms: int = 10, *, aps: int = 1) -> Layout:
    tr = Space("telecommunications-room", "TR-3", rect(0, 0, 4000, 4000))
    offices = [Space("work-area", f"Office {i}", rect(4000 + 4000 * i, 0, 4000, 6000))
               for i in range(rooms)]  # fmt: skip
    lay = Layout(Floor("Level 3", rect(0, 0, 120000, 30000)), spaces=[tr, *offices])
    for i in range(rooms):
        x = 6000 + 4000 * i
        lay.outlets.append(Outlet(f"3-{i:02}A", x, 100, served_from="TR-3"))
        for k in range(aps):
            lay.outlets.append(Outlet(f"3-{i:02}W{k}", x, 3000 + 500 * k,
                                      faceplate="2-port-ceiling", jacks=(Jack(),),
                                      use="wireless", served_from="TR-3"))  # fmt: skip
    return lay


def test_plan_places_one_desk_ont_per_office():
    p = pol.plan(floor())
    assert len(p.onts) == 10 and p.splitters == p.olt_ports == p.olts == 1
    assert p.room == "TR-3" and p.problems == ()
    o = p.onts[0]
    assert o.space == "Office 0" and (o.x_mm, o.y_mm) == (6000, 100)
    # The outlet the ONT stands at is reached by a cord; the access point by copper.
    assert [q.copper_m for q in o.ports] == [0.0, 0.0, 5.7]
    assert [q.draw_w for q in o.ports] == [0.0, 0.0, 25.5]
    assert o.poe.demand_w == 30.0 and o.input_w == 38.0
    assert p.active_devices == 11 and p.room_rack_units == 1


def test_xgs_pon_in_a_building_needs_a_pad_and_gpon_does_not():
    lay = floor()
    n1 = pol.plan(lay, pon_class="xgs-pon-n1")
    assert n1.pads_db == (1.0,) and n1.problems == ()
    [odn] = n1.odns
    assert odn.olt == "olt-1/1" and odn.graph.nodes["sp-1"]["label"] == "1:32 + 1 dB pad"
    budgets = ont_budgets(odn.graph, odn.olt, pon_class="xgs-pon-n1")
    assert len(budgets) == 10 and all(b.passes for b in budgets.values())
    bare = pol.plan(lay, pon_class="xgs-pon-n1", attenuators=False)
    assert bare.pads_db == (0.0,)
    assert {p.kind for p in bare.problems} == {"optical"}
    assert pol.plan(lay, pon_class="gpon-b-plus").pads_db == (0.0,)


def test_splitters_fill_olt_ports_and_chassis():
    p = pol.plan(floor(40), split=8)
    assert len(p.onts) == 40 and p.splitters == 5 and p.olts == 1
    assert [odn.olt for odn in p.odns] == [f"olt-1/{i}" for i in range(1, 6)]
    assert [odn.spare_legs() for odn in p.odns] == [{}] * 5
    assert pol.plan(floor(40), split=2).olts == 2
    with pytest.raises(PonError, match="power of 2"):
        pol.plan(floor(), split=24)


def test_poe_and_port_problems():
    p = pol.plan(floor(2, aps=3))  # two access points on a desk ONT with 30 W of PoE
    assert {x.kind for x in p.problems} == {"poe"}
    assert pol.plan(floor(2, aps=3), ont="wall-8").problems == ()
    lay = floor(1, aps=0)
    lay.outlets = [Outlet(f"AP-{k}", 6000, 1000 + 500 * k, faceplate="2-port-ceiling",
                          jacks=(Jack(),), use="security") for k in range(3)]  # fmt: skip
    kinds = [x.kind for x in pol.plan(lay).problems]
    assert kinds[0] == "ports" and "poe" in kinds  # three cameras, two PoE ports


def test_zones_group_outlets_and_place_enclosures_in_the_middle():
    p = pol.plan(floor(), ont="enclosure-24", zone_mm=20000)
    assert [o.space for o in p.onts] == ["Zone 1.1", "Zone 2.1", "Zone 3.1"]
    assert len(p.onts[0].outlets) == 8
    assert p.problems == ()
    far = pol.plan(floor(), ont="enclosure-24", zone_mm=200000)
    assert len(far.onts) == 2  # 30 jacks fill two 24-port ONTs
    wide = Layout(
        Floor("Long", rect(0, 0, 250000, 10000)),
        spaces=[Space("telecommunications-room", "TR", rect(0, 0, 4000, 4000))],
    )
    wide.outlets = [Outlet("W", 1000, 5000), Outlet("E", 240000, 5000)]
    [o] = pol.plan(wide, ont="enclosure-24", zone_mm=500000).onts
    assert o.x_mm == 120500
    kinds = {x.kind for x in pol.plan(wide, ont="enclosure-24", zone_mm=500000).problems}
    assert kinds == {"copper"}


def test_switched_lan_reach_and_poe():
    s = pol.switched(floor())
    assert s.switches == 1 and len(s.cables) == 30 and s.problems == ()
    assert s.uplink_fibers == 2 and s.room_rack_units == 2
    assert s.budgets[0].demand_w == 300.0
    lay = floor()
    lay.outlets.append(Outlet("3-FAR", 110000, 25000, faceplate="2-port-ceiling",
                              jacks=(Jack(),), use="wireless", served_from="TR-3"))  # fmt: skip
    assert [p.kind for p in pol.switched(lay).problems] == ["reach"]
    assert pol.plan(lay).problems == ()


def test_compare_is_a_sweep():
    options = pol.compare(floor(), onts=("desktop-4", "enclosure-24"), zones_mm=(None, 20000))
    assert [o.label() for o in options][-1] == "lan=switched"
    assert len(options) == 5 and not options[1].feasible
    assert set(options[0].scores) == set(pol.OBJECTIVES)
    front = pareto(options, ["cables", "power_w"])
    assert [o.settings["lan"] for o in front] == ["pol", "pol", "switched"]
    assert rank(options, {"cables": 1.0})[0].scores["cables"] == 3.0
    rows = table(options, ["cables"])
    assert rows[1]["feasible"] is False and "PoE demand" in rows[1]["problems"]
    assert [o.settings for o in pol.compare(floor(), onts=("wall-8",))] == [
        {"lan": "pol", "ont": "wall-8"}, {"lan": "switched"}]  # fmt: skip


def test_lookups_and_rooms():
    assert [t.slug for t in pol.ont_types()] == ["desktop-4", "wall-8", "enclosure-24"]
    assert pol.olt().pon_ports == 16 and pol.switch_type().ethernet_ports == 48
    for bad in (lambda: pol.ont_type("x"), lambda: pol.olt("x"), lambda: pol.switch_type("x")):
        with pytest.raises(PonError, match="Unknown"):
            bad()
    lay = floor()
    with pytest.raises(PonError, match="no space named"):
        pol.plan(lay, room="TR-9")
    lay.spaces = [s for s in lay.spaces if s.kind == "work-area"]
    with pytest.raises(PonError, match="no telecommunications room"):
        pol.plan(lay)
    assert pol.plan(floor(), room="TR-3").room == "TR-3"
    assert pol.plan(Layout(Floor("Empty", rect(0, 0, 1000, 1000)), spaces=[
        Space("telecommunications-room", "TR", rect(0, 0, 500, 500))])).onts == ()  # fmt: skip


# --- the POL on the site model, for the PON's drawings (#1100) -----------------------------


def test_to_site_pon_keeps_the_plans_budgets():
    from ictdesign.network.pon.osp import budgets, check, ladder

    lay = floor()
    p = pol.plan(lay, pon_class="xgs-pon-n1")
    site, pon = pol.to_site_pon(lay, p)
    assert check(site, pon) == []
    assert [o.name for o in pon.olts] == ["OLT-1"] and pon.olts[0].at == "TR-3"
    [sp] = pon.splitters
    assert (sp.at, sp.feed, sp.cables, sp.attenuator_db) == ("TR-3", "OLT-1/1", (), 1.0)
    assert [o.at for o in pon.onts] == [f"Office {i}" for i in range(10)]
    assert pon.onts[0].feed == "SP-1/1" and pon.onts[0].cables == ("F-ONT-01",)
    found = budgets(site, pon)
    for o in p.onts:
        b = found[o.name]
        assert b.max_loss_db == pytest.approx(o.optical.max_loss_db)
        assert b.min_loss_db == pytest.approx(o.optical.min_loss_db)
        assert b.length_m == pytest.approx(o.fiber_m)
    # The ladder shows the pad as its own step and sums to the budget.
    steps = ladder(site, pon, "ONT-01")
    assert [e.kind for e in steps].count("attenuator") == 1
    assert steps[-1].total_db == pytest.approx(found["ONT-01"].link("downstream").max_loss_db)
    assert not [e for e in steps if e.kind == "fiber" and e.length_m == 0]


def test_to_site_pon_draws_the_tree_ladder_and_fibers():
    from ictdesign.draw.svg import to_svg
    from ictdesign.network.pon.osp_views import assignment_diagram, loss_ladder, pon_tree

    lay = floor(4)
    p = pol.plan(lay)
    site, pon = pol.to_site_pon(lay, p)
    assert "ONT-04" in to_svg(pon_tree(site, pon))
    assert "1 dB attenuator" in to_svg(loss_ladder(site, pon, "ONT-01"))
    assert "F-ONT-02" in to_svg(assignment_diagram(site, pon))


def test_to_site_pon_gives_zones_a_space_and_refuses_a_feeder():
    lay = floor()
    zoned = pol.plan(lay, ont="enclosure-24", zone_mm=20000)
    site, pon = pol.to_site_pon(lay, zoned)
    from ictdesign.network.pon.osp import check

    assert check(site, pon) == []
    assert {o.at for o in pon.onts} <= set(site.rooms())
    assert all(o.at.startswith("Zone ") for o in pon.onts)
    with pytest.raises(PonError, match="no feeder"):
        pol.to_site_pon(lay, pol.plan(lay, feeder_m=30))


def test_site_rooms_are_places_and_stations():
    from ictdesign.cabling.osp import Placement
    from ictdesign.cabling.osp import check as cable_check
    from ictdesign.network.pon.osp import places
    from ictdesign.spaces.site import Site, SiteBuilding

    lay = floor(2)
    site = Site("Campus", buildings=[SiteBuilding("HQ", lay.floor.outline, layouts=[lay])])
    assert site.rooms() == {"TR-3": "HQ", "Office 0": "HQ", "Office 1": "HQ"}
    assert places(site)["TR-3"] == "room" and places(site)["HQ"] == "building"
    site.cables.append(Placement.from_length("F-1", "drop-flat-12", "TR-3", "Office 1", 20))
    site.cables.append(Placement.from_length("F-2", "drop-flat-12", "TR-3", "Nowhere", 20))
    assert [p.refs for p in cable_check(site)] == [("F-2", "Nowhere")]
