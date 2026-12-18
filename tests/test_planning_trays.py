"""Tray capacity per route class for AI fabrics, against NVIDIA's own tray sizing."""

import math

import pytest

from ictdesign.planning import PlanningError
from ictdesign.planning.trays import (
    ROUTES,
    Derating,
    cord,
    cords,
    fiber_scaling,
    tray_capacity,
)

CORD_MM2 = math.pi / 4 * 3.0**2  # NVIDIA's 3.0 mm MPO-12 cord


def test_cords_cite_their_sources():
    assert set(cords()) == {"mpo12-cord", "copper-dac", "cat6-oob"}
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
    assert (row.width_in, row.levels) == (12, 1) and row.fill_pct <= 25
    assert (row.reach_m, row.usable_m, row.horizontal_m) == (50, 45, 37)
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
    assert mda.kinds[0][1] == 9216 and mda.levels >= 2 and mda.fill_pct <= 25


def test_bad_settings():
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
    with pytest.raises(PlanningError, match="rack_kw"):
        tray_capacity("dgx-rubin-nvl8", sus=1)
    assert tray_capacity("dgx-rubin-nvl8", sus=1, rack_kw=60).rack_kw == 60


def _su_in_a_row(per, spine_at):
    from ictdesign.network.rail import superpod
    from ictdesign.routing.catalog import hall

    racks = {f"SU1-R0{i}": f"rack:R{i - 1:03d}" for i in range(1, 9)}
    racks |= {"SU1-NET": "rack:R008", "SPINE": f"rack:R{spine_at:03d}"}
    return superpod("dgx-gb300", 1), hall(1, per), racks


def test_route_loads_checks_reach_and_fill_on_routed_lengths():
    from ictdesign.planning.trays import route_loads

    t, lay, racks = _su_in_a_row(10, 9)
    row, mda = route_loads(t, lay, racks=racks)
    assert (row.name, row.cables, mda.name, mda.cables) == ("row", 576, "mda", 576)
    assert row.within_reach and mda.within_reach and not row.unplaced
    # The farthest compute rack (R000) to the network rack (R008): 8 cabinets of 700 mm along
    # the row tray, 2 m of slack at each end, and the rise and drop at each rack.
    assert 8 * 700 + 2 * 2000 < row.longest_mm < 8 * 700 + 2 * 2000 + 2 * 1200
    assert (row.reach_mm, row.usable_mm) == (50_000, 45_000)
    assert row.fullest == "Row 0" and 0 < row.fill_pct <= row.limit_pct == 50


def test_route_loads_reports_a_spine_out_of_reach():
    from ictdesign.planning.trays import route_loads

    t, lay, racks = _su_in_a_row(80, 79)  # spines 71 cabinets (49.7 m) from the network rack
    row, mda = route_loads(t, lay, racks=racks)
    assert row.within_reach and not mda.within_reach
    assert mda.unplaced == 576 and "50 m or shorter" in mda.why


def test_fiber_scaling_factor_by_hand():
    # GB300 at 4 SUs: 2,304 node and 2,304 spine links over 4.8 MW, MPO-12 (12 fibers).
    f = fiber_scaling("dgx-gb300")
    assert (f.mw, f.tiers, f.fibers_per_link) == (4.8, 2, 12)
    assert f.cables_per_mw == 4608 / 4.8 == 960
    assert f.fibers_per_mw == 960 * 12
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
    assert (cables, fibers) == (11520, 138240)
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
