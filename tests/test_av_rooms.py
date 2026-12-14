import doctest

import pytest

from ictdesign import data
from ictdesign.av import problems, rooms
from ictdesign.av.problems import errors, warnings
from ictdesign.av.rooms import (
    DivisibleRoom,
    Opening,
    Partition,
    Room,
    RoomError,
    check,
    check_divisible,
    occupancies,
    occupancy,
    room_type,
    room_types,
)
from ictdesign.spaces.floor import Floor, Space, rect
from ictdesign.spaces.walls import WallError


def test_module_doctests():
    assert doctest.testmod(rooms).failed == 0
    assert doctest.testmod(problems).failed == 0


def test_every_row_has_a_source_and_is_pending_validation():
    for table in ("occupancy", "room_type"):
        for row in data.rows("av_rooms", table):
            assert "needs validation (#411)" in row["source"], row["slug"]


def test_room_types_name_known_occupancies_and_a_sane_range():
    slugs = {o.slug for o in occupancies()}
    for t in room_types():
        assert t.occupancy.slug in slugs
        assert 0 < t.min_people <= t.max_people
        assert t.layout in ("boardroom", "classroom", "u-shape", "theater", "cabaret")


def test_occupant_load_by_hand():
    # 10 m x 8 m = 80 m² = 861.1 ft²; at 15 ft² net, 57.4, rounded up to 58
    room = Room("Training", rect(0, 0, 10_000, 8_000), type="training")
    assert room.occupant_load == 58
    # the same floor as a classroom, 20 ft² net: 43.06 -> 44
    assert Room("Class", rect(0, 0, 10_000, 8_000), type="classroom").occupant_load == 44
    # an exact multiple is not rounded up: 150 ft² at 15 ft² is 10
    side_mm = (150 * 0.3048**2) ** 0.5 * 1000
    assert Room("Exact", rect(0, 0, side_mm, side_mm), type="huddle").occupant_load == 10


def test_fixed_seating_load_is_its_seats():
    hall = Room("Lecture", rect(0, 0, 15_000, 20_000), type="lecture-hall", seats=180)
    assert hall.occupant_load == 180
    assert Room("Lecture", rect(0, 0, 15_000, 20_000), type="lecture-hall").occupant_load is None
    assert occupancy("assembly-fixed-seats").area_ft2_per_person is None


def test_occupancy_override():
    room = Room("Board", rect(0, 0, 6000, 5000), type="boardroom", occupancy_slug="business")
    assert room.occupancy.basis == "gross"
    assert room.occupant_load == 3  # 30 m² = 322.9 ft² / 150 -> 2.15 -> 3
    assert occupancy("business").area_ft2_per_person == 150


def test_walls_know_their_side_either_way_round():
    cw = Room("A", rect(0, 0, 4000, 3000))
    ccw = Room("A", tuple(reversed(rect(0, 0, 4000, 3000))))
    assert [w.side for w in cw.walls] == ["north", "east", "south", "west"]
    assert sorted(w.side for w in ccw.walls) == ["east", "north", "south", "west"]
    assert cw.perimeter_m == 14.0
    assert cw.wall(3).length_mm == 4000.0


def test_l_shaped_room_surfaces_add_up():
    outline = ((0, 0), (8000, 0), (8000, 4000), (4000, 4000), (4000, 7000), (0, 7000))
    room = Room("L", outline, ceiling_mm=3000, front_wall=6)
    assert room.area_m2 == 44.0
    assert room.front.side == "west"
    walls = [s for s in room.surfaces if s.kind == "wall"]
    assert len(walls) == 6
    assert sum(s.area_m2 for s in walls) == pytest.approx(room.perimeter_m * 3.0)


def test_openings_come_off_their_wall_and_carry_their_material():
    room = Room(
        "R",
        rect(0, 0, 5000, 4000),
        openings=(Opening(2, 3000, 1500, kind="window", sill_mm=900),),
        finishes={"walls": "gypsum board", "window": "glass"},
    )
    by_name = {s.name: s for s in room.surfaces}
    assert by_name["wall 2"].area_m2 == 6.3  # 4 m x 2.7 m less 3 m x 1.5 m
    assert by_name["window in wall 2"].material == "glass"
    assert by_name["wall 1"].material == "gypsum board"


def test_from_space_takes_heights_from_the_space_or_floor():
    floor = Floor("Level 2", rect(0, 0, 30_000, 20_000), ceiling_mm=3200)
    space = Space("other", "Room 2.104", rect(1000, 1000, 6000, 4500), source_id="ifc-123")
    room = Room.from_space(space, "conference", floor=floor, seats=10)
    assert (room.name, room.ceiling_mm, room.source_id, room.space) == (
        "Room 2.104",
        3200,
        "ifc-123",
        space,
    )
    raised = Space("other", "Lab", rect(0, 0, 5000, 5000), floor_mm=300, ceiling_mm=3000)
    assert Room.from_space(raised).ceiling_mm == 2700


def test_check_finds_overloaded_rooms_and_misfit_openings():
    room = Room("Huddle", rect(0, 0, 2400, 3000), type="huddle", seats=8,
                openings=(Opening(1, 3000, 2100, name="Door"),))  # fmt: skip
    found = check(room)
    assert [p.kind for p in errors(found)] == ["occupancy", "opening"]
    assert [p.kind for p in warnings(found)] == ["room-type"]
    assert "Table 1004.5" in found[0].source
    assert check(Room("OK", rect(0, 0, 6000, 4500), type="conference", seats=12)) == []


@pytest.mark.parametrize(
    "kwargs",
    [
        {"outline": ((0, 0), (1000, 0))},
        {"ceiling_mm": 0},
        {"type": "ballroom"},
        {"occupancy_slug": "mercantile"},
        {"front_wall": 5},
        {"openings": (Opening(9, 900, 2100),)},
        {"seats": -1},
    ],
)
def test_bad_rooms_are_refused(kwargs):
    args = {"name": "R", "outline": rect(0, 0, 4000, 3000)} | kwargs
    with pytest.raises(RoomError):
        Room(**args)


def test_bad_openings_are_refused():
    with pytest.raises(WallError):
        Opening(1, 900, 2100, kind="hatch")
    with pytest.raises(WallError):
        Opening(1, 0, 2100)


def _three_bay():
    bays = tuple(
        Room(f"Bay {n}", rect(i * 8000, 0, 8000, 10_000), type="multipurpose", seats=40)
        for i, n in enumerate("ABC")
    )
    parts = (Partition("1", ("Bay A", "Bay B"), stc=50), Partition("2", ("Bay B", "Bay C")))
    return DivisibleRoom("Hall", bays, parts)


def test_three_bays_give_four_configurations():
    hall = _three_bay()
    configs = hall.configurations()
    assert [c.name for c in configs] == [
        "Bay A | Bay B | Bay C",
        "Bay A + Bay B | Bay C",
        "Bay A | Bay B + Bay C",
        "Bay A + Bay B + Bay C",
    ]
    whole = configs[-1].rooms[0]
    assert (whole.seats, whole.area_m2, whole.volume_m3) == (120, 240.0, 648.0)
    assert whole.occupant_load == 3 * occupancy("assembly-unconcentrated").load(80.0)
    assert check_divisible(hall) == []


def test_a_ring_of_partitions_is_listed_once_per_state():
    a, b, c = (Room(n, rect(0, 0, 4000, 4000)) for n in "ABC")
    ring = DivisibleRoom("Ring", (a, b, c), (Partition("ab", ("A", "B")),
                         Partition("bc", ("B", "C")), Partition("ca", ("C", "A"))))  # fmt: skip
    names = [cfg.name for cfg in ring.configurations()]
    assert len(names) == len(set(names)) == 5
    assert ring.configuration("ab", "bc").rooms == ring.configuration("ab", "bc", "ca").rooms


def test_a_partition_between_rooms_apart_is_a_problem():
    a = Room("A", rect(0, 0, 4000, 4000))
    b = Room("B", rect(5000, 0, 4000, 4000))
    hall = DivisibleRoom("Split", (a, b), (Partition("p", ("A", "B")),))
    assert hall.shared_wall(hall.partitions[0]) is None
    [p] = check_divisible(hall)
    assert (p.kind, p.refs) == ("partition", ("Split", "p"))


def test_partial_shared_wall_length():
    a = Room("A", rect(0, 0, 4000, 6000))
    b = Room("B", rect(4000, 2000, 4000, 6000))
    hall = DivisibleRoom("Offset", (a, b), (Partition("p", ("A", "B")),))
    wa, wb, run_mm = hall.shared_wall(hall.partitions[0])
    assert (wa.side, wb.side, run_mm) == ("east", "west", 4000.0)


def test_bad_divisible_rooms_are_refused():
    a = Room("A", rect(0, 0, 4000, 4000))
    with pytest.raises(RoomError):
        DivisibleRoom("D", (a, a))
    with pytest.raises(RoomError):
        DivisibleRoom("D", (a,), (Partition("p", ("A", "Z")),))
    with pytest.raises(RoomError):
        DivisibleRoom("D", (a,), (Partition("p", ("A", "A")),))
    with pytest.raises(RoomError):
        DivisibleRoom("D", (a,)).configuration("nope")
    with pytest.raises(RoomError):
        room_type("ballroom")
