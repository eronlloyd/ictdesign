"""Tray capacity per route class for AI fabrics, against NVIDIA's own tray sizing."""

import contextlib
import math

import pytest

from ictdesign.errors import UnknownNameError
from ictdesign.planning import PlanningError
from ictdesign.planning.reference import systems
from ictdesign.planning.trays import (
    ROUTES,
    Derating,
    cord,
    cords,
    fiber_scaling,
    paths_needed,
    tray_capacity,
)

CORD_MM2 = math.pi / 4 * 3.0**2  # NVIDIA's 3.0 mm MPO-12 cord


def test_cords_cite_their_sources():
    assert set(cords()) == {"mpo12-cord", "copper-dac", "cat6-oob", "mpo8-cord-2mm",
                            "edge-mtp-trunk-144"}  # fmt: skip
    assert all(c.source for c in cords().values())
    assert cord("mpo12-cord").area_mm2 == pytest.approx(CORD_MM2)
    with pytest.raises(PlanningError, match="No cord"):
        cord("cat9")


def test_h100_su_matches_nvidia_tray_sizing():
    # NVIDIA's DGX H100 data center design guide sizes one SU of 3 mm cords (252 node and 256
    # spine cables) at 11.5 in^2 (7,419 mm^2) of tray at 50 % fill. By hand: 508 x 7.07 mm^2
    # / 0.5 = 7,181 mm^2, 3 % under NVIDIA's, which rounds its cord up.
    p = tray_capacity("dgx-h100", sus=1, fill_fraction=0.5, ethernet_ports=0)
    row, mda = p.route("row"), p.route("mda")
    assert (row.cables, mda.cables) == (252, 256)
    assert row.tray_area_mm2 + mda.tray_area_mm2 == pytest.approx(508 * CORD_MM2 / 0.5, abs=1)
    assert (row.tray_area_mm2 + mda.tray_area_mm2) / 7419 == pytest.approx(0.968, abs=0.01)


def test_gb300_routes_and_coefficients():
    p = tray_capacity("dgx-gb300", sus=4)
    assert (p.mw, p.racks, p.gpus, p.rack_kw) == (4.8, 32, 2304, 150)
    row = p.route("row")
    # One SU: 144 trays x 4 compute ports + 144 x 2 Ethernet ports, all MPO-12.
    assert row.cables == 144 * 4 + 144 * 2 == 864
    assert row.area_mm2 == pytest.approx(864 * CORD_MM2, abs=0.1)
    assert (row.width_in, row.tray_tiers) == (12, 1) and row.fill_pct <= 25
    # XDR DR4 single-mode, 500 m: 450 m usable, less 3 m up and down at each end and 2 m slack.
    assert (row.reach_m, row.usable_m, row.horizontal_m) == (500, 450, 442)
    mda = p.route("mda")
    assert mda.kinds[0][1] == 2304 and mda.per == "fabric"
    assert p.cables_per_mw_per_tier == 480 and p.cables_per_gpu_per_tier == 1
    assert [r.name for r in p.routes] == ["row", "mda"]
    with pytest.raises(KeyError, match="core"):
        p.route("core")


@pytest.mark.parametrize(("ra", "low", "high"), [
    ("dgx-h100", 750, 800), ("dgx-b200", 540, 580), ("dgx-b300-xdr", 560, 580),
    ("dgx-gb200", 590, 610), ("dgx-gb300", 470, 490),
    ("dgx-vera-rubin-nvl72", 570, 580)])  # fmt: skip
def test_cables_per_mw_per_tier_hold_across_generations(ra, low, high):
    assert low <= tray_capacity(ra, sus=4).cables_per_mw_per_tier <= high


def test_three_tiers_add_a_core_route():
    p = tray_capacity("dgx-gb200", sus=2)
    assert p.route("core").cables == p.core_links == 1152
    assert p.route("row").kinds[1] == ("node Ethernet", 144 * 4, 3.0)  # 4 x 200G a tray


def test_mw_rounds_up_to_whole_sus():
    p = tray_capacity("dgx-gb300", mw=2.5)
    assert p.sus == 3 and p.mw == 3.6
    assert any("rounds up to 3 SUs" in n for n in p.notes)
    assert tray_capacity("dgx-gb300", mw=2.4).sus == 2
    derated = tray_capacity("dgx-gb300", sus=1, load_factor=0.8)
    assert derated.mw == pytest.approx(0.96) and derated.cables_per_mw_per_tier == 600


def test_trunks_shrink_the_mda_route():
    cords_ = tray_capacity("dgx-gb300", sus=4).route("mda")
    trunks = tray_capacity("dgx-gb300", sus=4, mda="corning-rocketribbon-xd-1728").route("mda")
    # 1,728 fibers carry 144 links of 12 fibers: 16 trunks for 2,304 spine links.
    assert trunks.kinds[0][1] == 16
    assert trunks.area_mm2 < cords_.area_mm2 / 3


def test_oob_in_the_row_adds_copper():
    in_rack = tray_capacity("dgx-b200", sus=1)
    row = tray_capacity("dgx-b200", sus=1, oob="row")
    cat6 = math.pi / 4 * 7.55**2
    # Eight racks of four DGX B200, one BMC port each (assumed): 32 Cat6 cords.
    assert row.route("row").area_mm2 - in_rack.route("row").area_mm2 == pytest.approx(
        32 * cat6, abs=0.2
    )
    assert row.route("oob").cables == 4 and row.route("row").reach_m == 30
    assert "oob" not in [r.name for r in in_rack.routes] and set(ROUTES) >= {"oob"}


def test_a_whole_fabric_tier_goes_through_the_fill_engine():
    p = tray_capacity("dgx-vera-rubin-nvl72", sus=8)
    mda = p.route("mda")
    assert mda.kinds[0][1] == 9216 and mda.tray_tiers >= 2 and mda.fill_pct <= 25


def test_bad_settings(monkeypatch):
    with pytest.raises(PlanningError, match="not both"):
        tray_capacity("dgx-gb300")
    with pytest.raises(PlanningError, match="not both"):
        tray_capacity("dgx-gb300", mw=1, sus=1)
    with pytest.raises(PlanningError, match="No generation"):
        tray_capacity("dgx-a100", sus=1)
    with pytest.raises(PlanningError, match="fill_fraction"):
        tray_capacity("dgx-gb300", sus=1, fill_fraction=0.6)
    with pytest.raises(PlanningError, match="oob"):
        tray_capacity("dgx-gb300", sus=1, oob="floor")
    unknown = {k: v for k, v in systems().items() if k != "amd-helios"}
    monkeypatch.setattr("ictdesign.planning.reference.systems", lambda: unknown)
    with pytest.raises(PlanningError, match="rack_kw"):
        tray_capacity("amd-helios", sus=1)
    assert tray_capacity("amd-helios", sus=1, rack_kw=60).rack_kw == 60


def _su_in_a_row(per, spine_at, **kw):
    from ictdesign.network.rail import superpod
    from ictdesign.routing.catalog import hall

    racks = {f"SU1-R0{i}": f"rack:R{i - 1:03d}" for i in range(1, 9)}
    racks |= {"SU1-NET": "rack:R008", "SPINE": f"rack:R{spine_at:03d}"}
    return superpod("dgx-gb300", 1, **kw), hall(1, per), racks


def test_route_loads_checks_reach_and_fill_on_routed_lengths():
    from ictdesign.planning.trays import route_loads

    t, lay, racks = _su_in_a_row(10, 9)
    row, mda = route_loads(t, lay, racks=racks)
    assert (row.name, row.cables, mda.name, mda.cables) == ("row", 576, "mda", 576)
    assert row.within_reach and mda.within_reach and not row.unplaced
    # The farthest compute rack (R000) to the network rack (R008): 8 cabinets of 700 mm along
    # the row tray, 2 m of slack at each end, and the rise and drop at each rack.
    assert 8 * 700 + 2 * 2000 < row.longest_mm < 8 * 700 + 2 * 2000 + 2 * 1200
    assert (row.reach_mm, row.usable_mm) == (500_000, 450_000)
    assert row.fullest == "Row 0" and 0 < row.fill_pct <= row.limit_pct == 50


def test_route_loads_reports_a_spine_out_of_reach():
    from ictdesign.planning.trays import route_loads

    # On a 50 m multimode optic (which NVIDIA doesn't offer for XDR), spines 71 cabinets
    # (49.7 m) from the network rack are out of reach.
    t, lay, racks = _su_in_a_row(80, 79, optic="xdr-800g-sr4")
    row, mda = route_loads(t, lay, racks=racks)
    assert row.within_reach and not mda.within_reach
    assert mda.unplaced == 576 and "50 m or shorter" in mda.why


def test_fiber_scaling_factor_by_hand():
    # GB300 at 4 SUs: 2,304 node and 2,304 spine links over 4.8 MW, MPO-12 cords with 8 of
    # their 12 fibers lit (DR4).
    f = fiber_scaling("dgx-gb300")
    assert (f.mw, f.tiers, f.fibers_per_link, f.strands_per_link) == (4.8, 2, 8, 12)
    assert f.cables_per_mw == 4608 / 4.8 == 960
    assert (f.fibers_per_mw, f.strands_per_mw) == (960 * 8, 960 * 12)
    assert f.rack_cables == 2304 / 32 == 72
    assert f.tbps_per_mw_per_tier == 480 * 0.8
    assert f.cord_mm2_per_mw == pytest.approx(960 * CORD_MM2, abs=0.1)
    assert f.tray_mm2_per_mw == pytest.approx(960 * CORD_MM2 / 0.25, abs=0.1)
    # One tier in a 24 x 6 in tray: 609.6 x 152.4 mm at 25 % over 480 cords per MW.
    assert f.mw_per_tray(24, 6) == round(609.6 * 152.4 * 0.25 / (480 * CORD_MM2), 2)
    assert f.mw_per_tray(24, 6, tiers=2) == pytest.approx(f.mw_per_tray(24, 6) / 2, abs=0.01)
    assert f.mw_per_tray(24, 8) == f.mw_per_tray(24, 6)  # depth counted to 6 in
    with pytest.raises(PlanningError, match="tiers"):
        f.mw_per_tray(tiers=3)


def test_fiber_scaling_rises_in_proportion_to_it_load():
    f = fiber_scaling("dgx-vera-rubin-nvl72")
    cables, fibers, tray_mm2 = f.demand(10)
    assert (cables, fibers) == (11520, 11520 * 8)
    assert f.demand(20)[0] == 2 * cables and f.demand(20)[2] == pytest.approx(2 * tray_mm2, abs=1)
    assert fiber_scaling("dgx-gb200").tiers == 3


def test_abandoned_cable_comes_off_the_fill():
    d = Derating(abandoned_fraction=0.1)
    assert d.factor(0.25) == pytest.approx(0.15 / 0.25)
    clean, dirty = fiber_scaling("dgx-gb300"), fiber_scaling("dgx-gb300", derating=d)
    assert dirty.mw_per_tray(24, 6) == pytest.approx(clean.mw_per_tray(24, 6) * 0.6, abs=0.01)
    # A whole generation left in a tray sized at 25 % leaves nothing; at 50 %, half.
    with pytest.raises(PlanningError, match="remove it"):
        fiber_scaling("dgx-gb300", derating=Derating(abandoned_fraction=0.25))
    half = fiber_scaling("dgx-gb300", fill_fraction=0.5, derating=Derating(abandoned_fraction=0.25))
    assert half.mw_per_tray(24, 6) == clean.mw_per_tray(24, 6)


def test_slack_coils_multiply_the_cords_where_they_lie():
    # 1 m in a 300 mm coil: 1.06 loops, each crossing the tray twice, plus the cord itself.
    d = Derating(coil_slack_m=1.0, coil_mm=300.0)
    assert d.passes == pytest.approx(1 + 2 / (math.pi * 0.3))
    assert Derating(coil_slack_m=1.0, coiled_fraction=0.5).slack_multiplier == pytest.approx(
        1 + 0.5 * (d.passes - 1)
    )
    clean = tray_capacity("dgx-gb300", sus=4).route("row")
    coiled = tray_capacity("dgx-gb300", sus=4, derating=d).route("row")
    assert coiled.area_mm2 == clean.area_mm2  # the cords don't change, the tray does
    assert coiled.tray_area_mm2 == pytest.approx(clean.tray_area_mm2 * d.passes, abs=1)
    assert coiled.width_in > clean.width_in


def test_derated_plan_says_so():
    p = tray_capacity("dgx-gb300", sus=4, derating=Derating(abandoned_fraction=0.1))
    assert p.derating.abandoned_fraction == 0.1
    assert any(n.startswith("derated to 60%") for n in p.notes)
    assert p.route("row").fill_pct <= 25


@pytest.mark.parametrize("kw", [{"abandoned_fraction": 0.5}, {"abandoned_fraction": -0.1},
                                {"coil_slack_m": -1}, {"coil_mm": 0},
                                {"coiled_fraction": 1.5}])  # fmt: skip
def test_bad_derating(kw):
    with pytest.raises(PlanningError):
        Derating(**kw)


def test_tiers_step_up_past_the_fat_tree_limit():
    from ictdesign.planning.trays import tier_limit

    # 144-port switches, half their ports down: 2 x 72^2 node ports a plane in two tiers.
    assert tier_limit(144, 2) == 2 * 72**2 == 10368
    f = fiber_scaling("dgx-vera-rubin-nvl72")  # 576 cables per tier per MW over 2 planes
    assert f.max_mw == 10368 / 288 == 36
    assert f.tiers_at(36) == 2 and f.tiers_at(36.1) == 3
    assert f.demand(40)[0] == 576 * 3 * 40
    assert fiber_scaling("dgx-gb300").max_mw == round(10368 / 480, 1) == 21.6
    with pytest.raises(PlanningError, match="several fabrics"):
        f.tiers_at(1e6)


def test_thinner_cords_take_less_tray():
    thick = fiber_scaling("dgx-gb300")
    thin = fiber_scaling("dgx-gb300", fabric_cord="mpo8-cord-2mm")
    assert thin.cables_per_mw == thick.cables_per_mw
    assert thin.tray_mm2_per_mw / thick.tray_mm2_per_mw == pytest.approx((2.0 / 3.0) ** 2, rel=1e-4)
    with pytest.raises(PlanningError, match="fiber cord"):
        tray_capacity("dgx-gb300", sus=4, fabric_cord="cat6-oob")


def test_cords_pile_only_so_deep():
    f = fiber_scaling("dgx-gb300")
    assert f.mw_per_tray(24, 6, pile_in=3) == f.mw_per_tray(24, 3)


def test_left_in_place_is_a_share_of_the_design_cables():
    assert Derating.left_in_place(0.4).abandoned_fraction == 0.1
    assert Derating.left_in_place(0.4, fill_fraction=0.5).abandoned_fraction == 0.2
    with pytest.raises(PlanningError, match="negative"):
        Derating.left_in_place(-0.1)


def test_coils_tighter_than_the_bend_radius_are_refused():
    tight = Derating(coil_slack_m=1.0, coil_mm=50.0)  # under 2 x 30 mm
    with pytest.raises(PlanningError, match="bend radius"):
        tray_capacity("dgx-gb300", sus=4, derating=tight)


def test_coils_add_their_weight():
    d = Derating(coil_slack_m=1.0, coil_mm=300.0)
    clean = tray_capacity("dgx-gb300", sus=4).route("row")
    coiled = tray_capacity("dgx-gb300", sus=4, derating=d).route("row")
    assert coiled.weight_kg_per_m * coiled.tray_tiers == pytest.approx(
        clean.weight_kg_per_m * clean.tray_tiers * d.passes, rel=0.01)  # fmt: skip


def test_spines_take_racks_by_their_units():
    from ictdesign.planning.trays import switch_racks

    # 36 Q3400 spines of 4U in racks of 42U less 4U kept: 9 a rack, so 4 racks.
    r = switch_racks("dgx-gb300", 8)
    assert (r.switch_u, r.usable_u, r.spines, r.spine_racks) == (4, 38, 36, 4)
    assert r.lost_per_spine_rack == 0.25
    assert switch_racks("dgx-gb300", 8, spine_racks=6).lost_per_spine_rack == round(6 / 36, 3)
    with pytest.raises(PlanningError, match="need 4 racks"):
        switch_racks("dgx-gb300", 8, spine_racks=1)


def test_trunks_run_per_rack_pair():
    # 8 network racks x 4 spine racks = 32 pairs of 144 links; a 144-fiber trunk carries 18
    # links of 8 lit fibers, so 8 trunks a pair.
    p = tray_capacity("dgx-gb300", sus=8, tray="basket", mda="edge-mtp-trunk-144")
    spine = p.route("mda").kinds[0]
    assert spine[1] == 32 * math.ceil(4608 / 32 / 18) == 256
    assert any("32 network-rack and spine-rack pairs" in n for n in p.notes)
    outdoor = tray_capacity("dgx-gb300", sus=8, mda="corning-rocketribbon-xd-1728")
    assert any("not listed for indoor use" in n for n in outdoor.notes)


def test_basket_load_from_the_makers_rating():
    from ictdesign.pathways.tray import basket_rating
    from ictdesign.units import in_to_mm

    # Cablofil CF105/600: 91.7 daN/m at 1.5 m, about 93.5 kg/m.
    r = basket_rating(in_to_mm(24))
    assert r.rating_kg_per_m == pytest.approx(91.7 * 10 / 9.80665)
    assert basket_rating(in_to_mm(30)) is None  # wider than any rated basket


def test_pulled_trunks_hold_a_shallow_tray_to_the_grips_clearance():
    laid = tray_capacity("dgx-gb300", sus=8, mda="edge-mtp-trunk-144", tray="basket")
    pulled = tray_capacity("dgx-gb300", sus=8, mda="edge-mtp-trunk-144", tray="basket",
                           pulled=True)  # fmt: skip
    a, b = laid.route("mda"), pulled.route("mda")
    assert b.tray_area_mm2 > a.tray_area_mm2 * 1.5
    assert b.fill_pct < 0.17 * 100
    assert laid.route("row") == pulled.route("row")
    assert any("pulled" in n and "holds the MDA route" in n for n in pulled.notes)


def test_a_deep_tray_leaves_the_design_fill_for_a_pulled_trunk():
    kw = {"sus": 8, "mda": "edge-mtp-trunk-144", "tray": "basket", "depth_mm": 152.4}
    assert (tray_capacity("dgx-gb300", pulled=True, **kw).route("mda")
            == tray_capacity("dgx-gb300", **kw).route("mda"))  # fmt: skip


def test_a_published_grip_overrides_the_estimate():
    p = tray_capacity("dgx-gb300", sus=8, mda="edge-mtp-trunk-144", pulled=True,
                      grip_od_mm=50.8)  # fmt: skip
    assert any("50.8 mm grip (given)" in n for n in p.notes)


def test_pulled_needs_a_trunk_and_room_for_its_grip():
    with pytest.raises(PlanningError, match="trunk"):
        tray_capacity("dgx-gb300", sus=8, pulled=True)
    with pytest.raises(PlanningError, match="can't pass"):
        tray_capacity("dgx-gb300", sus=8, mda="edge-mtp-trunk-144", pulled=True,
                      depth_mm=50.8)  # fmt: skip


def test_pooled_trunks_run_between_one_pair_of_patch_fields():
    kw = {"sus": 18, "tray": "basket", "depth_mm": 152.4, "mda": "corning-rocketribbon-xd-1728"}
    per_pair = tray_capacity("dgx-vera-rubin-nvl72", **kw)
    pooled = tray_capacity("dgx-vera-rubin-nvl72", trunk_pairs=1, **kw)
    links = pooled.spine_links
    # 216 links of 8 lit fibers a 1,728-fiber trunk, pooled: ceil(links / 216) trunks.
    spine = next(n for label, n, _ in pooled.route("mda").kinds if label.startswith("spine"))
    assert spine == math.ceil(links / 216)
    assert pooled.route("mda").cables < per_pair.route("mda").cables
    assert pooled.route("mda").tray_tiers == 1
    assert any("between two patch fields" in n for n in pooled.notes)
    with pytest.raises(PlanningError, match="trunk_pairs"):
        tray_capacity("dgx-vera-rubin-nvl72", trunk_pairs=0, **kw)


def test_backbone_paths_share_the_spine_links():
    kw = {"sus": 18, "tray": "basket", "depth_mm": 152.4}
    one = tray_capacity("dgx-vera-rubin-nvl72", **kw).route("mda")
    four = tray_capacity("dgx-vera-rubin-nvl72", backbone_paths=4, **kw).route("mda")
    assert (one.paths, four.paths) == (1, 4)
    assert four.cables == pytest.approx(one.cables / 4, abs=len(one.kinds))
    assert (one.width_in, one.tray_tiers) == (36, 5)
    assert (four.width_in, four.tray_tiers) == (24, 2)


def test_row_paths_split_an_sus_cords_and_keep_the_tray_per_mw():
    kw = {"sus": 8, "tray": "basket", "depth_mm": 152.4}
    one = tray_capacity("dgx-gb300", **kw)
    two = tray_capacity("dgx-gb300", row_paths=2, **kw)
    assert two.route("row").cables == one.route("row").cables / 2
    assert two.route("row").width_in < one.route("row").width_in
    assert two.mm2_per_mw("row") >= one.mm2_per_mw("row") * 0.5


def test_paths_must_be_in_range():
    with pytest.raises(PlanningError, match="paths"):
        tray_capacity("dgx-gb300", sus=8, backbone_paths=0)
    with pytest.raises(PlanningError, match="paths"):
        tray_capacity("dgx-gb300", sus=8, row_paths=17)


def test_a_width_cap_stacks_tray_tiers_instead():
    kw = {"sus": 12, "tray": "basket", "depth_mm": 152.4, "backbone_paths": 2}
    free = tray_capacity("dgx-gb300", **kw).route("mda")
    capped = tray_capacity("dgx-gb300", max_width_in=24, **kw).route("mda")
    assert (free.width_in, free.tray_tiers) == (36, 1)
    assert capped.width_in <= 24 and capped.tray_tiers == 2


def test_paths_needed_follows_the_simple_formula():
    # paths = ceil(backbone cords / (cords one 24 x 6 in tray takes at 25 % x tray tiers))
    kw = {"tray": "basket", "depth_mm": 152.4}
    cords = tray_capacity("dgx-vera-rubin-nvl72", sus=18, **kw).route("mda").cables
    one_tray = 3285  # 3.0 mm cords in a 24 x 6 in tray at 25 %, from the post
    for tiers in (1, 2):
        expected = math.ceil(cords / (one_tray * tiers))
        got = paths_needed("dgx-vera-rubin-nvl72", 18, width_in=24, tray_tiers=tiers, **kw)
        assert got == expected


def test_paths_needed_grows_with_the_pod():
    kw = {"tray": "basket", "depth_mm": 152.4}
    counts = [paths_needed("dgx-vera-rubin-nvl72", n, **kw) for n in (4, 8, 12, 16, 18)]
    assert counts == sorted(counts) and counts[0] == 1


def test_paths_needed_refuses_what_never_fits():
    with pytest.raises(PlanningError, match="route"):
        paths_needed("dgx-gb300", 8, route="core")
    with pytest.raises(PlanningError, match="fit"):
        paths_needed("dgx-vera-rubin-nvl72", 18, width_in=6, tray_tiers=1, tray="basket")


def _powered_ras():
    from ictdesign.network.rail import superpods

    out = []
    for ra in superpods():
        with contextlib.suppress(PlanningError):  # no rack power in data/planning.toml yet
            out.append(fiber_scaling(ra))
    return out


def test_the_one_line_formula_holds_for_every_ra_with_rack_power():
    # cables per MW per switch tier = 1000 x ports per GPU / kW per GPU
    from ictdesign.network.rail import fabric_counts, superpod, superpods
    from ictdesign.planning.trays import _rack_kw

    rows = superpods()
    checked = _powered_ras()
    assert len(checked) >= 7
    for f in checked:
        row = rows[f.ra]
        c = fabric_counts(superpod(f.ra, 4))
        ports_per_gpu = c.node_links / (4 * row["nodes_per_su"] * row["gpus_per_node"])
        kw, _ = _rack_kw(f.ra, row, None)
        kw_per_gpu = kw / (row["nodes_per_rack"] * row["gpus_per_node"])
        assert f.cables_per_tier_per_mw == pytest.approx(
            1000 * ports_per_gpu / kw_per_gpu, rel=1e-3
        )


def test_the_paths_formula_holds_for_every_ra_and_pod():
    # paths = ceil(backbone cords / (cords one tray takes x tray tiers))
    capacity = {24: 3285, 36: 4928}  # 3.0 mm cords in 24 and 36 x 6 in basket at 25 %
    kw = {"tray": "basket", "depth_mm": 152.4}
    for f in _powered_ras():
        for sus in (1, 4, 8, 16):
            try:
                cords = tray_capacity(f.ra, sus=sus, **kw).route("mda").cables
            except PlanningError:
                continue  # too big for one fabric of this generation
            for width_in, tiers in ((24, 1), (24, 2), (36, 2)):
                expected = math.ceil(cords / (capacity[width_in] * tiers))
                assert (
                    paths_needed(f.ra, sus, width_in=width_in, tray_tiers=tiers, **kw) == expected
                )


def test_base_12_trunks_carry_one_dr4_link_a_connector():
    kw = {"sus": 8, "mda": "edge-mtp-trunk-144", "trunk_pairs": 1}
    base8 = tray_capacity("dgx-gb300", **kw)
    base12 = tray_capacity("dgx-gb300", trunk_base=12, **kw)
    spine = lambda p: next(n for label, n, _ in p.route("mda").kinds if label.startswith("spine"))  # noqa: E731 (a one-line helper)
    links = base8.spine_links
    assert (spine(base8), spine(base12)) == (math.ceil(links / 18), math.ceil(links / 12))
    with pytest.raises(PlanningError, match="trunk_base"):
        tray_capacity("dgx-gb300", trunk_base=0, **kw)


def test_connection_loss_is_a_setting():
    p = tray_capacity("dgx-gb300", sus=8, mda="edge-mtp-trunk-144", connection_db=0.35)
    assert any("0.7 dB at 0.35 dB a connection" in n for n in p.notes)


def test_too_many_tray_tiers_on_one_path_says_split_it():
    p = tray_capacity("dgx-vera-rubin-nvl72", sus=18, tray="basket", depth_mm=152.4)
    assert p.route("mda").tray_tiers == 5
    assert any("split it" in n for n in p.notes)
    assert any("conservative for a deeper one" in n for n in p.notes)


def test_oob_copper_has_weight():
    p = tray_capacity("dgx-gb300", sus=8, oob="row")
    assert p.route("oob").weight_kg_per_m > 0


def test_patch_fields_at_both_ends_of_the_trunks_by_hand():
    # 4,608 spine links over 8 network racks x 4 spine racks: 144 a pair, 8 trunks of 18 links.
    # A network rack ends 4 pairs (576 ports), a spine rack 8 (1,152), 72 ports to a rack unit.
    p = tray_capacity("dgx-gb300", sus=8, tray="basket", mda="edge-mtp-trunk-144")
    net, spine = [f for f in p.patch_fields if f.label == "spine links"]
    assert (net.end, net.fields, net.links, net.trunks, net.ports, net.rack_units) == (
        "network racks", 8, 576, 32, 576, 8)  # fmt: skip
    assert (spine.end, spine.fields, spine.links, spine.trunks, spine.ports, spine.rack_units) == (
        "spine racks", 4, 1152, 64, 1152, 16)  # fmt: skip
    assert net.spare == spine.spare == 0
    # every trunk lands once at each end
    trunks = p.route("mda").kinds[0][1]
    assert net.fields * net.trunks == spine.fields * spine.trunks == trunks == 256
    # nine 4U spines and a 16U field are 52U: no rack holds them
    [note] = [n for n in p.notes if "52U" in n]
    assert "spine racks takes 16U" in note


def test_pooled_patch_fields_and_ports_with_no_cord():
    p = tray_capacity("dgx-gb300", sus=8, mda="corning-rocketribbon-xd-1728", trunk_pairs=5)
    ends = [f for f in p.patch_fields if f.label == "spine links"]
    # 922 links a pair take 5 trunks of 216: 1,080 connectors land, 158 with no cord in front
    assert [(f.end, f.fields, f.links, f.trunks, f.ports, f.spare) for f in ends] == [
        ("rows", 5, 922, 5, 1080, 158), ("spines", 5, 922, 5, 1080, 158)]  # fmt: skip
    dense = tray_capacity("dgx-gb300", sus=8, mda="corning-rocketribbon-xd-1728", trunk_pairs=5,
                          patch_panel="mpo-housing-1u")  # fmt: skip
    assert (ends[0].rack_units, dense.patch_fields[0].rack_units) == (16, 23)


def test_cords_have_no_patch_field_and_a_panel_must_exist():
    assert tray_capacity("dgx-gb300", sus=4).patch_fields == ()
    with pytest.raises(UnknownNameError, match="patch panel"):
        tray_capacity("dgx-gb300", sus=4, mda="edge-mtp-trunk-144", patch_panel="shelf")


def test_a_third_tier_has_fields_at_the_cores():
    p = tray_capacity("dgx-gb200", sus=4, mda="edge-mtp-trunk-144")
    assert {f.end for f in p.patch_fields if f.route == "core"} == {"spine racks", "core racks"}
