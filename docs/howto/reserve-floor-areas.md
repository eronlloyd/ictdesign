---
index: 126
group: "Spaces and data halls"
summary: "name a hall's floor tiles as a grid and keep areas free for a parked lift, staging or later growth: by tiles, by an exact corner and size, or near a door, checked against cabinets, corridors, walks and floor load."
---

# Reserve areas of a hall's floor

A hall needs floor for more than cabinets: a scissor lift to park, racks to unpack, a test bench, room
to grow. [`planning.floor.areas`](../reference/planning/floor/areas.md) names the floor's tiles, keeps
areas of them free, and says what each area is in the way of.

## Lay out a hall

Here are three rows of cabinets in a room with one door. Every size is an example:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A row is ten cabinets side by side
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> def row(n, y_mm, facing):
...     group = RackGroup(f"row-{n}", f"Row {n}")
...     return [
...         PlacedRack(Rack(kind, name=f"R{n}-{i + 1}"), 1800 + 600 * i, y_mm, facing, group)
...         for i in range(10)
...     ]
>>> # The dock door is a place to keep clear
>>> dock = Keepout("Dock", rect(0, 9600, 100, 1200), "door", 0, 2400)
>>> # A hall with three rows
>>> room = Layout(
...     Floor("Hall 1", rect(0, 0, 12_000, 12_000), [dock], ceiling_mm=4000),
...     racks=row(1, 1200, "south") + row(2, 4100, "north") + row(3, 7000, "south"),
... )
```

## Name the tiles

Rows of tiles are letters, from the top of the plan down, and columns are numbers from the left. After
row Z come AA and AB:

```pycon
>>> from ictdesign.planning.floor.areas import FloorGrid
>>> # Lay a 600 mm grid over the floor
>>> grid = FloorGrid.of(room, tile=600)
>>> # Which tile is this point on?
>>> grid.rows, grid.columns, grid.tile((8500, 7500))
(20, 20, 'M15')
```

`tile` can be any size, in millimeters or as text such as `"2 ft"`. `start` is a corner of any real
tile, measured from the room's corner, so that the names match the floor on site. `split` cuts each tile
into finer units:

```pycon
>>> # 2 ft tiles, starting away from the corner, split in quarters
>>> fine = FloorGrid.of(room, tile="2 ft", start=(150, "4 in"), split=4)
>>> # The tile, the part of it, and that part's size
>>> fine.tile((8500, 7500)), fine.unit((8500, 7500)), round(fine.unit_mm, 1)
('N15', 'N15.1.3', 152.4)
```

`N15.1.3` is the first row of units in tile N15, and the third unit across. Moving or splitting the
grid never moves anything on the plan.

## Reserve the areas

Give an area by its tiles, or by its corner and its size. A size is kept exactly as you give it, and is
never rounded to the grid:

```pycon
>>> from ictdesign.planning.floor.areas import ReservedArea, reserve
>>> # One area named by tiles, one by its corner and size
>>> areas = [
...     ReservedArea("Staging", tiles="Q13:S18"),
...     ReservedArea("Lift", corner=(9000, 4200), size=("6 ft 3 in", "32 in"), weight_kg=1500),
... ]
>>> # Put them on the floor
>>> planned = reserve(room, grid, areas)
```

An area that can't be read, or that isn't wholly in the room, is an error that names it and the field.

## Draw the plan

`floor_plan` draws each area with its name and size, and `add_grid` draws the tiles. The grid and the
areas are on layers of their own, so a reader can hide either:

```pycon
>>> from ictdesign.planning.floor.areas import add_grid
>>> from ictdesign.spaces.floor import floor_plan
>>> # Draw the plan with its grid
>>> d = add_grid(floor_plan(planned, clearances=False), planned, grid)
```

<!-- output: d as reserved-areas.svg -->
![A plan of three rows of cabinets in a room 12 m square, over a light grid of floor tiles with letters A to T down the left side and numbers 1 to 20 along the top. Two reserved areas are shaded orange: a lift, 1,905 by 812.8 mm, to the right of Row 2, and staging, 3,600 by 1,800 mm, near the bottom right corner](images/reserved-areas.svg)

## Check them

`check_areas` compares each area with the cabinets and the floor people work on before and behind them,
columns, door swings, corridors, other areas, and the walks to each cabinet:

```pycon
>>> from ictdesign.planning.floor.areas import check_areas
>>> # Check the areas against everything else
>>> for problem in check_areas(planned, areas):
...     print(problem.message)
Lift brings 9.50 kN/m²; the floor's rating is unknown, so this isn't checked.
```

Give the floor's rating, from the structural engineer, and the weight is checked too. An area moved up
against a row is on its working floor:

```pycon
>>> # Move the lift, and give the floor's rating
>>> moved = [areas[0], ReservedArea("Lift", corner=(6500, 5300), size=(1905, 813), weight_kg=1500)]
>>> for problem in check_areas(reserve(room, grid, moved), moved, distributed_kn_m2=7.2):
...     print(problem.message)
Lift reaches 1070 mm into the working floor of R2-10 and 5 more.
Lift brings 9.50 kN/m², more than the floor's 7.2 kN/m²: it may weigh 1,137 kg.
```

[Walks](../reference/planning/floor/walks.md) and [equipment routes](equipment-routes.md) go round a reserved area, and
name the cabinets it cuts off.

## Find a place near a door

An area with only a size and a door takes the nearest place that breaks no rule. The same hall always
gives the same place:

```pycon
>>> from ictdesign.planning.floor.areas import place_near
>>> # Or say how big it is and what it should be near
>>> carts = ReservedArea("Carts", size=(1500, 900), near="Dock")
>>> # It finds the closest free place
>>> placed, no_place = place_near(planned, [carts])
>>> found = placed.floor.keepouts[-1]
>>> found.name, found.outline[0], no_place
('Carts', (0, 8700.0), [])
```

When no place is left, `no_place` says so.

## Plan a hall around them

[Plan a hall from one command](plan-a-hall.md) keeps cabinets off the areas in the hall's file. Those near
a door are placed once the cabinets are:

```toml
[grid]
tile = "2 ft"
start = [0, 0]      # a corner of any real tile, from the room's corner
split = 4

[[area]]
name = "Staging"
tiles = "AK3:AP8"

[[area]]
name = "Lift parking"
size = ["6 ft 3 in", "32 in"]
near = "Exit"
weight_kg = 1500    # checked when [room] has distributed_kn_m2
```

A cabinet keeps 1200 mm before and behind it free of an area; the setting `beside-area` in
[the rule file](layout-rules.md) changes that. An area may stand in a corridor only where the corridor
keeps its least width beside it. The plan never holds more pods than it would without the areas, and
usually fewer: the search removes the cabinets that would stand there.

[Put a hall plan on a raised floor](raised-floor-hall.md) lays panels on the same tiles, and checks them under each area's
weight.
