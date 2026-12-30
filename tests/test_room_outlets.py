"""Outlets, access points and cameras by what a room is for (#1020)."""

from dataclasses import replace
from math import dist

import pytest

from ictdesign.cabling.horizontal import Jack, Outlet
from ictdesign.cabling.room_outlets import (
    Rule,
    RuleError,
    check,
    propose,
    read_rules,
    rules,
    wanted,
)
from ictdesign.cabling.work_areas import Furniture, work_areas
from ictdesign.geometry.plan import inside
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
from ictdesign.spaces.uses import uses

ELL = ((0, 0), (12000, 0), (12000, 4000), (4000, 4000), (4000, 12000), (0, 12000))


def level(*spaces: Space, **more) -> Layout:
    return Layout(Floor("Level 2", rect(0, 0, 30000, 20000), **more), list(spaces))


def room(use: str, w: float, h: float, name: str = "201") -> Space:
    return Space("work-area", name, rect(0, 0, w, h), use=use)


def counts(layout: Layout, *areas, **more) -> dict[str, int]:
    return {w.symbol: w.count for w in wanted(layout, *areas, **more)}


def test_the_library_has_rules_for_uses_it_knows_and_says_where_each_comes_from():
    assert all(r.source for r in rules())
    assert len({(r.use, r.symbol) for r in rules()}) == len(rules())
    assert {r.use for r in rules()} <= set(uses())


def test_the_count_follows_the_area_and_rounds_up():
    # 60 m2: six floor boxes at one for each 10 m2, and one access point for up to 100.
    assert counts(level(room("open-office", 10000, 6000))) == {"floor-box": 6, "access-point": 1}
    # 20 m2 is under the 40 m2 where an office gets an access point.
    assert counts(level(room("office", 5000, 4000))) == {"outlet": 2}
    assert counts(level(room("office", 5000, 4200))) == {"outlet": 3}


def test_a_long_room_gets_its_places_in_a_line():
    asked, _ = wanted(level(room("open-office", 24000, 2500)))
    assert asked.points == tuple((2000 + 4000 * i, 1250) for i in range(6))


def test_every_place_is_in_the_room_and_off_the_columns():
    ell = Space("work-area", "201", ELL, use="open-office")
    column = Keepout("K1", rect(1000, 1000, 2000, 2000), "column")
    asked, _ = wanted(level(ell, keepouts=[column]))
    assert 8 <= asked.count <= 10  # 80 m2 asks for eight
    assert all(inside(p, ELL) and not inside(p, column.outline) for p in asked.points)


def test_a_column_in_the_middle_moves_an_only_one():
    column = Keepout("K1", rect(4500, 2500, 1000, 1000), "column")
    lobby = level(room("lobby", 10000, 6000), keepouts=[column])
    points = next(w.points for w in wanted(lobby) if w.symbol == "camera")
    assert len(points) == 1 and not inside(points[0], column.outline)


def test_an_office_gets_its_outlets_in_the_middle_of_its_long_walls():
    asked = wanted(level(room("office", 5000, 4000)))[0]
    assert asked.points == ((2500, 0), (2500, 4000))
    door = Keepout("K1", rect(2000, -100, 1000, 200), "door")
    asked = wanted(level(room("office", 5000, 4000), keepouts=[door]))[0]
    assert asked.points[1] == (2500, 4000) and not 2000 < asked.points[0][0] < 3000


def test_a_use_without_a_rule_an_unknown_use_and_a_divided_room_get_nothing():
    whole = room("open-office", 10000, 6000)
    part = Space("other", "201A", rect(0, 0, 2000, 2000), use="corridor", parent=whole)
    assert wanted(level(whole, part, Space("other", "202", rect(12000, 0, 9000, 9000)))) == []


def test_the_desks_of_a_furnished_room_bring_its_data_outlets():
    layout = level(room("open-office", 10000, 6000))
    areas = work_areas(layout, [Furniture("desk", rect(1000, 1000, 1600, 800))])
    assert [a.room for a in areas] == ["201"]
    assert counts(layout, areas) == {"access-point": 1}
    assert [o.tag for o in propose(layout, areas)] == ["201-AP1"]


def test_only_what_is_missing_is_proposed_and_far_from_what_is_there():
    layout = level(room("open-office", 10000, 6000))
    there = Outlet("201-1", 1700, 1500, "4-port-floor", (Jack("cat6a"),), space="201")
    layout.outlets.append(there)
    new = [o for o in propose(layout) if o.use == "data"]
    assert len(new) == 5 and len({o.tag for o in new} | {"201-1"}) == 6
    assert min(dist((o.x_mm, o.y_mm), (1700, 1500)) for o in new) > 2000
    assert layout.outlets == [there]


def test_what_is_proposed_passes_and_leaves_nothing_more_to_propose():
    layout = level(
        room("restaurant", 12000, 8000),
        Space("work-area", "202", rect(12000, 0, 9000, 8000), use="meeting"),
    )
    assert [p.kind for p in check(layout)] == ["room-outlets"] * 6
    layout.outlets += propose(layout, media="cat6")
    assert check(layout) == [] and propose(layout) == []
    assert {j.media for o in layout.outlets for j in o.jacks} == {"cat6"}
    ceiling = [(o.x_mm, o.y_mm) for o in layout.outlets if o.mounting == "ceiling"]
    assert all(dist(a, b) >= 1000 for i, a in enumerate(ceiling) for b in ceiling[:i])


def test_a_speaker_is_no_display_outlet():
    layout = level(room("meeting", 6000, 4000))
    layout.outlets.append(Outlet("S1", 3000, 2000, "2-port-ceiling", (Jack("cat6a"),),
                                 space="201", use="av"))  # fmt: skip
    assert "201-D1" in [o.tag for o in propose(layout)]


def test_check_says_what_is_short():
    problem = check(level(room("office", 5000, 4000)))[0]
    assert problem.message == "201 (office) has 0 outlets; its rule asks for 2."
    assert problem.severity == "warning" and "ANSI/TIA-569" in problem.source


def test_rules_of_a_project(tmp_path):
    path = tmp_path / "mine.toml"
    path.write_text('[[rule]]\nuse = "office"\nsymbol = "outlet"\neach_m2 = 5\n')
    mine = read_rules(path)
    assert mine == (Rule("office", "outlet", 5),)
    assert counts(level(room("office", 5000, 4000)), rules=mine) == {"outlet": 4}


@pytest.mark.parametrize(("text", "says"), [
    ("nonsense", "not a TOML file"),
    ("", "no .*rule.* rows"),
    ("rule = 3", "no .*rule.* rows"),
    ("rule = [3]", "Rule 1 is not a table"),
    ('[[rule]]\nuse = "office"\nsymbol = "outlet"', "Rule 1 has no each_m2"),
    ('[[rule]]\nuse = "office"\nsymbol = "outlet"\neach_m2 = "5"', "areas as numbers"),
    ('[[rule]]\nuse = "office"\nsymbol = "outlet"\neach_m2 = 5\nper = 2', "a field “per”"),
    ('[[rule]]\nuse = "office"\nsymbol = "toaster"\neach_m2 = 5', "not a symbol"),
    ('[[rule]]\nuse = "office"\nsymbol = "outlet"\neach_m2 = 0', "an area above 0"),
])  # fmt: skip
def test_a_file_that_is_wrong_says_what(tmp_path, text, says):
    path = tmp_path / "mine.toml"
    path.write_text(text)
    with pytest.raises(RuleError, match=says):
        read_rules(path)


def test_a_rule_that_asks_for_far_too_many_is_refused():
    fine = [replace(rules()[0], each_m2=0.01)]
    with pytest.raises(RuleError, match="asks for 10000 in 201: 5000 is the most"):
        wanted(level(room("office", 10000, 10000)), rules=fine)


def test_a_very_large_room_is_no_trouble():
    big = ((0, 0), (120000, 0), (120000, 40000), (40000, 40000), (40000, 120000), (0, 120000))
    hall = Layout(Floor("Level 2", big), [Space("work-area", "201", big, use="open-office")])
    assert 800 <= counts(hall)["floor-box"] <= 840  # 8,000 m2


def test_rooms_that_share_a_name_each_get_theirs():
    other = Space("work-area", "201", rect(20000, 0, 5000, 4000), use="office")
    layout = level(room("office", 5000, 4000), other)
    assert len({o.tag for o in propose(layout)}) == 4
    layout.outlets += propose(level(room("office", 5000, 4000)))
    assert {o.x_mm for o in propose(layout)} == {22500}


def test_an_outlet_that_names_no_room_counts_where_it_stands():
    layout = level(room("office", 5000, 4000), Space("work-area", "202", rect(5000, 0, 5000, 4000)))
    layout.outlets = [Outlet("A", 1000, 100), Outlet("B", 4000, 100), Outlet("C", 7000, 100)]
    assert [w.has for w in wanted(layout)] == [2] and check(layout) == []
    # One that names its room is in that one, wherever it stands.
    layout.outlets[0].space = "202"
    assert [w.has for w in wanted(layout)] == [1]
