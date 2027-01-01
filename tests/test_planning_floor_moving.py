"""Rows moved across a planned hall, and what the rules say of it (#980)."""

from dataclasses import replace

import pytest

from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.floor.moving import move_rows, row_places
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.spaces.floor import Keepout, rect

# The example's best layout has seven lines of four rows, 1,829 mm apart, with columns in the
# fourth line's doors' swing. Row 1 stands at 2,804 mm, 204 mm past the way in.


@pytest.fixture(scope="module")
def request_():
    return example().request()


@pytest.fixture(scope="module")
def found(request_):
    return search(**request_)


@pytest.fixture(scope="module")
def best(found):
    return found.best


def broken(moved):
    return [p.kind for p in moved.problems]


def south_mm(layout, row):
    """The low side of a row's cabinets, and their number."""
    at = [r.y_mm for r in layout.racks if r.group and r.group.name == f"Row {row}"]
    return set(at), len(at)


def test_rows_left_where_they_are_give_the_same_layout(found, request_):
    for design in found.designs:
        got = move_rows(design, {}, request_)
        assert not got.by_mm and not got.problems
        assert got.design.plan == design.plan
        assert (got.design.goals, got.design.limits) == (design.goals, design.limits)


def test_a_row_takes_its_line_and_its_trays_along(best, request_):
    got = move_rows(best, {26: 20498}, request_)
    assert got.by_mm == {25: 300, 26: 300, 27: 300, 28: 300} and not got.problems
    was, now = best.layout, got.design.layout
    assert south_mm(was, 27)[0] == {20198} and south_mm(now, 27)[0] == {20498}
    assert south_mm(was, 27)[1] == south_mm(now, 27)[1]
    assert south_mm(was, 21) == south_mm(now, 21)
    tray = [{w.name: w for w in d.plan.pathways()}["Row 27 tray"] for d in (best, got.design)]
    (a,), (b,) = ({p[1] for p in w.points} for w in tray)
    assert b - a == pytest.approx(300)


@pytest.mark.parametrize(
    ("to", "kinds"),
    [
        ({5: 5703 - 100}, ["aisle-min"]),  # 1,729 mm to the rows before
        ({25: 20198 + 612}, ["aisle-max"]),  # 2,441 mm
        ({25: 20198 + 611}, []),
        ({1: 2804 - 205}, ["door"]),
        ({1: 1199}, ["aisle-max", "wall", "door"]),
        ({25: 26000 - 1070 - 1199}, ["aisle-max", "wall", "door"]),
    ],
)
def test_each_rule_a_move_breaks_is_named(best, request_, to, kinds):
    assert sorted(broken(move_rows(best, to, request_))) == sorted(kinds)


def test_a_broken_rule_says_who_has_to_agree(best, request_):
    (one,) = move_rows(best, {5: 5603}, request_).problems
    assert "1,729 mm" in one.message and one.message.endswith("To change it, ask: owner.")


def test_a_limit_is_measured_again(best, request_):
    rules = request_["rules"].changed("walk", 30)
    got = move_rows(best, {}, request_ | {"rules": rules})
    assert broken(got) == ["walk"] and "at most 30 m" in got.problems[0].message


def test_a_row_cannot_stand_in_or_past_another_or_outside(best, request_):
    for to, why in (({5: 3800}, "stand in each other"), ({5: 1000}, "change places"),
                    ({1: -1}, "outside the room"), ({28: 25_000}, "outside the room"),
                    ({29: 9000}, "no Row 29"), ({0: 9000}, "no Row 0"),
                    ({5: 5700, 6: 5800}, "one place")):  # fmt: skip
        with pytest.raises(RuleError, match=why):
            move_rows(best, to, request_)


def test_rows_can_move_together(best, request_):
    """Two lines go 200 mm south, so the aisle between them stays as it is."""
    got = move_rows(best, {21: 17299 + 200, 25: 20198 + 200}, request_)
    assert set(got.by_mm.values()) == {200} and len(got.by_mm) == 8 and not got.problems


def test_a_column_in_the_way_of_a_pod_is_refused(best, request_):
    """Columns from wall to wall where Row 5 would go take its cabinets' places."""
    room = request_["room"]
    wall = Keepout("Columns", rect(3000, 6900, 44_000, 200), "column")
    floor = replace(room.floor, keepouts=[*room.floor.keepouts, wall])
    plan = best.plan
    with_it = replace(
        plan, rows=replace(plan.rows, room=type(plan.rows.room).of(replace(room, floor=floor)))
    )
    design = replace(best, cabling=replace(best.cabling, plan=with_it))
    with pytest.raises(RuleError, match="no longer has room for its cabinets"):
        move_rows(design, {5: 6000}, request_ | {"room": replace(room, floor=floor)})


def test_places_to_stop_are_between_the_rows_on_either_side(best, request_):
    got = {t.at_mm: (t.rank, t.why) for t in row_places(best, 5, request_["rules"])}
    assert got[5703] == (0, "where it stands")
    # 2,440 mm past Row 1's cabinets, which are 1,070 mm deep: 2,804 + 1,070 + 2,440
    assert got[6314] == (3, "2,440 mm, the widest aisle, to rows 1 to 4")
    assert all(2804 + 1070 <= at <= 8602 - 1070 for at in got)


def test_a_place_beside_a_column_keeps_the_way_past_it(best, request_):
    """A column 400 mm deep in front of Row 21, which then stops 1,200 mm past it."""
    room = request_["room"]
    post = Keepout("New column", rect(100, 18_500, 400, 400), "column")
    there = replace(room, floor=replace(room.floor, keepouts=[*room.floor.keepouts, post]))
    plan = best.plan
    rows = replace(plan.rows, room=type(plan.rows.room).of(there))
    design = replace(best, cabling=replace(best.cabling, plan=replace(plan, rows=rows)))
    why = {t.at_mm: t.why for t in row_places(design, 25, request_["rules"])}
    assert why[18_900 + 1200] == "1,200 mm past a column"
    got = move_rows(design, {25: 20_050}, request_ | {"room": there})
    assert "beside-column" in broken(got)


def test_every_place_to_stop_can_be_moved_to(best, request_):
    for row in range(1, 29, 4):
        for t in row_places(best, row, request_["rules"]):
            move_rows(best, {row: t.at_mm}, request_)


def test_rows_that_run_north_to_south_move_east_and_west(request_):
    room = request_["room"]
    turned = [replace(k, outline=[(y, x) for x, y in k.outline]) for k in room.floor.keepouts]
    floor = replace(room.floor, outline=[(0, 0), (26_000, 0), (26_000, 50_000), (0, 50_000)],
                    keepouts=turned)  # fmt: skip
    asked = request_ | {"room": replace(room, floor=floor), "rows_along": "y"}
    design = search(**asked).best
    x = design.plan.rows.lines[-1].y_mm
    row = len(design.plan.rows.lines) * len(design.plan.rows.rows)
    places = row_places(design, row, request_["rules"])
    assert {t.axis for t in places} == {"x"} and x in {t.at_mm for t in places}
    got = move_rows(design, {row: x + 50}, asked)
    at = {r.x_mm for r in got.design.layout.racks if r.group.name == f"Row {row}"}
    assert at == {x + 50}
