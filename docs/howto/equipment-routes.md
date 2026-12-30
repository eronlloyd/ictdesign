---
index: 119
group: "Spaces and data halls"
summary: "find how a crated cabinet or a lift gets from a hall's door to every rack: the longest route, its tightest place, and the racks it can't get to, with the door, column, tray or turn that stops it."
---

# Check equipment routes

A cabinet has to get to its place, and a lift has to follow it later. A door, a corridor, a column in
an aisle, a tray overhead or a tight turn can each stop one.
[`planning.floor.equipment`](../reference/planning/floor/equipment.md) finds the way for each load from
the doors equipment may use to every cabinet of a floor plan, and says what stops it where there is no
way.

## Lay out a hall

Here are three rows of cabinets, with a column in the aisle between Row 1 and Row 2. Equipment comes in
by the dock door. Every size is an example:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A small room with three rows of ten cabinets
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> def row(n, y_mm, facing):
...     group = RackGroup(f"row-{n}", f"Row {n}")
...     return [
...         PlacedRack(Rack(kind, name=f"R{n}-{i + 1}"), 3000 + 600 * i, y_mm, facing, group)
...         for i in range(10)
...     ]
>>> # The way in, and a column in the aisle
>>> dock = Keepout("Dock", rect(0, 700, 100, 1500), "door", 0, 2400)
>>> column = Keepout("C1", rect(6200, 4070, 300, 600), "column")
>>> room = Layout(
...     Floor("Hall 1", rect(0, 0, 12_000, 12_000), [dock, column], ceiling_mm=4000),
...     racks=row(1, 3000, "south") + row(2, 5900, "north") + row(3, 8700, "south"),
... )
```

## Say what has to move

A `Load` has the size and weight of what moves, with its pallet jack or its wheels, and `side_mm`, the
room to keep on each side of it. Take them from the maker's data and from the people who will move it:

```pycon
>>> from ictdesign.planning.floor.equipment import Load, add_route, equipment_routes
>>> # The crate's width, length and height in mm, its weight in kg, and room beside it
>>> crate = Load("Crated cabinet", 1300, 1000, 2200, 1200, side_mm=100)
>>> # Find a way from the dock to every cabinet
>>> found = equipment_routes(room, crate, "Dock")
>>> way = found.longest
>>> way.rack, round(way.length_m, 1), way.turns
('R3-10', 17.6, 2)
```

`"Dock"` names the doors the load may use. Any other door is left alone, however wide it is.

## Draw the longest route

`add_route` draws a route on the floor plan, on a layer of its own. The bar marks the tightest place on
the way, with its width:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> # Draw the longest way on the plan
>>> d = add_route(floor_plan(room, clearances=False), way)
```

<!-- output: d as equipment-routes.svg -->
![Three rows of cabinets in a room with a column in the first aisle. A dashed violet route runs from the dock door down the west side of the rows and along the front of Row 3 to its last cabinet, with its length beside it. A violet bar marks the door, 1500 mm wide, as its tightest place](images/equipment-routes.svg)

A load moves lengthwise and square to the building. It turns on the spot where the floor is clear for
its diagonal, or goes round a corner if it is short enough for the two ways that meet there.

## See what is in the way

`problems` says which rows a load can't get to and why, and what the plan doesn't tell. Here the floor
has no rolling load yet:

```pycon
>>> # What to look into along the way
>>> for problem in found.problems:
...     print(problem.message)
The floor has no rolling load: Crated cabinet puts up to 5.9 kN on one wheel.
```

A wider load has no room beside the column. It gets to the rest of the aisle from both ends, but not to
the racks the column stands between:

```pycon
>>> # A wider crate can't get everywhere
>>> wide = Load("Wide crate", 1300, 1200, 2200, 1200, side_mm=100)
>>> stopped = equipment_routes(room, wide, "Dock")
>>> [stop.rack for stop in stopped.cut_off]
['R1-6', 'R2-6']
>>> # Where it is stopped, and by how much
>>> print(stopped.problems[-1].message)
Wide crate can't get to Row 1 (1 rack), Row 2 (1 rack): the way is 1230 mm wide by C1; the load needs 1400 mm.
```

A taller one doesn't get past the door:

```pycon
>>> # A taller one doesn't fit through the door
>>> tall = Load("Tall crate", 1300, 1000, 2450, 1200, side_mm=100)
>>> for problem in equipment_routes(room, tall, "Dock").problems:
...     print(problem.message)
Dock is 2400 mm high; Tall crate needs 2450 mm.
The floor has no rolling load: Tall crate puts up to 5.9 kN on one wheel.
```

[Closed aisles](close-the-aisles.md) count too: a load has to fit through their doors and under their
roofs. [Reserved areas](reserve-floor-areas.md) are in the way of one as a column is.

[Get equipment from the dock to the hall](way-in-from-the-dock.md) finds the rest of the way: from the
loading dock to the hall's door, through corridors, lifts and ramps.

## Check the floor

Each wheel puts a share of the load's weight on a small spot of floor. Give the floor its rolling load,
from the structural engineer, and the check compares the two. `wheel_share` is the part of the weight
on the heaviest wheel, half of it unless you say otherwise:

```pycon
>>> from dataclasses import replace
>>> # Give the floor a rating, and the wheels are checked too
>>> structure = replace(room.floor.structure, rolling_kn=5)
>>> rated = replace(room, floor=replace(room.floor, structure=structure))
>>> for problem in equipment_routes(rated, crate, "Dock").problems:
...     print(problem.message)
Crated cabinet puts up to 5.88 kN on one wheel; the floor's rolling load is 5 kN.
```

## Check every layout of a planned hall

[Plan a hall from one command](plan-a-hall.md) checks the best layout it finds when the hall's file says
what has to move, and draws each load's longest route on the plan:

```toml
[equipment]
doors = ["Way in"]

[[equipment.load]]
name = "Crated cabinet"
length_mm = 1300
width_mm = 1000
height_mm = 2200
weight_kg = 1200
side_mm = 100       # the room to keep on each side of it

[[equipment.load]]
name = "Lift"
length_mm = 1880
width_mm = 810
height_mm = 1990
weight_kg = 900
side_mm = 100
```

A made-up room gives a door's height as `height_mm` and the floor's rolling load as `rolling_kn`. The
notes under the results have each load's longest route, its tightest place and the rows it can't get to.
What stops a load is a note, and doesn't rule a layout out.

## Check a raised floor panel by panel

The check above compares a load with one rolling load for the whole floor.
[Bring racks in over a raised floor](raised-floor-access.md) follows the routes over a raised floor's
panels, and finds the ones that have to be stronger. [Put a hall plan on a raised floor](raised-floor-hall.md)
does so for every cabinet of a planned hall.

[Check a hall's structural loads](structural-loads.md) checks the floor and the structure above it for
everything else in the hall.
