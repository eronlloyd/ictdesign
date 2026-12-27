"""The way in over a raised floor, ramps at its doors, and where its tile grid starts."""

import random

import pytest

from ictdesign.draw import Text
from ictdesign.planning.floor.equipment import Load, equipment_routes
from ictdesign.spaces.floor import Floor, Grid, Keepout, Layout, PlacedRack, RackGroup, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import FloorLoad, RaisedFloor, RaisedFloorError, check_loads
from ictdesign.spaces.raised_floor_access import (
    Way,
    access_plan,
    check_way_in,
    fit_grid,
    ramp_at,
    with_ramps,
)

HEAVY = Load("GPU cabinet", 1200, 600, 2300, 1470, side_mm=100)
LIGHT = Load("Network cabinet", 1200, 600, 2300, 700, side_mm=100)


def room(w=9600, h=6000, **kw):
    return RaisedFloor(rect(0, 0, w, h), Grid(pitch_mm=600), height_mm=600, **kw)


def kinds(problems):
    return [p.kind for p in problems]


# --- the way in ----------------------------------------------------------------------------


def test_only_the_tiles_under_the_load_count():
    # by hand: a straight way 600 wide down the middle of row 02, over 3 m; it stops at x = 2400
    # and reaches half its length, 600, past that: five tiles
    found = check_way_in(room(), HEAVY, [Way(((0, 900), (2400, 900)))])
    assert list(found.passes) == ["AA02", "AB02", "AC02", "AD02", "AE02"]
    assert set(found.passes.values()) == {2}
    assert found.weak == tuple(found.passes)
    assert not found.ok


def test_a_load_off_the_middle_of_a_row_crosses_two():
    found = check_way_in(room(), HEAVY, [Way(((0, 1000), (600, 1000)))])
    assert sorted(found.passes) == ["AA02", "AA03", "AB02", "AB03"]


def test_a_turn_counts_the_square_of_its_diagonal():
    # half the diagonal of 1200 by 600 is 671: from 2329 to 3671 along x, 1529 to 2871 along y
    found = check_way_in(room(), HEAVY, [Way(((0, 2100), (3000, 2100), (3000, 5000)))])
    assert {"AD03", "AG03", "AD05", "AG05"} <= set(found.passes)
    assert "AH04" not in found.passes


def test_passes_add_up_and_lower_the_rating():
    # 700 kg is 772 lb on one wheel: under 1,000 lb for 10 passes and 800 lb for 10,000
    way = Way(((0, 900), (2400, 900)))
    assert check_way_in(room(), LIGHT, [way] * 6).ok
    middling = Load("Cabinet", 1200, 600, 2300, 800, side_mm=100)  # 882 lb: between the two
    assert check_way_in(room(), middling, [way] * 5).ok  # 10 passes
    found = check_way_in(room(), middling, [way] * 6)  # 12
    assert kinds(found.problems) == ["rolling"] and "10,000 passes" in found.problems[0].message
    assert check_way_in(room(), middling, [way] * 6, passes_each=1).ok


def test_strengthen_changes_only_the_way():
    way = Way(((0, 900), (2400, 900)))
    found = check_way_in(room(), HEAVY, [way])
    strong = found.strengthen()
    assert set(strong.changed) == set(found.weak)
    assert set(strong.changed.values()) == {"concrete-2500"}
    assert check_way_in(strong, HEAVY, [way]).problems == ()
    assert check_way_in(room(), LIGHT, [way]).strengthen() == room()
    named = found.strengthen("concrete-3000")
    assert check_way_in(named, HEAVY, [way]).ok


def test_strengthen_says_when_no_panel_will_do():
    crate = Load("Transformer", 1200, 600, 2300, 5000, side_mm=100)
    found = check_way_in(room(), crate, [Way(((0, 900), (2400, 900)))])
    with pytest.raises(RaisedFloorError, match="No panel here takes"):
        found.strengthen()


def test_an_airflow_panel_stays_one():
    way = Way(((0, 900), (2400, 900)))
    middling = Load("Cabinet", 1200, 600, 2300, 1000, side_mm=100)  # 1,102 lb
    f = room(changed={"AB02": "grate-1000", "AC02": "perforated-1250"})
    found = check_way_in(f, middling, [way])
    assert "rolling-unknown" in kinds(found.problems)
    assert "AB02" in found.weak and "AC02" not in found.weak
    assert found.strengthen().changed["AB02"] == "directional-grate-1500"
    # no airflow panel takes the heavy one: it stays, and the check says so again
    again = check_way_in(check_way_in(f, HEAVY, [way]).strengthen(), HEAVY, [way])
    assert again.weak == ("AB02",)


def test_a_cut_panel_on_the_way_is_a_question():
    f = room(w=9700)
    found = check_way_in(f, LIGHT, [Way(((9700, 900), (6000, 900)))])
    assert found.ok and kinds(found.problems) == ["cut-panel"]
    assert found.problems[0].refs == ("AQ02",)


def test_a_way_is_square_and_has_two_points():
    with pytest.raises(RaisedFloorError, match="two points"):
        Way(((0, 0),))
    with pytest.raises(RaisedFloorError, match="square"):
        Way(((0, 0), (100, 100)))
    with pytest.raises(RaisedFloorError, match="at least once"):
        check_way_in(room(), HEAVY, [], passes_each=0)


def test_ways_from_the_equipment_routes():
    kind = rack_type("generic-cabinet-42u-600x1070")
    row = RackGroup("row-1", "Row 1")
    door = Keepout("Dock", rect(0, 900, 100, 1500), "door", 0, 2500)
    racks = [PlacedRack(Rack(kind, name=f"R{i + 1}"), 3600 + 600 * i, 4200, "north", row)
             for i in range(6)]  # fmt: skip
    layout = Layout(Floor("Hall", rect(0, 0, 9600, 6000), [door], ceiling_mm=3000), racks=racks)
    routes = equipment_routes(layout, HEAVY, "Dock")
    ways = [Way(routes.to_rack(r).points, r.box_mm) for r in racks]
    found = check_way_in(room(), HEAVY, ways)
    at_door = found.floor.tile_at((50, 1650)).name
    assert found.passes[at_door] == 12  # six cabinets, two passes each
    under = {found.floor.tile_at((r.box_mm[0] + 300, r.box_mm[1] + 500)).name for r in racks}
    assert under <= set(found.passes)
    assert len(found.weak) < len(found.floor.tiles)


# --- ramps ---------------------------------------------------------------------------------


def test_a_ramp_by_hand():
    f = RaisedFloor(rect(0, 0, 9600, 6000), Grid(pitch_mm=600), height_mm=300)
    r = ramp_at(f, "D1", (0, 1200, 100, 2400))
    assert r.up == (1, 0)
    # 1525 of landing and 3600 of ramp end at 5125: the landing grows by 275, to the line at 5400
    assert r.landing == (0, 1200, 1800, 2400)
    assert r.run == (1800, 1200, 1800 + 12 * 300, 2400)
    assert (r.length_mm, r.width_mm) == (5400, 1200)
    assert r.problems(f) == []


@pytest.mark.parametrize(("door", "up"), [
    ((0, 1200, 100, 2400), (1, 0)),
    ((9500, 1200, 9600, 2400), (-1, 0)),
    ((1200, 0, 2400, 100), (0, 1)),
    ((1200, 5900, 2400, 6000), (0, -1)),
    ((-100, 1200, 0, 2400), (1, 0)),
])  # fmt: skip
def test_a_ramp_goes_into_the_room(door, up):
    r = ramp_at(room(), "D1", door)
    assert r.up == up
    a, b, c, d = r.landing
    assert (a == 0, c == 9600, b == 0, d == 6000)[
        {(1, 0): 0, (-1, 0): 1, (0, 1): 2, (0, -1): 3}[up]
    ]


def test_a_ramp_ends_on_a_tile_line_whichever_way_it_goes():
    f = RaisedFloor(rect(0, 0, 9650, 9650), Grid(pitch_mm=600), height_mm=300)
    for door in (0, 1200, 100, 2400), (9550, 1200, 9650, 2400), (1200, 9550, 2400, 9650):
        r = ramp_at(f, "D1", door)
        end = {(1, 0): r.run[2], (-1, 0): r.run[0], (0, -1): r.run[1]}[r.up]
        assert end % 600 == 0
        assert 1525 <= r.length_mm - 3600 < 1525 + 600


def test_a_high_floor_needs_a_landing_on_the_way():
    f = RaisedFloor(rect(0, 0, 30_000, 6000), Grid(pitch_mm=600), height_mm=900)
    r = ramp_at(f, "D1", (0, 1200, 100, 2400))
    assert r.run[2] - r.run[0] == 900 * 12 + 1525
    f = RaisedFloor(rect(0, 0, 30_000, 6000), Grid(pitch_mm=600), height_mm=760)
    r = ramp_at(f, "D1", (0, 1200, 100, 2400))
    assert r.run[2] - r.run[0] == 760 * 12


def test_a_ramp_that_does_not_fit():
    r = ramp_at(room(), "D1", (0, 1200, 100, 2400))  # 1525 + 7200 + 1525 in 9600
    assert kinds(r.problems(room())) == ["ramp-room"]
    f = RaisedFloor(
        rect(0, 0, 12_000, 6000), Grid(pitch_mm=600), columns=((4000, 2200, 4400, 2300),)
    )
    assert kinds(ramp_at(f, "D1", (0, 1200, 100, 2400)).problems(f)) == ["ramp-column"]
    assert ramp_at(f, "D1", (0, 1200, 100, 2400), width_mm=700).problems(f) == []


def test_a_route_goes_up_the_ramp_before_it_turns():
    f = RaisedFloor(rect(0, 0, 12_000, 9000), Grid(pitch_mm=600), height_mm=300)
    door = Keepout("Dock", rect(0, 1200, 100, 1800), "door", 0, 2500)
    r = ramp_at(f, "Dock", (0, 1200, 100, 3000))
    kind = rack_type("generic-cabinet-42u-600x1070")
    rack = PlacedRack(Rack(kind, name="R1"), 6000, 7000, "north", RackGroup("row-1", "Row 1"))
    for keep, turns_on_it in ((), True), (r.rails(), False):
        layout = Layout(Floor("Hall", f.outline, [door, *keep], ceiling_mm=3000), racks=[rack])
        x, _ = equipment_routes(layout, HEAVY, "Dock").to_rack("R1").points[1]
        assert (x < r.run[2]) == turns_on_it


def test_a_door_has_to_be_in_a_wall():
    with pytest.raises(RaisedFloorError, match="isn't in a wall"):
        ramp_at(room(), "D1", (4000, 3000, 5200, 3100))
    with pytest.raises(RaisedFloorError, match="width and a slope"):
        ramp_at(room(), "D1", (0, 1200, 100, 2400), run_ratio=0)


def test_with_ramps_takes_the_tiles_out():
    f = RaisedFloor(rect(0, 0, 9600, 6000), Grid(pitch_mm=600), height_mm=300,
                    changed={"AA03": "concrete-2500", "AP10": "concrete-2500"})  # fmt: skip
    r = ramp_at(f, "D1", (0, 1200, 100, 2400))
    less = with_ramps(f, [r])
    # 5400 long and 1200 wide: nine whole tiles in each of two rows go, and none is cut
    assert len(f.tiles) - len(less.tiles) == 18
    assert not any(t.cut for t in less.tiles)
    assert less.changed == {"AP10": "concrete-2500"}
    on_ramp = check_loads(less, [FloorLoad("R1", (600, 1200, 1200, 2400), 700)])
    assert set(kinds(on_ramp.problems)) == {"off-floor"}


# --- where the grid starts -----------------------------------------------------------------


def cut(f):
    return sum(t.cut for t in f.tiles)


def test_a_room_of_whole_tiles_keeps_its_grid():
    fit = fit_grid(room())
    assert fit.floor == room()
    assert (fit.cut, fit.cut_at_doors, fit.narrowest_mm) == (0, 0, 600)


def test_the_cut_row_moves_away_from_the_door():
    # 6300 deep: one row is cut whichever wall it stands at, and the door is in the north wall
    f = RaisedFloor(rect(0, 0, 9600, 6300), Grid(origin_mm=(0, 300), pitch_mm=600))
    assert cut(f) == 16
    fit = fit_grid(f, doors=[(1200, 0, 2400, 100)])
    assert (fit.cut, fit.cut_at_doors, fit.narrowest_mm) == (16, 0, 300)
    assert not any(t.cut for t in fit.floor.tiles if t.box[1] == 0)


def test_a_thin_strip_is_shared_between_two_walls():
    fit = fit_grid(room(h=6050))
    assert fit.narrowest_mm == 325 and fit.cut == 32
    ys = sorted({t.box[3] - t.box[1] for t in fit.floor.tiles})
    assert ys == [325, 600]


def test_a_column_lands_in_one_tile():
    # 400 square across a corner of the grid cuts four tiles; the room is half a tile over both
    # ways, so the cut strip can go to the walls that put it in one
    f = RaisedFloor(rect(0, 0, 9900, 6300), Grid(pitch_mm=600), columns=((4600, 2800, 5000, 3200),))
    assert cut(f) == 11 + 17 - 1 + 4
    fit = fit_grid(f)
    assert fit.cut == cut(fit.floor) < cut(f)
    assert sum(t.cut and 600 < t.box[0] < 9000 and 600 < t.box[1] < 5400
               for t in fit.floor.tiles) <= 2  # fmt: skip


def test_the_count_matches_the_floor():
    rng = random.Random(1)
    for _ in range(25):
        w, h = rng.randrange(4000, 9000, 50), rng.randrange(4000, 9000, 50)
        a, b = rng.randrange(1000, 3000, 50), rng.randrange(1000, 3000, 50)
        outline = ((0, 0), (w, 0), (w, h - b), (w - a, h - b), (w - a, h), (0, h))
        x, y = rng.randrange(300, 2500, 50), rng.randrange(300, 2500, 50)
        f = RaisedFloor(outline, Grid(pitch_mm=600), columns=((x, y, x + 700, y + 400),))
        fit = fit_grid(f, doors=[(1000, 0, 2000, 100)])
        assert fit.cut == cut(fit.floor)
        if fit.narrowest_mm >= 150:
            assert min(min(t.box[2] - t.box[0], t.box[3] - t.box[1])
                       for t in fit.floor.tiles) >= 150  # fmt: skip


def test_fit_the_grid_before_changing_tiles():
    with pytest.raises(RaisedFloorError, match="before any tile"):
        fit_grid(room(changed={"AA01": "concrete-2500"}))


# --- drawing -------------------------------------------------------------------------------


def test_the_plan_shows_the_way_and_the_ramp():
    f = RaisedFloor(rect(0, 0, 12_000, 6000), Grid(pitch_mm=600), height_mm=300)
    r = ramp_at(f, "D1", (0, 1200, 100, 2400))
    f = with_ramps(f, [r])
    way = Way(((0, 1800), (9000, 1800)))
    found = check_way_in(f, HEAVY, [way])
    assert "AA03" not in found.passes  # on the ramp, not on a panel
    d = access_plan(f, found, [r], places=[(9600, 3000, 10_200, 4200)], title="Way in")
    said = [i.text for i in d.items if isinstance(i, Text)]
    assert "Up 1:12" in said and "On the way in, too weak for one wheel" in said
    fixed = access_plan(found.strengthen(), check_way_in(found.strengthen(), HEAVY, [way]), [r])
    assert "Another panel" in [i.text for i in fixed.items if isinstance(i, Text)]
