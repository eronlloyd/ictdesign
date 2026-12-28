"""What hangs over a hall's rows: clear heights, the check and the section (#980)."""

import dataclasses
import doctest
import re

import pytest

from ictdesign.cabling.devices import Device
from ictdesign.draw import svg_file
from ictdesign.pathways.services import RowService, over_row
from ictdesign.planning.floor import overhead
from ictdesign.planning.floor.overhead import (
    Over,
    check_overhead,
    clear_heights,
    over_floor,
    overhead_section,
    section_across,
)
from ictdesign.planning.floor.pods import PodRacks, pod_plans
from ictdesign.planning.floor.racking import fit_racking
from ictdesign.planning.floor.rows import Room, Spacing, row_plans
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.power_cooling import RackLoad, Services, power_and_cooling
from ictdesign.spaces.containment import close_aisles
from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, RackGroup, rect
from ictdesign.spaces.racks import Rack, rack_type

CABINET = rack_type("generic-cabinet-42u-600x1070")  # 2,000 mm high
PIPE = RowService("coolant-supply", 740, 2500, "dn100")


def hall(*things, turned=False, services=()):
    """Two rows of eight, front to front over a cold aisle of 1,800 mm. Row 1 stands at y 1,500
    to 2,570 and Row 2 at 4,370 to 5,440, or at those x in a hall turned a quarter."""
    size = (6800, 7000)
    room = Layout(Floor("Hall", rect(0, 0, *(size[::-1] if turned else size)), ceiling_mm=4000,
                        keepouts=things))  # fmt: skip
    for n, (at, facing) in enumerate(((1500, "east" if turned else "south"),
                                      (4370, "west" if turned else "north")), 1):  # fmt: skip
        room.row([Rack(CABINET, name=f"R{n}-{i}") for i in range(1, 9)],
                 (at, 1000) if turned else (1000, at), facing=facing,
                 group=RackGroup(f"row-{n}", f"Row {n}"))  # fmt: skip
    return over_row(room, "Row 1", services) if services else room


def thing(kind, x, y, wide, deep, low, high, name=""):
    return Keepout(name or f"{kind} 1", rect(x, y, wide, deep), kind=kind, z_min_mm=low,
                   z_max_mm=high)  # fmt: skip


def heights(layout):
    return {c.place: (c.clear_mm, c.lowest) for c in clear_heights(layout)}


def said(layout):
    return [(p.kind, p.severity, p.message) for p in check_overhead(layout)]


def words(d):
    return re.sub(r"<[^>]+>", "\n", svg_file(d).decode())


def test_the_examples_run():
    assert doctest.testmod(overhead).failed == 0


def test_an_empty_hall_is_clear_to_the_ceiling():
    assert heights(hall()) == {
        "Row 1": (2000, "the ceiling"),
        "Row 2": (2000, "the ceiling"),
        "Cold aisle, Row 1 to Row 2": (4000, "the ceiling"),
        "Open floor": (4000, "the ceiling"),
    }
    assert check_overhead(hall()) == []


def test_the_lowest_thing_counts_where_it_hangs():
    room = hall(thing("duct", 900, 3000, 300, 300, 3100, 3500), services=[PIPE])
    got = heights(room)
    # 2,500 less the cabinet's 2,000, the strut and the ends of its rods
    assert got["Row 1"] == (408.7, "Trapeze under Row 1 coolant supply")
    assert got["Row 2"] == (2000, "the ceiling")
    assert got["Cold aisle, Row 1 to Row 2"] == (3100, "duct 1")


def test_what_only_reaches_past_the_rows_counts_on_the_open_floor():
    assert heights(hall(thing("duct", 0, 0, 6800, 400, 2700, 3000)))["Open floor"][0] == 2700
    inside = hall(thing("duct", 2000, 3000, 400, 400, 2700, 3000))
    assert heights(inside)["Open floor"] == (4000, "the ceiling")


def test_a_closed_aisle_is_as_high_as_its_roof():
    got = heights(close_aisles(hall(), "cold"))
    assert got["Cold aisle, Row 1 to Row 2"][0] == 2000


def test_a_trapeze_hangs_below_its_tray():
    room = hall()
    room.pathways.append(Pathway("Tray", ((500, 2035), (6300, 2035)), 300, 2700))
    clear, lowest = heights(room)["Row 1"]
    assert lowest == "Trapeze under Tray"
    rods = [o for o in over_floor(room) if o.kind == "support"]
    assert clear == round(min(o.low_mm for o in rods) - 2000, 1)
    assert {o.holds for o in rods} == {("Tray",)}


def test_wall_arms_and_center_hangers_hold_trays_too():
    room = hall()
    room.pathways += [
        Pathway("Wall tray", ((500, 300), (6300, 300)), 300, 2700, held_by="wall-arm"),
        Pathway("Middle tray", ((500, 3470), (6300, 3470)), 300, 2700, held_by="center-hanger"),
    ]
    held = {o.name: o for o in over_floor(room) if o.kind == "support"}
    assert set(held) == {"Wall arm under Wall tray", "Center hanger under Middle tray"}
    assert held["Wall arm under Wall tray"].box_mm[1] < 0 + 25  # it reaches the wall
    assert held["Center hanger under Middle tray"].high_mm == 4000  # its rod is listed last
    assert not [p for p in check_overhead(room) if p.kind == "overhead-clash"]
    assert "Center hanger under Middle tray" in words(overhead_section(room))


def test_a_pipe_through_a_light_is_an_error():
    pipe_y = next(o for o in over_floor(hall(services=[PIPE])) if o.kind == "coolant").box_mm[1]
    clear = hall(thing("lighting", 2000, pipe_y, 1200, 100, 2700, 2800), services=[PIPE])
    met = hall(thing("lighting", 2000, pipe_y, 1200, 100, 2550, 2800), services=[PIPE])
    assert not [p for p in said(clear) if p[0] == "overhead-clash"]
    assert ("overhead-clash", "error", "Row 1 coolant supply runs into lighting 1.") in said(met)


def test_nothing_is_said_twice():
    room = hall(thing("duct", 3000, 0, 400, 7000, 2600, 2900))
    room.pathways.append(Pathway("Tray", ((500, 2035), (6300, 2035)), 300, 2700))
    assert len([p for p in check_overhead(room) if "Tray" in p.message
                and "Trapeze" not in p.message and "duct 1" in p.message]) == 1  # fmt: skip


def test_rods_through_a_busway_are_a_warning():
    room = hall()
    room.pathways.append(Pathway("Tray", ((500, 2035), (6300, 2035)), 600, 2700))
    [edge] = {o.box_mm[1] for o in over_floor(room)
              if o.kind == "support" and o.box_mm[1] < 1740 and o.high_mm > 3900}  # fmt: skip
    bar = thing("plumbing", 500, edge - 50, 5800, 100, 3300, 3400, "Main")
    [found] = [p for p in check_overhead(dataclasses.replace(room, floor=dataclasses.replace(
        room.floor, keepouts=[bar]))) if p.kind == "overhead-clash"]  # fmt: skip
    assert (found.severity, found.refs) == ("warning", ("Trapeze under Tray", "Main"))
    assert "Hang it elsewhere" in found.message


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("paths", [4, 8])
@pytest.mark.parametrize("off_mm", [130, -130])
def test_a_planned_rows_rods_pass_its_busways(turned, paths, off_mm):
    room = hall(turned=turned)
    # The planner lays a tray off the cabinets' center, over which it centers the busways.
    for n, center in enumerate((2035, 4905), 1):
        ends = ((700, center + off_mm), (5700, center + off_mm))
        room.pathways.append(Pathway(f"Row {n} tray", tuple((y, x) for x, y in ends) if turned
                                     else ends, 609.6, 2700))  # fmt: skip
    made = power_and_cooling(room, [RackLoad("*", 30)], [], services=Services(paths=paths)).layout
    assert sum(w.service == "power" for w in made.pathways) == 2 * paths
    alone = [o for o in over_floor(made) if o.kind == "support" and len(o.holds) == 1]
    assert alone  # some trapezes hold the tray by itself, under the busways
    assert not [p for p in check_overhead(made) if p.kind == "overhead-clash"]


@pytest.mark.parametrize(("low", "warned"), [(3400, False), (2900, True)])
def test_a_tray_needs_room_over_it(low, warned):
    room = hall(thing("plumbing", 500, 1900, 5800, 100, low, low + 100, "Main"))
    room.pathways.append(Pathway("Tray", ((500, 2035), (6300, 2035)), 300, 2700))
    found = [p for p in check_overhead(room) if p.kind == "tray-access"]
    assert [p.refs for p in found] == ([("Main", "Tray")] if warned else [])


def test_the_cut_goes_from_row_to_row():
    line = section_across(hall())
    assert line.start[0] == line.end[0]
    assert {line.start[1], line.end[1]} == {0, 5740}  # 1,500 past Row 1, 300 past Row 2


def test_the_cut_turns_with_the_hall():
    line = section_across(hall(turned=True))
    assert line.start[1] == line.end[1]
    assert {line.start[0], line.end[0]} == {0, 5740}
    assert "Cold aisle" in words(overhead_section(hall(turned=True)))


def test_the_cut_keeps_clear_of_columns():
    plain = section_across(hall())
    x = plain.start[0]
    post = Keepout("C1", rect(x - 250, 3200, 500, 500), kind="column")
    line = section_across(hall(post))
    assert not x - 250 < line.start[0] < x + 250


def test_the_row_with_the_most_over_it_is_cut():
    room = over_row(hall(), "Row 2", [PIPE])
    assert overhead_section(room).title == "Section A–A: over Row 2"
    assert overhead_section(room, row="Row 1").title == "Section A–A: over Row 1"


def test_the_drawing_says_what_is_there_and_how_high():
    text = words(overhead_section(hall(services=[PIPE])))
    for s in ("Row 1 coolant supply", "2500", "409 mm", "Cold aisle", "No problems found here"):
        assert s in text
    assert "Problems here" not in text


def test_the_drawing_lists_the_problems_it_shows():
    pipe_y = next(o for o in over_floor(hall(services=[PIPE])) if o.kind == "coolant").box_mm[1]
    room = hall(thing("lighting", 1000, pipe_y, 4800, 100, 2550, 2800), services=[PIPE])
    text = words(overhead_section(room))
    assert "Error: Row 1 coolant supply runs into lighting 1." in text
    assert "Problems here" not in words(overhead_section(room, problems=False))


def test_only_so_far_behind_the_cut():
    room = hall()
    x = section_across(room).start[0]
    room = hall(thing("lighting", x + 1000, 3000, 200, 200, 3400, 3500))
    ahead = [overhead_section(room, beyond_mm=b) for b in (500, 1800)]
    line = section_across(room)
    looks = line.look[0]  # it stands behind the cut only when the cut looks that way
    assert ["lighting 1, behind the cut" in words(d) for d in ahead] == [False, looks > 0]


def test_devices_are_shown():
    room = hall()
    x = section_across(room).start[0]
    room.devices.append(Device("CAM-1", x, 3400, "camera-fixed", height_mm=3000))
    [seen] = [o for o in over_floor(room) if o.kind == "device"]
    assert seen == Over("CAM-1", "device", (x - 125, 3275, x + 125, 3525), 3000, 3150)
    assert "CAM-1" in words(overhead_section(room))


def test_racking_and_a_raised_floor():
    floor = Floor("Hall", rect(0, 0, 20000, 14000), ceiling_mm=4000)
    floor = dataclasses.replace(floor, structure=dataclasses.replace(
        floor.structure, raised_floor_mm=600, tile_mm=600))  # fmt: skip
    room = Layout(floor)
    sizes = Spacing((1829, 2440), (1830, 3050), (6, 10), post_gap_mm=120, bay_cabinets=4)
    racks = PodRacks(("A", "B"), sus=8, mda=4, mdas=1)
    plan = pod_plans(row_plans(Room.of(room), sizes, pairs=True)[0], racks, mda_lines=(1,))[0]
    made = fit_racking(plan, plan.place(room, Rack(CABINET))).layout
    assert all(c.lowest.endswith("racking beams") for c in clear_heights(made) if c.kind == "row")
    text = words(overhead_section(made))
    assert "Slab −600" in text
    assert "Hot aisle" in text  # the cut goes through the rows across both aisles
    assert "racking posts" in text


def test_several_names_are_said_as_one():
    short = overhead._short
    assert short([f"Row 7 busway {n}" for n in ("A1", "B1", "C1", "D1")]) == "Row 7 busway A1 to D1"
    assert short(["Row 7 tray", "Row 7 busway A1"]) == "Row 7 tray and busway A1"
    assert short(["Tray", "Main"]) == "Tray and Main"
    assert short([]) == ""


def test_what_cannot_be_cut():
    with pytest.raises(RuleError, match="no rows"):
        section_across(Layout(Floor("Hall", rect(0, 0, 5000, 5000))))
    with pytest.raises(RuleError, match="no row named 'Row 9'"):
        overhead_section(hall(), row="Row 9")
    with pytest.raises(RuleError, match="not both"):
        overhead_section(hall(), section_across(hall()), row="Row 1")
