"""A hall template's vertical cable managers, by the role of the rack (#761)."""

import math

import pytest

from ictdesign import serialize
from ictdesign.pathways.components import check_waterfalls, components
from ictdesign.planning import PlanningError
from ictdesign.planning.floor import HallError, HallTemplate, RackManagers, deal
from ictdesign.planning.floor.rack_managers import check_managers, manager_fills, rack_role


@pytest.fixture(scope="module")
def gb300():
    return deal(HallTemplate(), "dgx-gb300", 16)


def types(hall):
    return {rack_role(p.rack.name): p.rack.rack_type for p in hall.layout.racks}


def test_managers_are_sized_by_the_cords_of_the_fullest_rack(gb300):
    """A leaf rack's 1,152 cords of 3.0 mm, 576 a side: 576 x pi/4 x 9 = 4,072 mm2, at 30 % is
    13,572 mm2, in the 58.7 mm a 600 mm cabinet leaves is 231 mm, so 240 mm in steps of 10."""
    left, right = types(gb300)["network"].managers
    assert left.width_mm == pytest.approx((600 - 482.6) / 2)
    assert left.depth_mm == right.depth_mm == 240
    fill = next(f for f in manager_fills(gb300) if rack_role(f.rack) == "network")
    assert fill.count == 576
    assert fill.fill_pct == pytest.approx(100 * 576 * math.pi / 4 * 9 / (58.7 * 240))
    assert check_managers(gb300) == []


def test_a_compute_racks_managers_are_the_shallowest(gb300):
    assert {m.depth_mm for m in types(gb300)["compute"].managers} == {100}


def test_every_waterfall_is_over_a_manager(gb300):
    falls = [c for c in components(gb300.layout) if c.kind == "waterfall"]
    assert len(falls) == 2 * len(gb300.layout.racks)
    assert check_waterfalls(gb300.layout) == []


def test_managers_too_small_are_reported_by_role():
    yours = (RackManagers("network", depth_mm=150), RackManagers("spine", sides=1, depth_mm=300))
    hall = deal(HallTemplate(managers=yours), "dgx-gb300", 16)
    assert types(hall)["compute"].managers == ()  # a role that isn't listed has none
    assert [m.name for m in types(hall)["spine"].managers] == ["front left manager"]
    network, spine = check_managers(hall)
    assert network.kind == spine.kind == "manager-fill"
    assert network.message.startswith("The vertical managers of 16 network racks are past the 30 %")
    assert "with 1,152 cords in each" in spine.message  # one side takes them all
    assert len(network.refs) == 16


def test_a_template_with_no_managers_deals_the_plain_cabinet():
    hall = deal(HallTemplate(managers=()), "dgx-gb300", 4)
    assert {p.rack.rack_type.slug for p in hall.layout.racks} == {"generic-cabinet-42u-600x1070"}
    assert manager_fills(hall) == []
    assert HallTemplate.from_layout(hall.layout).managers == ()


def test_a_tighter_basis_makes_them_deeper():
    hall = deal(HallTemplate(manager_basis="leviton-front-initial"), "dgx-gb300", 4)
    assert types(hall)["network"].managers[0].depth_mm == 280  # 277.5 at 25 %


def test_managers_that_do_not_fit_are_refused():
    with pytest.raises(PlanningError, match="use a wider cabinet"):
        deal(HallTemplate(managers=(RackManagers("spine", width_mm=100),)), "dgx-gb300", 4)
    with pytest.raises(PlanningError, match="front half"):
        deal(HallTemplate(managers=(RackManagers("spine", depth_mm=600),)), "dgx-gb300", 4)
    with pytest.raises(PlanningError, match="role"):
        RackManagers("storage")
    with pytest.raises(PlanningError, match="1 or 2 sides"):
        RackManagers("spine", sides=3)
    with pytest.raises(HallError, match="twice"):
        HallTemplate(managers=(RackManagers("spine"), RackManagers("spine")))
    with pytest.raises(HallError, match="list of tables"):
        HallTemplate.from_record({"managers": [{"roles": "spine"}]})


def test_a_saved_hall_keeps_its_managers(gb300):
    again = serialize.loads(serialize.dumps(gb300.layout))
    assert [p.rack.rack_type for p in again.racks] == [p.rack.rack_type for p in gb300.layout.racks]
    one = HallTemplate(managers=(RackManagers("spine", sides=1),))
    back = HallTemplate.from_layout(deal(one, "dgx-gb300", 4).layout)
    assert back == one


def test_a_frame_with_its_own_managers_keeps_them():
    t = HallTemplate(rack="ocp-orv3-44ou", rack_depth_mm=1068, row_pitch_mm=2900)
    hall = deal(t, "dgx-gb300", 4)
    assert {len(k.managers) for k in types(hall).values()} == {2}
    assert {k.slug for k in types(hall).values()} == {"ocp-orv3-44ou"}
