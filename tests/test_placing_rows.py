"""The rows of a room plan, and the system each item belongs to."""

import doctest
import re

import pytest

from ictdesign.draw import to_svg
from ictdesign.spaces import placing, placing_rows

ROOM = """room TR-1, 30 ft x 20 ft
rack R2, generic-2-post-45u, facing {facing}
  left 6 in from R1 right
  front aligned with R1 front
rack R1, generic-2-post-45u, facing {facing}
  {left} 5 ft from {side} wall
  rear 5 ft from {behind} wall
rack R3, generic-2-post-45u, facing {facing}
  left 6 ft from R1 right
  front aligned with R1 front
box NVR-1, 24 in x 30 in, security, facing south
  left 20 ft from west wall
  front 2 ft from south wall
panel LP-1, 20 in x 6 in, facing south
  left 24 ft from west wall
  rear 0 in from north wall
"""


def test_the_examples():
    assert doctest.testmod(placing_rows).failed == 0


@pytest.mark.parametrize(
    ("facing", "left", "side", "behind", "row"),
    [
        ("south", "left", "west", "north", ("R1", "R2")),
        ("north", "left", "east", "south", ("R2", "R1")),
        ("east", "left", "south", "west", ("R2", "R1")),
        ("west", "left", "north", "east", ("R1", "R2")),
    ],
)
def test_a_row_is_read_from_the_west_or_the_north(facing, left, side, behind, row):
    text = ROOM.format(facing=facing, left=left, side=side, behind=behind)
    plan = placing.from_text(text)
    assert placing_rows.rows(plan) == [row, ("R3",)]
    (joined,) = placing_rows.rows(plan, gap_mm=2000)
    assert set(joined) == {"R1", "R2", "R3"}


def test_a_room_with_no_racks_has_no_rows():
    assert placing_rows.rows(placing.from_text("room TR-1, 12 ft x 10 ft")) == []


@pytest.fixture
def plan():
    text = ROOM.format(facing="south", left="left", side="west", behind="north")
    return placing.remove(placing.from_text(text), "R3")


def test_an_item_belongs_to_the_usual_system_unless_it_says(plan):
    assert [(i.name, i.system, i.belongs_to) for i in plan.items] == [
        ("R2", "", "telecom"),
        ("R1", "", "telecom"),
        ("NVR-1", "security", "security"),
        ("LP-1", "", "power"),
    ]
    assert "box NVR-1, 24 in x 30 in, security, facing south" in placing.to_text(plan)
    assert placing.from_text(placing.to_text(plan)).items == plan.items


def test_each_system_is_drawn_on_its_own_layer(plan):
    svg = to_svg(placing.drawing(placing.assign(plan, "R1", "av")), interactive=True)
    layers = dict(re.findall(r'inkscape:label="([^"]+)" data-layer="(equipment/\w+)"', svg))
    assert {"Telecom": "equipment/telecom", "Power": "equipment/power", "A/V": "equipment/av",
            "Security": "equipment/security"}.items() <= layers.items()  # fmt: skip
    assert 'data-system="security"' in svg
    assert svg.index('data-layer="spaces"') < svg.index('data-layer="equipment"')  # on the floor


def test_an_item_is_given_to_another_system(plan):
    after = placing.edit(plan, [{"op": "assign", "name": "R1", "system": "av"}])
    assert after.item("R1").belongs_to == "av"
    assert placing.positions(after) == placing.positions(plan)
    (change,) = placing.compare(plan, after).changes
    assert change.message == "R1 belongs to A/V now."
    assert placing.assign(after, "R1", "telecom").item("R1").system == ""
    assert placing.assign(after, "R1", "").item("R1").belongs_to == "telecom"


def test_what_cannot_be_assigned_is_refused(plan):
    with pytest.raises(placing.PlanError, match="is not a system: use telecom, power"):
        placing.assign(plan, "R1", "plumbing")
    with pytest.raises(placing.PlanError, match="There is no"):
        placing.assign(plan, "R9", "power")
    tray = "tray T-1, ladder, 12 in wide, 90 in above floor, facing east"
    hung = placing.add(plan, tray, ["rear 1 ft from west wall", "front 1 ft from east wall",
                                    "left 1 ft from north wall"])  # fmt: skip
    with pytest.raises(placing.PlanError, match="any system"):
        placing.assign(hung, "T-1", "power")
