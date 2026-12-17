"""Per-copy overrides and roll-ups of modules (#548, phase 2)."""

import pytest

from ictdesign.modules import (
    Module,
    ModuleError,
    Override,
    SubModule,
    Supply,
    array,
    capacity_plan,
    flatten,
    rollup,
    rollup_rows,
    row,
    stamp,
)
from ictdesign.parts.assembly import bom
from ictdesign.spaces.capacity import Basis, Parameter, RackProfile
from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
from ictdesign.spaces.racks import Rack, rack_type

CAB = rack_type("generic-cabinet-42u-600x1070")
NET = rack_type("generic-cabinet-45u-800x1200")
AI = RackProfile("ai-30", it_kw=30, liquid_fraction=0.6, weight_kg=1200, width_mm=600,
                 depth_mm=1070, feeds=2, fibers=16)  # fmt: skip


def pod(cdu_kw: float = 200, pdu_kw: float = 400) -> Module:
    """Two rows of five 30 kW racks around a hot aisle, with its PDUs and CDU."""
    a = [Rack(CAB, name=f"A{i}") for i in range(1, 6)]
    b = [Rack(CAB, name=f"B{i}") for i in range(1, 6)]
    return Module("pod-10", "Pod of ten", (
        *row(a, (0, 600), facing="north", group="A", profile=AI),
        *row(b, (0, 2870), facing="south", group="B", profile=AI),
        Keepout("CDU", rect(3000, 2870, 600, 1070), "equipment"),
    ), size_mm=(3600, 4540), supplies=(
        Supply("power_kw", pdu_kw, path="A", name="PDU-A"),
        Supply("power_kw", pdu_kw, path="B", name="PDU-B"),
        Supply("liquid_cooling_kw", cdu_kw, name="CDU"),
        Supply("air_cooling_kw", 60), Supply("air_cooling_kw", 60),
        Supply("uplink_gbps", 8 * 400),
    ))  # fmt: skip


# --- overrides ----------------------------------------------------------------------------


def test_an_override_leaves_a_rack_out_of_one_copy_only():
    copies = [stamp(pod(), "P1"), stamp(pod(), "P2", (3600, 0), overrides=[Override("A5")])]
    lay = Layout(Floor("Hall", rect(0, 0, 10000, 6000)))
    placed = flatten(lay, copies)
    assert "P1/A5" in placed and "P2/A5" not in placed
    assert copies[1].type.slug == "pod-10" and copies[1].type.overrides == (Override("A5"),)
    assert copies[1].type.size_mm == (3600, 4540)
    assert {r[2]: r[0] for r in bom(copies)}["generic-cabinet-42u-600x1070"] == 19


def test_an_override_swaps_a_rack_in_place_keeping_its_name():
    v = pod().variant(Override("B1", Rack(NET, name="whatever")))
    b1 = next(m for m in v.members if m.name == "B1")
    assert b1.rack.rack_type is NET and (b1.x_mm, b1.y_mm) == (0, 2870)


def test_an_override_reaches_into_a_sub_module():
    block = Module("block", "Block", (SubModule(pod(), "POD-1"), SubModule(pod(), "POD-2", 3600)))
    v = block.variant(Override("POD-2/A1"))
    lay = Layout(Floor("Hall", rect(0, 0, 10000, 6000)))
    placed = flatten(lay, [stamp(v, "B")])
    assert "B/POD-1/A1" in placed and "B/POD-2/A1" not in placed


@pytest.mark.parametrize(("override", "message"), [
    (Override("Z9"), "no member"),
    (Override("CDU/A1"), "not a sub-module"),
    (Override("CDU", Rack(CAB)), "not a rack"),
])  # fmt: skip
def test_bad_overrides_are_refused(override, message):
    with pytest.raises(ModuleError, match=message):
        pod().variant(override)


# --- roll-ups -----------------------------------------------------------------------------


def test_one_copy_rolls_up_by_hand():
    r = rollup(pod())
    c = r.copies[0]
    # 10 racks × 30 kW = 300 kW; 60 % to liquid = 180 kW, 120 kW to air; 10 × 1200 kg.
    assert (c.racks, c.it_kw, c.liquid_kw, c.air_kw, c.weight_kg) == (10, 300, 180, 120, 12000)
    assert (c.fibers, c.feeds, c.area_m2) == (160, 20, round(3.6 * 4.54, 3))
    got = {(b.service, b.path): (b.demand_value, b.supply_value) for b in c.balances}
    # 1200 kg × 9.80665 m/s² on 0.6 × 1.07 m: 18.33 kN/m², with no floor rating declared.
    load, rating = got.pop(("floor_load_kn_m2", ""))
    assert load == pytest.approx(1200 * 9.80665 / 1000 / (0.6 * 1.07)) and rating is None
    assert got == {
        ("power_kw", "A"): (300, 400), ("power_kw", "B"): (300, 400),
        ("liquid_cooling_kw", ""): (180, 200), ("air_cooling_kw", ""): (120, 120),
        ("uplink_gbps", ""): (None, 3200),
    }  # fmt: skip
    assert c.passes and r.passes


def test_tray_area_rolls_up_with_it_load():
    # 300 kW at 20,000 mm^2 a MW is 6,000 mm^2 of tray; a 6 x 4 in ladder (152.4 x 101.6 mm,
    # 15,484 mm^2) holds it; at 60,000 mm^2 a MW it is 18,000 and the tray is short.
    six = Supply("tray_mm2", 152.4 * 101.6, name="6 x 4 in ladder")
    p = pod()
    p = Module(p.slug, p.name, p.members, size_mm=p.size_mm, supplies=(*p.supplies, six))
    tray = next(b for b in rollup(p, tray_mm2_per_mw=20_000).copies[0].balances
                if b.service == "tray_mm2")  # fmt: skip
    assert (tray.demand_value, round(tray.supply_value)) == (6000, 15484) and tray.ok
    short = next(b for b in rollup(p, tray_mm2_per_mw=60_000).copies[0].balances
                 if b.service == "tray_mm2")  # fmt: skip
    assert short.demand_value == 18_000 and not short.ok
    unknown = next(b for b in rollup(p).copies[0].balances if b.service == "tray_mm2")
    assert unknown.demand_value is None and unknown.ok


def test_a_short_cdu_fails_its_own_copy():
    r = rollup(pod(cdu_kw=150))
    c = r.copies[0]
    liquid = next(b for b in c.balances if b.service == "liquid_cooling_kw")
    assert liquid.margin == -30 and not liquid.ok
    assert [p.kind for p in c.problems] == ["cooling"] and not r.passes


def test_each_power_path_must_carry_the_whole_load():
    # 2N: A at 400 kW and B at 250 kW; the copy counts on the weaker path.
    m = pod()
    m = Module(m.slug, m.name, m.members, size_mm=m.size_mm, supplies=(
        Supply("power_kw", 400, path="A"), Supply("power_kw", 250, path="B")))  # fmt: skip
    r = rollup(m)
    assert capacity_plan([stamp(m, "P")]).spaces[0].power_kw.value == 250
    assert [p.kind for p in r.copies[0].problems] == ["power"]


def test_copies_sum_and_meet_the_utility_at_the_pue():
    basis = Basis(utility_kw=1000, pue=1.3, cdu_module_kw=200, cooling_redundancy="N+1")
    three = rollup(array(pod(), 3, names="P{n}"), basis=basis)
    # 3 × 300 = 900 kW IT, × 1.3 = 1,170 kW over the 1,000 kW utility.
    assert (three.it_kw, three.facility_kw) == (900, 1170)
    assert [p.kind for p in three.problems] == ["power"]
    assert all(c.passes for c in three.copies)
    # 540 kW to liquid in 200 kW CDUs, N+1: 3 + 1.
    assert three.cdu_modules == 4
    two = rollup(array(pod(), 2, names="P{n}"), basis=basis)
    assert two.passes and two.facility_kw == 780


def test_sub_module_supplies_and_racks_count_in_the_block():
    power = (Supply("power_kw", 1000, "A"), Supply("power_kw", 1000, "B"))
    skid = Module("skid", "Power skid", (Keepout("UPS", rect(0, 0, 2000, 1000)),),
                  supplies=power)  # fmt: skip
    cooling = (Supply("liquid_cooling_kw", 200), Supply("air_cooling_kw", 120))
    nopower = Module("pod", "Pod", pod().members, size_mm=(3600, 4540), supplies=cooling)
    block = Module("block", "Block", (SubModule(nopower, "P1"), SubModule(nopower, "P2", 3600),
                                      SubModule(skid, "S", 0, 4540)))  # fmt: skip
    c = rollup(block).copies[0]
    assert c.racks == 20 and c.it_kw == 600
    power = [
        (b.path, b.demand_value, b.supply_value) for b in c.balances if b.service == "power_kw"
    ]
    assert power == [("A", 600, 1000), ("B", 600, 1000)]
    assert next(b for b in c.balances if b.service == "liquid_cooling_kw").supply_value == 400


def test_racks_without_a_profile_are_named_and_add_nothing():
    m = Module("m", "M", row([Rack(CAB, name="R1"), Rack(CAB, name="R2")], (0, 0)),
               supplies=(Supply("power_kw", 10),))  # fmt: skip
    c = rollup(m).copies[0]
    assert c.unprofiled == ("R1", "R2") and c.it_kw == 0 and c.racks == 2


def test_a_demand_with_no_supply_is_shown_without_a_supply():
    m = Module("m", "M", row([Rack(CAB, name="R1")], (0, 0), profile=AI), size_mm=(1000, 2000))
    got = {b.service: (b.demand_value, b.supply_value, b.ok) for b in rollup(m).copies[0].balances}
    assert got["power_kw"] == (30, None, True)


def test_supplies_take_parameters_and_check_their_service():
    s = Supply("power_kw", Parameter(400, "electrical", "confirmed", "PDU data sheet"))
    assert s.value == 400 and s.rating.status == "confirmed"
    assert Supply("uplink_gbps", 800).rating.owner == "telecom"
    with pytest.raises(ModuleError, match="Unknown service"):
        Supply("power_w", 1)
    with pytest.raises(ModuleError, match="0 or more"):
        Supply("power_kw", -1)


def test_rollup_rows_and_capacity_plan():
    copies = array(pod(), 2, names="P{n}")
    rows = rollup_rows(rollup(copies))
    assert rows[0][:4] == ("P1", 10, round(3.6 * 4.54, 3), 300)
    assert rows[-1][0] == "Total" and rows[-1][3] == 600
    plan = capacity_plan(copies, "Hall 2")
    assert [s.name for s in plan.spaces] == ["P1", "P2"]
    assert [r.name for r in plan.spaces[0].rows] == ["A ai-30", "B ai-30"]
    assert [p.slug for p in plan.profiles] == ["ai-30"]


def test_two_different_profiles_with_one_slug_are_refused():
    other = RackProfile("ai-30", it_kw=99)
    m = Module("m", "M", (*row([Rack(CAB, name="R1")], (0, 0), profile=AI),
                          *row([Rack(CAB, name="R2")], (600, 0), profile=other)))  # fmt: skip
    with pytest.raises(ModuleError, match="Two rack profiles"):
        rollup(m)


def test_rollup_is_deterministic():
    a = rollup(array(pod(), 3), basis=Basis(utility_kw=900, pue=1.2))
    b = rollup(array(pod(), 3), basis=Basis(utility_kw=900, pue=1.2))
    assert rollup_rows(a) == rollup_rows(b) and a.problems == b.problems
