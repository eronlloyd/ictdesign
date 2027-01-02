"""Keeping a fitted row to use again, and swapping a rack or a device for another."""

import pytest

from ictdesign import api
from ictdesign.cabling.patching import LineError
from ictdesign.design import (
    DesignError,
    check,
    compare,
    extract,
    from_text,
    insert,
    swap_device,
)
from ictdesign.spaces import placing

PLAN = """
room TR-1, 24 ft x 20 ft
guide G1, 60 in from north wall
rack R1, generic-2-post-45u, facing south, clearance front 36 in, rear 24 in
  left 24 in from west wall
  front 0 in from G1
rack R2, generic-2-post-45u, facing south
  left 6 in from R1 right
  front aligned with R1 front
panel LP-1, 20 in x 6 in, facing west
  rear 0 in from east wall
  center 36 in from north wall
"""
RACKS = """
rack R1, generic-2-post-45u
U42 PP-1, patch-panel-24-1u
U40 SW-1, switch-48-1u
rack R2, generic-2-post-45u
U42 PP-2, patch-panel-24-1u
PP-1 1-2 to SW-1 interface 1-2, cat6a, 1 m
PP-2 1 to SW-1 interface 20, cat6a, 2 m
"""


@pytest.fixture
def plan():
    return placing.from_text(PLAN)


@pytest.fixture
def racks():
    return from_text(RACKS)


def gap(plan, a, b):
    boxes = placing.positions(plan)
    return [round(q - p, 1) for p, q in zip(boxes[a], boxes[b], strict=True)]


# --- items of a room ---


def test_a_row_is_kept_and_put_into_another_room(plan):
    piece = placing.extract(plan, ["R1", "R2"])
    assert placing.from_text(placing.to_text(piece)) == piece  # it goes to a file and back
    assert not piece.guides
    line = "rack R1, generic-2-post-45u, facing south"
    there = ["left 24 in from west wall", "front 99 in from north wall"]
    other = placing.add(placing.from_text("room TR-9, 30 ft x 30 ft"), line, there)
    at = ["left 100 in from west wall", "rear 40 in from north wall"]
    after = placing.insert(other, placing.to_text(piece), at)
    assert [i.name for i in after.items] == ["R1", "R2", "R3"]  # R1 was taken, and then R2
    assert after.revision == other.revision + 1


def test_the_copies_stand_as_the_originals_do(plan):
    at = ["left 24 in from west wall", "rear 150 in from north wall"]
    after = placing.insert(plan, placing.extract(plan, ["R1", "R2"]), at)
    assert gap(after, "R3", "R4") == gap(plan, "R1", "R2")
    assert str(after.item("R4").at[0]) == "left 6 in from R3 right"
    assert after.item("R3").clearance == "front 36 in, rear 24 in"


def test_a_piece_needs_something_in_it(plan):
    with pytest.raises(placing.PlanError, match="nothing in the piece"):
        placing.insert(plan, "room X, 2 ft x 2 ft", ["left 0 in from west wall"])
    with pytest.raises(placing.PlanError, match="Select 1"):
        placing.extract(plan, [])


def test_a_rack_is_swapped_in_place(plan):
    after = placing.edit(plan, [{"op": "swap", "name": "R1", "what": "generic-4-post-42u"}])
    was, now = plan.item("R1"), after.item("R1")
    assert now.rack_type == "generic-4-post-42u"
    assert (now.at, now.clearance, now.facing) == (was.at, was.clearance, was.facing)
    assert gap(after, "R1", "R2")[3] == 0  # still in line at the front
    panel = placing.swap(plan, "LP-1", "24 in x 8 in").item("LP-1")
    assert panel.size_mm == pytest.approx((24 * 25.4, 8 * 25.4))


@pytest.mark.parametrize("what", ["no-such-rack", "generic-4-post-42u, facing north", ""])
def test_what_cannot_be_swapped_in_is_refused(plan, what):
    with pytest.raises(placing.PlanError):
        placing.swap(plan, "R1", what)


def test_a_locked_rack_is_not_swapped(plan):
    held = placing.lock(plan, "R1", "bolted down")
    with pytest.raises(placing.PlanError, match="locked"):
        placing.swap(held, "R1", "generic-4-post-42u")


# --- what is in the racks ---


def test_racks_are_kept_with_the_cables_among_them(racks):
    piece = extract(racks, ["R1"])
    assert len(piece.cables) == 1  # the one to R2 stays behind
    after = insert(racks, piece, {"R1": "R3"})
    assert [d.name for d in after.racks[2].devices] == ["PP-3", "SW-2"]
    assert after.cables[-1].startswith("PP-3 1-2 to SW-2 interface 1-2")
    assert check(after) == check(racks)
    assert len(extract(racks, ["R1", "R2"]).cables) == 2


def test_a_rack_needs_a_name_of_its_own(racks):
    with pytest.raises(DesignError, match="already"):
        insert(racks, extract(racks, ["R1"]))
    with pytest.raises(DesignError, match="No rack"):
        extract(racks, ["R9"])


def test_a_swap_takes_out_only_the_cables_that_no_longer_fit(racks):
    same = swap_device(racks, "SW-1", "switch-48-poe-1u")
    assert same.cables == racks.cables
    fewer = swap_device(racks, "SW-1", "server-1u")
    left_out = [c for c in racks.cables if c not in fewer.cables]
    assert len(left_out) > 0
    assert not [p for p in check(fewer) if p.path.startswith("cables")]
    assert any(left_out[0] in str(c) for c in compare(racks, fewer))
    with pytest.raises(DesignError, match="no device type"):
        swap_device(racks, "SW-1", "switch-9000")


def test_a_swap_that_needs_taken_units_is_reported(racks):
    after = swap_device(racks, "SW-1", "fiber-enclosure-4u")
    assert [p for p in check(after) if p.severity == "error"]


def test_an_agent_swaps_a_device_too():
    made = api.design_edit(None, [
        {"op": "add-rack", "name": "A", "rack_type": "generic-4-post-42u"},
        {"op": "place", "rack": "A", "device_type": "switch-48-1u", "position": 40, "name": "SW-1"},
        {"op": "swap-device", "device": "SW-1", "device_type": "switch-48-poe-1u"},
    ])  # fmt: skip
    assert made["ok"]
    assert "switch-48-poe-1u" in made["text"]


def test_a_design_that_does_not_read_gives_no_piece():
    broken = from_text("rack A, generic-4-post-42u\nU40 PP-1, patch-panel-24-1u")
    broken = type(broken)(racks=broken.racks, cables=("PP-1 1 to PP-9 1, cat6a",))
    with pytest.raises(LineError):
        extract(broken, ["A"])
