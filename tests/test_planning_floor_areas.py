"""Reserved areas on a floor grid, by the rows G1 to G12 of the test catalog of #994, approved on
2026-12-27."""

import hashlib
import random
from dataclasses import replace

import pytest

from ictdesign.draw import Line, Text
from ictdesign.geometry.plan import bounding_box, boxes_overlap
from ictdesign.pathways.racking import in_the_way
from ictdesign.planning.floor.areas import (
    RESERVED,
    FloorGrid,
    ReservedArea,
    add_grid,
    check_areas,
    place_near,
    reserve,
)
from ictdesign.planning.floor.equipment import Load, equipment_routes
from ictdesign.planning.floor.hall_file import example, example_texts, loads
from ictdesign.planning.floor.hall_results import finish, plan, results
from ictdesign.planning.floor.mirror import mirror_room
from ictdesign.planning.floor.open_floor import floor_left_m2
from ictdesign.planning.floor.pod_fit import fit_pods
from ictdesign.planning.floor.rows import Room, Spacing
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.planning.floor.walks import walks
from ictdesign.serialize import dumps
from ictdesign.spaces.floor import (
    Floor,
    Keepout,
    Layout,
    PlacedRack,
    RackGroup,
    floor_plan,
    rect,
)
from ictdesign.spaces.racks import Rack, rack_type

KIND = rack_type("generic-cabinet-42u-600x1070")


def hall(width=12_000, depth=9000, *keepouts, racks=()):
    return Layout(Floor("Hall", rect(0, 0, width, depth), list(keepouts)), racks=list(racks))


def row(n, x, y, count=5, facing="south"):
    group = RackGroup(f"row-{n}", f"Row {n}")
    return [PlacedRack(Rack(KIND, name=f"R{n}-{i + 1}"), x + 600 * i, y, facing, group)
            for i in range(count)]  # fmt: skip


def door(name="Way in", x=0, y=400, width=100, depth=1000):
    return Keepout(name, rect(x, y, width, depth), "door", 0, 2400)


def at(name, x, y, w, d, **more):
    return ReservedArea(name, corner=(x, y), size=(w, d), **more)


def with_areas(layout, *areas, **grid):
    return reserve(layout, FloorGrid.of(layout, **grid), areas)


def said(layout, *areas, **more):
    return [p.message for p in check_areas(with_areas(layout, *areas), areas, **more)]


# --- the grid ------------------------------------------------------------------------------


def test_g1_each_tile_has_a_name_and_corners_as_counted_by_hand():
    grid = FloorGrid.of(hall(3000, 18_000), tile=600)
    assert (grid.columns, grid.rows) == (5, 30)
    assert grid.box("A1") == (0, 0, 600, 600)
    assert grid.box("B2") == (600, 600, 1200, 1200)
    assert grid.box("Z5") == (2400, 15_000, 3000, 15_600)  # the 26th row
    assert grid.box("AA1") == (0, 15_600, 600, 16_200)
    assert grid.box("AD5") == (2400, 17_400, 3000, 18_000)
    names = [grid.tile((x, y)) for y in range(300, 18_000, 600) for x in range(300, 3000, 600)]
    assert len(set(names)) == 150
    assert (names[0], names[7], names[-1]) == ("A1", "B3", "AD5")


def test_g1_a_shared_edge_is_in_one_tile_only():
    grid = FloorGrid.of(hall(3000, 1800), tile=600)
    assert grid.tile((599.999, 0)) == "A1"
    assert grid.tile((600, 0)) == "A2"
    assert grid.tile((600, 600)) == "B2"
    assert grid.tile((3000, 1800)) == "C5"  # the walls' own corner is in the last tile
    with pytest.raises(RuleError, match="outside the floor"):
        grid.tile((3000.1, 0))


def test_g1_tiles_in_feet_meet_without_a_gap():
    grid = FloorGrid.of(hall(30_480, 6096), tile="2 ft")
    assert (grid.columns, grid.rows) == (50, 10)
    for n in range(1, 50):
        assert grid.box(f"A{n}")[2] == grid.box(f"A{n + 1}")[0]
        assert grid.tile((n * 609.6, 0)) == f"A{n + 1}"


def test_g2_the_grid_moves_and_nothing_else_does():
    column = Keepout("C1", rect(5000, 5000, 400, 400), "column")
    layout = with_areas(hall(12_000, 9000, column, racks=row(1, 2000, 2000)),
                        at("Bench", 7000, 5000, 1500, 900))  # fmt: skip
    before = dumps(layout)
    still, moved = FloorGrid.of(layout), FloorGrid.of(layout, start=(200, "6 in"))
    assert still.tile((300, 200)) == "A1"
    assert moved.box("A1") == (0, 0, 200, 152.4)  # what the walls leave of the first tile
    assert moved.box("B2") == (200, 152.4, 800, 752.4)
    assert moved.tile((300, 200)) == "B2"
    assert dumps(layout) == before
    # any corner of any tile says the same
    assert FloorGrid.of(layout, start=(200 + 5 * 600, 152.4 + 600)).box("C3") == pytest.approx(
        moved.box("C3"), abs=1e-6)  # fmt: skip
    # an area given in millimeters stays; one given by its tiles goes with them
    assert moved.area(at("Bench", 7000, 5000, 1500, 900)) == (7000, 5000, 8500, 5900)
    assert moved.area(ReservedArea("Lift", tiles="C3")) == (800, 752.4, 1400, 1352.4)


@pytest.mark.parametrize("split", [2, 4, 7, 24])
def test_g3_split_tiles_keep_their_names_and_an_area_its_size(split):
    layout = hall(12_000, 9000)
    whole, fine = FloorGrid.of(layout, tile="2 ft"), FloorGrid.of(layout, tile="2 ft", split=split)
    for place in ((10, 10), (5000, 3000), (11_990, 8990)):
        assert fine.tile(place) == whole.tile(place)
        assert fine.unit(place).startswith(whole.tile(place) + ".")
    for tiles in ("B2:D3", "A1", "C4:H9"):
        assert fine.box(tiles) == whole.box(tiles)
    last = f"B2.{split}.{split}"
    assert fine.box(f"B2.1.1:{last}") == whole.box("B2")
    unit = 609.6 / split
    assert fine.box("A1.2.1") == pytest.approx(
        (0, unit, unit, 2 * unit), abs=0.001
    )  # its second row, its first column
    assert fine.unit((unit / 2, unit * 1.5)) == "A1.2.1"
    for r in range(1, split + 1):  # every unit's own box is named by it
        assert fine.around(fine.box(f"C7.{r}.{split}")) == f"C7.{r}.{split}"
    assert fine.around(whole.box("B2")) == f"B2.1.1:{last}"


def test_g4_tiles_and_a_corner_with_a_size_are_the_same_rectangle():
    layout = hall()
    grid = FloorGrid.of(layout, tile="2 ft")
    by_tiles = grid.area(ReservedArea("A", tiles="B2:D3"))
    by_mm = grid.area(at("A", 609.6, 609.6, 1219.2, 1828.8))
    by_feet = grid.area(at("A", "2 ft", "24 in", "4 ft", "6' 0\""))
    assert by_tiles == pytest.approx((609.6, 609.6, 1828.8, 2438.4), abs=0.001)
    assert by_mm == pytest.approx(by_tiles, abs=0.001)
    assert by_feet == pytest.approx(by_tiles, abs=0.001)


def test_g4_nothing_is_rounded_to_the_grid():
    layout = with_areas(hall(), at("Lift", 1234.5, "3 ft 7 1/8 in", 1905.25, 812.75))
    (kept,) = (k for k in layout.floor.keepouts if k.kind == RESERVED)
    assert bounding_box(kept.outline) == (1234.5, 1095.375, 3139.75, 1908.125)


@pytest.mark.parametrize(
    ("area", "words"),
    [
        (ReservedArea("Lift", tiles="2B"), "Lift: tiles: “2B” is not a tile"),
        (ReservedArea("Lift", tiles="B0"), "Lift: tiles: “B0” is not a tile"),
        (ReservedArea("Lift", tiles="B2:C3:D4"), "Lift: tiles: .* is not a tile"),
        (ReservedArea("Lift", tiles="B99"), "Lift: tiles: B99 is not on the floor.* O20"),
        (ReservedArea("Lift", tiles="ZZZ1"), "Lift: tiles: ZZZ1 is not on the floor"),
        (ReservedArea("Lift", tiles="D3:B2"), "Lift: tiles: .* comes before the first"),
        (ReservedArea("Lift", tiles="B2.5.1"), "Lift: tiles: B2.5.1: a tile has 4 units"),
        (at("Lift", "6 lengths", 0, 100, 100), "Lift: corner: “6 lengths” is not a length"),
        (at("Lift", 0, 0, "36", 100), "Lift: size: “36” is not a length"),
        (at("Lift", 0, 0, 0, 100), "Lift: size: it has to be more than zero"),
        (at("Lift", 0, 0, 100, -5), "Lift: size: it has to be more than zero"),
        (at("Lift", 0, 0, 100, float("nan")), "Lift: size: nan is not a length"),
        (at("Lift", 11_000, 0, 1001, 100), "Lift: corner: it reaches outside the room"),
        (at("Lift", -1, 0, 100, 100), "Lift: corner: it reaches outside the room"),
        (ReservedArea("Lift", size=(1, 1), near="Dock"), "Lift: near: no door is called Dock"),
    ],
)
def test_g5_what_cannot_be_read_names_the_area_and_the_field(area, words):
    with pytest.raises(RuleError, match=words):
        with_areas(hall(), area, split=4)


def test_g5_every_wrong_area_is_named_at_once():
    with pytest.raises(RuleError) as e:
        with_areas(hall(), ReservedArea("One", tiles="?"), at("Two", 0, 0, "x", 1),
                   at("Three", 0, 0, 100, 100), at("Three", 0, 0, 100, 100))  # fmt: skip
    assert [line.split(":")[:2] for line in str(e.value).splitlines()] == [
        ["One", " tiles"], ["Two", " size"], ["Three", " name"]]  # fmt: skip


@pytest.mark.parametrize("given", [
    {}, {"tiles": "A1", "size": (1, 1)}, {"corner": (0, 0)}, {"size": (1, 1)}, {"near": "Dock"},
    {"tiles": "A1", "near": "Dock"}, {"corner": (0, 0), "size": (1, 1), "near": "Dock"},
])  # fmt: skip
def test_g5_an_area_is_given_in_one_way(given):
    with pytest.raises(RuleError, match="Lift: give its tiles, or its corner and size"):
        ReservedArea("Lift", **given)


@pytest.mark.parametrize("tile", [0, -600, 1, float("nan"), float("inf"), "2 feet long"])
def test_g5_a_tile_of_no_size_is_an_error(tile):
    with pytest.raises(RuleError, match="tile: "):
        FloorGrid.of(hall(), tile=tile)


@pytest.mark.parametrize("split", [0, -1, 1.5, True])
def test_g5_a_tile_splits_into_whole_units(split):
    with pytest.raises(RuleError, match="split: "):
        FloorGrid.of(hall(), split=split)


def test_g5_the_hall_file_names_them_too():
    text = example_texts()[0]
    with pytest.raises(RuleError, match="Lift: tiles: “7” is not a tile"):
        loads(text + '[[area]]\nname = "Lift"\ntiles = "7"\n').layout()
    with pytest.raises(RuleError, match="grid: tile: “big” is not a length"):
        loads(text + '[grid]\ntile = "big"\n[[area]]\nname = "Lift"\ntiles = "A1"\n').layout()
    with pytest.raises(RuleError, match=r"area\[0\]"):
        loads(text + '[[area]]\nname = "Lift"\ntile = "A1"\n')


# --- the checks ----------------------------------------------------------------------------


def test_g6_an_area_may_touch_a_working_floor_and_not_be_on_it():
    layout = hall(12_000, 9000, racks=row(1, 3000, 2000))  # its back is at 3070
    assert said(layout, at("Bench", 3000, 4270, 1200, 900)) == []
    assert said(layout, at("Bench", 3000, 4269, 1200, 900)) == [
        "Bench reaches 1 mm into the working floor of R1-1 and 1 more."]  # fmt: skip
    assert said(layout, at("Bench", 6000, 2000, 1200, 900)) == []  # beside the last cabinet
    assert said(layout, at("Bench", 5990, 2000, 1200, 900)) == [
        "Bench reaches 10 mm into the cabinet R1-5."]  # fmt: skip


def test_g7_a_column_a_door_and_another_area_are_each_named():
    column = Keepout("C1", rect(5000, 5000, 400, 400), "column")
    layout = hall(12_000, 9000, column, door(y=6000))
    assert said(layout, at("Bench", 4500, 4500, 1000, 1000)) == ["Bench stands on C1."]
    assert said(layout, at("Bench", 4000, 4500, 1000, 1000)) == []
    # a door 1,000 mm wide swings over 1,000 mm of floor
    assert said(layout, at("Bench", 1000, 6000, 1000, 1000)) == []
    assert said(layout, at("Bench", 999, 6000, 1000, 1000)) == [
        "Bench stands where the door Way in swings."]  # fmt: skip
    two = at("Bench", 7000, 2000, 1000, 1000), at("Lift", 7999, 2000, 1000, 1000)
    assert said(layout, *two) == ["Bench overlaps Lift."]


def corridor(width=2500):
    """Two rows either side of a corridor, in two lines."""
    return hall(12_000, 12_000, racks=[
        *row(1, 1000, 1500, 5), *row(2, 4000 + width, 1500, 5),
        *row(3, 1000, 9000, 5), *row(4, 4000 + width, 9000, 5)])  # fmt: skip


def test_g7_a_corridor_keeps_its_least_width_beside_an_area():
    layout = corridor()
    # level with Row 1 and Row 2: 2,500 mm less 670 is 1,830
    assert said(layout, at("Cart", 4000, 1500, 670, 1000)) == []
    assert said(layout, at("Cart", 4000, 1500, 671, 1000)) == []  # the corridor ends at it
    # a third line above it: the corridor goes on
    layout = replace(layout, racks=[*layout.racks, *row(5, 1000, 0, 5), *row(6, 6500, 0, 5)])
    assert said(layout, at("Cart", 4000, 1500, 670, 1000)) == []
    assert said(layout, at("Cart", 4000, 1500, 671, 1000)) == [
        "Cart leaves 1829 mm of a corridor; keep 1830 mm."]  # fmt: skip
    # between the lines there is floor on both sides
    assert said(layout, at("Cart", 4000, 4000, 2500, 1000)) == []


def alcove(*areas):
    """A row behind a partition, with one opening 1,500 mm wide, and a door on this side."""
    wall = [Keepout("W1", rect(0, 5000, 5000, 100), "wall"),
            Keepout("W2", rect(6500, 5000, 5500, 100), "wall")]  # fmt: skip
    layout = hall(12_000, 12_000, door(), *wall, racks=row(1, 3000, 8000, 5, "north"))
    return with_areas(layout, *areas)


def test_g8_a_walk_goes_round_an_area_or_the_cabinets_cut_off_are_named():
    open_ = alcove()
    assert walks(open_).cut_off == ()
    part = alcove(at("Pallets", 5000, 4000, 500, 1500))  # leaves 1,000 mm
    assert check_areas(part) == []
    assert walks(part).to_rack("R1-1").length_mm > walks(open_).to_rack("R1-1").length_mm
    full = alcove(at("Pallets", 5000, 4000, 1500, 1500), at("Bench", 9000, 1000, 1000, 1000))
    assert [p.message for p in check_areas(full)] == [
        "Pallets cuts off R1-1 and 4 more: no walk reaches the front."]  # fmt: skip


def test_g8_two_areas_that_only_together_block_a_way_are_both_named():
    both = alcove(at("Left", 5000, 4000, 500, 500), at("Right", 6000, 4000, 500, 500))
    assert [p.message for p in check_areas(both)] == [
        "Left and Right together cut off R1-1 and 4 more: no walk reaches the front."]  # fmt: skip


def test_g8_a_load_goes_round_an_area_or_the_area_is_named():
    crate = Load("Crate", 1200, 800, 2000, 900, side_mm=50)
    assert equipment_routes(alcove(), crate, "Way in").cut_off == ()
    part = equipment_routes(alcove(at("Pallets", 5000, 4000, 400, 1500)), crate, "Way in")
    assert part.cut_off == ()
    # 1,500 mm less 700 is 800: a person gets by, and a load of 900 doesn't
    tight = equipment_routes(alcove(at("Pallets", 5000, 4000, 700, 1500)), crate, "Way in")
    assert len(tight.cut_off) == 5
    assert any("Pallets" in p.message for p in tight.problems)


def test_g9_a_weight_passes_at_the_rating_and_fails_a_kilogram_over():
    # 2 by 2.5 m is 5 m2, and 9.80665 kN/m2 over it is 5,000 kg
    layout, rating = hall(), 9.80665
    good, over = (at("Lift", 0, 0, 2000, 2500, weight_kg=kg) for kg in (5000, 5001))
    assert said(layout, good, distributed_kn_m2=rating) == []
    assert said(layout, over, distributed_kn_m2=rating) == [
        "Lift brings 9.81 kN/m², more than the floor's 9.80665 kN/m²: "
        "it may weigh 5,000 kg."]  # fmt: skip


def test_g9_no_rating_is_unknown_and_no_weight_is_not_checked():
    lift = at("Lift", 0, 0, 2000, 2500, weight_kg=5000)
    (unknown,) = check_areas(with_areas(hall(), lift), [lift])
    assert (unknown.severity, "rating is unknown" in unknown.message) == ("warning", True)
    assert said(hall(), at("Bench", 0, 0, 2000, 2500)) == []


# --- the search ----------------------------------------------------------------------------


def look(text="", **more):
    h = loads(example_texts()[0] + text)
    rules = example().ruleset()
    return h, rules, search(**h.request(rules), **more)


@pytest.fixture(scope="module")
def plain():
    return look()


AREAS = """
[grid]
split = 4

[[area]]
name = "Staging"
tiles = "AK3:AP8"

[[area]]
name = "Test bench"
corner = [23000, 9000]
size = [3000, 1500]
"""


@pytest.fixture(scope="module")
def planned():
    return look(AREAS)


def test_g10_nothing_stands_on_an_area(plain, planned):
    _, rules, found = planned
    assert found.designs
    work = Spacing.of(rules).beside_area_mm
    assert work == 1200
    for d in found.designs:
        kept = [k for k in d.layout.floor.keepouts if k.kind == RESERVED]
        assert [k.name for k in kept] == ["Staging", "Test bench"]
        boxes = [bounding_box(k.outline) for k in kept]
        for r in d.layout.racks:
            a, b, c, e = r.box_mm
            around = (a, b - work, c, e + work)  # rows along x face north or south
            assert r.facing in ("north", "south")
            assert not any(boxes_overlap(around, box) for box in boxes)
        assert check_areas(d.layout) == []
        assert len(d.plan.pods) <= len(plain[2].best.plan.pods)
    assert found.at_most == plain[2].at_most


def test_g10_random_areas_never_add_a_pod(plain):
    request = plain[0].request(plain[1])
    spacing, room = Spacing.of(plain[1]), request["room"]
    without = fit_pods(Room.of(room), spacing, request["racks"], request["trays"])
    rng = random.Random(994)
    for _ in range(6):
        w, d = rng.randrange(800, 6000), rng.randrange(800, 5000)
        x, y = rng.randrange(0, 50_000 - w), rng.randrange(0, 26_000 - d)
        made = with_areas(room, at("Any", x, y, w, d))
        try:
            fit = fit_pods(Room.of(made), spacing, request["racks"], request["trays"])
        except RuleError:
            continue
        assert len(fit.best.pods) <= len(without.best.pods)
        for p in fit.plans[:3]:
            for r in p.place(made, request["rack"]).racks:
                a, b, c, e = r.box_mm
                assert not boxes_overlap((a, b - 1200, c, e + 1200), (x, y, x + w, y + d))


def test_g10_with_no_area_the_layouts_are_as_before(plain):
    # where the cabinets of the example's five layouts stood before there were areas
    where = repr([[(r.rack.name, r.box_mm, r.facing) for r in d.layout.racks]
                  for d in plain[2].designs])  # fmt: skip
    assert hashlib.sha256(where.encode()).hexdigest()[:16] == "1000e875d0fa7ac4"
    # a grid with no area on it changes none of it either
    _, _, found = look("[grid]\ntile = 500\n")
    assert [dumps(d.layout) for d in found.designs] == [dumps(d.layout) for d in plain[2].designs]
    assert found.digest == plain[2].digest


def test_g10_an_area_in_a_corridor_takes_cabinets_from_the_side_with_fewer():
    room = Room.of(example().layout())
    spacing = Spacing.of(example().ruleset())
    from ictdesign.planning.floor.rows import row_plans

    best = row_plans(room, spacing)[0]
    one, two = best.rows[:2]
    end, line = one.x_mm + 600 * one.cabinets, best.lines[1]
    # 900 mm of the corridor, against the first row
    area = (end, line.y_mm, end + 900, line.y_mm + 1070)
    there = replace(best, room=replace(room, areas=(area,)))
    gone = {s[:3] for s in best.positions()} - {s[:3] for s in there.positions()}
    assert gone  # the corridor was as narrow as it may be
    assert {n for n, *_ in gone} <= {0, 1, 2}
    left = min(s[3][0] for s in there.positions() if s[0] == 1 and s[1] == 1)
    assert left - area[2] >= spacing.corridor_mm[0]
    assert two.x_mm - area[2] < spacing.corridor_mm[0]


def test_g10_a_mirrored_room_mirrors_its_areas():
    room = replace(Room.of(hall()), areas=((1000, 500, 3000, 1500),))
    assert mirror_room(room).areas == ((9000, 500, 11_000, 1500),)
    assert mirror_room(room, "y").areas == ((1000, 7500, 3000, 8500),)
    assert mirror_room(mirror_room(room)) == room


# --- near a door ---------------------------------------------------------------------------


def test_g11_an_area_takes_the_nearest_place_that_breaks_no_rule():
    layout = hall(12_000, 9000, door(y=4000), racks=row(1, 4000, 1000))
    lift = ReservedArea("Lift", size=(1900, 800), near="Way in")
    first, none = place_near(layout, [lift])
    assert none == []
    (kept,) = (k for k in first.floor.keepouts if k.kind == RESERVED)
    # the door swings over y 4,000 to 5,000 and x 0 to 1,000: beside it, on the wall
    assert bounding_box(kept.outline) == (0, 3200, 1900, 4000)
    assert check_areas(first) == []
    assert dumps(place_near(layout, [lift])[0]) == dumps(first)

    # no place on a 50 mm raster is nearer
    def far(x, y):
        return max(x, 0) ** 2 + max(y - 4500, 4500 - y - 800, 0) ** 2

    for x in range(0, 2000, 50):
        for y in range(2500, 6500, 50):
            if far(x, y) < far(0, 3200) - 1:
                assert said(layout, at("Lift", x, y, 1900, 800))  # fmt: skip


def test_g11_the_next_area_makes_room_for_the_first():
    layout = hall(12_000, 9000, door(y=4000))
    two = [ReservedArea(n, size=(1900, 800), near="Way in") for n in ("One", "Two")]
    placed, none = place_near(layout, two)
    assert none == []
    assert check_areas(placed) == []
    assert len({k.outline for k in placed.floor.keepouts if k.kind == RESERVED}) == 2


def test_g11_it_says_so_when_there_is_no_place():
    layout = hall(12_000, 9000, door(y=4000), racks=row(1, 4000, 1000))
    placed, none = place_near(layout, [ReservedArea("Hall", size=(11_000, 8000), near="Way in")])
    assert placed == layout
    assert [p.message for p in none] == [
        "Hall has no place near Way in: "
        "no open floor of 11000 by 8000 mm keeps every rule."]  # fmt: skip
    heavy = ReservedArea("Safe", size=(1000, 1000), near="Way in", weight_kg=5000)
    _, none = place_near(layout, [heavy], distributed_kn_m2=7.2)
    assert "more than the floor's 7.2 kN/m²" in none[0].message
    _, none = place_near(layout, [replace(heavy, weight_kg=None)], keeps=lambda made: False)
    assert len(none) == 1


# --- the plan ------------------------------------------------------------------------------


def test_g12_the_plan_has_the_grid_and_each_area_on_layers_of_their_own():
    layout = with_areas(hall(6000, 4800, door()), at("Lift", 3000, 2400, 1905, 1200))
    d = add_grid(floor_plan(layout), layout, FloorGrid.of(layout))
    grid = [i for i in d.items if i.layer == "grid/floor-tiles"]
    assert sum(isinstance(i, Line) for i in grid) == 9 + 7  # between 10 columns and 8 rows
    said = [i for i in grid if isinstance(i, Text)]
    assert [t.text for t in said if t.y < 0] == [str(n) for n in range(1, 11)]
    assert [t.text for t in said if t.x < 0] == list("ABCDEFGH")
    names = [i for i in d.items if isinstance(i, Text) and i.style == "reserved-label"]
    assert [t.text for t in names] == ["Lift", "1,905 × 1,200 mm"]
    assert d.styles["reserved-label"].layer == "reserved-areas"
    assert list(d.layers)[-1] == "reserved-areas"  # over the trays
    assert d.styles["keepout-reserved"].layer == "spaces/reserved"
    assert all(3000 < t.x < 4905 and 2400 < t.y < 3600 for t in names)


def test_g12_the_names_of_tiles_stand_clear_of_the_walls():
    wall = Keepout("West wall", rect(-250, 0, 250, 4800), "wall")
    for walls, right in (((), 0), ((wall,), -250)):
        layout = hall(6000, 4800, *walls)
        d = add_grid(floor_plan(layout), layout, FloorGrid.of(layout))
        letters = [i for i in d.items if isinstance(i, Text) and i.text == "C"
                   and i.layer == "grid/floor-tiles"]  # fmt: skip
        assert [(t.anchor, t.x < right) for t in letters] == [("end", True)]
        title = next(i for i in d.items if isinstance(i, Text) and i.text == "Hall")
        number = next(i for i in d.items if isinstance(i, Text) and i.text == "1"
                      and i.layer == "grid/floor-tiles")  # fmt: skip
        assert title.y + title.size / 2 < number.y - number.size / 2


def test_g12_a_small_area_is_named_beside_it():
    layout = with_areas(hall(6000, 4800), at("Cart", 5400, 4200, 500, 500))
    (name,) = (i for i in floor_plan(layout).items
               if isinstance(i, Text) and i.style == "reserved-label")  # fmt: skip
    assert name.text == "Cart, 500 × 500 mm"
    assert name.y < 4200


def test_g12_the_open_floor_left_matches_a_hand_count():
    assert floor_left_m2(hall(10_000, 5000)) == 50
    # a column of 1 m2, a door's way in of 1 by 3 m, and an area of 2 by 1.5 m
    column = Keepout("C1", rect(5000, 2000, 1000, 1000), "column")
    layout = with_areas(hall(10_000, 5000, column, door(y=0)), at("Lift", 7000, 0, 2000, 1500))
    assert floor_left_m2(layout) == 50 - 1 - 3 - 3
    # five cabinets are 3 by 1.07 m; with 1.2 m all round, 5.4 by 3.47 m
    layout = hall(10_000, 5000, racks=row(1, 2000, 1500))
    assert floor_left_m2(layout) == pytest.approx(50 - 5.4 * 3.47)


def test_g12_a_hall_plan_says_and_shows_its_areas(plain, planned):
    h, rules, found = planned
    notes = results(h, rules, found)["notes"]
    assert "Staging: 3600 by 3600 mm at AK3.1.1:AP8.4.4." in notes
    assert "Test bench: 3000 by 1500 mm at P39.1.2:R44.2.2." in notes
    assert any(n.startswith("Open floor left: ") for n in notes)
    d = plan(h, found.best, finish(h, [found.best], rules)[0])
    assert list(d.layers)[-1] == "reserved-areas"
    assert any(i.layer == "grid/floor-tiles" for i in d.items)
    shown = [i.text for i in d.items if isinstance(i, Text)]
    assert {"Staging", "Test bench", "3,600 × 3,600 mm"} <= set(shown)
    without = plan(plain[0], plain[2].best, finish(plain[0], [plain[2].best], plain[1])[0])
    assert "reserved-areas" not in without.layers
    assert not any(i.layer == "grid/floor-tiles" for i in without.items)


def test_g11_a_hall_file_places_an_area_near_its_door():
    h, rules, found = look('[[area]]\nname = "Lift"\nsize = ["6 ft 3 in", "32 in"]\n'
                           'near = "Exit"\nweight_kg = 1500\n', target_value=7)  # fmt: skip
    assert not any(k.kind == RESERVED for k in found.best.layout.floor.keepouts)
    done, wrong = h.place_areas(h.close(found.best.layout), rules)
    (kept,) = (k for k in done.floor.keepouts if k.kind == RESERVED)
    a, b, c, d = bounding_box(kept.outline)
    assert (c - a, d - b) == pytest.approx((1905, 812.8))
    assert c == 50_000  # on the exit's wall
    assert [p.severity for p in wrong] == ["warning"]  # the floor's rating is unknown
    rated = replace(h, room=replace(h.room, distributed_kn_m2=12))
    assert rated.place_areas(rated.close(found.best.layout), rules)[1] == []
    assert rated.layout().floor.structure.distributed_kn_m2 == 12


def test_racking_keeps_its_posts_off_reserved_areas():
    lift = """
[racking]
bay_cabinets = [6]

[[area]]
name = "Lift"
size = [1905, 813]
near = "Exit"
"""
    h, rules, found = look(AREAS + lift, target_value=6)
    (made,) = finish(h, [found.best], rules)
    assert made.racking and not made.why and not made.problems
    areas = [bounding_box(k.outline) for k in made.layout.floor.keepouts if k.kind == RESERVED]
    posts = [bounding_box(k.outline) for k in made.layout.floor.keepouts
             if k.kind == "racking-post"]  # fmt: skip
    assert len(areas) == 3 and len(posts) == len(made.racking.posts)
    assert not [1 for a in areas for p in posts if boxes_overlap(a, p)]
    assert not [p for r in made.layout.racking for p in in_the_way(made.layout, r)
                if "reserved" in p.message]  # fmt: skip
