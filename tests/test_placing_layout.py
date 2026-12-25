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
    place,
    positions,
    to_text,
)
from ictdesign.spaces.placing_layout import from_layout
from ictdesign.spaces.racks import Rack, rack_type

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
