"""Which telecommunications room serves which rooms (``cabling.serving``)."""

import pytest

from ictdesign.cabling.horizontal import Jack, Outlet, links
from ictdesign.cabling.serving import (
    check,
    plan,
    runs,
    schedule,
    schedule_csv,
    schedule_table,
    serve,
    suggest,
)
from ictdesign.draw import Polyline, Text
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect

TR = "telecommunications-room"


def room(name, x, y, w, h, kind="work-area", **more):
    return Space(kind, name, rect(x, y, w, h), **more)


def floor(*spaces, w=80000, h=20000, name="Level 2", **more):
    return Layout(Floor(name, rect(0, 0, w, h), ceiling_mm=3000, **more), list(spaces))


def test_a_length_matches_a_hand_calculation():
    tr, office = room("TR", 0, 0, 4000, 2000, TR), room("201", 10000, 0, 6000, 5000)
    [run] = serve(floor(tr, office))
    # from (2, 1) to (16, 5): 14 + 4 across, 3 up and 3 down, 3 m of slack in the room and 0.3 m
    # at the outlet
    assert run.length_m == pytest.approx(14 + 4 + 6 + 3.3)
    assert run.points[0] == (2000, 1000) and run.points[-1] == (16000, 5000)
    assert office.served_by is tr


def test_no_outlet_in_the_room_has_a_longer_link():
    tr, office = room("TR", 0, 0, 4000, 2000, TR), room("201", 10000, 3000, 6000, 5000)
    lay = floor(tr, office)
    [run] = serve(lay)
    for i, (x, y) in enumerate(office.outline):
        lay.outlets.append(Outlet(f"O{i}", x, y, served_from="TR",
                                  jacks=(Jack(link="2TR.A01-35:01"),)))  # fmt: skip
    assert max(k.length_m for k in links(lay)) <= run.length_m


def test_each_room_gets_the_nearest_and_a_choice_is_kept():
    a, b = room("A", 0, 0, 4000, 3000, TR), room("B", 76000, 0, 4000, 3000, TR)
    west, east = room("W", 5000, 0, 20000, 9000), room("E", 50000, 0, 20000, 9000)
    lay = floor(a, b, west, east)
    serve(lay)
    assert (west.served_by, east.served_by) == (a, b)
    west.served_by = b
    assert serve(lay)[0].source == "B"
    assert serve(lay, again=True)[0].source == "A"


def test_a_way_stays_on_the_floor_and_goes_around_shafts_and_stairs():
    # a U: the straight way from one leg to the other would cross the court
    outline = ((0, 0), (10000, 0), (10000, 20000), (30000, 20000), (30000, 0), (40000, 0),
               (40000, 30000), (0, 30000))  # fmt: skip
    tr, office = room("TR", 0, 0, 4000, 2000, TR), room("201", 32000, 0, 6000, 4000)
    lay = Layout(Floor("Level 2", outline, ceiling_mm=3000), [tr, office])
    [run] = serve(lay)
    assert run.length_m == pytest.approx(36 + 19 + 20 + 6 + 3.3)  # down one leg and up the other

    def blocked(*more, **options):
        ends = room("TR", 0, 9000, 2000, 2000, TR), room("201", 20000, 9000, 2000, 2000)
        return serve(floor(*ends, *more, **options))[0].length_m

    free = blocked()
    assert blocked(room("S1", 8000, 5000, 4000, 13000, "other", use="stair")) > free
    assert blocked(keepouts=[Keepout("SH", rect(8000, 5000, 4000, 13000), "shaft")]) > free


def test_an_outline_at_an_angle_is_measured():
    tr = room("TR", 5000, 5000, 3000, 3000, TR)
    office = Space("work-area", "201", ((15000, 9000), (25000, 9000), (25000, 5000), (19000, 5000)))
    lay = Layout(Floor("Level 2", ((0, 0), (30000, 0), (22000, 20000), (0, 20000)),
                       ceiling_mm=3000), [tr, office])  # fmt: skip
    [run] = serve(lay)
    assert run.length_m == pytest.approx(18.5 + 2.5 + 6 + 3.3)


def test_check_finds_what_is_out_of_reach_or_not_served():
    tr, far = room("TR", 0, 0, 4000, 3000, TR), room("201", 78000, 0, 2000, 20000)
    lay = floor(tr, far)
    assert [p.kind for p in check(lay)] == ["none"]
    serve(lay)
    [p] = check(lay)
    assert (p.kind, p.refs, p.severity) == ("reach", ("201", "TR"), "error")
    assert p.source

    [p] = check(floor(room("201", 0, 0, 9000, 9000), name="Level 9"))
    assert p.message == "Level 9 has 1 work area and no telecommunications room."
    assert check(floor(room("Lobby", 0, 0, 9000, 9000, "other"))) == []


def test_a_room_off_the_floor_or_served_from_another_has_no_way():
    tr, off = room("TR", 0, 0, 4000, 3000, TR), room("201", 90000, 0, 2000, 2000)
    lay = floor(tr, off)
    off.served_by = tr
    assert [p.message for p in check(lay)] == ["No way on the plan from TR to 201."]
    other = floor(
        room("301", 0, 0, 9000, 9000, served_by=tr), room("TR-3", 9000, 0, 3000, 3000, TR)
    )
    [run] = runs(other)
    assert (run.source, run.length_m, run.ok) == ("TR", None, False)


def test_telecom_rooms_that_do_not_stack():
    def level(n, *spaces):
        return floor(*spaces, name=f"Level {n}", level=n)

    building = [level(3, room("3T", 40000, 0, 4000, 3000, TR)),
                level(1, room("ER", 0, 0, 6000, 6000, "equipment-room")),
                level(2, room("2T", 1000, 0, 4000, 3000, TR))]  # fmt: skip
    [p] = check(building)
    assert (p.kind, p.severity) == ("stack", "warning")
    assert p.message == "Level 3: 3T does not stand over 2T on Level 2."


def test_suggest_leaves_out_tenants_rooms_and_floors_in_reach():
    tr, far = room("TR", 0, 0, 4000, 3000, TR), room("201", 78000, 0, 2000, 20000)
    stores = [room("Theirs", 70000, 0, 4000, 3000, "other", use="storage", tenant="Acme"),
              room("Ours", 60000, 0, 4000, 3000, "other", use="storage"),
              room("Closer", 65000, 0, 4000, 3000, "other", use="storage")]  # fmt: skip
    assert [s.room for s in suggest(floor(tr, far, *stores))] == ["Closer", "Ours"]
    assert suggest(floor(tr, room("201", 5000, 0, 9000, 9000), *stores)) == ()


def test_the_plan_and_the_schedule_say_the_same():
    tr = room("TR", 0, 0, 4000, 3000, TR)
    lay = floor(tr, room("201", 5000, 0, 9000, 9000), room("202", 78000, 0, 2000, 20000))
    assert [r[-1] for r in schedule(lay)] == ["not served", "not served"]
    near, far = serve(lay)
    d = plan(lay)
    drawn = [i.style for i in d.items if isinstance(i, Polyline) and i.style.startswith("run")]
    assert drawn == ["run-long", "run"]
    said = {i.text for i in d.items if isinstance(i, Text)}
    assert {f"{near.length_m:g} m", f"{far.length_m:g} m"} <= said
    assert "<svg" in to_svg(d)
    assert [r[-1] for r in schedule(lay)] == ["ok", "out of reach"]
    head, *rows = schedule_csv(lay).splitlines()
    assert head == "Id,Floor,Room,Served from,Longest run (m),Limit (m),Status"
    assert [r.split(",")[0] for r in rows] == [f"space:{near.room}", f"space:{far.room}"]
    assert len(schedule_table([lay, lay]).rows) == 4
