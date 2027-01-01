"""Fitted racks in the hall planner (#1041)."""

from dataclasses import replace

import pytest

from ictdesign.planning.fitted_hall import fitted_hall
from ictdesign.planning.fitted_planner import (
    compute_cabinet,
    deployments,
    network_cabinet,
    with_fitted,
)
from ictdesign.planning.floor.hall_brief import BriefDoor, HallBrief
from ictdesign.planning.floor.hall_cabinets import HallCabinets, NetworkCabinet
from ictdesign.planning.reference import PlanningError
from ictdesign.spaces.cooling import CoolingError
from ictdesign.spaces.fitted_racks import FittedRack, Placed, fitted_rack
from ictdesign.spaces.rack_products import rack_product

MGX = fitted_rack("mgx-1.2-cabled")


@pytest.fixture(scope="module")
def found():
    own = HallCabinets(
        compute_cabinet(MGX, "GPU", {"leaf switches": "LEAF"}),
        (
            NetworkCabinet("LEAF", count=1, serves=8, cables={"CORE": 64}),
            NetworkCabinet("CORE", count=2, serves=32),
        ),
    )
    doors = (BriefDoor.read("west 0.8 m"), BriefDoor.read("east 23.4 m"))
    brief = HallBrief(length_mm=50_000, width_mm=26_000, column_rows=1, doors=doors, cabinets=own)
    return brief.search()


def test_a_fitted_rack_says_what_the_planner_asks():
    gpu = compute_cabinet(MGX, "GPU", {"leaf switches": "LEAF"}, cables={"LEAF": 8}, gpus=72)
    assert gpu.cables == {"LEAF": 80} and gpu.gpus == 72
    assert gpu.it_kw == 490.72 and gpu.size_mm == (600.0, 1200.0, 2286.0)
    assert gpu.weight_kg is None  # no document gives the trays' weight
    with pytest.raises(PlanningError, match="no cable to the moon: its cables go to leaf"):
        compute_cabinet(MGX, "GPU", {"the moon": "LEAF"})


def test_its_weight_is_given_once_every_part_has_one():
    shelf = next(p.item for p in MGX.placed if p.draws_w)
    rack = FittedRack(rack_product("orv3"), (Placed(5, shelf, load_w=1000, weight_kg=20),))
    known = [p for p in rack.check() if p.kind == "weight"]
    got = network_cabinet(rack, "LEAF", count=1, serves=8, liquid_fraction=0.5)
    assert got.weight_kg == (None if known else rack.gear_kg())
    assert got.liquid_pct == 50 and got.it_kw == 1


def test_a_rack_with_no_load_or_no_known_liquid_share_is_refused():
    with pytest.raises(PlanningError, match="has no load"):
        compute_cabinet(FittedRack(rack_product("two-post-45u"), name="Empty"), "GPU")
    wet = next(p for p in MGX.placed if p.item.kind == "compute")
    rack = FittedRack(rack_product("two-post-45u"), (wet,))
    with pytest.raises(CoolingError, match="No liquid share"):
        compute_cabinet(rack, "GPU", cables={"LEAF": 1})


def test_the_planned_places_take_the_racks(found):
    layout = found.best.layout
    made = with_fitted(layout, {"GPU": MGX})
    assert [p.rack.name for p in made.racks] == [p.rack.name for p in layout.racks]
    hall = fitted_hall(made)
    assert len(hall.placed) == found.best.goals["pods"] * 32
    assert all("-GPU" in p.rack.name for p, _ in hall.placed)
    with pytest.raises(PlanningError, match="no TPU cabinet"):
        with_fitted(layout, {"TPU": MGX})
    wide = replace(MGX, product=rack_product("orw"), links=(), modules=(), placed=())
    with pytest.raises(PlanningError, match=r"takes 1200 mm of width .* has 600 mm"):
        with_fitted(layout, {"GPU": wide})


def test_layouts_are_sorted_by_racks_then_cable(found):
    ranked = deployments(found.designs, {"GPU": MGX})
    assert [(-d.racks, d.cable_m) for d in ranked] == sorted((-d.racks, d.cable_m) for d in ranked)
    c = ranked[0].design.cabling
    meters = sum(r.quantity * c.routes[r.route].length_mm for r in c.runs) / 1000
    assert ranked[0].cable_m == pytest.approx(meters, abs=0.1)
    assert all(d.fits for d in ranked)


def test_a_layout_the_building_can_feed_comes_first(found):
    each_kw = MGX.load_w() / 1000
    ranked = deployments(found.designs, {"GPU": MGX}, power_kw=100.5 * each_kw)
    assert ranked[0].fits and ranked[0].racks == 96
    (p,) = ranked[-1].problems
    assert p.kind == "power" and "enough for 100 of the 128" in p.message
    dry = deployments(found.designs, {"GPU": MGX}, air_kw=1, flow_lpm=1)
    assert [p.kind for p in dry[0].problems] == ["air", "coolant"]
