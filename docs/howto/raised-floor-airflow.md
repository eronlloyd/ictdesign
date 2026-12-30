---
index: 142
group: "Spaces and data halls"
summary: "cool racks through a raised floor: the air through a panel at a pressure, enough airflow panels in each cold aisle for the heat of its racks, what leaks, and how much of the space under the floor the trays take."
---

# Cool a room through a raised floor

Cooling units blow air under the floor, and airflow panels let it up in the cold aisles. This recipe works
out how many panels a small colocation suite needs, where they go, and what its trays leave of the space
under the floor. It uses
[`spaces.raised_floor_airflow`](../reference/spaces/raised_floor_airflow.md) with the floor of
[Frame a raised floor and check its loads](raised-floor.md).

## See what a panel lets through

A maker rates a panel at 0.1 in of water, about 25 Pa. The air goes with the square root of the pressure, so
at a fifth of it a panel gives a bit less than half. The figures are in
[`raised_floors.toml`](../reference/data/raised_floors.md):

```pycon
>>> from ictdesign.spaces.raised_floor import panels
>>> from ictdesign.spaces.raised_floor_airflow import panel_airflow_m3_per_h
>>> # The air each panel gives at three pressures
>>> for p in panels():
...     if p.airflow_m3_per_h:
...         air = [panel_airflow_m3_per_h(p.slug, pa) for pa in (5, 12.5, 25)]
...         print(f"{p.slug}: {air} m³/h, {p.capture_percent} % taken in")
perforated-1250: [582, 921, 1302] m³/h, 93 % taken in
grate-1000: [1599, 2527, 3574] m³/h, 50 % taken in
directional-grate-1500: [2112, 3340, 4723] m³/h, 93 % taken in
directional-grate-2500: [2169, 3430, 4851] m³/h, 93 % taken in
```

The last figure is the share of the air that the rack beside the panel takes in when the aisle is open. A
directional panel blows at the rack, and a plain grate straight up, so half of its air misses.

## Set the room

Two rows of eight cabinets face a cold aisle on a floor 750 mm over the slab. Three trays run under it:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, Structure, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> # A room with two rows on a cold aisle
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> suite = Floor(
...     "Suite 4",
...     rect(0, 0, 7200, 7200),
...     structure=Structure(raised_floor_mm=750, tile_mm=600),
...     ceiling_mm=3000,
... )
>>> racks = [
...     PlacedRack(
...         Rack(kind, name=f"R{n}-{i + 1}"),
...         1200 + 600 * i,
...         y_mm,
...         facing,
...         RackGroup(f"row-{n}", f"Row {n}"),
...     )
...     for n, y_mm, facing in ((1, 1330, "south"), (2, 4200, "north"))
...     for i in range(8)
... ]
>>> # Three trays under the floor
>>> def tray(name, start, end, height_mm):
...     return Pathway(name, (start, end), 304.8, height_mm, "underfloor", depth_mm=101.6)
>>> trays = [
...     tray("Tray 1", (600, 1500), (6600, 1500), -300),
...     tray("Tray 2", (600, 5100), (6600, 5100), -300),
...     tray("Link", (900, 1500), (900, 5100), -450),
... ]
>>> layout = Layout(suite, racks=racks, pathways=trays)
>>> floor = RaisedFloor.of(layout)
```

## Lay the panels

Give the heat each rack puts into the air. Two racks here give 12 kW and the others 5 kW. For a rack with
cold plates, give only what is left for the air
([`cooling.split`](../reference/spaces/cooling.md)):

```pycon
>>> from ictdesign.spaces.raised_floor_airflow import check_airflow, lay_airflow
>>> # The heat of each rack, then the panels to cool them
>>> heat_kw = {"R1-[12]": 12, "R*": 5}
>>> cooled = lay_airflow(floor, layout, heat_kw)
>>> # Does each aisle get enough air?
>>> found = check_airflow(cooled, layout, heat_kw)
>>> for aisle in found.aisles:
...     print(
...         f"{aisle.heat_kw} kW: {aisle.air_m3_per_h:,} of {aisle.need_m3_per_h:,} m³/h", aisle.panels
...     )
94 kW: 24,850 of 23,360 m³/h ('AC05', 'AD05', 'AF05', 'AH05', 'AJ05', 'AC07', 'AF07', 'AJ07')
>>> # The panel it chose
>>> print(set(cooled.changed.values()))
{'directional-grate-1500'}
>>> # The air through the panels, and through the leaks
>>> print(f"{found.panels_m3_per_h:,} + {found.leaks_m3_per_h:,} = {found.supply_m3_per_h:,} m³/h")
26,720 + 1,885 = 28,605 m³/h
```

- With no pressure given, 12.5 Pa is used, half of what panels are rated at. Give yours with `pressure_pa`.
- The air is taken to leave a rack 12 °C warmer than it goes in; `rise_c` changes that.
- With no panel named, `lay_airflow` takes one whose air the racks take in best, and of those the one with
  the least airflow that is enough. Panels go in front of the racks that are shortest of air.
- The leaks are those of a typical floor's joints and of its cable cutouts. The cooling units have to blow
  the sum.

## Draw it

```pycon
>>> from ictdesign.spaces.raised_floor import rack_load
>>> from ictdesign.spaces.raised_floor_airflow import airflow_plan
>>> # Show the panels on the plan
>>> loads = [rack_load(r, r.rack.name) for r in racks]
>>> d = airflow_plan(cooled, found, loads, title="Suite 4: airflow panels")
```

<!-- output: d as raised-floor-airflow.svg -->
![Plan of the suite: two rows of eight cabinets with the cold aisle between them outlined in green, eight airflow panels in it, two of them side by side at the racks with the most heat, and a label that says the racks get more air than they need](images/raised-floor-airflow.svg)

## See when a panel is too small

The perforated panel doesn't let enough through, even with one on every tile of the aisle. Closing the
aisle keeps all of its air at the racks, which is still short here. Doubling the pressure gives 41 % more,
and is enough:

```pycon
>>> from ictdesign.spaces.containment import close_aisles
>>> # A plain perforated panel, tried three ways
>>> closed = close_aisles(layout, "cold")
>>> for where, room, pa in (("open", layout, 12.5), ("closed", closed, 12.5), ("open", layout, 25)):
...     tried = lay_airflow(floor, room, heat_kw, slug="perforated-1250", pressure_pa=pa)
...     result = check_airflow(tried, room, heat_kw, pressure_pa=pa)
...     print(where, pa, len(result.aisles[0].panels), [p.message for p in result.problems])
open 12.5 24 ['The cold aisle of Row 1 and Row 2 gets 20,557 m³/h of the 23,360 its racks need for 94 kW.']
closed 12.5 24 ['The cold aisle of Row 1 and Row 2 gets 22,104 m³/h of the 23,360 its racks need for 94 kW.']
open 25 20 []
```

Airflow panels have load ratings of their own, and the perforated one has no rolling load from its maker.
[Bring racks in over a raised floor](raised-floor-access.md) checks the way in over them: hand it `cooled`.

## See what the trays leave for the air

`plenum_cuts` finds where the trays take the most of the space between the slab and the stringers, for air
that flows along x and along y. `check_plenum` compares what is left with the 24 in of clear height that
the US Department of Energy's guide for data centers advises:

```pycon
>>> from ictdesign.spaces.raised_floor_airflow import check_plenum, plenum_cuts
>>> # How much the trays block the air
>>> for cut in plenum_cuts(floor, trays):
...     print(cut.flow, cut.at_mm, cut.blocked_percent, cut.clear_mm, cut.pathways)
x 900.0 9.4 611.3 ('Tray 1', 'Tray 2', 'Link')
y 1500.0 13.8 581.7 ('Tray 1', 'Link')
>>> # The worst place is under one tray crossing
>>> for problem in check_plenum(floor, trays):
...     print(problem.message)
Air along y has the room of a clear height of 582 mm under the floor: Tray 1, Link take up 13.8 % of it at y = 1500 mm. The advice is 610 mm.
```

A tray counts as solid here, so an almost empty basket is judged too strictly.

## What this doesn't check

All panels are taken to have the same pressure under them. In a real floor the air is fast near a cooling
unit and its pressure low, so panels there give less, or draw air down. A flow model or a measurement shows
that. The rows at the edge of a room, with no row across the aisle, are named in a warning and get no
panels.

## Learn more

- [Work on a raised floor in a live room](raised-floor-work.md): how much air an open panel takes.
- [Plan what runs under a hall's raised floor](plan-underfloor.md): these panels laid by the hall planner.
- [Power and cool a hall from under its floor](power-and-cool-from-below.md): coolant pipes in the same space.
- [Run trays under a raised floor](underfloor-pathways.md).
- [Bond a raised floor](raised-floor-bonding.md).
- [Put a hall plan on a raised floor](raised-floor-hall.md).
- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md): all of these checks on one job, in the
  order of the work.
