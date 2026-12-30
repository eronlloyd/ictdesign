"""A building's riser from its floors, and its drawing set (#1020)."""

from dataclasses import replace

import pytest

from ictdesign.cabling import risers
from ictdesign.cabling.building_sheets import sheet_set
from ictdesign.cabling.horizontal import Outlet
from ictdesign.cabling.risers import RiserError, demands, place, propose, rule
from ictdesign.draw.svg import to_svg
from ictdesign.schematic.models import from_backbone
from ictdesign.spaces.backbone import BackboneCable, BackboneSpace, BuildingBackbone, plan_check
from ictdesign.spaces.backbone import check as check_backbone
from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, Space, floor_plan, rect
from ictdesign.spaces.racks import Rack, rack_type

TR = "telecommunications-room"


def level(n: int, *spaces: Space, keepouts=(), outlets=()) -> Layout:
    floor = Floor(f"Level {n}", rect(0, 0, 30000, 12000), level=n, elevation_mm=(n - 1) * 4000,
                  ceiling_mm=3000, keepouts=list(keepouts))  # fmt: skip
    return Layout(floor, list(spaces), outlets=list(outlets))


def closet(name: str, x: float = 0, y: float = 9000) -> Space:
    return Space(TR, name, rect(x, y, 3000, 3000))


def shop(name: str) -> Space:
    return Space("work-area", name, rect(6000, 0, 9000, 6000), use="retail", tenant=name)


def tower(**options) -> list[Layout]:
    main = Space("equipment-room", "1E1", rect(20000, 6000, 6000, 6000))
    return [level(1, main, shop("Books"), **options), level(2, closet("2T1"), shop("Tea")),
            level(3, closet("3T1"), shop("Shoes"))]  # fmt: skip


def outlets(n: int, space: str = "", **options) -> list[Outlet]:
    return [Outlet(f"{space or 'x'}-{i}", 1000 + i, 1000, space=space, **options) for i in range(n)]


def test_a_cable_goes_to_every_room_and_the_backbone_checks():
    floors = tower()
    found = propose(floors)
    assert found.main == "1E1"
    assert [(c.b, c.count, c.pathways) for c in found.cables] == [
        ("2T1", 12, ("R1-1",)), ("3T1", 12, ("R1-1",))]  # fmt: skip
    assert not floors[1].risers  # only proposed
    backbone = place("Tower", floors, found)
    assert backbone.main_space.name == "1E1"
    assert check_backbone(backbone).problems == ()
    assert [p.kind for p in plan_check(floors)] == ["space"] * 3  # through the ceiling of Level 1
    place("Tower", floors, found)
    assert [len(f.risers) for f in floors] == [3, 3, 3]  # not twice


def test_a_length_by_hand():
    floors = tower()
    found = propose(floors)
    at = found.risers[1][0]
    main, room = (23000, 9000), (1500, 10500)
    across = abs(main[0] - at.x_mm) + abs(main[1] - at.y_mm)
    there = abs(room[0] - at.x_mm) + abs(room[1] - at.y_mm)
    # up 4 m to Level 2, 3 m more to its ceiling, and 3 m of slack at each end
    assert found.cables[0].length_m == pytest.approx((across + there) / 1000 + 7 + 6, abs=0.06)
    assert found.cables[1].length_m == pytest.approx(found.cables[0].length_m + 4)


def test_working_strands_and_spare_size_the_cable():
    # 100 ports: 3 switches, 6 strands; the shop has 2 more. 8 of 12 leaves a third spare.
    floors = tower()
    floors[1].outlets += outlets(50)
    need = next(d for d in demands(floors) if d.room == "2T1")
    assert (need.ports, need.switches, need.own_strands, need.tenant_strands) == (100, 3, 6, 2)
    assert need.working == 8
    assert propose(floors).cables[0].count == 12
    assert propose(floors, rule=replace(rule(), spare_pct=50)).cables[0].count == 24


def test_a_tenants_outlets_count_only_when_asked_or_served_by_name():
    floors = tower()
    floors[1].outlets += outlets(5, "Tea")
    assert demands(floors)[0].ports == 0
    assert demands(floors, tenant_ports=True)[0].ports == 10
    floors[1].outlets += [replace(o, tag=f"n{o.tag}", served_from="3T1") for o in outlets(5, "Tea")]
    assert [d.ports for d in demands(floors)] == [0, 10]


def test_more_strands_than_a_cable_has_take_several_and_another_sleeve():
    floors = tower()
    many = replace(rule(), least_strands=500)
    found = propose(floors, rule=many)
    to_2 = [c for c in found.cables if c.b == "2T1"]
    assert [c.name for c in to_2] == [f"BB-2T1-{i}" for i in range(1, 6)]
    assert sum(c.count for c in to_2) * 0.75 >= 502
    used = {p for c in found.cables for p in c.pathways}
    small = propose(floors, rule=replace(many, size=53))
    assert len({p for c in small.cables for p in c.pathways}) > len(used)
    assert len(small.risers[0]) == len({p for c in small.cables for p in c.pathways}) + 1
    assert not check_backbone(place("Tower", floors, small)).problems


def test_sleeves_are_in_every_room_and_clear_of_doors_and_columns():
    door = Keepout("door", rect(500, 8850, 900, 150), kind="door")
    column = Keepout("column", rect(2600, 11600, 400, 400), kind="column")
    main = Space("equipment-room", "1E1", rect(20000, 6000, 6000, 6000))
    floors = [level(1, main, closet("1T1")), level(2, closet("2T1", 500), keepouts=[door]),
              level(3, closet("3T1"), keepouts=[column])]  # fmt: skip
    found = propose(floors)
    assert len({r.tag for f in found.risers for r in f}) == 3  # one stack
    for r in found.risers[0]:
        assert 550 < r.x_mm < 2950 and r.y_mm > 10000
        assert not (2548 < r.x_mm < 3052 and 11548 < r.y_mm < 12052)
    place("Tower", floors, found)
    assert plan_check(floors) == []


def test_rooms_that_dont_stand_over_each_other_get_a_stack_each():
    main = Space("equipment-room", "1E1", rect(20000, 6000, 6000, 6000))
    second = level(2, closet("2T1"), closet("2T2", 26000))
    floors = [level(1, main), second, level(3, closet("3T1"))]
    found = propose(floors)
    assert {c.b: c.pathways[0] for c in found.cables} == {
        "2T1": "R1-1", "2T2": "R2-1", "3T1": "R1-1"}  # fmt: skip
    assert [len(f) for f in found.risers] == [6, 6, 3]


def test_the_main_room_can_be_above_and_in_the_stack():
    floors = [level(1, closet("1T1")), level(2, closet("2T1")), level(3, closet("3T1"))]
    assert propose(floors).main == "1T1"
    found = propose(floors, main="2T1")
    assert [c.b for c in found.cables] == ["1T1", "3T1"]
    down, up = (c.length_m for c in found.cables)
    assert down == up  # 4 m either way, and to the ceiling of the higher room
    assert [len(f) for f in found.risers] == [3, 3, 3]


def test_an_entrance_room_can_reach_every_tenant():
    floors = tower()
    floors[0].spaces.append(Space("entrance-room", "1N1", rect(27000, 9000, 3000, 3000)))
    found = propose(floors)
    need = next(d for d in found.demands if d.room == "1N1")
    assert need.tenant_strands == 4  # a pair to each shop upstairs
    assert next(c for c in found.cables if c.b == "1N1").pathways == ()


@pytest.mark.parametrize(
    ("floors", "options", "said"),
    [
        ([level(1, shop("Tea"))], {}, "no equipment room"),
        ([level(1, closet("T1"))], {"main": "T9"}, "no telecommunications space “T9”"),
        ([level(1, closet("T1")), level(2, closet("T1"))], {}, "Two telecommunications spaces"),
        ([level(2, closet("T2")), level(1, closet("T1"))], {}, "not above"),
        ([level(1, closet("T1"))], {"rule": "copper"}, "Unknown riser rule"),
    ],
)
def test_what_cant_be_done_says_why(floors, options, said):
    with pytest.raises(RiserError, match=said):
        propose(floors, **options)


def test_rules_and_floors_that_dont_fit_are_refused():
    with pytest.raises(RiserError, match="spare"):
        replace(rule(), spare_pct=100)
    with pytest.raises(RiserError, match="over zero"):
        replace(rule(), sleeves=0)
    with pytest.raises(RiserError, match="3 floors, not 1"):
        place("Tower", tower()[:1], propose(tower()))


def test_a_room_with_no_clear_wall_still_gets_its_sleeves():
    tiny = Space("telecommunications-enclosure", "2E1", rect(0, 0, 400, 400))
    main = Space("equipment-room", "1E1", rect(20000, 6000, 6000, 6000))
    found = propose([level(1, main), level(2, tiny)])
    assert [(r.x_mm, r.y_mm) for r in found.risers[1]] == [(0, 200), (200, 200), (400, 200)]


def test_the_schedule_says_why():
    found = propose(tower())
    assert risers.schedule_csv(found).splitlines() == [
        "Floor,Room,Tenant strands,Ports,Switches,Own strands,Working,Cable strands",
        "Level 2,2T1,2,0,0,4,6,12",
        "Level 3,3T1,2,0,0,4,6,12",
    ]
    assert len(risers.schedule_table(found).rows) == 2


def test_sleeves_side_by_side_share_a_tag_on_the_plan():
    floors = tower()
    place("Tower", floors, propose(floors))
    svg = to_svg(floor_plan(floors[1]))
    assert "R1-1, R1-2, R1-3" in svg and svg.count("103 emt") == 1


def test_no_cable_crosses_a_room_beside_the_main_one():
    b = BuildingBackbone("HQ", [BackboneSpace("ER", 1, "equipment-room"), BackboneSpace("T1", 1),
                                BackboneSpace("T2", 2)])  # fmt: skip
    b.cables += [BackboneCable("BB-1", "ER", "T1", "smf-os2", 12, 20),
                 BackboneCable("BB-2", "ER", "T2", "smf-os2", 12, 20)]  # fmt: skip
    rooms = [e.nw for e in from_backbone(b).elements if type(e).__name__ == "Room" and e.nw[0] < 1]
    assert len({x for x, _ in rooms}) == 1 and len({y for _, y in rooms}) == 3


def test_the_drawing_set_has_every_floor_the_riser_and_the_schedules():
    floors = tower()
    floors[1].outlets += outlets(2)
    found = propose(floors)
    out = sheet_set(floors, place("Tower", floors, found), riser=found, year="2026")
    assert [s.number for s in out.sheets] == ["T-101", "T-102", "T-103", "T-601", "T-602"]
    assert [t.title for t, *_ in out.sheets[-1].tables] == [
        "Backbone cable schedule", "Riser strands", "Tenant connections",
        "Rooms served"]  # fmt: skip
    # tower()'s outlets stand 1 mm apart, so their names overlap
    assert [p.kind for p in out.check()] == ["text-overlap"]
    assert out.project.notice == "© 2026 ictdesign.dev · CC BY 4.0"
    assert [t for _, t in out.sheets[1].legend.entries] == [
        "Outlet on a wall", "Tenant's demarcation", "Drop to a tenant", "Riser sleeve"]  # fmt: skip
    assert len(out.pages()) == 7


def test_a_set_with_no_backbone_yet_is_the_plans_and_what_is_known():
    out = sheet_set([level(1, closet("1T1"))])
    assert [s.number for s in out.sheets] == ["T-101"]
    assert out.sheets[0].legend is None


@pytest.mark.filterwarnings("error::DeprecationWarning")
def test_sleeves_stay_clear_of_a_rack():
    floors = tower()
    before = propose(floors).risers[1]
    x, y = before[1].x_mm, before[1].y_mm
    floors[1].racks.append(PlacedRack(Rack(rack_type("generic-4-post-42u"), "R1"), x, y))
    x0, y0, x1, y1 = floors[1].racks[0].box_mm
    after = propose(floors).risers[1]
    assert after != before
    assert not any(x0 < r.x_mm < x1 and y0 < r.y_mm < y1 for r in after)
