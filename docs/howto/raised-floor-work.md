---
index: 409
group: "Spaces and data halls"
summary: "plan the work on a raised floor in a room that stays live: how many panels may be open at once, which to lift for the new trays, which to change before the cabinets roll in, and in what order to set the cabinets and lay the airflow panels."
---

# Work on a raised floor in a live room

New cabinets often go into a room that is running. Every panel that is lifted there lets out cooling air that
the racks next to it need, and a cable opening that is cut too early lies in the way of the next cabinet.
[`spaces.raised_floor_work`](../reference/spaces/raised_floor_work.md) compares the floor as it is with the
floor to end with, and puts the work in order.

The numbers here are an example. Go over the result with the floor's maker and with whoever runs the room.

## Start from the floor before and after

[Fit a cage onto an existing raised floor](raised-floor-retrofit.md) shows how to get from one to the other.
Here is a smaller case, two rows of four cabinets:

```pycon
>>> from ictdesign.planning.floor.equipment import Load, equipment_routes
>>> from ictdesign.spaces.floor import (
...     Floor,
...     Grid,
...     Keepout,
...     Layout,
...     Pathway,
...     PlacedRack,
...     RackGroup,
...     Structure,
...     rect,
... )
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A bay with its door at the left
>>> bay = Floor(
...     "Hall 2, bay D",
...     rect(0, 0, 9000, 6600),
...     [Keepout("Dock", rect(-100, 2400, 100, 1800), "door", 0, 2500)],
...     Structure(raised_floor_mm=600, tile_mm=600),
...     ceiling_mm=3200,
...     grids=(Grid(origin_mm=(0, 0)),),
... )
>>> # Two rows of four cabinets that face each other
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> racks = [
...     PlacedRack(
...         Rack(kind, name=f"R{n}-{i + 1}"),
...         4200 + 600 * i,
...         y_mm,
...         facing,
...         RackGroup(f"row-{n}", f"Row {n}"),
...     )
...     for n, y_mm, facing in ((1, 1330, "south"), (2, 4200, "north"))
...     for i in range(4)
... ]
>>> # A tray under the back of each row
>>> trays = [
...     Pathway(
...         f"Row {n} tray",
...         ((3000, y_mm), (7200, y_mm)),
...         304.8,
...         -240,
...         "underfloor",
...         depth_mm=101.6,
...         product="generic:basket-12x4",
...     )
...     for n, y_mm in ((1, 1500), (2, 5100))
... ]
>>> layout = Layout(bay, racks=racks, pathways=trays)
```

The floor changes twice. It gets [stronger panels](raised-floor-access.md) where the cabinets roll, and
[airflow panels](raised-floor-airflow.md) and [cable openings](underfloor-pathways.md) for when they run:

```pycon
>>> from ictdesign.pathways.underfloor import cutout, with_cutouts
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> from ictdesign.spaces.raised_floor_access import Way, check_way_in
>>> from ictdesign.spaces.raised_floor_airflow import lay_airflow
>>> # The floor as it is
>>> today = RaisedFloor.of(layout, panel_slug="concrete-1250")
>>> # The way of each cabinet from the dock
>>> cabinet = Load("Cabinet", 1200, 600, 2150, 1300, side_mm=100)
>>> routes = equipment_routes(layout, cabinet, "Dock")
>>> ways = {r.rack.name: Way(routes.to_rack(r).points, r.box_mm) for r in racks}
>>> # Stronger panels where they roll
>>> moving = check_way_in(today, cabinet, ways.values()).strengthen()
>>> # Airflow panels in the cold aisle, and an opening behind each cabinet
>>> cooled = lay_airflow(moving, layout, {"R*": 4})
>>> behind = [(r.box_mm[0] + 300, 1500 if r.group.name == "Row 1" else 5100) for r in racks]
>>> after = with_cutouts(cooled, [cutout(cooled, cooled.tile_at(at).name) for at in behind])
```

## Say how much air the room can lose

A panel that is up lets out several times what an airflow panel does:

```pycon
>>> from ictdesign.spaces.raised_floor_airflow import opening_m3_per_h, panel_airflow_m3_per_h
>>> # One open tile, and one airflow panel
>>> opening_m3_per_h(0.6 * 0.6), panel_airflow_m3_per_h("perforated-1250")
(3465, 921)
```

`LiveAir` holds what the cooling units blow under the whole floor now, what they have to spare, and the
least share of their air that the running racks can do with. Ask the room's operator for these:

```pycon
>>> from ictdesign.spaces.raised_floor_work import LiveAir, floor_work
>>> # The numbers the operator gave
>>> air = LiveAir(supply_m3_per_h=120_000, spare_m3_per_h=8_000, keep_share=0.93)
>>> air.panels(600)
5
```

When you have the whole hall as a layout, `LiveAir.of(check_airflow(...))` works it out from the aisle with
the least to spare.

## Put the work in order

```pycon
>>> # No more than four panels open, by the rules of the site
>>> work = floor_work(
...     today, after, moving=moving, runs=trays, load=cabinet, ways=ways, air=air, open_most=4
... )
>>> work.most_open, work.limit
(4, "the room's operator")
>>> # Each step with the panels to lift
>>> for step in work.steps:
...     tiles = " ".join(step.tiles) if len(step.tiles) < 6 else f"{len(step.tiles)} panels"
...     print(f"{step.number}. {step.what}: {tiles}")
1. Lay Row 1 tray, section 1 of 3: AE03 AF03 AG03 AH03
2. Lay Row 1 tray, section 2 of 3: AI03 AJ03 AK03 AL03
3. Lay Row 1 tray, section 3 of 3: AM03
4. Lay Row 2 tray, section 1 of 3: AE09 AF09 AG09 AH09
5. Lay Row 2 tray, section 2 of 3: AI09 AJ09 AK09 AL09
6. Lay Row 2 tray, section 3 of 3: AM09
7. Lay Steel panel filled with concrete, 2,500 lb: 28 panels
8. Set R1-4: AK03
9. Set R2-4: AK09
10. Set R1-3: AJ03
11. Set R2-3: AJ09
12. Set R1-2: AI03
13. Set R2-2: AI09
14. Set R1-1: AH03
15. Set R2-1: AH09
16. Lay the airflow panels as the new cabinets start up: 10 panels
```

`open_most` is the site's own rule. Two operators' published work rules allow three and five open tiles, so
ask for yours. The floor has a limit too: Tate's manual says to take out no more than six panels side by
side. The least of the three counts, and `work.limit` names it.

The order has reasons:

- **Trays first**, the lowest before those that cross over it, in sections of as many panels as may be open. A
  panel that has to be changed is changed when its section is closed.
- **Then the panels on the way in**, one at a time.
- **Then the cabinets.** The openings under a cabinet have to be cut before it stands there, but a cut
  panel has no rating for a wheel. So each cabinet waits for the last one that rolls over its panels.
- **Airflow panels last**, as the new cabinets start up. Until then their air would be taken from the
  others.

## Read what is in the way

```pycon
>>> # What to settle before the work starts
>>> for problem in work.problems:
...     print(f"{problem.severity}: {problem.message}")
warning: Row 1 tray and 1 more: the opening is 2400 mm long, and a piece of tray is 3048 mm. Order shorter pieces, or ask to open more panels.
warning: R1-4, R2-4, R1-3, R2-3 and 4 more roll over cut panels (AH03, AI03, AJ03, AK03 and 4 more), which no rating covers. Lay a plate over them, or ask the floor's maker for more pedestals.
```

Pieces of tray come 10 ft long unless you give `piece_mm`. Stringers cross the opening as well:
`step.stringers` counts those between panels that are open together. Take out only the ones you need, and
keep people and carts away from there, because the floor can shift.

`standing` names the cabinets that stay where they are, each with its box. A panel to lift under one of them
is an error that names both.

## Draw it and hand it out

```pycon
>>> from ictdesign.spaces.raised_floor_work import work_plan
>>> # The plan, with the numbers of the steps
>>> d = work_plan(work, {r.rack.name: r.box_mm for r in racks}, title="Bay D: order of work")
```

<!-- output: d as raised-floor-work.svg -->
![Plan of the bay's tiles, each panel to lift in the color of its last step and with its steps' numbers](images/raised-floor-work.svg)

`bring()` lists the panels to bring, and `leave()` what is left over at the end. That includes the stronger
panels that only lay in the cold aisle while the cabinets rolled in:

```pycon
>>> # What to bring, and what goes back
>>> for count, panels in (("Bring", work.bring()), ("Left over", work.leave())):
...     for name, n in panels:
...         print(f"{count}: {n} × {name}")
Bring: 36 × Steel panel filled with concrete, 2,500 lb
Bring: 10 × Perforated steel panel, 25% open, 1,250 lb
Left over: 36 × Steel panel filled with concrete, 1,250 lb
Left over: 10 × Steel panel filled with concrete, 2,500 lb
>>> # The first lines of the table
>>> for row in work.rows()[:3]:
...     print(row)
(1, 'Lay Row 1 tray, section 1 of 3', 'AE03', 'its own', '')
(1, 'Lay Row 1 tray, section 1 of 3', 'AF03', 'its own', '')
(1, 'Lay Row 1 tray, section 1 of 3', 'AG03', 'its own', '')
```

`rows()` has a line for each panel of each step, ready for a spreadsheet.

## Do it for a phase of a planned hall

A hall that [opens in phases](open-a-hall-in-phases.md) with [trays under its floor](plan-underfloor.md) is
live from its second phase on. `Buildout.floor_work(2)` gives the order of work for phase 2, with the pods
of phase 1 as the racks that stay on, and `ictutils hall-plan` writes the order for every later phase as
`layout-1-floor-work.csv`. The stronger panels and the bonding grid are laid with phase 1, so they aren't in
it. In that file the site has no rule of its own and the cooling units have nothing to spare: give
`open_most` and `spare_m3_per_h` in Python.

## What this doesn't check

- How long each step takes, and who may lift which panel. Some operators move airflow panels only
  themselves.
- Fire detection and suppression under the floor while it is open.
- The air near one opening: the pressure is taken as the same under the whole floor.
- Pulling the cables.

## Learn more

- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md): what to change, and why.
- [Cool a room through a raised floor](raised-floor-airflow.md).
- [Run trays under a raised floor](underfloor-pathways.md).
- [Open a hall in phases](open-a-hall-in-phases.md).
