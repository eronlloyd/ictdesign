---
index: 139
group: "Spaces and data halls"
summary: "bond a raised floor: a grid of conductors clamped to the pedestals, tied to the room's busbar, with a bond of its own for each rack and tray, checked, drawn and listed."
---

# Bond a raised floor

Under a raised floor, a grid of copper conductors clamped to the pedestals joins the floor, the
cabinets and the trays to the room's bonding busbar. It was long called a signal reference grid;
ANSI/TIA-607 calls it a mesh bonding network. This recipe lays one under a small colocation suite with
[`spaces.raised_floor_bonding`](../reference/spaces/raised_floor_bonding.md) and checks it with the
rest of the room's bonding ([`spaces.bonding`](../reference/spaces/bonding.md)).

The numbers here come from published guide specifications that cite the standard. Check them against
the standard and your project's specification before you build from them.

## The suite

It is the suite of [Run trays under a raised floor](underfloor-pathways.md), with its trays between
the pedestals and a secondary bonding busbar, SBB-4, near one corner:

```pycon
>>> from ictdesign.spaces.bonding import Busbar
>>> from ictdesign.spaces.floor import (
...     Floor,
...     Layout,
...     Pathway,
...     PlacedRack,
...     RackGroup,
...     Space,
...     Structure,
...     rect,
... )
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A room with two rows and trays under the floor
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [
...     PlacedRack(
...         Rack(kind, name=f"R{n}-{i + 1}"),
...         1200 + 600 * i,
...         y_mm,
...         facing,
...         RackGroup(f"row-{n}", f"Row {n}"),
...     )
...     for n, y_mm, facing in ((1, 1200, "north"), (2, 3600, "south"))
...     for i in range(6)
... ]
>>> trays = [
...     Pathway(
...         name, points, 304.8, -226.6, "underfloor", depth_mm=101.6, product="generic:basket-12x4"
...     )
...     for name, points in (
...         ("Row 1", ((600, 2100), (5614, 2100))),
...         ("Row 2", ((600, 3900), (5614, 3900))),
...         ("Link", ((5614, 2100), (5614, 3900))),
...     )
... ]
>>> # The busbar, and the room it serves
>>> outline = rect(0, 0, 7200, 6000)
>>> busbar = Busbar("SBB-4", 6600, 300)
>>> layout = Layout(
...     Floor("Suite 4", outline, structure=Structure(raised_floor_mm=450, tile_mm=600)),
...     racks=racks,
...     pathways=trays,
...     spaces=[Space("computer-room", "Suite 4", outline)],
...     bonding=[busbar],
... )
```

## Lay the grid

`bonding_grid` puts a conductor along the walls and at most four tiles apart between them, and a clamp
on each pedestal where two cross:

```pycon
>>> from ictdesign.spaces.raised_floor import RaisedFloor, rack_load
>>> from ictdesign.spaces.raised_floor_bonding import bonding_grid, bonding_plan, check_grid
>>> # A grid of copper under the floor
>>> grid = bonding_grid(RaisedFloor.of(layout))
>>> grid.size, grid.length_m, len(grid.clamps)
('6 AWG', 52.8, 16)
```

Four 600 mm tiles are 2.4 m. The Defense Department's guide specification, UFGS 27 05 26, gives about
that as the recommended spacing, 12 ft (3.7 m) as the most, and 6 AWG as the least conductor. Other
sources clamp every pedestal: `every=1` does that.

## Bond everything to it

`bonds` ties the grid to the busbar in two places that share no conductor, then gives each cabinet and
tray a bond of its own to the nearest conductor. The
specifications don't allow bonds run from one cabinet to the next:

```pycon
>>> # Tie it to the busbar
>>> layout.bonding += grid.bonds(layout, busbar)
>>> check_grid(grid, layout)
[]
>>> from ictdesign.spaces.bonding import plan_check, schedule
>>> # Everything in the room is bonded
>>> plan_check(layout)
[]
>>> # The bonds as a schedule
>>> for row in schedule(layout)[:5]:
...     print(row)
('SBB-4', 'SBB busbar', 'Suite 4', '', '', '')
('GRID-1', 'Bonding grid', 'SBB-4', 'P13', '1/0 AWG', '1.1')
('GRID-2', 'Bonding grid', 'SBB-4', 'P61', '1/0 AWG', '3.2')
('RBC-R1-1', 'Rack bonding conductor', 'GRID-1', 'R1-1', '6 AWG', '1.1')
('RBC-R1-2', 'Rack bonding conductor', 'GRID-1', 'R1-2', '6 AWG', '0.8')
>>> d = bonding_plan(grid, layout, [rack_load(r, r.rack.name) for r in racks], title="Bonding grid")
```

<!-- output: d as raised-floor-bonding.svg -->
![The suite's floor in plan with green conductors every four tiles and a clamp where they cross, two dark ties to the busbar in the top right corner, and an amber bond from each cabinet and tray to the nearest conductor](images/raised-floor-bonding.svg)

The lengths run to the middle of each cabinet and down to the slab, so they are on the long side. Short
bonds work better at high frequencies; a closer grid makes them shorter:

```pycon
>>> from ictdesign.spaces.bonding import bond_length_m
>>> # A closer grid takes more copper, and shorter bonds
>>> for every in (4, 2, 1):
...     closer = bonding_grid(grid.floor, every=every)
...     rbcs = [b for b in closer.bonds(layout, busbar) if b.kind == "rbc"]
...     print(every, closer.length_m, len(closer.clamps), max(bond_length_m(layout, b) for b in rbcs))
4 52.8 16 1.1
2 85.2 42 0.8
1 157.2 143 0.5
```

## See what a check finds

A grid with wider gaps and one tie doesn't pass:

```pycon
>>> from dataclasses import replace
>>> # Too wide a grid, and too thin a tie
>>> wide = bonding_grid(grid.floor, every=8)
>>> bad = replace(layout, bonding=[busbar, *wide.bonds(layout, busbar, ties=1, tie_size="6 AWG")])
>>> for problem in check_grid(wide, bad):
...     print(problem.message)
The grid's conductors are up to 4800 mm apart along x; keep 3658 mm or less.
The grid's conductors are up to 4800 mm apart along y; keep 3658 mm or less.
The grid's ties to the room's busbar: 1; give it 2 or more.
GRID-1 to the busbar: use 1/0 AWG or larger.
```

## List the parts

```pycon
>>> # What to order
>>> for part, count in grid.parts(layout):
...     print(f"{count:g} {part}")
64.8 Conductor, 6 AWG copper, m
4.3 Conductor, 1/0 AWG copper, m
16 Pedestal clamp for two conductors
17 Tap from a conductor to a bond
17 Two-hole lug
```

A clamp has to fit the floor's pedestals and be listed for bonding. The makers' clamps read for this
page take two conductors from 6 AWG to 1/0 AWG.

## Learn more

- [Plan what runs under a hall's raised floor](plan-underfloor.md): this grid laid by the hall planner.
- [Design a building's telecom bonding](bonding.md): the busbars, backbones and their sizes.
- [Frame a raised floor and check its loads](raised-floor.md).
- [Run trays under a raised floor](underfloor-pathways.md).
- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md): all of these checks on one job, with
  the grid in an IFC model.
