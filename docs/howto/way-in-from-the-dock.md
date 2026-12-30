---
index: 174
group: "Spaces and data halls"
summary: "find how a crated cabinet gets from the loading dock to a data hall: every door, corridor, turn, ramp, lift and floor on the way, what each one allows, and what has to change where the load doesn't fit."
---

# Get equipment from the dock to the hall

A hall can have room for every cabinet and still be out of reach. Between the truck and the hall's door
there may be a door too low, a corner too tight, a lift too light or a step.
[`planning.floor.way_in`](../reference/planning/floor/way_in.md) finds the ways from the dock through
the building, moves each load along them, and says what every place on the way allows.

[Check equipment routes](equipment-routes.md) takes it from the hall's door to each cabinet.

## Start from the building

`way_floors("building.ifc")` reads every floor of the architect's model with its lifts, ramps and stairs
([`ifc.ways`](../reference/ifc/ways.md)). To run without a file, this recipe draws a small building. The
dock is on Level 1, with two corridors to Hall 1, and a freight lift goes up to Hall 2. Every size is an
example:

```pycon
>>> from ictdesign.planning.floor.building_ways import BuildingFloor, Lift, Ramp
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, Space, rect
>>> # Two short helpers: a wall and a door are both things on the floor
>>> def wall(name, *box):
...     return Keepout(name, rect(*box), "wall")
>>> def door(name, high_mm, *box):
...     return Keepout(name, rect(*box), "door", 0, high_mm)
>>> outside = [
...     wall("North wall", 0, 0, 30_000, 200),
...     wall("South wall", 0, 15_800, 30_000, 200),
...     wall("West wall", 0, 0, 200, 16_000),
...     wall("East wall", 29_800, 0, 200, 16_000),
... ]
>>> inside = [
...     wall("Dock wall", 7000, 200, 200, 15_600),
...     wall("Hall wall", 9000, 2400, 200, 13_400),
...     wall("Hall north wall", 9000, 2400, 20_800, 200),
...     wall("Lift wall", 200, 11_000, 6800, 200),
... ]
>>> doors = [
...     door("Dock door", 3000, 0, 3000, 200, 2400),
...     door("D-1", 2600, 7000, 500, 200, 1600),
...     door("D-2", 2100, 7000, 7000, 200, 1200),
...     door("Hall 1 north", 2600, 24_000, 2400, 1800, 200),
...     door("Hall 1 west", 2400, 9000, 8000, 200, 1600),
...     door("L-1", 2500, 700, 11_000, 2000, 200),
... ]
>>> # The rooms, by what they are for
>>> rooms = [
...     Space("other", "Dock", rect(200, 200, 6800, 10_800)),
...     Space("other", "Corridor A", rect(7200, 200, 22_600, 2200)),
...     Space("other", "Corridor B", rect(7200, 2400, 1800, 13_400)),
...     Space("computer-room", "Hall 1", rect(9200, 2600, 20_600, 13_200)),
... ]
>>> level_1 = Floor("Level 1", rect(0, 0, 30_000, 16_000), outside + inside + doors, ceiling_mm=3000)
>>> # A lift: its shaft, its car and what it carries
>>> lift = Lift("Freight lift", (500, 11_200, 2900, 14_200), 2100, 2800, 2500, 3000)
>>> ground = BuildingFloor(Layout(level_1, rooms), lifts=(lift,))
```

The lift's last four numbers are the clear width, depth and height of its car, and what it is rated for
in kg.

## Find the way in

`HallWayIn` names the dock's door, and `hall_ways` finds the ways from it to the hall's equipment doors
for each [`Load`](equipment-routes.md#say-what-has-to-move):

```pycon
>>> from ictdesign.planning.floor.equipment import Load
>>> from ictdesign.planning.floor.way_in import HallWayIn, WayFloor, hall_ways
>>> # What has to get in, with 100 mm to spare on each side
>>> crate = Load("Crated cabinet", 1300, 1100, 2400, 1500, side_mm=100)
>>> want = HallWayIn(("Dock door",), floor=(WayFloor("*", 12, 7),))
>>> found = hall_ways([ground], "Hall 1", [crate], want, [["Hall 1 north", "Hall 1 west"]])
>>> # The best way, and how many meters it is
>>> way = found.ways[0]
>>> way.best.doors, round(way.best.length_mm / 1000, 1)
(('Dock door', 'D-1', 'Hall 1 west'), 19.6)
```

`WayFloor("*", 12, 7)` says every floor carries 12 kN on one wheel and 7 kN/m² of spread load. Those
ratings come from the structural engineer.

The best way is the shortest one that passes every check. The others are there too, with what stops each
one:

```pycon
>>> # The other ways, and what would have to change
>>> for other in way.others:
...     print(other.doors, round(other.length_mm / 1000, 1), other.ok)
...     for change in other.changes:
...         print("  ", change)
('Dock door', 'D-2', 'Hall 1 west') 14.7 False
   D-2 is 1200 mm wide and Crated cabinet needs 1300 mm: 100 mm more
   D-2 is 2100 mm high and Crated cabinet is 2400 mm: 300 mm more
('Dock door', 'D-1', 'Hall 1 north') 28.6 True
('Dock door', 'D-2', 'Hall 1 north') 35.3 False
   D-2 is 1200 mm wide and Crated cabinet needs 1300 mm: 100 mm more
   D-2 is 2100 mm high and Crated cabinet is 2400 mm: 300 mm more
```

`way_sheet` draws a plan of every floor on the way and lists every place with what the load needs and
what the place allows:

```pycon
>>> from ictdesign.planning.floor.way_sheet import way_sheet
>>> d = way_sheet(found, "Hall 1")
```

<!-- output: d as way-in-from-the-dock.svg -->
![A sheet for Hall 1 with a floor plan at the top. A dashed violet route runs from the dock door east through D-1, down Corridor B and to the hall's west door, with a numbered mark at each door, corridor and turn. Under the plan, a table lists what the crate needs and what each place allows, and a second one lists the other ways](images/way-in-from-the-dock.svg)

A turn passes when the crate can go round the corner between the two ways that meet there, or can turn
on the spot. `corner_mm(load, from_mm)` gives the width a load needs after a corner when it comes from a
way that wide:

```pycon
>>> from ictdesign.planning.floor.building_ways import corner_mm
>>> # How wide a corridor it can turn into, from three widths
>>> long = Load("Lift truck", 2400, 900, 2000, 1200, side_mm=50)
>>> [(wide, corner_mm(long, wide)) for wide in (1500, 1800, 2400)]
[(1500, 1614), (1800, 1341), (2400, 1014)]
```

## See what has to change

When no way passes, the result names the way that needs the fewest changes, and each change:

```pycon
>>> # A crate too tall for any of them
>>> tall = Load("Tall crate", 1300, 1100, 2650, 1500, side_mm=100)
>>> stuck = hall_ways([ground], "Hall 1", [tall], want, [["Hall 1 north", "Hall 1 west"]])
>>> stuck.ways[0].best is None
True
>>> for problem in stuck.problems:
...     print(problem.message)
Tall crate can't get to Hall 1. The way by Dock door, D-1, Hall 1 west needs the fewest changes: 2.
D-1 is 2600 mm high and Tall crate is 2650 mm: 50 mm more.
Hall 1 west is 2400 mm high and Tall crate is 2650 mm: 250 mm more.
```

Something hung from the ceiling counts as well. Here is a cable tray along Corridor A:

```pycon
>>> from dataclasses import replace
>>> # Hang a tray in the corridor, and ask again
>>> tray = Pathway("Corridor tray", ((7200, 1300), (29_800, 1300)), elevation_mm=2350, width_mm=600)
>>> hung = replace(ground, layout=replace(ground.layout, pathways=[tray]))
>>> under = hall_ways([hung], "Hall 1", [crate], want, [["Hall 1 north"]])
>>> print(under.problems[1].message)
Corridor A is 2350 mm high (Corridor tray) and Crated cabinet is 2400 mm: 50 mm more.
```

## Go up a floor

Lifts join the floors of a building. A load rides with what moves it and with the people beside it, so
their weight and length count too. On Level 2 the hall's floor is 300 mm higher, with a ramp up to it:

```pycon
>>> # The floor above, where the lift comes out
>>> up_there = [
...     *outside[:3],
...     wall("East wall", 29_800, 0, 200, 16_000),
...     wall("Hall wall", 9000, 200, 200, 15_600),
...     wall("Lift wall", 200, 11_000, 8800, 200),
...     door("L-2", 2500, 700, 11_000, 2000, 200),
...     door("Hall 2 door", 2600, 9000, 4000, 200, 1800),
... ]
>>> above = [
...     Space("other", "Landing", rect(200, 200, 8800, 10_800)),
...     Space("computer-room", "Hall 2", rect(9200, 200, 20_600, 15_600)),
... ]
>>> level_2 = Floor("Level 2", rect(0, 0, 30_000, 16_000), up_there, ceiling_mm=3000)
>>> # A ramp 300 mm high and 4 m long
>>> ramp = Ramp("Ramp 2", (5000, 3500, 9000, 6200), 300, 4000)
>>> upstairs = BuildingFloor(Layout(level_2, above), lifts=(lift,), ramps=(ramp,))
>>> want = HallWayIn(
...     ("Dock door",),
...     floor=(WayFloor("*", 12, 7),),
...     mover_kg=250,
...     mover_length_mm=600,
... )
>>> crate = replace(crate, slope_pct=8)
>>> # Now find the way up to the second hall
>>> second = hall_ways([ground, upstairs], "Hall 2", [crate], want, [["Hall 2 door"]])
>>> best = second.ways[0].best
>>> best.doors, best.lifts
(('Dock door', 'L-1', 'L-2', 'Hall 2 door'), ('Freight lift',))
>>> # The checks at the lift and the ramp
>>> for place in best.places:
...     if place.kind in ("lift", "ramp"):
...         for check in place.checks:
...             print(place.name, check.what, check.value, "of", check.limit, check.unit)
Freight lift car width 1300 of 2100 mm
Freight lift car depth 1900 of 2800 mm
Freight lift car height 2400 of 2500 mm
Freight lift weight 1950.0 of 3000 kg
Ramp 2 slope 7.5 of 8 %
```

```pycon
>>> d = way_sheet(second, "Hall 2")
```

<!-- output: d as way-in-from-the-dock-lift.svg -->
![A sheet for Hall 2 with a plan of each floor. On Level 1 the route goes from the dock door to the freight lift; on Level 2 it goes from the lift over a ramp to the hall's door. The tables list each door, room, turn, the lift's car and rated load, and the ramp's slope](images/way-in-from-the-dock-lift.svg)

`slope_pct` is the steepest slope the load may be rolled up. Without it the check assumes 8.33 %, a rise
of 1 in 12, and only warns.

## Check it with every plan of a hall

[Plan a hall from one command](plan-a-hall.md) does all of this when the hall's room comes from an IFC
file and its file has a `[way_in]` part. The loads and the hall's doors are those of
[`[equipment]`](equipment-routes.md):

```toml
[room]
ifc = "building.ifc"
space = "Data hall 1"

[way_in]
dock = ["DK-1"]             # the dock's doors, by their tags or names
avoid = ["Lobby"]           # rooms and doors it must keep out of
mover_kg = 250              # the pallet jack or tug that goes in the lift too
mover_length_mm = 600
people = 2

[[way_in.floor]]            # from the structural engineer; "*" is every other room
room = "*"
rolling_kn = 12
distributed_kn_m2 = 7

[[way_in.door]]             # where the model is wrong or doesn't say
name = "D-4"
height_mm = 2550

[[way_in.lift]]
name = "Freight*"
rated_kg = 3000

[[way_in.ramp]]             # one the model doesn't have
at = "1-1"
rise_mm = 300
run_mm = 4000
```

The notes under the results then have each load's way in, and the sheet is saved as
`layout-1-way-in.svg`. The table is on the [architect's sheet](hand-a-hall-plan-over.md) too. What stops a load
is a note, and doesn't rule a layout out.

Some values are missing from most models: how high a door is, what a lift carries, what a floor is rated
for. The check assumes one for each, marks it as assumed on the sheet, and puts it on the hall's
[list of assumed values](hand-a-hall-plan-over.md) with who should confirm it. Going over an assumed value only
warns.

## Plan for a later phase

A hall that [opens in phases](open-a-hall-in-phases.md) gets its equipment more than once, and the
building may be different by then. `opens` and `shuts` give the phase from which a room or a door can be
used, and the one from which it can't:

```toml
[way_in]
dock = ["DK-1"]
opens = {"Corridor 2" = 2}  # still being built in phase 1
shuts = {"D-1" = 2}         # walled up when phase 2 starts
```

Each phase then has a way in of its own, for the hall doors it can use. Phases with the same way share
one plan.

[Each hall of a building](one-hall.md) has its own file, so each has its own way in. The way to one hall
never goes through another. When the second hall is [the first one's mirror image](mirror-a-hall.md), the
way is still worked out again, because the corridors to it are not mirrored.
