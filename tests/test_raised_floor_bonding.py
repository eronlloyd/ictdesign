"""The bonding grid under a raised floor: its lines, clamps, ties, bonds and checks."""

import math
import random
from dataclasses import replace
from itertools import pairwise

import pytest

from ictdesign.draw import Text
from ictdesign.spaces.bonding import Bond, Busbar, bond_length_m, plan_check, rooms, schedule
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, Space, Structure, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.raised_floor import RaisedFloor, RaisedFloorError
from ictdesign.spaces.raised_floor_bonding import (
    BondingGrid,
    bonding_grid,
    bonding_plan,
    check_grid,
)

BAR = Busbar("SBB-1", 300, 300)


def suite(w=7200, h=6000, racks=2, ways=()):
    kind = rack_type("generic-cabinet-42u-600x1070")
    return Layout(
        Floor("S", rect(0, 0, w, h), structure=Structure(raised_floor_mm=600, tile_mm=600)),
        racks=[
            PlacedRack(Rack(kind, name=f"R{i + 1}"), 1200 + 600 * i, 1200) for i in range(racks)
        ],
        pathways=list(ways),
        spaces=[Space("computer-room", "S", rect(0, 0, w, h))],
        bonding=[BAR],
    )


def kinds(problems):
    return [p.kind for p in problems]


def test_lines_run_from_wall_to_wall():
    grid = bonding_grid(RaisedFloor.of(suite()))
    # by hand: 12 tiles by 10, a line every 4 and at the far wall
    assert grid.x_lines_mm == (0, 2400, 4800, 7200)
    assert grid.y_lines_mm == (0, 2400, 4800, 6000)
    assert grid.length_m == 4 * 6 + 4 * 7.2
    assert len(grid.clamps) == 16
    assert grid.pieces == 1


@pytest.mark.parametrize("every", range(1, 9))
@pytest.mark.parametrize("w", [2400, 5100, 7350, 12250])
def test_no_gap_is_wider_than_asked(every, w):
    lines = bonding_grid(RaisedFloor.of(suite(w=w, racks=0)), every=every).x_lines_mm
    assert (lines[0], lines[-1]) == (0, w)
    assert max(b - a for a, b in pairwise(lines)) <= every * 600


def test_every_pedestal_is_clamped_at_one():
    floor = RaisedFloor.of(suite())
    assert bonding_grid(floor, every=1).clamps == floor.pedestals
    with pytest.raises(RaisedFloorError, match="every 0 tiles"):
        bonding_grid(floor, every=0)


def test_a_column_stops_a_conductor():
    floor = replace(RaisedFloor.of(suite()), columns=((2300, 1100, 2500, 1300),))
    grid = bonding_grid(floor)
    assert grid.pieces == 1
    # the pedestal at (2400, 1200) is gone, and the two stretches that met there
    assert grid.length_m == pytest.approx(52.8 - 1.2)


def test_lines_that_never_meet_are_two_pieces():
    layout = suite()
    grid = BondingGrid(RaisedFloor.of(layout), (0, 7200), ())
    assert grid.pieces == 2
    assert "grid-pieces" in kinds(check_grid(grid, layout))


def test_the_bonds_satisfy_the_rooms_checks():
    way = Pathway("T", ((600, 2100), (6600, 2100)), 300, -300, "underfloor", depth_mm=100)
    layout = suite(ways=[way])
    grid = bonding_grid(RaisedFloor.of(layout))
    assert kinds(plan_check(layout)) == ["rack", "rack", "bond"]
    layout.bonding += grid.bonds(layout, BAR)
    assert plan_check(layout) == []
    assert check_grid(grid, layout) == []
    (room,) = rooms(layout)
    assert (room.racks, room.racks_bonded) == (2, 2)
    # without its ties, nothing under the floor reaches the busbar
    layout.bonding = [b for b in layout.bonding if getattr(b, "kind", "") != "grid"]
    assert "target" in kinds(plan_check(layout))


def test_ties_share_no_conductor():
    layout = suite()
    ties = [b for b in bonding_grid(RaisedFloor.of(layout)).bonds(layout, BAR) if b.kind == "grid"]
    assert [b.points for b in ties] == [((0, 0),), ((2400, 2400),)]
    assert {b.size for b in ties} == {"1/0 AWG"}
    with pytest.raises(RaisedFloorError, match="too few conductors for 9"):
        bonding_grid(RaisedFloor.of(layout)).bonds(layout, BAR, ties=9)


def test_a_racks_bond_is_worked_by_hand():
    layout = suite()
    layout.bonding += bonding_grid(RaisedFloor.of(layout)).bonds(layout, BAR)
    bond = next(b for b in layout.bonding if isinstance(b, Bond) and b.to == "R1")
    # its middle is at (1500, 1735), 665 mm from the conductor at y = 2400, plus 600 mm down
    assert bond.points == ((1500, 2400),)
    assert bond_length_m(layout, bond) == 1.3
    assert ("RBC-R1", "Rack bonding conductor", "GRID-1", "R1", "6 AWG", "1.3") in schedule(layout)


@pytest.mark.parametrize(
    ("every", "size", "found"),
    [
        (4, "6 AWG", []),
        (5, "6 AWG", [("grid-spacing", "warning")] * 2),
        (6, "6 AWG", [("grid-spacing", "warning")] * 2),
        (7, "6 AWG", [("grid-spacing", "error")] * 2),
        (4, "2/0 AWG", [("grid-size", "error")]),
    ],
)
def test_the_checks(every, size, found):
    layout = suite(w=16800, h=12600)
    grid = bonding_grid(RaisedFloor.of(layout), every=every, size=size)
    layout.bonding += grid.bonds(layout, BAR)
    assert [(p.kind, p.severity) for p in check_grid(grid, layout)] == found


def test_too_few_or_thin_ties():
    layout = suite()
    grid = bonding_grid(RaisedFloor.of(layout))
    layout.bonding += grid.bonds(layout, BAR, ties=1, tie_size="6 AWG")
    assert kinds(check_grid(grid, layout)) == ["grid-ties", "grid-ties"]


def test_parts_and_plan():
    layout = suite()
    grid = bonding_grid(RaisedFloor.of(layout))
    layout.bonding += grid.bonds(layout, BAR)
    parts = dict(grid.parts(layout))
    assert parts["Pedestal clamp for two conductors"] == 16
    assert parts["Two-hole lug"] == 4
    said = [i.text for i in bonding_plan(grid, layout, title="Grid").items if isinstance(i, Text)]
    assert {"Grid", "SBB-1", "Tie to the busbar"} <= set(said)


def test_the_nearest_place_is_the_nearest_of_all():
    grid = bonding_grid(RaisedFloor.of(suite()))
    rng = random.Random(5)
    for _ in range(300):
        at = rng.uniform(-2000, 9000), rng.uniform(-2000, 8000)
        found = grid.nearest(at)
        far = []
        for a, b in grid.conductors:  # each one runs along x or y
            x = min(max(at[0], min(a[0], b[0])), max(a[0], b[0]))
            y = min(max(at[1], min(a[1], b[1])), max(a[1], b[1]))
            far.append(math.dist(at, (x, y)))
        assert math.dist(found, at) == pytest.approx(min(far), abs=1)
