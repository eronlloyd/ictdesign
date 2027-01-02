"""A room plan started from a space of a layout, drawn here or read from an IFC model (#1023)."""

import pytest

from ictdesign.geometry.plan import bounding_box
from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, rect
from ictdesign.spaces.placing import (
    PlanError,
    add,
    check,
    drawing,
    from_text,
    guide,
    keep,
    lock,
    place,
    positions,
    remove,
    rename,
    to_text,
    unlock,
)
from ictdesign.spaces.placing_layout import from_layout, next_issue, to_layout
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

from .ifc_room import needs_ifc

# The room is 4 x 3 m, its northwest corner at (6000, 2000) of a larger floor.
ROOM = rect(6000, 2000, 4000, 3000)


def site(*keepouts, outline=ROOM, name="TR 1.01"):
    room = Space("telecommunications-room", name, outline, source_id="ifc:a")
    return Layout(Floor("Level 1", rect(0, 0, 20000, 20000), keepouts=list(keepouts)), [room])


def door(x, y, w, h):
    return from_layout(site(Keepout("D1", rect(x, y, w, h), "door")), "TR 1.01")


def test_the_room_keeps_its_size_and_says_where_it_is():
    start = from_layout(site(), "TR 1.01")
    assert (start.plan.name, start.plan.width_mm, start.plan.depth_mm) == ("TR-1.01", 4000, 3000)
    assert start.origin_mm == (6000, 2000)
    assert start.source_id == "ifc:a"
    assert start.left_out == start.to_verify == ()


def test_what_stands_on_the_floor_is_where_the_model_has_it():
    ks = [Keepout("C1", rect(6000, 2000, 400, 400), "column"),
          Keepout("C2", rect(9100, 4300, 500, 300), "column"),
          Keepout("Shaft", rect(7600, 3400, 800, 200), "shaft")]  # fmt: skip
    start = from_layout(site(*ks), "TR 1.01")
    dx, dy = start.origin_mm
    for name, (x0, y0, x1, y1) in positions(start.plan).items():
        want = next(bounding_box(k.outline) for k in ks if k.name == name)
        assert (x0 + dx, y0 + dy, x1 + dx, y1 + dy) == pytest.approx(want)
    assert len(positions(start.plan)) == 3
    assert check(start.plan) == []


def test_a_column_half_in_the_wall_is_cut_at_the_wall():
    start = from_layout(site(Keepout("C1", rect(5800, 3000, 400, 400), "column")), "TR 1.01")
    assert positions(start.plan)["C1"] == pytest.approx((0, 1000, 200, 1400))


def test_what_only_touches_the_room_is_not_in_it():
    wall = Keepout("W1", rect(5800, 2000, 200, 3000), "wall")
    far = Keepout("C9", rect(12000, 2000, 400, 400), "column")
    start = from_layout(site(wall, far), "TR 1.01")
    assert start.plan.items == () and start.left_out == ()


def test_the_architects_column_cant_be_moved_and_a_rack_on_it_is_a_problem():
    plan = from_layout(site(Keepout("C1", rect(7000, 3000, 400, 400), "column")), "TR 1.01").plan
    with pytest.raises(PlanError, match="C1 is locked"):
        place(plan, "C1", ["left 2 m from west wall"])
    racked = add(plan, "rack R1, generic-2-post-45u, facing south",
                 ["left 1 m from west wall", "rear 1 m from north wall"])  # fmt: skip
    assert [p.message for p in check(racked)] == ["C1 overlaps R1."]


@pytest.mark.parametrize(
    ("at", "wall", "offset", "corner"),
    [
        ((6300, 1850, 900, 150), "north", 300, "west"),
        ((8900, 5000, 900, 150), "south", 200, "east"),
        ((5850, 2100, 150, 900), "west", 100, "north"),
        ((10000, 3900, 150, 900), "east", 200, "south"),
        ((8900, 4990, 900, 200), "south", 200, "east"),  # its frame stands proud of the wall
        ((8900, 4050, 900, 950), "south", 200, "east"),  # drawn open into the room
        ((8900, 5000, 900, 950), "south", 200, "east"),  # drawn open out of the room
    ],
)
def test_a_door_is_in_its_wall(at, wall, offset, corner):
    start = door(*at)
    (d,) = start.plan.doors
    assert (d.wall, d.width_mm, d.offset_mm, d.from_wall) == (wall, 900, offset, corner)
    assert start.to_verify == (
        f"D1 is taken to swing in, with its hinges on the {corner} side.",
    )  # fmt: skip


@pytest.mark.parametrize(
    ("gap_mm", "doors"),
    [(399, 1), (400, 1), (401, 0)],
)
def test_a_door_is_the_rooms_up_to_a_heavy_wall_away(gap_mm, doors):
    assert len(door(8900, 5000 + gap_mm, 900, 100).plan.doors) == doors


def test_a_door_in_a_wall_that_meets_the_rooms_is_not_the_rooms():
    start = door(8000, 5050, 100, 900)
    assert start.plan.doors == () and start.left_out == ()


def test_a_door_in_a_partition_is_named_as_left_out():
    assert door(7000, 3500, 900, 100).left_out == (
        "D1 (door) is not in one of the room's four walls.",
    )


def test_nothing_in_the_room_is_left_out_without_a_word():
    ring = ((6500, 2500), (7500, 2500), (7500, 3500), (7400, 3500), (7400, 2600), (6500, 2600))
    lay = site(Keepout("Duct 4", rect(6000, 3000, 4000, 500), "duct", 2600),
               Keepout("Pit", rect(8000, 3000, 400, 400), "other", -900, -100),
               Keepout("W7", ring, "wall"))  # fmt: skip
    lay.place(Rack(rack_type("generic-2-post-45u"), name="OLD-1"), 8800, 2600)
    start = from_layout(lay, "TR 1.01")
    assert start.plan.items == ()
    assert start.left_out == (
        "Duct 4 (duct) is 2600 mm above the floor.",
        "Pit (other) is below the floor.",
        "W7 (wall) is not one straight wall square to the room.",
        "Racks that stand in the room already: OLD-1.",
    )


def test_names_from_a_model_become_names_a_plan_can_hold():
    long = "M_Concrete-Rectangular-Column:300 x 450mm:3456"
    ks = [Keepout(long, rect(6000 + 1000 * n, 2000, 300, 450), "column") for n in range(3)]
    ks.append(Keepout("柱", rect(9500, 4000, 300, 300), "column"))
    plan = from_layout(site(*ks), "TR 1.01").plan
    names = [i.name for i in plan.items]
    assert len(set(names)) == 4 and names[1] == names[0] + "-2" and names[3] == "Unnamed"
    assert from_text(to_text(plan)) == plan


def test_a_round_column_takes_the_square_around_it():
    octagon = ((7100, 3000), (7300, 3000), (7400, 3100), (7400, 3300), (7300, 3400), (7100, 3400),
               (7000, 3300), (7000, 3100))  # fmt: skip
    plan = from_layout(site(Keepout("C1", octagon, "column")), "TR 1.01").plan
    assert positions(plan)["C1"] == pytest.approx((1000, 1000, 1400, 1400))


@pytest.mark.parametrize(
    "outline",
    [
        ((6000, 2000), (10000, 2000), (10000, 5000), (8000, 5000), (8000, 4000), (6000, 4000)),
        ((6000, 2000), (10000, 2010), (9990, 5010), (5990, 5000)),
    ],
    ids=["an L", "a little turned"],
)
def test_a_room_that_isnt_a_square_rectangle_is_refused(outline):
    with pytest.raises(PlanError, match="not a rectangle square to the building"):
        from_layout(site(outline=outline), "TR 1.01")


def test_a_rooms_corners_may_be_off_by_the_noise_of_a_model():
    noisy = tuple((x + 1e-7, y - 1e-7) for x, y in ROOM)
    plan = from_layout(site(outline=noisy), "TR 1.01").plan
    assert (plan.width_mm, plan.depth_mm) == (4000, 3000)


def test_an_unknown_or_repeated_name_lists_the_choices():
    lay = site()
    with pytest.raises(PlanError, match=r"no space “TR 2” in the layout; it has TR 1\.01"):
        from_layout(lay, "TR 2")
    lay.spaces.append(Space("other", "TR 1.01", rect(0, 0, 2000, 2000), source_id="ifc:b"))
    with pytest.raises(PlanError, match=r"2 spaces named “TR 1\.01”.*ifc:a, ifc:b"):
        from_layout(lay, "TR 1.01")
    assert from_layout(lay, "ifc:b").plan.width_mm == 2000


def test_the_layout_isnt_changed_and_the_plan_draws():
    lay = site(Keepout("C1", rect(7000, 3000, 400, 400), "column"))
    before = repr(lay)
    start = from_layout(lay, "TR 1.01")
    assert repr(lay) == before and start.plan.revision == 1
    assert drawing(start.plan).items


@needs_ifc
def test_a_room_from_an_ifc_file(tmp_path):
    """Written with plain IfcOpenShell: a 6 x 4 m room, a column in it and a door in its south
    wall. IFC has y to the north."""
    import ifcopenshell
    import ifcopenshell.api as api
    import numpy as np

    from ictdesign.ifc.site import site_from_ifc

    f = ifcopenshell.file(schema="IFC4X3_ADD2")
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Office")
    api.run("unit.assign_unit", f)  # millimeters
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)  # fmt: skip
    level = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Level 2")
    api.run("aggregate.assign_object", f, products=[level], relating_object=project)

    def box(cls, name, x, y, w, d, h):
        e = api.run("root.create_entity", f, ifc_class=cls, name=name)
        m = np.identity(4)
        m[:3, 3] = (x, y, 0)
        api.run("geometry.edit_object_placement", f, product=e, matrix=m)
        pts = [
            f.create_entity("IfcCartesianPoint", p)
            for p in ((0.0, 0.0), (w * 1.0, 0.0), (w * 1.0, d * 1.0), (0.0, d * 1.0))
        ]
        profile = f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None,
                                  f.create_entity("IfcPolyline", pts + pts[:1]))  # fmt: skip
        rep = api.run("geometry.add_profile_representation", f, context=body, profile=profile,
                      depth=h)  # fmt: skip
        api.run("geometry.assign_representation", f, product=e, representation=rep)
        return e

    room = box("IfcSpace", "101", 0, 0, 6000, 4000, 3.0)
    api.run("aggregate.assign_object", f, products=[room], relating_object=level)
    fixed = [
        box("IfcColumn", "C2", 2.8, 1.8, 400, 400, 3.0),
        box("IfcDoor", "D101", 0.3, -0.15, 1000, 150, 2.1),
    ]
    api.run("spatial.assign_container", f, products=fixed, relating_structure=level)
    path = tmp_path / "office.ifc"
    f.write(str(path))

    start = from_layout(site_from_ifc(path), "101")
    assert to_text(start.plan).splitlines()[:2] == [
        "room 101, 6000 mm x 4000 mm",
        "door D101, south wall, 1000 mm, 300 mm from west wall, swings in, hinge west",
    ]
    assert positions(start.plan) == {"C2": pytest.approx((2800, 1800, 3200, 2200))}
    assert start.source_id == f"ifc:{room.GlobalId}"
    plan = add(start.plan, f"rack R1, {POST}, facing south",
               ["left 200 mm from C2 right", "front aligned with C2 front"])  # fmt: skip
    done = to_layout(plan, start, site_from_ifc(path)).layout
    assert where(done)["R1"][0] - done.spaces[0].outline[0][0] == pytest.approx(3400)
    # The next issue: the column moves 500 mm east.
    m = np.identity(4)
    m[:3, 3] = (3.3, 1.8, 0)
    api.run("geometry.edit_object_placement", f, product=fixed[0], matrix=m)
    f.write(str(path))
    issue = next_issue(plan, start, site_from_ifc(path))
    assert positions(issue.plan)["R1"][0] == pytest.approx(3900)


# --- back to the layout, and on to its next issue (#1023) ---------------------------------------

POST = "generic-2-post-45u"
C2 = Keepout("C2", rect(6000, 2000, 400, 400), "column", source_id="ifc:c2")
D1 = Keepout("D1", rect(8900, 5000, 900, 150), "door", source_id="ifc:d1")


def planned(*keepouts, clearance=""):
    """A room with a column and a door, and racks R1 (beside the column) and R2 (beside R1)."""
    lay = site(*(keepouts or (C2, D1)))
    start = from_layout(lay, "TR 1.01")
    asks = f", clearance {clearance}" if clearance else ""
    plan = add(start.plan, f"rack R1, {POST}, facing south{asks}",
               ["left 100 mm from C2 right", "rear 600 mm from north wall"])  # fmt: skip
    plan = add(plan, f"rack R2, {POST}, facing south",
               ["left 150 mm from R1 right", "front aligned with R1 front"])  # fmt: skip
    return lay, start, plan


def where(layout):
    return {p.rack.name: (p.x_mm, p.y_mm) for p in layout.racks}


def test_racks_stand_in_the_building_where_the_plan_has_them():
    lay, start, plan = planned(clearance="front 36 in, rear 24 in")
    before = repr(lay)
    done = to_layout(plan, start, lay)
    assert where(done.layout) == {"R1": (6500, 2600), "R2": (7170, 2600)}  # R1 is 520 mm wide
    r1 = done.layout.racks[0]
    assert r1.space is done.layout.spaces[0] and r1.clearance.front_mm == pytest.approx(914.4)
    assert (done.new, done.kept, done.taken_out, done.left_out) == (("R1", "R2"), (), (), ())
    assert repr(lay) == before
    # The column and the door are the building's: there is still one of each.
    assert done.layout.floor.keepouts == lay.floor.keepouts


def test_handing_over_again_moves_what_is_there_and_keeps_its_devices():
    lay, start, plan = planned()
    first = to_layout(plan, start, lay).layout
    first.racks[0].rack.devices.append(Device(device_type("patch-panel-24-1u"), 42, name="PP-A"))
    first.racks[0].status = "active"
    plan = remove(place(plan, "R1", ["left 300 mm from C2 right"]), "R2")
    plan = add(plan, f"rack R3, {POST}, facing north", ["right 1 m from east wall",
                                                       "rear 1 m from south wall"])  # fmt: skip
    again = to_layout(plan, start, first)
    assert (again.new, again.kept, again.taken_out) == (("R3",), ("R1",), ("R2",))
    r1, r3 = again.layout.racks
    assert (r1.x_mm, r1.status, r1.rack.devices[0].name) == (6700, "active", "PP-A")
    assert r3.facing == "north"
    assert to_layout(plan, start, again.layout).layout == again.layout


def test_racks_given_are_the_ones_placed():
    lay, start, plan = planned()
    full = Rack(rack_type(POST), [Device(device_type("patch-panel-24-1u"), 42, name="PP-A")], "R1")
    extra = Rack(rack_type(POST), name="R9")
    done = to_layout(plan, start, lay, racks=[full, extra])
    assert done.layout.racks[0].rack is full and done.layout.racks[1].rack.devices == []
    assert done.left_out == ("R9 is not a rack in the plan.",)
    other = Rack(rack_type("generic-cabinet-42u-600x1070"), name="R1")
    with pytest.raises(PlanError, match="R1 is a generic-2-post-45u in the plan"):
        to_layout(plan, start, lay, racks=[other])


def test_a_panel_brings_its_working_space_and_a_box_its_height():
    lay, start, plan = planned()
    plan = add(plan, "panel LP-1, 500 mm x 150 mm, facing west",
               ["rear 0 in from east wall", "center 1500 mm from north wall"])  # fmt: skip
    plan = add(plan, "box UPS, 600 mm x 800 mm, facing south, clearance front 900 mm",
               ["left 0 in from west wall", "front 0 in from south wall"])  # fmt: skip
    done = to_layout(plan, start, lay, heights_mm={"UPS": 1200})
    found = {k.name: k for k in done.layout.floor.keepouts if k not in lay.floor.keepouts}
    assert {n: k.kind for n, k in found.items()} == {
        "LP-1": "electrical",
        "LP-1 working space": "working-space",
        "UPS": "equipment",
    }
    assert bounding_box(found["LP-1"].outline) == (9850, 3250, 10000, 3750)
    x0, _, x1, _ = bounding_box(found["LP-1 working space"].outline)
    assert x1 == 9850 and x1 - x0 == pytest.approx(900, abs=20)  # 110.26(A)(1): 3 ft
    assert found["UPS"].z_max_mm == 1200
    assert done.to_verify == (
        "LP-1 has no height in the plan and is taken to reach the ceiling.",)  # fmt: skip
    assert done.left_out == ("UPS's clearance, front 900 mm, is checked in the plan only.",)
    # Once more: the same things, not twice.
    assert to_layout(plan, start, done.layout, heights_mm={"UPS": 1200}).layout == done.layout


def test_the_buildings_own_things_stay_whatever_the_plan_says():
    lay, start, plan = planned()
    plan = place(unlock(plan, "C2"), "C2", ["left 1 m from west wall"])
    done = to_layout(plan, start, lay)
    assert done.left_out == (
        "C2 is elsewhere in the plan. It is the building's, so it stays where it was.",
    )
    assert done.layout.floor.keepouts == lay.floor.keepouts


def test_a_room_that_is_elsewhere_now_is_refused():
    _, start, plan = planned()
    with pytest.raises(PlanError, match="next_issue first"):
        to_layout(plan, start, site(C2, D1, outline=rect(6000, 2000, 4500, 3000)))


def test_what_a_plan_placed_is_not_taken_for_the_buildings():
    lay, start, plan = planned()
    plan = add(plan, "panel LP-1, 500 mm x 150 mm, facing west",
               ["rear 0 in from east wall", "center 1500 mm from north wall"])  # fmt: skip
    again = from_layout(to_layout(plan, start, lay).layout, "TR 1.01")
    assert again.plan == start.plan
    assert again.left_out == (
        "Placed from a room plan already: R1, R2, LP-1. Go on with that plan to change them.",
    )


def test_the_next_issue_takes_along_what_was_placed_from_a_column():
    _, start, plan = planned()
    moved = Keepout("C2", rect(6300, 2000, 400, 400), "column", source_id="ifc:c2")
    issue = next_issue(plan, start, site(moved, D1))
    assert [c.message for c in issue.comparison.changes if c.kind == "moved"] == [
        "C2 moves 11 13/16 in east.",
        "R1 moves 11 13/16 in east, following C2.",
        "R2 moves 11 13/16 in east, following R1.",
    ]
    assert issue.fits and issue.plan.revision == plan.revision + 1
    assert where(to_layout(issue.plan, issue.start, site(moved, D1)).layout)["R1"] == (6800, 2600)
    with pytest.raises(PlanError, match="C2 is locked"):
        place(issue.plan, "C2", ["left 0 in from west wall"])


def test_a_new_column_under_a_rack_no_longer_fits():
    _, start, plan = planned()
    new = Keepout("C3", rect(7300, 2700, 400, 400), "column", source_id="ifc:c3")
    issue = next_issue(plan, start, site(C2, new, D1))
    assert not issue.fits
    assert [p.message for p in issue.comparison.new] == ["C3 overlaps R2."]


def test_a_column_taken_out_leaves_what_stood_by_it_where_it_was():
    _, start, plan = planned()
    plan = keep(plan, "R1 left 50 mm from C2 right")
    issue = next_issue(plan, start, site(D1))
    was, now = positions(plan), positions(issue.plan)
    assert now == {n: pytest.approx(b) for n, b in was.items() if n != "C2"}
    assert issue.plan.rules == () and "C2" not in to_text(issue.plan)


def test_a_column_renamed_or_exported_with_another_id_is_the_same_column():
    _, start, plan = planned()
    named = Keepout("K-7", C2.outline, "column", source_id="ifc:c2")
    issue = next_issue(plan, start, site(named, D1))
    assert str(issue.plan.item("R1").at[0]) == "left 100 mm from K-7 right"
    fresh = Keepout("C2", C2.outline, "column", source_id="ifc:new")
    assert next_issue(plan, start, site(fresh, D1)).comparison.changes == ()


def test_a_new_thing_with_a_name_the_plan_uses_gets_another():
    _, start, plan = planned()
    plan = rename(plan, "R2", "C5")
    new = Keepout("C5", rect(9000, 4000, 300, 300), "column", source_id="ifc:c5")
    issue = next_issue(plan, start, site(C2, new, D1))
    assert issue.plan.item("C5").kind == "rack" and issue.plan.item("C5-2").kind == "box"
    assert issue.notes == ("C5-2 is C5 in the building's model. The plan has a C5 of its own.",)
    # And the issue after that one still knows it by its id.
    assert next_issue(issue.plan, issue.start, site(C2, new, D1)).comparison.changes == ()


def test_walls_that_moved_take_the_plan_along_and_a_doors_swing_stays_corrected():
    _, start, plan = planned()
    corrected = from_text(to_text(plan).replace("swings in, hinge east", "swings out, hinge west"))
    bigger = rect(5700, 2000, 4300, 3000)
    issue = next_issue(corrected, start, site(D1, outline=bigger))
    (d,) = issue.plan.doors
    assert (d.swing, d.hinge, d.offset_mm) == ("out", "west", 200)
    assert issue.notes == ("The room's northwest corner is 11 13/16 in west of where it was in the "
                           "building, and the plan goes with it.",)  # fmt: skip
    assert issue.comparison.changes[0].message == "The room becomes 14 ft 1 5/16 in by 118 1/8 in."


def test_your_own_guides_locks_and_ratings_come_along():
    _, start, plan = planned()
    plan = lock(guide(plan, "G1, 1 m from C2 right"), "R1", "it is bolted down")
    wider = Keepout("C2", rect(6000, 2000, 500, 400), "column", source_id="ifc:c2")
    after = next_issue(plan, start, site(wider, D1)).plan
    assert [k.name for k in after.locks] == ["C2", "R1"]
    assert str(after.guides[0]) == "1000 mm from C2 right"


def test_the_plan_says_which_door_changed():
    _, start, plan = planned()
    other = Keepout("D2", rect(6300, 1850, 900, 150), "door", source_id="ifc:d2")
    narrower = Keepout("D1", rect(8900, 5000, 800, 150), "door", source_id="ifc:d1")
    changes = next_issue(plan, start, site(C2, narrower, other)).comparison.changes
    assert [c.message for c in changes] == [
        "Door D1 is now south wall, 800 mm, 300 mm from east wall, swings in, hinge east. It was "
        "south wall, 900 mm, 200 mm from east wall, swings in, hinge east.",
        "Door D2 is added: north wall, 900 mm, 300 mm from west wall, swings in, hinge west.",
    ]  # fmt: skip
    gone = next_issue(plan, start, site(C2)).comparison.changes
    assert [c.message for c in gone] == ["Door D1 is removed."]
