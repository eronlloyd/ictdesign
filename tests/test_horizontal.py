"""Telecommunications outlets placed on a floor (cabling.horizontal, #571 step 1)."""

import pytest

from ictdesign.cabling.horizontal import (
    MOUNTINGS,
    HorizontalError,
    Jack,
    Outlet,
    check,
    faceplate,
    faceplates,
    media,
    mounting,
    work_area,
)
from ictdesign.problems import Problem
from ictdesign.spaces.floor import Floor, Layout, Space, rect


def _layout(*outlets: Outlet) -> Layout:
    tr = Space("telecommunications-room", "TR-2", rect(8000, 0, 2000, 3000))
    office = Space("work-area", "Office 201", rect(0, 0, 4000, 3000))
    hall = Space("other", "Corridor", rect(0, 3000, 10000, 3000))
    return Layout(Floor("Level 2", rect(0, 0, 10000, 6000)), spaces=[tr, office, hall],
                  outlets=list(outlets))  # fmt: skip


def _kinds(layout: Layout) -> list[str]:
    return [p.kind for p in check(layout)]


def test_every_faceplate_has_a_known_mounting_and_a_source():
    assert faceplates()
    for f in faceplates():
        assert f.mounting in MOUNTINGS
        assert f.ports >= 1 and f.gangs >= 1
        assert f.source


def test_faceplates_filter_by_mounting():
    assert {f.mounting for f in faceplates("wall")} == {"wall"}
    assert [f.slug for f in faceplates("floor")] == ["4-port-floor"]


def test_unknown_names_are_refused_with_the_choices():
    with pytest.raises(HorizontalError, match="2-port-wall"):
        faceplate("nope")
    with pytest.raises(HorizontalError, match="ceiling"):
        mounting("roof")
    with pytest.raises(HorizontalError, match="commercial"):
        work_area("residential")


def test_heights_come_from_the_mounting_unless_given():
    assert Outlet("A", 0, 0).center_height_mm == 457.0  # 18 in, the wall row
    assert Outlet("B", 0, 0, faceplate="4-port-floor", jacks=(Jack(),)).center_height_mm == 0.0
    assert Outlet("C", 0, 0, faceplate="2-port-ceiling").center_height_mm is None
    assert Outlet("D", 0, 0, height_mm=1200).center_height_mm == 1200.0


def test_media_covers_copper_fiber_and_coax():
    m = media()
    assert {"cat5e", "cat6a", "os2", "om4", "coax"} <= set(m)


def test_outlets_refuse_what_cannot_be_built():
    with pytest.raises(HorizontalError, match="don't fit"):
        Outlet("A", 0, 0, faceplate="1-port-wall")  # two jacks by default
    with pytest.raises(HorizontalError, match="no jacks"):
        Outlet("A", 0, 0, jacks=())
    with pytest.raises(HorizontalError, match="tag"):
        Outlet("", 0, 0)
    with pytest.raises(HorizontalError, match="use"):
        Outlet("A", 0, 0, use="toaster")
    with pytest.raises(HorizontalError, match="below the floor"):
        Outlet("A", 0, 0, height_mm=-1)
    with pytest.raises(HorizontalError, match="media"):
        Jack("cat9")
    with pytest.raises(HorizontalError, match="link"):
        Jack(link="not a port")


def test_labels_are_the_panel_ports():
    o = Outlet("201-A", 2000, 100, jacks=(Jack(link="2TR.A01-35:01"), Jack("os2")))
    assert o.labels() == ("2TR.A01-35:01", "")


def test_a_complete_work_area_passes():
    assert check(_layout(Outlet("201-A", 2000, 100, served_from="TR-2"))) == []


def test_problems_are_library_problems():
    [p] = check(_layout())
    assert isinstance(p, Problem)
    assert p.kind == "work-area" and p.refs == ("Office 201",) and "568.1" in p.source


def test_a_work_area_needs_two_ports():
    one = Outlet("201-A", 2000, 100, faceplate="1-port-wall", jacks=(Jack(),))
    [p] = check(_layout(one))
    assert p.message == "Work area Office 201 has 1 outlet ports; it needs at least 2."


def test_a_work_area_needs_twisted_pair_of_the_minimum_category():
    fiber = Outlet("201-A", 2000, 100, jacks=(Jack("os2"), Jack("om4")))
    assert [p.message for p in check(_layout(fiber))] == [
        "Work area Office 201 has no twisted-pair port of cat5e or better."
    ]
    cat5e = Outlet("201-A", 2000, 100, jacks=(Jack("cat5e"), Jack("os2")))
    assert check(_layout(cat5e)) == []


def test_ports_count_toward_the_space_an_outlet_names():
    # the outlet sits in the corridor but serves the office by name: it counts for the office,
    # and is reported as outside it
    o = Outlet("201-A", 5000, 4000, space="Office 201")
    assert _kinds(_layout(o)) == ["space"]


def test_off_the_floor_and_unknown_spaces():
    off = Outlet("X", 20000, 100)
    named = Outlet("Y", 2000, 100, space="Office 999")
    kinds = _kinds(_layout(off, named))
    assert kinds.count("floor") == 1 and kinds.count("space") == 1


def test_served_from_must_be_a_telecommunications_space():
    ok = Outlet("201-A", 2000, 100, served_from="TR-2")
    hall = Outlet("201-B", 2000, 200, served_from="Corridor")
    gone = Outlet("201-C", 2000, 300, served_from="TR-9")
    msgs = [p.message for p in check(_layout(ok, hall, gone)) if p.kind == "served-from"]
    assert msgs == [
        "Outlet 201-B is served from Corridor (support space): a horizontal cable comes from a "
        "telecommunications room, enclosure or distribution area.",
        "Outlet 201-C is served from TR-9, which isn't in the layout.",
    ]


def test_tags_and_panel_ports_used_twice():
    a = Outlet("201-A", 2000, 100, jacks=(Jack(link="2TR.A01-35:01"), Jack()))
    b = Outlet("201-A", 3000, 100, jacks=(Jack(link="2TR.A01-35:01"), Jack()))
    found = [(p.kind, p.refs) for p in check(_layout(a, b))]
    assert ("duplicate", ("201-A", "201-A")) in found
    assert ("duplicate", ("201-A",)) in found


def test_layout_starts_with_no_outlets():
    assert Layout(Floor("F", rect(0, 0, 1000, 1000))).outlets == []


# --- step 2: outlets on the plan, and the outlet schedule ------------------------------------


def _floor() -> Layout:
    return _layout(
        Outlet("201-B", 3000, 100, served_from="TR-2"),
        Outlet("201-A", 2000, 100, served_from="TR-2", jacks=(Jack(link="2TR.A01-35:01"), Jack())),
        Outlet("201-C", 1000, 2000, faceplate="2-port-ceiling", use="wireless"),
        Outlet("201-D", 3000, 2000, faceplate="4-port-floor", jacks=(Jack(), Jack("os2"))),
    )


def test_jack_summary_counts_by_media():
    from ictdesign.cabling.horizontal import jack_summary

    o = Outlet("A", 0, 0, faceplate="4-port-wall", jacks=(Jack("os2"), Jack(), Jack()))
    assert jack_summary(o) == "1 × os2 + 2 × cat6a"


def test_schedule_rows_sorted_by_tag_with_ceiling_heights():
    from ictdesign.cabling.horizontal import SCHEDULE_HEADER, schedule

    rows = schedule(_floor())
    assert [r[0] for r in rows] == ["201-A", "201-B", "201-C", "201-D"]
    assert all(len(r) == len(SCHEDULE_HEADER) for r in rows)
    a, _, c, d = rows
    assert a[1:4] == ("Office 201", "TR-2", "data") and a[6] == 457 and a[8] == "2TR.A01-35:01"
    assert c[5] == "ceiling" and c[6] == 3000  # the floor's ceiling
    assert d[5] == "floor" and d[6] == 0 and d[7] == "1 × cat6a + 1 × os2"


def test_schedule_csv_and_table_agree():
    from ictdesign.cabling.horizontal import schedule_csv, schedule_table

    layout = _floor()
    text = schedule_csv(layout).splitlines()
    assert text[0].startswith("Tag,Space,Served from") and len(text) == 5
    t = schedule_table(layout)
    assert t.title == "Outlet schedule" and len(t.rows) == 4 and t.rows[0][5] == "457 mm"
    assert t.draw(0, 0)


def test_floor_plan_draws_outlets_on_their_layers():
    from ictdesign.spaces.floor import floor_plan

    d = floor_plan(_floor())
    styles = [getattr(it, "style", "") for it in d.items]
    assert styles.count("outlet") == 4
    assert styles.count("outlet-box") == 2  # the floor box and the ceiling ring
    assert d.styles["outlet"].layer == "cabling/outlets"
    assert "outlet" not in [
        getattr(it, "style", "") for it in floor_plan(_floor(), outlets=False).items
    ]


def test_floor_plan_rings_outlets_with_problems():
    from ictdesign.spaces.floor import floor_plan

    bad = _layout(Outlet("X", 2000, 100, served_from="TR-9"))
    styles = [getattr(it, "style", "") for it in floor_plan(bad).items]
    assert styles.count("outlet-problem") == 1
    assert "outlet-problem" not in [
        getattr(it, "style", "") for it in floor_plan(bad, problems=False).items
    ]
