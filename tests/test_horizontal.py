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
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type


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
    assert text[0].startswith("Id,Tag,Space,Served from") and len(text) == 5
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


def test_an_outlets_tag_moves_off_the_next_ones():
    from ictdesign.spaces.floor import floor_plan

    layout = _layout(Outlet("A-1", 2000, 500), Outlet("A-2", 2100, 500), Outlet("A-3", 5000, 500))
    at = {t.text: t.anchor for t in floor_plan(layout).items
          if getattr(t, "style", "") == "outlet-label"}  # fmt: skip
    assert at == {"A-1": "start", "A-2": "end", "A-3": "start"}


def test_floor_plan_rings_outlets_with_problems():
    from ictdesign.spaces.floor import floor_plan

    bad = _layout(Outlet("X", 2000, 100, served_from="TR-9"))
    styles = [getattr(it, "style", "") for it in floor_plan(bad).items]
    assert styles.count("outlet-problem") == 1
    assert "outlet-problem" not in [
        getattr(it, "style", "") for it in floor_plan(bad, problems=False).items
    ]


# --- step 3: links, consolidation points, MUTOAs and equipment outlets -----------------------


def _office(*outlets: Outlet, cps=()) -> Layout:
    tr = Space("telecommunications-room", "TR-2", rect(20000, 0, 4000, 4000))
    wa = Space("work-area", "Open office", rect(0, 4000, 24000, 8000))
    lay = Layout(Floor("Level 2", rect(0, 0, 24000, 12000)), spaces=[tr, wa],
                 outlets=list(outlets))  # fmt: skip
    lay.consolidation_points += list(cps)
    return lay


def test_link_rules_have_a_source():
    from ictdesign.cabling.horizontal import link_rules

    r = link_rules()
    assert (r.max_permanent_link_m, r.cp_min_from_room_m) == (90, 15)
    assert (r.cp_max_work_areas, r.mutoa_max_work_areas) == (12, 12)
    assert "568.1" in r.source
    with pytest.raises(HorizontalError, match="commercial"):
        link_rules("ship")


def test_a_link_by_hand():
    # outlet at (2000, 10000), 457 mm up; the TR's middle at (22000, 2000) at the 3000 mm
    # ceiling: 20 m + 8 m across, 2.543 m up, 3 m + 0.3 m slack
    from ictdesign.cabling.horizontal import links

    lay = _office(Outlet("2-001", 2000, 10000, served_from="TR-2",
                         jacks=(Jack(link="2TR.A01-35:01"), Jack())))  # fmt: skip
    [lk] = links(lay)
    assert (lk.outlet, lk.jack, lk.panel_port, lk.media) == ("2-001", 1, "2TR.A01-35:01", "cat6a")
    assert (lk.horizontal_m, lk.vertical_m, lk.slack_m, lk.length_m) == (28.0, 2.543, 3.3, 33.843)
    assert lk.points_mm[0] == (2000, 10000, 457.0)
    assert lk.points_mm[1] == (2000, 10000, 3000.0)
    assert lk.points_mm[-1] == (22000, 2000, 3000.0)


def test_a_link_ends_at_the_top_of_its_rack():
    from ictdesign.cabling.horizontal import links

    lay = _office(Outlet("2-001", 2000, 10000, jacks=(Jack(link="2TR.A01-35:01"),)))
    lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 21000, 1000)
    [lk] = links(lay)
    top = lk.points_mm[-1][2]
    assert 1900 < top < 2200  # a 42U cabinet
    assert lk.vertical_m == round((3000 - 457 + 3000 - top) / 1000, 3)


def test_a_link_with_no_far_end_has_no_length():
    from ictdesign.cabling.horizontal import cable_schedule, links

    lay = _office(Outlet("2-001", 2000, 10000, jacks=(Jack(link="2TR.A01-35:01"),)))
    [lk] = links(lay)
    assert lk.points_mm == () and lk.length_m is None
    assert cable_schedule(lay)[0][-1] == "unknown"


def test_links_through_a_consolidation_point():
    from ictdesign.cabling.horizontal import ConsolidationPoint, links

    cp = ConsolidationPoint("CP-1", 6000, 6000)
    jacks = (Jack(link="2TR.A01-35:01", cp="CP-1"), Jack())
    lay = _office(Outlet("2-001", 2000, 10000, served_from="TR-2", jacks=jacks), cps=[cp])
    [lk] = links(lay)
    # 4 + 4 m to the CP, then 16 + 4 m to the room: 28 m, the same square distance
    assert lk.horizontal_m == 28.0 and lk.cp == "CP-1"
    assert (6000, 6000, 3000.0) in lk.points_mm
    assert check(lay) == []


def test_long_links_are_flagged():
    far = Outlet("2-099", 0, 12000, served_from="TR-2", jacks=(Jack(link="2TR.A01-35:01"),))
    lay = _office(far)
    lay.floor.outline = rect(0, 0, 100000, 12000)
    lay.outlets[0].x_mm = -60000  # off the floor too, but far enough to be over 90 m
    found = [p for p in check(lay) if p.kind == "length"]
    assert len(found) == 1 and "a permanent link may be 90 m" in found[0].message


def test_consolidation_point_rules():
    from ictdesign.cabling.horizontal import ConsolidationPoint

    near = ConsolidationPoint("CP-1", 18000, 4000, served_from="TR-2")  # 6 m from the TR's middle
    lay = _office(Outlet("2-001", 2000, 10000, served_from="TR-2",
                         jacks=(Jack(link="2TR.A01-35:01", cp="CP-1"), Jack(cp="CP-9"))),
                  cps=[near])  # fmt: skip
    msgs = [p.message for p in check(lay) if p.kind == "cp"]
    assert "Outlet 2-001 names a consolidation point, CP-9, that isn't in the layout." in msgs
    assert any("CP-1 is about 6 m from its room" in m for m in msgs)
    with pytest.raises(HorizontalError):
        ConsolidationPoint("", 0, 0)
    with pytest.raises(HorizontalError):
        ConsolidationPoint("CP", 0, 0, ports=0)


def test_a_consolidation_point_serves_at_most_twelve_work_areas():
    from ictdesign.cabling.horizontal import ConsolidationPoint

    tr = Space("telecommunications-room", "TR-2", rect(90000, 0, 4000, 4000))
    areas = [Space("work-area", f"WA {i}", rect(i * 6000, 6000, 6000, 6000)) for i in range(13)]
    lay = Layout(Floor("L2", rect(0, 0, 100000, 12000)), spaces=[tr, *areas])
    lay.consolidation_points.append(ConsolidationPoint("CP-1", 40000, 3000, served_from="TR-2"))
    for i in range(13):
        lay.outlets.append(Outlet(f"O{i}", i * 6000 + 3000, 9000, jacks=(Jack(cp="CP-1"), Jack())))
    assert [p.message for p in check(lay) if p.kind == "cp"] == [
        "Consolidation point CP-1 serves 13 work areas; at most 12."
    ]


def test_mutoa_rules():
    ok = Outlet("M1", 2000, 6000, faceplate="12-port-mutoa", work_areas=12,
                jacks=tuple(Jack() for _ in range(12)))  # fmt: skip
    many = Outlet("M2", 3000, 6000, faceplate="12-port-mutoa", work_areas=13)
    plain = Outlet("P1", 4000, 6000, work_areas=2)
    msgs = [p.message for p in check(_office(ok, many, plain)) if p.kind == "mutoa"]
    assert msgs == [
        "MUTOA M2 serves 13 work areas; at most 12.",
        "Outlet P1 serves 2 work areas: only a MUTOA serves more than one.",
    ]
    assert faceplate("12-port-mutoa").mutoa and not faceplate("2-port-wall").mutoa
    with pytest.raises(HorizontalError):
        Outlet("X", 0, 0, work_areas=0)


def test_an_equipment_outlet_in_an_eda():
    eo = Outlet("EO-AJ05", 5000, 5000, faceplate="24-port-eo", served_from="HDA",
                jacks=(Jack(link="1DC.AD02-35:01"),))  # fmt: skip
    hda = Space("hda", "HDA", rect(0, 0, 3000, 3000))
    eda = Space("eda", "EDA", rect(3000, 0, 7000, 10000))
    lay = Layout(Floor("Hall", rect(0, 0, 10000, 10000)), spaces=[hda, eda], outlets=[eo])
    assert eo.mounting == "rack" and eo.center_height_mm == 1500.0
    assert check(lay) == []


def test_cable_schedule_csv_and_table():
    from ictdesign.cabling.horizontal import (
        CABLE_SCHEDULE_HEADER,
        cable_schedule,
        cable_schedule_csv,
        cable_schedule_table,
    )

    lay = _office(
        Outlet("2-002", 4000, 10000, served_from="TR-2", jacks=(Jack(link="2TR.A01-35:02"),)),
        Outlet("2-001", 2000, 10000, served_from="TR-2", jacks=(Jack(link="2TR.A01-35:01"),)),
    )
    rows = cable_schedule(lay)
    assert [r[0] for r in rows] == ["2TR.A01-35:01", "2TR.A01-35:02"]
    assert rows[0] == ("2TR.A01-35:01", "2-001", 1, "cat6a", "", "28.0", "2.5", "3.3", "33.8",
                       "estimated")  # fmt: skip
    assert all(len(r) == len(CABLE_SCHEDULE_HEADER) for r in rows)
    assert cable_schedule_csv(lay).splitlines()[0].startswith("Id,Cable,Outlet,Jack")
    t = cable_schedule_table(lay)
    assert t.rows[0][-1] == "33.8 m" and "estimates" in t.notes[0] and t.draw(0, 0)


def test_floor_plan_draws_consolidation_points():
    from ictdesign.cabling.horizontal import ConsolidationPoint
    from ictdesign.spaces.floor import floor_plan

    lay = _office(cps=[ConsolidationPoint("CP-1", 6000, 6000)])
    texts = [getattr(it, "text", "") for it in floor_plan(lay).items]
    assert "CP" in texts and "CP-1" in texts


def test_floor_plan_draws_link_paths_on_request():
    from ictdesign.spaces.floor import floor_plan

    lay = _office(Outlet("2-001", 2000, 10000, served_from="TR-2",
                         jacks=(Jack(link="2TR.A01-35:01"), Jack())))  # fmt: skip
    assert "link" not in [getattr(it, "style", "") for it in floor_plan(lay).items]
    drawn = [it for it in floor_plan(lay, links=True).items if getattr(it, "style", "") == "link"]
    assert len(drawn) == 1 and drawn[0].points[0] == (2000, 10000)
    assert "about 33.843 m" in drawn[0].title


def _racked(link, *, devices=("patch-panel-48-2u",)):
    """A room with rack A01, a two-unit panel at units 40 and 41, and one outlet linked to it."""
    lay = Layout(Floor("Level 1", rect(0, 0, 10000, 10000)))
    tr = Space("telecommunications-room", "TR-1", rect(0, 0, 3000, 3000))
    office = Space("work-area", "Office", rect(3000, 0, 7000, 10000), served_by=tr)
    lay.spaces += [tr, office]
    r = Rack(rack_type("generic-4-post-42u"), name="A01")
    for position, slug in zip((40, 38), devices, strict=False):
        r.devices.append(Device(device_type(slug), position, name=slug))
    lay.place(r, 1000, 1000, space=tr)
    jacks = (Jack(link=link), Jack())
    lay.outlets.append(Outlet("S1", 5000, 5000, served_from="TR-1", jacks=jacks))
    return lay


@pytest.mark.parametrize(
    ("link", "said"),
    [
        ("1TR.A01-41:48", None),
        ("1TR.Z99-41:01", "Rack Z99, where the cables of outlet S1 end, isn't in TR-1."),
        ("1TR.A01-40:01", "is inside patch-panel-48-2u: a panel is named by its top unit, 41."),
        ("1TR.A01-41:77", "Outlet S1 is cabled to 1TR.A01-41:77, but patch-panel-48-2u has 48 "),
        ("1TR.A01-38:01", "holds switch-48-poe-1u, not a patch panel."),
        ("1TR.A01-12:01", "A01 unit 12, where the cables of outlet S1 end, holds no patch panel."),
    ],
)
def test_a_link_ends_on_a_port_that_exists(link, said):
    found = check(_racked(link, devices=("patch-panel-48-2u", "switch-48-poe-1u")))
    if said is None:
        assert found == []
    else:
        (p,) = found
        assert p.kind == "link"
        assert said in p.message


def test_links_wait_for_the_racks_to_be_drawn():
    lay = _racked("1TR.A01-41:01", devices=())
    assert check(lay) == []  # an empty rack
    lay.racks.clear()
    assert check(lay) == []  # a room with no rack
