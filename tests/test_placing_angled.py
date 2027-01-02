"""Room plans of rooms that stand at an angle to their building (#1023)."""

from dataclasses import replace

import pytest

from ictdesign.ifc.guid import global_id
from ictdesign.pathways.firestop import RatedBarrier
from ictdesign.spaces.floor import (
    Floor,
    Grid,
    Keepout,
    Layout,
    LayoutError,
    PlacedRack,
    Space,
    rect,
)
from ictdesign.spaces.floor_move import moved
from ictdesign.spaces.floor_turn import square_turn, turned, turned_point
from ictdesign.spaces.placing import PlanError, add, check, positions, to_text
from ictdesign.spaces.placing_layout import from_layout, next_issue, to_layout
from ictdesign.spaces.racks import Device, Rack, device_type, rack_type

from .ifc_room import needs_ifc

ROOM = rect(6000, 2000, 4000, 3000)
RACK = "rack R1, generic-2-post-45u, facing south"
AT = ["left 6 in from C1 right", "rear 24 in from north wall"]


def square(c1=6000, **floor):
    """The room in a building that is square to it."""
    things = [Keepout("C1", rect(c1, 2000, 400, 400), "column", source_id="ifc:" + global_id("c1")),
              Keepout("D1", rect(8900, 5000, 900, 150), "door", source_id="ifc:" + global_id("d1")),
              Keepout("Duct", rect(6000, 3000, 4000, 400), "duct", 2600)]  # fmt: skip
    lay = Layout(Floor("Level 1", rect(0, 0, 12000, 9000), keepouts=things, **floor),
                 [Space("telecommunications-room", "TR 1", ROOM,
                        source_id="ifc:" + global_id("room"))])  # fmt: skip
    lay.barriers.append(RatedBarrier("W1", ((6000, 1950), (10000, 1950)), 1.0))
    return lay


def at_angle(deg, **kw):
    """The same building as an architect drew it at an angle."""
    lay, _ = turned(square(**kw), deg)
    lay.turned_deg = 0.0
    return lay


@pytest.mark.parametrize("deg", [30, -12.345678, 44.9, 0.5])
def test_the_plan_is_that_of_the_room_drawn_square(deg):
    start, want = from_layout(at_angle(deg), "TR 1"), from_layout(square(), "TR 1")
    assert to_text(start.plan) == to_text(want.plan)
    assert "1 h" in to_text(start.plan)
    assert start.turned_deg == pytest.approx(-deg, abs=0.005)
    assert (start.left_out, start.to_verify[1:]) == (want.left_out, want.to_verify)
    side = "east" if deg > 0 else "west"
    by = f"{abs(start.turned_deg):g} degrees {side}"
    assert start.to_verify[0] == f"The plan's north is {by} of the building's."
    assert start.in_building((0, 0)) == pytest.approx(turned_point((6000, 2000), deg), abs=0.3)
    assert want.in_building((1, 2)) == (6001, 2002)


def test_past_45_degrees_another_wall_is_the_north_one():
    start = from_layout(at_angle(60), "TR 1")
    assert start.turned_deg == 30
    assert (start.plan.width_mm, start.plan.depth_mm) == pytest.approx((3000, 4000), abs=0.01)


def test_a_room_with_a_square_corner_is_left_as_it_is():
    cut = ((0, 0), (4000, 0), (4000, 3000), (2000, 3000), (0, 1500))
    assert square_turn(cut) == 0
    lay = Layout(Floor("Level 1", rect(0, 0, 9000, 9000)), [Space("other", "A", cut)])
    assert from_layout(lay, "A").turned_deg == 0


def test_racks_go_back_to_the_building_turned():
    lay = at_angle(30)
    start = from_layout(lay, "TR 1")
    plan = add(start.plan, RACK, AT)
    placed = to_layout(plan, start, lay)
    assert lay.turned_deg == 0 and not lay.racks
    assert placed.layout.turned_deg == -30 and placed.new == ("R1",)
    (rack,) = placed.layout.racks
    box = positions(plan)["R1"]
    assert start.in_building(box[:2]) == pytest.approx(
        turned_point((rack.x_mm, rack.y_mm), 30), abs=0.01)  # fmt: skip
    want = to_layout(add(from_layout(square(), "TR 1").plan, RACK, AT),
                     from_layout(square(), "TR 1"), square()).layout.racks[0]  # fmt: skip
    assert (rack.x_mm, rack.y_mm) == pytest.approx((want.x_mm, want.y_mm), abs=0.01)
    assert {p.kind for p in placed.layout.check()} <= {"derived-height"}


def test_handing_it_over_again_keeps_the_devices():
    lay = at_angle(30)
    start = from_layout(lay, "TR 1")
    plan = add(start.plan, RACK, AT)
    fitted = Rack(rack_type("generic-2-post-45u"), name="R1")
    fitted.devices.append(Device(device_type("patch-panel-24-1u"), 45, name="PP-1"))
    once = to_layout(plan, start, lay, racks=[fitted]).layout
    again = to_layout(plan, start, once)
    assert again.kept == ("R1",) and not again.new
    assert again.layout.racks[0].rack.devices[0].name == "PP-1"
    assert again.layout.turned_deg == -30
    assert from_layout(once, "TR 1").turned_deg == -30


def test_what_cannot_be_turned_is_said_or_refused():
    lay = at_angle(30)
    lay.floor.grids = (Grid("Floor tiles"),)
    start = from_layout(lay, "TR 1")
    assert "Floor tiles stand at an angle to the room." in start.left_out
    assert start.plan.tiles is None
    assert "Floor tiles can't stand at an angle." in to_layout(start.plan, start, lay).left_out
    lay.racks.append(PlacedRack(Rack(rack_type("generic-2-post-45u"), name="A1"), 500, 500))
    with pytest.raises(PlanError, match=r"TR 1 stands at an angle to the building.*holds A1"):
        to_layout(start.plan, start, lay)
    lay.racks[0] = replace(lay.racks[0], source_id="ifc:rack")
    assert "A1 can't stand at an angle." in to_layout(start.plan, start, lay).left_out


def test_a_column_square_to_the_building_is_taken_as_the_box_around_it():
    lay = at_angle(45)
    x, y = turned_point((8000, 3500), 45)
    lay.floor.keepouts.append(Keepout("C9", rect(x - 200, y - 200, 400, 400), "column"))
    start = from_layout(lay, "TR 1")
    x0, y0, x1, y1 = positions(start.plan)["C9"]
    assert (x1 - x0, y1 - y0) == pytest.approx((565.7, 565.7), abs=0.11)
    assert start.to_verify[-1].startswith("C9 stands at an angle to the room")


def test_the_next_issue_turned_further():
    lay = at_angle(30)
    start = from_layout(lay, "TR 1")
    plan = add(start.plan, RACK, AT)
    same = next_issue(plan, start, at_angle(30))
    assert same.notes == () and same.fits and not same.comparison.changes
    # past 45 degrees the walls keep their names
    further = next_issue(plan, start, at_angle(50))
    assert further.start.turned_deg == -50
    assert positions(further.plan)["R1"] == pytest.approx(positions(plan)["R1"], abs=0.01)
    assert further.notes[0].startswith("The room is turned 20 degrees clockwise in the building")
    column = next_issue(plan, start, at_angle(30, c1=6300))
    assert positions(column.plan)["R1"][0] == pytest.approx(
        positions(plan)["R1"][0] + 300, abs=0.01
    )
    assert to_layout(column.plan, column.start, at_angle(30, c1=6300)).new == ("R1",)
    with pytest.raises(PlanError, match="is not where the plan has it"):
        to_layout(plan, start, at_angle(50))


def test_a_turned_floor_is_not_moved_with_its_building():
    there, _ = turned(square(), 10)
    with pytest.raises(LayoutError, match="next_issue"):
        moved(there, (100, 0))


@needs_ifc
def test_the_ifc_has_the_rack_at_the_angle_of_the_building(tmp_path):
    import ifcopenshell.util.placement as up

    from ictdesign.ifc.beside import write_ifc_beside
    from ictdesign.ifc.site import site_from_ifc
    from ictdesign.ifc.write import to_ifc

    theirs = tmp_path / "building.ifc"
    to_ifc(at_angle(30)).write(str(theirs))
    lay = site_from_ifc(theirs, space="TR 1")
    start = from_layout(lay, "TR 1")
    assert start.turned_deg == -30
    plan = add(start.plan, RACK, ["left 6 in from west wall", "rear 24 in from north wall"])
    assert check(plan) == []
    out = tmp_path / "racks.ifc"
    write_ifc_beside(to_layout(plan, start, lay).layout, out, theirs)
    import ifcopenshell

    rack = next(e for e in ifcopenshell.open(str(out)).by_type("IfcFurniture") if e.Name == "R1")
    m = up.get_local_placement(rack.ObjectPlacement)
    x0, y0, x1, y1 = positions(plan)["R1"]
    corners = [start.in_building(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    assert any(m[:2, 3] == pytest.approx((x, -y), abs=0.01) for x, y in corners)
    assert abs(m[0, 0]) == pytest.approx(3**0.5 / 2, abs=1e-6)
    # read back beside the building, the rack stands in the room
    there = site_from_ifc(out, racks=True)
    (rack,) = there.racks
    cx, cy = start.in_building(((x0 + x1) / 2, (y0 + y1) / 2))
    bx0, by0, bx1, by1 = rack.box_mm
    assert ((bx0 + bx1) / 2, (by0 + by1) / 2) == pytest.approx((cx, cy), abs=1)
