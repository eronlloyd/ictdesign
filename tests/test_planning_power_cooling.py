"""Power and cooling on a hall plan, with the numbers worked out by hand (#980)."""

import math
from collections import Counter

import pytest

from ictdesign.data import by_slug
from ictdesign.draw import to_svg
from ictdesign.pathways.trapezes import TrapezeParts, check_trapezes, is_over
from ictdesign.planning.floor.pods import PodRacks, pod_plans
from ictdesign.planning.floor.quantities import quantities
from ictdesign.planning.floor.rows import Room, Spacing, row_plans
from ictdesign.planning.power_cooling import (
    OpenPlace,
    RackLoad,
    Services,
    add_heat,
    open_places,
    power_and_cooling,
)
from ictdesign.planning.reference import PlanningError
from ictdesign.spaces.floor import Floor, Layout, Pathway, RackGroup, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

CABINET = rack_type("generic-cabinet-42u-600x1070")
GPU = RackLoad("GPU*", 120, 0.85)


def hall(gpus=16, free=14, *, pods=1, turned=False, ceiling=5000):
    """Rows of GPU racks, a pod each and 4 m apart, each with open positions after its racks."""
    long, wide = 1000 + (gpus + free) * 600 + 1000, 2000 + pods * 4000
    size = (wide, long) if turned else (long, wide)
    lay = Layout(Floor("Hall", rect(0, 0, *size), ceiling_mm=ceiling))
    places = []
    for n in range(1, pods + 1):
        y = 2000 + (n - 1) * 4000
        box = (1000, y, 1000 + (gpus + free) * 600, y + 1070)
        if turned:
            box = (box[1], box[0], box[3], box[2])
        pod = Space("eda", f"Pod {n}", rect(box[0], box[1], box[2] - box[0], box[3] - box[1]))
        lay.spaces.append(pod)
        lay.row([Rack(CABINET, name=f"GPU{n}-{i}") for i in range(gpus)], box[:2],
                facing="east" if turned else "south", group=RackGroup(f"row-{n}", f"Row {n}"),
                space=pod)  # fmt: skip
        for i in range(gpus, gpus + free):
            a = 1000 + i * 600
            b = (y, a, y + 1070, a + 600) if turned else (a, y, a + 600, y + 1070)
            places.append(OpenPlace(f"Row {n}", f"Pod {n}", b))
    return lay, places


def kinds(plan):
    return [p.kind for p in plan.check()]


def test_the_flow_can_ask_for_more_cdus_than_the_heat():
    lay, places = hall()
    [pod] = power_and_cooling(lay, [GPU], places).pods
    # 16 x 120 kW, 85 % to PG25 (1,025 kg/m3, 3.95 kJ/kg K) at 10 K
    assert (pod.heat_kw, pod.liquid_kw, pod.air_kw) == (1920, 1632, 288)
    assert pod.flow_lpm == pytest.approx(1632 / (1025 * 3.95 * 10) * 60_000, abs=0.1)
    # 1,632 kW is one 2 MW unit; 2,418.5 L/min is two of 1,892.7
    assert (pod.cdus_needed, pod.cdus, pod.places_needed) == (2, 3, 9)
    [pod] = power_and_cooling(lay, [GPU], places, Services(rise_c=16)).pods
    assert (pod.cdus_needed, pod.cdus) == (1, 2)


def test_a_row_is_fed_with_a_path_lost():
    lay, places = hall()
    [row] = power_and_cooling(lay, [GPU], places).rows
    # 1,920 kW and three CDUs of 74 kW; 1,000 A at 415 V and 80 % is 575 kW
    assert row.load_kw == 1920 + 3 * 74
    assert row.busway_kw == pytest.approx(math.sqrt(3) * 415 * 1000 * 0.8 / 1000, abs=0.1)
    # 2,142 / 3 paths = 714 kW a path: two busways on each
    assert (row.paths, row.busways_per_path) == (4, 2)
    assert row.used_pct == pytest.approx(100 * 2142 / (3 * 2 * 575), abs=0.1)
    ab = power_and_cooling(lay, [GPU], places, Services(paths=2, spare_paths=1)).rows[0]
    assert ab.busways_per_path == 4  # 2,142 kW on one path


@pytest.mark.parametrize(
    ("services", "kind"),
    [
        (Services(busways_per_path=1), "row"),
        (Services(pod_feed_kw=2141), "pod"),
        (Services(hall_feed_kw=2141), "hall"),
    ],
)
def test_more_load_than_the_feed_is_an_error(services, kind):
    lay, places = hall()
    [problem] = [p for p in power_and_cooling(lay, [GPU], places, services).check() if p.is_error]
    assert problem.kind == kind
    assert "2,142 kW" in problem.message


def test_a_feed_just_large_enough_passes():
    lay, places = hall()
    good = Services(pod_feed_kw=2142, hall_feed_kw=2142, busways_per_path=2)
    assert kinds(power_and_cooling(lay, [GPU], places, good)) == ["air"]


def test_a_busway_may_run_at_its_full_voltage():
    lay, places = hall()
    full = by_slug("busway", "busway")[Services().busway]["max_v"]
    assert power_and_cooling(lay, [GPU], places, Services(voltage_v=full)).rows
    with pytest.raises(PlanningError, match=f"up to {full} V"):
        power_and_cooling(lay, [GPU], places, Services(voltage_v=full + 1))


@pytest.mark.parametrize("turned", [False, True])
def test_gear_stands_in_open_positions_with_its_front_in_line(turned):
    lay, places = hall(turned=turned)
    plan = power_and_cooling(lay, [RackLoad("GPU*", 120, 0.85, "dc")], places)
    k = 1 if turned else 0
    assert [g.places for g in plan.gear] == [3, 3, 3, 1, 1, 1]
    front = max(p.box_mm[3 - k] for p in lay.racks)
    boxes = [g.box_mm for g in plan.gear] + [p.box_mm for p in lay.racks]
    for g in plan.gear:
        assert g.box_mm[3 - k] == pytest.approx(front)
        wide, _, deep = g.item.size_mm()
        assert g.box_mm[k + 2] - g.box_mm[k] == pytest.approx(wide)
        assert g.box_mm[3 - k] - g.box_mm[1 - k] == pytest.approx(deep)
        for b in boxes:
            assert b == g.box_mm or min(b[k + 2], g.box_mm[k + 2]) <= max(b[k], g.box_mm[k]) + 0.01
    assert not [p for p in plan.layout.check() if p.is_error]


def test_the_layout_given_is_left_as_it_is():
    lay, places = hall()
    was = (list(lay.racks), list(lay.pathways), list(lay.floor.keepouts))
    plan = power_and_cooling(lay, [GPU], places)
    assert (lay.racks, lay.pathways, lay.floor.keepouts) == was
    assert plan == power_and_cooling(lay, [GPU], places)
    assert plan.layout.racks[0].rack.power_budget_w == 120_000


def test_every_pods_need_comes_before_a_spare_and_no_pod_takes_anothers_rows():
    lay, places = hall(pods=2, free=6)
    shared = [OpenPlace("Row 9", "", (1000 + i * 600, 9000, 1600 + i * 600, 10070))
              for i in range(3)]  # fmt: skip
    mine = [p for p in places if p.pod == "Pod 1"]
    plan = power_and_cooling(lay, [GPU], mine)
    assert [p.cdus for p in plan.pods] == [2, 0]
    assert kinds(plan)[:2] == ["cdu", "cdu"]
    assert [p.severity for p in plan.check()[:2]] == ["warning", "error"]
    plan = power_and_cooling(lay, [GPU], [*places[:-3], *shared])
    # Pod 2 has room for one in its row: the free row goes to it, not to Pod 1's spare
    assert [p.cdus for p in plan.pods] == [2, 2]
    assert [g.row for g in plan.gear if g.pod == "Pod 2"] == ["Row 2", "Row 9"]


def test_power_racks_carry_the_dc_racks():
    lay, places = hall()
    plan = power_and_cooling(lay, [RackLoad("GPU*", 120, 0.85, "dc")], places)
    [pod], [row] = plan.pods, plan.rows
    # 1,920 kW is two racks of 1.1 MW, and a spare
    assert (pod.power_racks_needed, pod.power_racks) == (2, 3)
    assert row.load_kw == pytest.approx(1920 / 0.965 + 3 * 74, abs=0.1)
    assert pod.feed_kw == row.load_kw
    # the first GPU rack's center to that of the first open position, 16 racks on
    near = min(g.box_mm[0] + 300 for g in plan.gear if g.item.kind == "power-rack")
    assert pod.dc_run_mm == pytest.approx(near - 1300 + (1219 - 1070) / 2)
    assert "dc-run" in kinds(plan)


def test_too_few_power_racks_draw_no_more_than_they_can():
    lay, places = hall(free=1)
    plan = power_and_cooling(lay, [RackLoad("GPU*", 120, 0, "dc")], places)
    assert plan.pods[0].power_racks == 1
    assert plan.gear[0].input_kw == pytest.approx(1100 / 0.965)
    assert plan.check()[0].kind == "power-rack"
    assert plan.check()[0].is_error


def test_busways_hang_over_the_trays_and_under_the_ceiling():
    lay, places = hall()
    lay.pathways.append(Pathway("Row 1 tray", ((1000, 2700), (19000, 2700)), 600, 2700,
                                depth_mm=150))  # fmt: skip
    plan = power_and_cooling(lay, [GPU], places)
    busways = [w for w in plan.layout.pathways if w.service == "power"]
    assert len(busways) == 8
    assert min(w.elevation_mm for w in busways) == pytest.approx(2850 + 304.8)
    assert max(w.elevation_mm + w.depth_mm for w in busways) == pytest.approx(
        plan.rows[0].top_mm, abs=0.2
    )
    for i, a in enumerate(busways):
        for b in busways[i + 1 :]:
            assert (abs(a.points[0][1] - b.points[0][1]) >= a.width_mm + 99.9
                    or abs(a.elevation_mm - b.elevation_mm) >= a.depth_mm + 99.9)  # fmt: skip
    lay.floor.ceiling_mm = plan.rows[0].top_mm - 1
    assert "ceiling" in kinds(power_and_cooling(lay, [GPU], places))


def test_heat_density_counts_half_of_each_aisle():
    lay, places = hall(pods=2)
    plan = power_and_cooling(lay, [GPU], places)
    # Pod 1: 2 m to the wall, 2.93 m to the next row; Pod 2: 2.93 m, and 2.93 m to the wall
    one, two = plan.pods
    assert one.area_m2 == pytest.approx(9.6 * (1.07 + 1 + 1.465), abs=0.05)
    assert two.area_m2 == pytest.approx(9.6 * (1.07 + 1.465 + 1.465), abs=0.05)
    assert one.heat_kw_per_m2 == pytest.approx(1920 / 33.9, abs=0.1)


def test_what_is_not_given_is_listed_as_assumed():
    lay, places = hall()
    plan = power_and_cooling(lay, [GPU], places)
    assert {"rise_c", "cdu_spare", "voltage_v", "paths", "it_kw of GPU*"} <= set(plan.assumptions)
    assert "power_rack_spare" not in plan.assumptions
    assert not any(p.dc_kw for p in plan.pods)
    assert all(a.status == "assumed" and a.note for a in plan.assumptions.values())
    known = [RackLoad("GPU*", 120, 0.85, assumed=False)]
    plan = power_and_cooling(lay, known, places, Services(rise_c=10, paths=4))
    assert not {"rise_c", "paths", "it_kw of GPU*"} & set(plan.assumptions)


def test_racks_without_a_load_are_named():
    lay, places = hall()
    lay.racks[0].rack.power_budget_w = 5000
    plan = power_and_cooling(lay, [], places)
    assert plan.heat_kw == 5
    [problem] = plan.check()
    assert problem.kind == "load"
    assert problem.message.startswith("15 racks")


def test_places_kept_open_in_the_planner():
    sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
    racks = PodRacks(("NET", "R1", "R2", "R3"), 8, (("SERVICE", 8),), 4, 1)
    rows = row_plans(Room(20_000, 20_000), sizes, pairs=True, worth=racks.worth)[0]
    plan = pod_plans(rows, racks)[0]
    lay = plan.place(Layout(Floor("Hall", rect(0, 0, 20_000, 20_000), ceiling_mm=5000)),
                     Rack(CABINET), prefix="H2 ")  # fmt: skip
    places = open_places(plan, kept="SERVICE", prefix="H2 ")
    assert sum(bool(p.kept_by) for p in places) == 8 * len(plan.pods)
    assert len(places) == plan.open + 8 * len(plan.pods) - _in_mda_lines(plan)
    out = power_and_cooling(lay, [RackLoad("*-R?", 120, 0.85)], places)
    assert not [p for p in out.layout.racks if "SERVICE" in p.rack.name]
    assert {p.pod for p in places} <= {"", *(p.name for p in out.pods)}
    boxes = {p.box_mm for p in out.layout.racks}
    assert not boxes & {p.box_mm for p in places}


def _in_mda_lines(plan):
    taken = {(c.line, c.row, c.place) for c in plan.cabinets()}
    lines = {(m.corridor, n) for m in plan.mdas for n in m.lines}
    return sum((n, r, i) not in taken and (r // 2, n) in lines
               for n, r, i, _ in plan.rows.positions())  # fmt: skip


@pytest.mark.parametrize("make", [
    lambda: RackLoad("A", -1),
    lambda: RackLoad("A", 1, 1.2),
    lambda: RackLoad("A", 1, supply="gas"),
    lambda: RackLoad.of_system("A", "dgx-h100"),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(cdu="none")),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(busway="none")),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(voltage_v=700)),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(paths=2, spare_paths=2)),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(busways_per_path=0)),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(cdu_spare=-1)),
    lambda: power_and_cooling(*hall()[:1], [GPU], (), Services(cdu="power-rack")),
])  # fmt: skip
def test_what_cannot_be_is_refused(make):
    with pytest.raises(PlanningError):
        make()


@pytest.mark.parametrize("turned", [False, True])
def test_the_drawing_says_the_load_and_what_is_assumed(turned):
    lay, places = hall(turned=turned, pods=2)
    plan = power_and_cooling(lay, [GPU], places)
    svg = to_svg(add_heat(floor_plan(plan.layout, clearances=False, problems=False), plan))
    assert "1.92 MW of heat, 0.29 MW to air" in svg
    assert "3 CDUs (2 needed)" in svg
    assert "Assumed, to be confirmed:" in svg
    assert "Pod 1 CDU 1: Coolant distribution unit" in svg


def test_a_plan_with_no_load_is_drawn_as_it_was():
    lay, _ = hall()
    d = floor_plan(lay)
    n = len(d.items)
    assert len(add_heat(d, power_and_cooling(lay, [])).items) == n


def test_busways_have_a_rating_and_a_size():
    for row in by_slug("busway", "busway").values():
        assert row["slug"] == f"track-{row['amperage_a']}a"
        assert 1 < row["width_in"] < row["height_in"] < 12


def with_a_tray(busways_per_path, *, turned=False):
    """A row of eight GPU racks with a tray and its busways over it."""
    room, _ = hall(gpus=8, turned=turned)
    ends = ((2535, 1000), (2535, 5800)) if turned else ((1000, 2535), (5800, 2535))
    room.pathways.append(Pathway("Row 1 tray", ends, 609.6, 2700, carrier="basket"))
    return power_and_cooling(room, [GPU], services=Services(busways_per_path=busways_per_path))


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("busways_per_path", [1, 2])
def test_the_supports_hold_the_busways(turned, busways_per_path):
    plan = with_a_tray(busways_per_path, turned=turned)
    busways = [w for w in plan.layout.pathways if w.service == "power"]
    assert {w.product for w in busways} == {"busway:track-1000a"}
    found = plan.supports()
    held = {h.pathway for t, _ in found for h in t.holds}
    assert held >= {w.name for w in busways}
    assert not [p for _, r in found for p in r.problems]
    assert "support" not in kinds(plan)
    # On the usual rods and clamps the rows with two busways a path are over.
    usual = check_trapezes(plan.layout, share=True)
    assert any(is_over(r) for _, r in usual) == (busways_per_path == 2)


@pytest.mark.parametrize("busways_per_path", [1, 2])
def test_the_list_of_parts_counts_the_rods_and_clamps_picked(busways_per_path):
    plan = with_a_tray(busways_per_path)
    want = Counter(h.size for t, _ in plan.supports() for h in t.frame.hangers)
    got = {x.part: x.quantity for x in quantities(plan.layout, share=True).lines}
    assert {s: got[f"generic:beam-clamp-{s.replace('/', '-')}"] for s in want} == want
    assert (set(want) != {"3/8"}) == (busways_per_path == 2)
    slab = [t for t, _ in plan.supports(made_of=TrapezeParts(anchor="channel-insert"))]
    got = {x.part: x.quantity for x in quantities(plan.layout, hung=slab).lines}
    assert got["generic:channel-insert-3-8"] == want.total()
    assert not any("clamp" in part for part in got)


def test_supports_that_nothing_holds_are_an_error():
    plan = power_and_cooling(hall(gpus=8)[0], [GPU], services=Services(busways_per_path=9))
    assert "support" in kinds(plan)
    assert "over a rating" in quantities(plan.layout, share=True).notes[0]
