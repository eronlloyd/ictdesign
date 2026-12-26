"""What an architect changed between two issues of a floor (``spaces.reissue``)."""

from dataclasses import replace

import pytest

from ictdesign.cabling.work_areas import Furniture
from ictdesign.draw import Drawing
from ictdesign.draw.svg import to_svg
from ictdesign.pathways.firestop import RatedBarrier
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, floor_plan, rect
from ictdesign.spaces.reissue import ReissueError, compare, overlay


def level(*spaces, keepouts=(), barriers=()):
    floor = Floor("Level 2", rect(0, 0, 20000, 10000), list(keepouts))
    return Layout(floor, list(spaces), barriers=list(barriers))


def room(name, x, y, w, h, source="", **more):
    return Space("work-area", name, rect(x, y, w, h), source_id=source and f"ifc:{source}", **more)


def said(a, b, **more):
    return [c.message for c in compare(a, b, **more)]


ROOMS = (
    room("201", 0, 0, 5000, 4000, "a"),
    room("202", 5000, 0, 5000, 4000, "b"),
    room("203", 0, 4000, 9000, 4000, "c"),
)


def test_the_same_floor_has_no_changes_however_its_outlines_are_written():
    a, b, c = ROOMS
    x = replace(a, outline=(*a.outline[2:], *a.outline[:2]))  # from another corner
    y = replace(b, outline=((5000, 0), (7000, 0), *b.outline[1:]))  # a corner on a straight side
    z = replace(c, outline=tuple((x + 2, y - 3) for x, y in c.outline))  # rounding
    assert compare(level(*ROOMS), level(z, y, x)) == []


def test_a_wall_that_moves_between_two_rooms():
    wall = Keepout("P1", rect(4900, 0, 100, 4000), "wall", source_id="ifc:w")
    moved = Keepout("P1", rect(5500, 0, 100, 4000), "wall", source_id="ifc:w")
    after = (room("201", 0, 0, 5600, 4000, "a"), room("202", 5600, 0, 4400, 4000, "b"), ROOMS[2])
    found = compare(level(*ROOMS, keepouts=[wall]), level(*after, keepouts=[moved]))
    # 5 m x 4 m to 5.6 m x 4 m, and 5 m x 4 m to 4.4 m x 4 m
    assert [(c.number, c.kind, c.part, c.message) for c in found] == [
        (1, "resized", "room", "Room 201 is resized, from 20 to 22.4 m²."),
        (2, "resized", "room", "Room 202 is resized, from 20 to 17.6 m²."),
        (3, "moved", "wall", "Wall P1 is moved 600 mm east."),
    ]
    assert found[2].before == wall.outline and found[2].after == moved.outline


def test_what_the_model_says_of_a_part():
    a, b, _ = ROOMS
    walls = [Keepout("W1", rect(0, 8000, 9000, 200), "wall", source_id="ifc:w")]
    hours = [[RatedBarrier("W1", ((0, 8100), (9000, 8100)), h)] for h in (1.0, 2.0)]
    before = level(a, replace(b, tenant="Bakery"), keepouts=walls, barriers=hours[0])
    after = level(replace(a, name="201A", use="office"), b, keepouts=walls, barriers=hours[1])
    assert said(before, after) == [
        "Room 201 is now named 201A.",
        "The use of room 201A is now “Office”.",
        "The tenant of room 202 is taken out.",
        "The fire rating of wall W1 changes from “1 h” to “2 h”.",
    ]


def test_an_issue_with_new_ids_is_matched_by_name_and_place():
    after = [
        room("201", 0, 0, 5600, 4000, "x"),  # by its name
        room("202", 5000, 0, 5000, 4000, "y"),
        room("204", 0, 4000, 9000, 4000, "z"),  # by its place
    ]
    assert said(level(*ROOMS), level(*after)) == [
        "Room 201 is resized, from 20 to 22.4 m².",
        "Room 203 is now named 204.",
    ]


def test_furniture_with_one_name_is_told_apart():
    def chairs(*spots, new=""):
        return [Furniture("chair", rect(x, y, 500, 500), "Chair", f"ifc:{new}{n}")
                for n, (x, y) in enumerate(spots)]  # fmt: skip

    was, now = chairs((0, 0), (1000, 0), (2000, 0)), chairs((0, 0), (1000, 0), (5000, 0), new="n")
    empty = level()
    found = compare(empty, empty, furniture_before=was, furniture_after=now)
    # Two stand where they did, and the only one left of the name went 3 m.
    assert [c.message for c in found] == ["Chair is moved 3 m east."]
    moved = chairs((0, 0), (1000, -1200), (2000, 0))
    assert said(empty, empty, furniture_before=was, furniture_after=moved) == [
        "Chair is moved 1.2 m north."
    ]


def test_a_model_with_another_origin_is_said_once():
    after = [replace(s, outline=tuple((x + 5000, y - 2000) for x, y in s.outline)) for s in ROOMS]
    after.append(room("205", 5000, 7000, 1000, 1000, "e"))
    found = compare(level(*ROOMS), level(*after))
    assert [c.message for c in found] == [
        "All of Level 2 is drawn 5 m east and 2 m north of where it was. That is left out below.",
        "Room 205 is added.",
    ]
    assert found[0].part == "floor" and not found[0].before


def test_the_changes_are_drawn_on_layers_of_their_own():
    column = Keepout("C1", rect(12000, 5000, 400, 400), "column")
    before = [
        replace(s, source_id="") for s in ROOMS
    ]  # the plan writes ids as an IFC file has them
    after = level(before[0], room("202", 5000, 0, 6000, 4000), keepouts=[column])
    changes = compare(level(*before), after)
    assert [c.kind for c in changes] == ["resized", "removed", "added"]
    plan = floor_plan(after)
    had = len(plan.items)
    svg = to_svg(overlay(plan, changes))
    assert len(plan.items) == had  # it isn't changed
    for n in (1, 2, 3):
        assert f'data-id="change-{n}"' in svg
    for layer in ("was", "now", "numbers"):
        assert f'data-layer="changes/{layer}"' in svg
    with pytest.raises(ReissueError, match="millimeters"):
        overlay(Drawing(units="in"), changes)
