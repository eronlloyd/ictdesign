"""Equipment routes, by the rows M1 to M12 of the test catalog of #994, approved on 2026-12-27."""

import dataclasses
from math import hypot

import pytest

from ictdesign.draw import Circle, Polyline, Text
from ictdesign.planning.floor.equipment import (
    Load,
    add_route,
    check_equipment,
    equipment_routes,
)
from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.walks import walks
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import (
    Floor,
    Keepout,
    Layout,
    Pathway,
    PlacedRack,
    RackGroup,
    Structure,
    floor_plan,
    rect,
)

from .test_containment import CABINET, room, turned

CRATE = Load("Crate", 1200, 800, 2200, 1000, side_mm=100)  # goes through 1,000 mm
OVER = hypot(1200, 1000) / 2  # half of what it takes to turn on the spot


def dock(y=3400, wide=1200, high=2500, name="Dock"):
    return Keepout(name, rect(0, y, 100, wide), "door", 0, high)


def said(found):
    return [p.message for p in found.problems if p.kind != "floor"]


@pytest.mark.parametrize("on_its_side", [False, True])
def test_m1_every_cabinet_has_a_route_and_the_longest_is_named(on_its_side):
    r = room(dock(), three=range(5))
    found = equipment_routes(turned(r) if on_its_side else r, CRATE, "Dock")
    assert found.cut_off == ()
    assert found.doors == ("Dock",)
    # straight in to the middle of the last cabinet of Row 1
    near = found.to_rack("R1-5")
    assert (near.length_mm, near.turns, near.door, near.load) == (5700, 0, "Dock", "Crate")
    # Row 3 faces the south wall: down the corridor, and along 500 mm off its front at y = 8870
    far = found.longest
    assert (far.rack, far.turns, far.length_mm) == ("R3-5", 2, 5700 + (8870 + 500 - 4000))
    ends = [p[::-1] if on_its_side else p for p in (far.points[0], far.points[-1])]
    assert ends == [(0, 4000), (5700, 9370)]


def test_m2_a_door_as_wide_as_the_load_and_its_room_passes_and_1_mm_less_fails():
    found = equipment_routes(room(dock(3500, 1000)), CRATE, "Dock")
    assert said(found) == []
    assert found.longest.pinch.width_mm == 1000
    assert found.longest.pinch.between == ("Dock", "Dock")
    found = equipment_routes(room(dock(3500, 999)), CRATE, "Dock")
    assert said(found) == ["Dock is 999 mm wide; Crate needs 1000 mm."]
    assert (found.longest, found.doors) == (None, ())
    assert {s.kind for s in found.cut_off} == {"door"}
    assert len(found.cut_off) == 10


def test_m3_a_door_as_high_as_the_load_passes_and_1_mm_less_fails():
    assert said(equipment_routes(room(dock(high=2200)), CRATE, "Dock")) == []
    found = equipment_routes(room(dock(high=2199)), CRATE, "Dock")
    assert said(found) == ["Dock is 2199 mm high; Crate needs 2200 mm."]
    assert found.longest is None
    found = equipment_routes(room(dock(high=None)), CRATE, "Dock")
    (p,) = [p for p in found.problems if p.kind == "door"]
    assert (p.severity, p.message) == ("warning", "Dock has no height: Crate needs 2200 mm.")
    assert found.longest


def parted(first, second):
    """A row behind a partition, with an opening straight ahead of the door from y = 3,500, and
    another from y = 7,000."""
    shut = (0, 3500), (3500 + first, 7000), (7000 + second, 10_000)
    walls = [Keepout(f"Partition {n}", rect(4000, a, 200, b - a), "other")
             for n, (a, b) in enumerate(shut, 1)]  # fmt: skip
    group = RackGroup("row-1", "Row 1")
    racks = [PlacedRack(dataclasses.replace(CABINET, name=f"R{i}"), 7000 + 600 * i, 5000,
                        "north", group) for i in range(3)]  # fmt: skip
    return Layout(Floor("Room", rect(0, 0, 12_000, 10_000), [dock(), *walls], ceiling_mm=4000),
                  racks=racks)  # fmt: skip


@pytest.mark.parametrize("on_its_side", [False, True])
def test_m4_a_way_1_mm_too_narrow_sends_it_round_or_cuts_the_row_off(on_its_side):
    def routes(*wide):
        r = parted(*wide)
        return equipment_routes(turned(r) if on_its_side else r, CRATE, "Dock")

    found = routes(1000, 2000).to_rack("R2")
    assert (found.length_mm, found.pinch.width_mm) == (8500, 1000)
    assert found.pinch.between == ("Partition 1", "Partition 2")
    # 3,500 mm down to the least it needs at the other opening, and back up to 500 mm off the row
    assert routes(999, 2000).to_rack("R2").length_mm == pytest.approx(8500 + 3500 + 3000)
    cut = routes(999, 0)
    (message,) = said(cut)
    assert message == ("Crate can't get to Row 1 (3 racks): the way is 999 mm wide by Partition 1; "
                       "the load needs 1000 mm.")  # fmt: skip
    with pytest.raises(RuleError, match="Crate can't get to R2: the way is 999 mm wide"):
        cut.to_rack("R2")
    assert cut.cut_off[0].at[1 if on_its_side else 0] == 4100


def test_m5_a_column_1_mm_nearer_sends_it_to_the_aisles_other_end():
    def routes(deep):
        return equipment_routes(room(dock(), Keepout("C1", rect(4300, 3070, 400, deep), "column")),
                                CRATE, "Dock")  # fmt: skip

    past = routes(830).to_rack("R2-5")  # 1,000 mm is left, with its middle at y = 4400
    assert (past.length_mm, past.turns) == (pytest.approx(5700 + 400), 0)
    assert (past.pinch.width_mm, past.pinch.between) == (1000, ("C1", "Row 2"))
    round_ = routes(831)
    # only the two cabinets the column stands between are lost: nothing 1,000 mm wide stops there
    assert [s.rack for s in round_.cut_off] == ["R1-3", "R2-3"]
    assert round_.to_rack("R2-1").length_mm == 3300
    # down west of the rows, along the south side of Row 2 with 500 mm to it, turning on the spot
    # where the row has ended, and back in from the east
    corner = 5970 + 500
    want = 2 * (6000 + OVER) - 5700 + (corner - 4000) + (corner - 4400)
    assert round_.to_rack("R2-5").length_mm == pytest.approx(want, abs=0.01)


def bend(long, a=2000, b=2000):
    """A corridor ``a`` wide, down from a door in the north wall, that turns into one ``b`` wide."""
    door = Keepout("Dock", rect(a / 2 - 600, 0, 1200, 100), "door", 0, 2500)
    solid = [(a, 0, 8000 - a, 10_000 - b), (8000, 0, 600, 8930 - b), (8600, 0, 1400, 10_000 - b)]
    shafts = [Keepout(f"Shaft {n}", rect(*s), "shaft") for n, s in enumerate(solid, 1)]
    rack = PlacedRack(dataclasses.replace(CABINET, name="R1"), 8000, 8930 - b, "south",
                      RackGroup("row-1", "Row 1"))  # fmt: skip
    r = Layout(Floor("Bend", rect(0, 0, 10_000, 10_000), [door, *shafts]), racks=[rack])
    return equipment_routes(r, dataclasses.replace(CRATE, length_mm=long), "Dock")


def test_m6_the_longest_load_that_turns_a_corner_by_geometry():
    # at 45 degrees in the middle of the turn: 2 * (2000 * sqrt(2) - 1000) = 3656.9 mm
    assert bend(3656).longest.turns == 1
    assert said(bend(3657)) == [
        "Crate can't get to Row 1 (1 rack): the load is 3657 mm long and can't turn between ways "
        "2000 and 2000 mm wide at (2000, 8000)."]  # fmt: skip


def test_m6_ways_of_different_width_follow_the_ladder():
    # a load of no width goes round when its length is no more than (a^2/3 + b^2/3)^(3/2)
    thin = Load("Pipe", 1, 1e-6, 100, 1, side_mm=0)
    most = (1500 ** (2 / 3) + 2400 ** (2 / 3)) ** 1.5
    assert dataclasses.replace(thin, length_mm=most - 0.1).turns(1500, 2400)
    assert not dataclasses.replace(thin, length_mm=most + 0.1).turns(2400, 1500)
    assert not CRATE.turns(999, 9000)


def test_m7_each_load_has_its_own_routes_and_only_the_one_that_fails_is_named():
    # columns at both ends of the aisle leave 1,000 mm: enough for the crate, not for the lift
    r = room(dock(), *(Keepout(f"C{n}", rect(x, 3070, 400, 830), "column")
                       for n, x in ((1, 3000), (2, 5600))))  # fmt: skip
    lift = Load("Lift", 1880, 810, 1990, 900, side_mm=100)
    assert equipment_routes(r, CRATE, "Dock").cut_off == ()
    stopped = {s.rack for s in equipment_routes(r, lift, "Dock").cut_off}
    assert {"R1-3", "R2-3"} <= stopped
    found = [p.message for p in check_equipment(r, [CRATE, lift], "Dock") if p.kind == "width"]
    assert found
    assert all(m.startswith("Lift can't get to Row 1") for m in found)
    assert "1000 mm wide by C1; the load needs 1010 mm" in found[0]


def test_m8_trays_and_roofs_lower_than_the_load():
    def tray(name, x, z):
        return Pathway(name, ((x, 2500), (x, 5500)), 300, z)

    straight = room(dock(), trays=[tray("Low", 4500, 2200)])
    assert equipment_routes(straight, CRATE, "Dock").to_rack("R2-5").length_mm == 5700
    low = room(dock(), trays=[tray("Low", 4500, 2199)])  # round to the aisle's other end
    assert equipment_routes(low, CRATE, "Dock").to_rack("R2-5").length_mm > 9000
    both = room(dock(), trays=[tray("Low 1", 3500, 2199), tray("Low 2", 5500, 2199)])
    assert any("Low 1 runs at 2199 mm, and the load is 2200 mm high" in m
               for m in said(equipment_routes(both, CRATE, "Dock")))  # fmt: skip
    roof = close_aisles(room(dock()), height_mm=2199)
    (message,) = said(equipment_routes(roof, CRATE, "Dock"))
    assert "the roof of Cold aisle 1 is 2199 mm high, and the load is 2200 mm high" in message
    assert said(equipment_routes(close_aisles(room(dock()), height_mm=2200), CRATE, "Dock")) == []


@pytest.mark.parametrize("on_its_side", [False, True])
def test_m8_a_containment_door_narrower_than_the_load(on_its_side):
    def routes(wide):
        r = room(dock())
        r = close_aisles(turned(r) if on_its_side else r, height_mm=2400, door_mm=wide)
        return equipment_routes(r, CRATE, "Dock")

    assert routes(1000).longest.pinch.width_mm == 1000
    (message,) = said(routes(999))
    assert "the way is 999 mm wide by the door of Cold aisle 1; the load needs 1000 mm" in message


def test_m8_blanking_closes_the_way_through_a_row():
    # an opening of three positions in Row 1, between the aisle and the floor behind it
    r = room(dock(500), one=(0, 4))
    shut = close_aisles(r)
    way = Load("Cart", 1000, 700, 1500, 100, side_mm=100)
    assert equipment_routes(r, way, "Dock").to_rack("R2-3").length_mm < (
        equipment_routes(shut, way, "Dock").to_rack("R2-3").length_mm)  # fmt: skip


def test_m9_the_floors_rolling_load():
    def floor(rating):
        r = room(dock())
        r.floor.structure = Structure(rolling_kn=rating)
        return [p for p in equipment_routes(r, CRATE, "Dock").problems if p.kind == "floor"]

    # half of 1,000 kg on one wheel: 4.903 kN
    assert floor(4.91) == []
    (p,) = floor(4.9)
    assert p.is_error
    assert p.message == (
        "Crate puts up to 4.90 kN on one wheel; the floor's rolling load is 4.9 kN."
    )
    (p,) = floor(None)
    assert p.severity == "warning"
    assert p.message == "The floor has no rolling load: Crate puts up to 4.9 kN on one wheel."


def test_m10_only_the_doors_marked_for_equipment_are_used():
    r = room(dock(), dock(7000, name="People"))
    found = equipment_routes(r, CRATE, "Dock")
    assert {found.to_rack(p.rack.name).door for p in r.racks} == {"Dock"}
    assert equipment_routes(r, CRATE, ["Dock", "Peo*"]).doors == ("Dock", "People")
    for none in ("", []):
        with pytest.raises(RuleError, match="No door is marked for equipment"):
            equipment_routes(r, CRATE, none)
    with pytest.raises(RuleError, match="there are: Dock, People"):
        equipment_routes(r, CRATE, "East")
    with pytest.raises(RuleError, match="No rack is called X"):
        found.to_rack("X")


def test_m11_the_walks_are_what_they_were_before_the_shared_network():
    # measured with the walks' own network, before planning.floor.circulation
    asked = example().request()
    plan = fit_pods(Room.of(asked["room"]), Spacing.of(asked["rules"]), asked["racks"]).best
    hall = plan.place(asked["room"], asked["rack"])
    found = walks(hall)
    far = found.longest
    assert (far.door, far.length_mm, far.points[0]) == ("Way in", 37_692.5, (13_850.0, 25_542.5))
    assert [(w.door, w.length_mm) for w in map(found.to_rack, hall.racks[::40])] == [
        ("Way in", 18_228.5), ("Way in", 12_430.5), ("Way in", 26_372.5), ("Way in", 20_206.5),
        ("Way in", 27_490.5), ("Way in", 30_804.5), ("Exit", 33_297.5), ("Exit", 26_613.5),
        ("Exit", 10_983.5), ("Exit", 12_469.5)]  # fmt: skip


def test_m12_the_plan_shows_the_route_and_its_tightest_place():
    r = room(dock(), Keepout("C1", rect(4300, 3070, 400, 830), "column"))
    route = equipment_routes(r, CRATE, "Dock").to_rack("R2-5")
    d = add_route(floor_plan(r), route)
    ours = [i for i in d.items if getattr(i, "layer", "") == "equipment-routes"]
    lines = [i for i in ours if isinstance(i, Polyline)]
    assert lines[0].points == route.points
    assert lines[0].title == "Crate: 6.1 m from Dock"
    assert lines[1].points == route.pinch.points == ((4500, 3900), (4500, 4900))
    assert lines[1].title == "Tightest place for Crate: 1000 mm"
    (ring,) = [i for i in ours if isinstance(i, Circle)]
    assert (ring.cx, ring.cy) == route.points[-1]
    assert {i.text for i in ours if isinstance(i, Text)} == {"Crate: 6.1 m from Dock", "1000"}


def test_a_load_has_sizes_that_make_sense():
    with pytest.raises(RuleError, match="Crate: a load has a length"):
        dataclasses.replace(CRATE, weight_kg=0)
    with pytest.raises(RuleError):
        dataclasses.replace(CRATE, wheel_share=1.5)
