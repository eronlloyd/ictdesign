"""A demarcation point and a drop for each tenant of a floor (#1020)."""

from dataclasses import replace

import pytest

from ictdesign.cabling.horizontal import link_rules
from ictdesign.cabling.tenants import (
    Drop,
    TenantError,
    check,
    connect,
    drop,
    drops,
    feeds,
    plan,
    schedule,
    schedule_csv,
    schedule_table,
)
from ictdesign.draw.svg import to_svg
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect


def room(name, x, y, w, h, use, tenant="", kind="other") -> Space:
    return Space(kind, name, rect(x, y, w, h), use=use, tenant=tenant)


def level(*more: Space, keepouts=(), tr=True) -> Layout:
    """A corridor 2 m wide from west to east, with a telecommunications room north of it."""
    spaces = [room("300", 0, 6000, 30000, 2000, "corridor")]
    if tr:
        spaces.append(room("3T1", 0, 8000, 3000, 3000, "telecom-room",
                           kind="telecommunications-room"))  # fmt: skip
    floor = Floor("Level 3", rect(0, 0, 30000, 14000), keepouts=list(keepouts))
    return Layout(floor, [*spaces, *more])


def home(name: str, x: float) -> list[Space]:
    return [room(f"{name}A", x, 0, 5000, 6000, "dwelling-room", name),
            room(f"{name}B", x + 5000, 0, 3000, 6000, "restroom", name)]  # fmt: skip


def test_the_length_is_the_way_the_heights_and_the_slack():
    [c] = connect(level(*home("301", 8000)))
    # From (1500, 9500) 3.5 m to the wall at y = 6000, 6.5 m along it to the corner at x = 8000 and
    # half a meter on, the height to the ceiling at both ends, and the slack.
    up = 2 * level().floor.ceiling_mm / 1000
    rules = link_rules("commercial")
    slack = rules.slack_room_m + rules.slack_outlet_m
    assert (c.room, c.source, c.point) == ("301A", "3T1", (8000, 5500))
    assert c.length_m == pytest.approx(3.5 + 6.5 + 0.5 + up + slack, abs=0.05)
    assert not c.through


def test_shops_and_apartments_are_told_apart_by_their_rooms():
    kitchen = room("Kitchen", 11000, 8000, 3000, 6000, "dwelling-room", "Corner Table")
    cafe = room("Cafe", 3000, 8000, 8000, 6000, "restaurant", "Corner Table")
    found = connect(level(*home("301", 0), cafe, kitchen))
    assert [(c.tenant, c.drop.to) for c in found] == [("Corner Table", "suite"),
                                                      ("301", "dwelling")]  # fmt: skip


def test_an_apartment_that_is_one_room_needs_no_tenant():
    found = connect(level(room("310", 0, 0, 8000, 6000, "dwelling")))
    assert [(c.tenant, c.room) for c in found] == [("310", "310")]


def test_the_point_goes_in_a_back_room_unless_one_is_chosen():
    shop = room("310", 3000, 8000, 9000, 6000, "retail", "Books")
    back = room("311", 12000, 8000, 3000, 6000, "storage", "Books")
    [c] = connect(level(shop, back))
    assert c.room == "311"
    [c] = connect(level(shop, back), rooms={"Books": "310"})
    assert c.room == "310"
    with pytest.raises(TenantError, match="no room “312”"):
        connect(level(shop, back), rooms={"Books": "312"})
    with pytest.raises(TenantError, match="no tenant “Toys”"):
        connect(level(shop, back), rooms={"Toys": "310"})


def test_it_is_never_in_a_restroom_and_stays_clear_of_a_door():
    door = Keepout("D1", rect(8000, 5900, 1000, 200), "door")
    [c] = connect(level(*home("301", 8000), keepouts=[door]))
    assert c.room == "301A"
    x, y = c.point
    assert y < 5900 or x > 9350
    [c] = connect(level(room("WC", 0, 0, 3000, 6000, "restroom", "Books")))
    assert c.point is None
    assert [p.kind for p in check(level(room("WC", 0, 0, 3000, 6000, "restroom", "Books")))] == [
        "place"]  # fmt: skip


def test_a_drop_goes_around_other_tenants_where_it_can():
    # The shortest way to 302 is through 301; the way along the corridor is as short or longer.
    layout = level(*home("301", 0), *home("302", 8000))
    assert not any(c.through for c in connect(layout))
    inner = room("Vault", 20000, 2000, 4000, 2000, "retail", "Vault")
    ring = [room(f"R{i}", *r, "retail", "Ring") for i, r in enumerate(
        ((18000, 0, 8000, 2000), (18000, 4000, 8000, 2000), (18000, 2000, 2000, 2000),
         (24000, 2000, 2000, 2000)))]  # fmt: skip
    layout = level(inner, *ring)
    assert {c.tenant: c.through for c in connect(layout)} == {"Ring": False, "Vault": True}
    assert [(p.kind, p.severity) for p in check(layout)] == [("through", "warning")]


def test_what_the_drops_add_up_to():
    homes = [s for i in range(3) for s in home(f"30{i}", 8000 * i)]
    layout = level(*homes, room("310", 3000, 8000, 9000, 6000, "retail", "Books"))
    [f] = feeds(connect(layout))
    assert (f.source, f.tenants, f.strands, f.splitters, f.onward) == ("3T1", 4, 10, 1, 3)
    [f] = feeds(connect(layout, dwelling="dwelling-home-run"))
    assert (f.strands, f.splitters, f.onward) == (10, 0, 8)
    [f] = feeds(connect(layout, dwelling=replace(drop("dwelling-pon"), split=2)))
    assert (f.splitters, f.onward) == (2, 4)
    assert f.cable_m == pytest.approx(sum(c.length_m for c in connect(layout)))


def test_a_floor_with_no_telecom_room_says_so_once():
    layout = level(*home("301", 0), *home("302", 8000), tr=False)
    found = connect(layout)
    assert all(c.point and c.length_m is None for c in found)
    assert feeds(found) == ()
    assert [p.message for p in check(layout, found)] == [
        "Level 3 has 2 tenants and no telecommunications room to feed them."]  # fmt: skip


def test_rooms_of_a_home_with_no_apartment_are_told():
    [p] = check(level(room("Bedroom", 0, 0, 5000, 6000, "dwelling-room")))
    assert (p.kind, p.refs) == ("whose", ("Bedroom",))


def test_a_floor_with_no_tenants_has_nothing():
    assert connect(level()) == () and check(level()) == []


def test_the_drops_of_the_library_and_your_own():
    assert set(drops()) == {"suite-fiber", "dwelling-pon", "dwelling-home-run"}
    assert all(d.source for d in drops().values())
    mine = Drop("mine", "Twelve strands", "suite", 12, 2)
    [c] = connect(level(room("310", 3000, 8000, 9000, 6000, "retail", "Books")), suite=mine)
    assert c.drop.strands == 12
    with pytest.raises(TenantError, match="goes to a dwelling, not a suite"):
        connect(level(), suite="dwelling-pon")
    with pytest.raises(TenantError, match="Unknown drop “x”"):
        connect(level(), suite="x")
    with pytest.raises(TenantError, match="not “barn”"):
        Drop("x", "X", "barn", 1, 1)
    with pytest.raises(TenantError, match="working strands"):
        Drop("x", "X", "suite", 1, 2)


def test_the_plan_and_the_schedule():
    layout = level(*home("301", 8000))
    found = connect(layout)
    svg = to_svg(plan(layout, found))
    assert f"3T1 to 301: {found[0].length_m:g} m" in svg
    row = ("Level 3", "301", "301A", "Passive optical drop", "2", "3T1", f"{found[0].length_m:.1f}")
    assert schedule(found) == [row]
    assert schedule_csv(found).splitlines()[1] == "tenant-drop:Level 3:301," + ",".join(row)
    assert 'data-id="tenant-drop:Level 3:301"' in svg
    assert schedule_table(found).rows == [row]
