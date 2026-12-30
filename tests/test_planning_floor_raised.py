"""A hall plan on a raised floor (#1140): its tiles, the panels it needs, and its racking posts."""

import doctest
import io
import json
from dataclasses import replace

import pytest

from ictdesign.cli import main
from ictdesign.pathways.racking import check_racking, from_slab, loads_on
from ictdesign.planning.floor import raised
from ictdesign.planning.floor.areas import FloorGrid, ReservedArea, reserve
from ictdesign.planning.floor.equipment import Load, equipment_routes
from ictdesign.planning.floor.hall_file import example_texts, load, write_example
from ictdesign.planning.floor.racking import HallRacking
from ictdesign.planning.floor.raised import HallRaisedFloor, add_raised, check_raised
from ictdesign.planning.floor.rules import RuleError
from ictdesign.spaces import layout_record
from ictdesign.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    PlacedRack,
    Structure,
    floor_plan,
    rect,
)
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import RowTiles
from ictdesign.supports.racking import Racking, tube
from ictdesign.supports.strut import SupportError

CABINET = rack_type("generic-cabinet-42u-600x1070")


def hall(*names, up=None, width_mm=4800):
    """A small hall with a row of cabinets on its tile lines."""
    room = Floor("Hall", rect(0, 0, 9000, width_mm), structure=Structure(raised_floor_mm=up))
    racks = [PlacedRack(Rack(CABINET, name=n), 1200 + 600 * i, 1200) for i, n in enumerate(names)]
    return Layout(room, racks=racks)


def check(layout, want, start=(0, 0), **more):
    return check_raised(layout, FloorGrid.of(layout, start=start), want, **more)


def frame(x_mm=3000, y_mm=1200):
    """One bay of racking, its first post at a point."""
    return Racking("Frame", (x_mm, x_mm + 2400), (y_mm, y_mm + 1800), (2700,))


def test_the_examples_run():
    r = doctest.testmod(raised)
    assert r.attempted and not r.failed


@pytest.mark.parametrize("start", [(0, 0), (150, 250), (-150, 700)])
def test_a_panel_has_the_name_the_hall_grid_gives_its_tile(start):
    layout = hall("A")
    grid = FloorGrid.of(layout, start=start)
    floor = check(layout, HallRaisedFloor(), start).floor
    for tile in floor.tiles:
        a, b, c, d = tile.box
        middle = (a + c) / 2, (b + d) / 2
        assert floor.tile_at(middle).name == tile.name == grid.tile(middle)


def test_a_cabinet_weighs_what_the_first_pattern_for_its_name_or_kind_says():
    want = HallRaisedFloor(weight_kg={"R1": 500, "GPU*": 1470, "*": 900})
    assert want.weighs("R1", "GPU") == 500
    assert want.weighs("P1-7", "GPU4") == 1470
    assert want.weighs("P1-7", "NET") == 900
    assert HallRaisedFloor().weighs("R1") is None


def test_a_cabinet_with_no_weight_counts_empty_and_is_named():
    found = check(hall("A", "B"), HallRaisedFloor(weight_kg={"A": 900}))
    assert found.unweighed == ("B",) and found.ok


def test_tiles_that_need_more_get_the_lightest_panel_that_will_do():
    # Two feet of 2,000 kg, one with a third of it and one with a third of the rest, may put
    # 10.90 kN on a tile: over 2,000 lb (8.90 kN), under 2,500 (11.12).
    found = check(hall("A"), HallRaisedFloor(weight_kg={"*": 2000}))
    assert dict(found.stronger) == {"C3": "concrete-2500", "D3": "concrete-2500"}
    assert found.ok and not found.problems
    assert all(t.panel.slug == found.stronger[t.name]
               for t in found.floor.tiles if t.name in found.stronger)  # fmt: skip
    assert dict(found.panels())[found.floor.panel.label] == len(found.floor.tiles) - 2


def test_the_stronger_panel_named_is_laid_and_checked():
    weak = check(hall("A"), HallRaisedFloor(stronger="concrete-1500", weight_kg={"*": 4000}))
    assert set(weak.stronger.values()) == {"concrete-1500"}
    assert not weak.ok and weak.problems[0].severity == "error"


def test_the_way_in_needs_a_panel_for_the_wheel_that_rolls_over_it():
    layout = hall("A", "B", width_mm=6000)
    layout.floor.keepouts.append(Keepout("Way in", rect(0, 3600, 100, 1800), "door"))
    crate = Load("Crate", 1300, 1000, 2200, weight_kg=1700, side_mm=100)
    routes = (equipment_routes(layout, crate, "Way in"),)
    still = check(layout, HallRaisedFloor(weight_kg={"*": 900}))
    moved = check(layout, HallRaisedFloor(weight_kg={"*": 900}), routes=routes)
    assert not still.stronger
    assert moved.ways and set(moved.stronger) == set(moved.ways[0].passes)
    assert moved.ok


def test_a_reserved_area_stands_on_the_floor_with_its_weight():
    layout = hall("A")
    area = ReservedArea("CDU", tiles="C8:D8", weight_kg=3000)
    layout = reserve(layout, FloorGrid.of(layout), (area,))
    found = check(layout, HallRaisedFloor(weight_kg={"*": 900}), areas=(area,))
    names = {n for t in found.result.tiles for n in t.names}
    assert names == {"A", "CDU"}


def test_racking_posts_cut_panels_and_say_where_the_understructure_is_in_the_way():
    layout = hall("A")
    layout.racking.append(frame(3000, 1200))  # a corner of the tiles: right on a pedestal
    on_base = check(layout, HallRaisedFloor(weight_kg={"*": 900}))
    assert len(on_base.posts_by_base) == 4 and not on_base.posts_by_stringer
    layout.racking[:] = [frame(3300, 1200)]  # the middle of a tile's side
    on_line = check(layout, HallRaisedFloor(weight_kg={"*": 900}))
    assert len(on_line.posts_by_stringer) == 4 and not on_line.posts_by_base
    layout.racking[:] = [frame(3300, 1500)]  # the middle of a tile
    clear = check(layout, HallRaisedFloor(weight_kg={"*": 900}))
    assert not clear.posts_by_base and not clear.posts_by_stringer
    assert len([t for t in clear.floor.tiles if t.cut]) >= 4


def test_a_cabinet_on_a_panel_cut_for_a_post_needs_more_pedestals():
    layout = hall("A")
    layout.racks[0] = replace(layout.racks[0], x_mm=1300)  # its right feet are past the tile line
    layout.racking.append(frame(2100, 1300))
    found = check(layout, HallRaisedFloor(weight_kg={"*": 900}))
    assert found.support and found.ok


def test_racking_is_as_tall_as_from_the_slab():
    low, high = hall("A"), hall("A", up=600)
    for layout in (low, high):
        layout.racking.append(frame())
    carried, _ = loads_on(high, high.racking[0])
    same, _ = from_slab(low, low.racking[0], carried)
    tall, moved = from_slab(high, high.racking[0], carried)
    assert same.levels_mm == (2700,) and tall.levels_mm == (3300,)
    assert [m.z_mm - c.z_mm for m, c in zip(moved, carried, strict=True)] == [600] * len(carried)
    (_, short), (_, long) = check_racking(low)[0], check_racking(high)[0]
    # what goes down the first post, the same load on both, grows by 600 mm of its own steel
    more = long.posts[0].down_kg - short.posts[0].down_kg
    assert more == pytest.approx(0.6 * tube(low.racking[0].post).weight_kg_per_m, abs=0.2)


def test_posts_that_stand_on_the_panels_are_loads_on_them(monkeypatch):
    want = HallRaisedFloor(weight_kg={"*": 900})
    layout = hall("A", up=600)
    layout.racking.append(frame(3300, 1500))  # the middle of a tile
    through = check(layout, want)
    layout.racking[:] = [replace(frame(3300, 1500), footing="panels")]
    on = check(layout, want)
    assert not through.on_panels and len(on.on_panels) == 4
    assert not on.posts_by_base and not on.posts_by_stringer
    assert not any(t.cut and t.box[0] <= 3300 <= t.box[2] and t.box[1] <= 1500 <= t.box[3]
                   for t in on.floor.tiles)  # fmt: skip
    ((_, result),) = check_racking(layout)
    first = on.on_panels[0]
    assert first.weight_kg == result.posts[0].down_kg > 0
    tile = next(t for t in on.result.tiles if first.name in t.names)
    assert tile.load_kn == pytest.approx(first.weight_kn, abs=0.01)
    assert first.sideways_kg == result.posts[0].sideways_kg > 0
    monkeypatch.setattr(raised, "check_racking", lambda _: [
        (layout.racking[0], replace(result, posts=tuple(
            replace(p, sideways_kg=30.0) for p in result.posts)))])  # fmt: skip
    pushed = check(layout, want)
    assert pushed.ok and [p.kind for p in pushed.problems] == ["overturning"] * 4
    carried, _ = loads_on(layout, layout.racking[0])
    same, _ = from_slab(layout, layout.racking[0], carried)  # no longer than over the panels
    assert same.levels_mm == (2700,)


def test_a_heavy_post_on_the_panels_gets_a_stronger_one(monkeypatch):
    layout = hall("A", up=600)
    layout.racking.append(replace(frame(3300, 1500), footing="panels"))
    real = check_racking(layout)
    heavy = [(r, replace(f, posts=tuple(replace(p, down_kg=900.0) for p in f.posts)))
             for r, f in real]  # fmt: skip
    monkeypatch.setattr(raised, "check_racking", lambda _: heavy)
    found = check(layout, HallRaisedFloor(weight_kg={"*": 500}))
    # 900 kg is 8.83 kN: over the usual panel's 5.56 kN, and within 11.12 kN
    under = {found.floor.tile_at(f.feet[0]).name for f in found.on_panels}
    assert under <= set(found.stronger) and found.ok


def test_a_footing_is_the_slab_or_the_panels():
    with pytest.raises(SupportError, match="slab or the panels"):
        replace(frame(), footing="roof")
    with pytest.raises(RuleError, match="footing"):
        HallRacking(footing="roof")


def test_the_marks_go_over_the_floor_and_under_the_cabinets():
    layout = hall("A")
    d = floor_plan(layout)
    found = check(layout, HallRaisedFloor(weight_kg={"*": 2300}))
    before = len(d.items)
    add_raised(d, found)
    fills = [n for n, i in enumerate(d.items) if getattr(i, "fill", "") == raised.STRONGER]
    floor = next(n for n, i in enumerate(d.items) if getattr(i, "style", "") == "floor")
    assert len(d.items) > before and fills[0] == floor + 1
    assert any("2 tiles: Steel panel" in getattr(i, "text", "") for i in d.items)


@pytest.mark.parametrize(
    ("made", "says"),
    [
        ({"panel": "oak"}, "oak"),
        ({"stronger": "oak"}, "oak"),
        ({"understructure": "string"}, "string"),
        ({"height": 20}, "too low"),
        ({"weight_kg": {"GPU": 0}}, "GPU"),
    ],
)
def test_a_floor_that_cannot_be_laid_says_why(made, says):
    with pytest.raises(RuleError, match=says):
        HallRaisedFloor(**made)


def test_tiles_of_a_size_no_panel_has_say_so():
    layout = hall("A")
    with pytest.raises(RuleError, match="raised_floor"):
        check_raised(layout, FloorGrid.of(layout, 750), HallRaisedFloor())


# --- a hall's file ------------------------------------------------------------------------------

SMALL = """
format = "ictdesign.hall-layout"
schema = 1
name = "Small hall"
rules = "rules.toml"
[room]
length_mm = 30000
width_mm = 17600
door = [
    {name = "Way in", x_mm = 0, y_mm = 900, width_mm = 100, depth_mm = 1000},
    {name = "Exit", x_mm = 29900, y_mm = 900, width_mm = 100, depth_mm = 1000},
]
[pods]
su = ["NET", "R1", "R2", "R3"]
sus = 8
network = {SPINE = 4}
mda = 4
mdas = 1
[grid]
tile = "2 ft"
[raised_floor]
height = "24 in"
weight_kg = {"R*" = 2200}
[search]
rows_along = "x"
"""


@pytest.fixture(scope="module")
def planned(tmp_path_factory):
    folder = tmp_path_factory.mktemp("hall")
    write_example(folder)
    file = folder / "hall.toml"
    file.write_text(SMALL)
    out = io.StringIO()
    code = main(["hall-plan", str(file), "-o", str(folder / "out"), "--json", "--quiet"],
                out=out, err=io.StringIO(), stdin=io.StringIO())  # fmt: skip
    return code, json.loads(out.getvalue()), load(file)


def test_the_hall_carries_its_raised_floor(planned):
    _, _, small = planned
    built = small.request()["room"].floor.structure
    assert built.raised_floor_mm == pytest.approx(609.6)


def test_a_hall_plan_says_what_its_raised_floor_takes(planned):
    code, said, _ = planned
    assert code == 0
    up = said["raised_floor"]
    assert up["height_mm"] == pytest.approx(609.6) and len(up["panels"]) == 2
    assert up["stronger"] and sum(up["panels"].values()) > len(up["stronger"])
    notes = "\n".join(said["notes"])
    assert "raised floor, 609.6 mm" in notes
    assert "A stronger panel is laid at" in notes and "give raised_floor.weight_kg" in notes


def test_the_example_shows_a_raised_floor_to_switch_on(tmp_path):
    write_example(tmp_path)
    text = example_texts()[0]
    a = text.index("# [raised_floor]")
    b = text.index("\n\n", a)
    on = "\n".join(line.removeprefix("# ") for line in text[a:b].splitlines())
    file = tmp_path / "hall.toml"
    file.write_text(text[:a] + on + text[b:])
    want = load(file).raised_floor
    assert want == replace(want, height=600, panel="concrete-1250")
    assert want.weighs("x", "GPU1") == 1470


def test_the_named_tiles_are_no_kind_of_layout_entry():
    """They only name tiles in another way, so a saved layout has nothing new in it."""
    assert RowTiles not in layout_record._subclasses(Grid)
