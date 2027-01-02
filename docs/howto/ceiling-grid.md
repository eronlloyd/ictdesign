---
index: 125
group: "Pathways"
summary: "a grid of channel laid out around a room's columns and beams, what hangs from it, the load on every anchor for the structural engineer, and a bridge between beams where there is nothing to hang from."
---

# Hang a ceiling grid of strut

A trapeze holds one route of trays. A **ceiling grid** holds everything over a room: main channels on
threaded rods, with cross channels under them that a tray, a light, a camera or a containment panel can hang
from anywhere. [`supports.grids`](../reference/supports/grids.md) lays one out from
[the same channel, rods and anchors as a trapeze](pathway-assemblies.md), and
[`pathways.grids`](../reference/pathways/grids.md) fits it to a room.

## Lay it out in the room

This equipment room has a column in the middle and a duct under the slab. The column and duct can come from
[a building model](ifc.md) just as well:

```pycon
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> # A room with a column, and a duct under its ceiling
>>> room = Layout(Floor("ER 1", rect(0, 0, 6000, 5000), ceiling_mm=4200))
>>> room.floor.keepouts += [
...     Keepout("Column C1", rect(2300, 1500, 400, 400), "column"),
...     Keepout("Duct 1", rect(0, 2700, 6000, 500), "duct", z_min_mm=3600, z_max_mm=4000),
... ]
>>> from ictdesign.pathways.grids import grid_in, in_the_way
>>> # The area to cover: left, front, right, back
>>> box = (600, 600, 5400, 4200)
>>> grid = grid_in(room, "Grid", box, z_mm=3000, anchor="spot-insert")
>>> print(len(grid.members), "channels,", len(grid.hangers), "rods")
9 channels, 20 rods
```

`z_mm` is the height of the underside that things hang from. The channels are 4 ft apart at most, or
`main_mm` and `cross_mm`, and one that would run into a column moves beside it. `in_the_way` says what the
channels and rods run into:

```pycon
>>> for problem in in_the_way(room, grid):
...     print(problem)
error (frame-clash): rod-3-1 of Grid runs into Duct 1 (duct).
```

The rods of one main go through the duct. A grid 900 mm narrower misses it:

```pycon
>>> # Stop short of the duct, and nothing is in the way
>>> box = (600, 600, 5400, 3300)
>>> grid = grid_in(room, "Grid", box, z_mm=3000, anchor="spot-insert")
>>> in_the_way(room, grid)
[]
```

## Hang something from it

`grid_loads` shares a weight among the cross channels it is under or between, spread over the rectangle it
covers. Here are a run of tray with its cables, and a light at one point:

```pycon
>>> from ictdesign.supports.checks import analyze
>>> from ictdesign.supports.grids import grid_loads
>>> # Two loads, each with the area it hangs over
>>> tray, light = (900, 900, 5100, 1300), (3300, 2600, 3300, 2600)
>>> loads = grid_loads(grid, tray, 260, "Tray") + grid_loads(grid, light, 12, "Light")
>>> result = analyze(grid, loads)
>>> result.problems
()
>>> # The three checks closest to their limits
>>> for check in sorted(result.checks, key=lambda c: -c.used_pct)[:3]:
...     print(f"{check.part:<9}{check.kind:<13}{check.value:g} of {check.limit:g} {check.unit}")
cross-2  bending      92.6 of 380 N·m
cross-4  bending      84.3 of 380 N·m
cross-3  bending      88.7 of 455.3 N·m
```

[`supports.checks`](../reference/supports/checks.md) works out each channel on all its supports, and checks
its bending and sag, the channel nuts, the rods and the anchors. A support that would have to push a channel
down goes slack, and the others hold it.

## Give the structural engineer the loads

The plan has the load on every anchor, and `anchor_schedule` has the same as a table:

```pycon
>>> from ictdesign.supports.frame_views import plan
>>> d = plan(grid, result, columns=[(2300, 1500, 2700, 1900)], carried={"Tray": tray})
```

<!-- output: d as ceiling-grid.svg -->
![The grid from above: three gray main channels with cross channels under them, one main beside the square column, the tray shaded across the top, and the kilograms on each of the anchors](images/ceiling-grid.svg)

```pycon
>>> from ictdesign.parts.assembly import Placement
>>> from ictdesign.supports.checks import SCHEDULE_HEADER, anchor_schedule
>>> # One row for each anchor, then the most loaded one
>>> rows = anchor_schedule([(result, Placement(0, 0))])
>>> print(SCHEDULE_HEADER)
('Frame', 'Anchor', 'Type', 'X (mm)', 'Y (mm)', 'Z (mm)', 'Load (kg)', 'Rated (kg)')
>>> print(max(rows, key=lambda row: row[6]))
('Grid', 'rod-2-4', 'Concrete spot insert, cast in', 4150, 1454, 4200, 58.6, 453.6)
```

The ratings are in [`data/strut.toml`](../reference/data/strut.md) with their sources and need validation.
Without `anchor` the rods get an insert cast in the slab, or a clamp under steel beams, and a clamp under a slab
is refused. The slab, the anchors chosen and any seismic bracing stay with the structural engineer.

## Hang it from the beams

Under a roof there is often no slab to anchor to, only beams. With `hang_from="beams"` the rods go only
where a main passes under a beam, as few as the spacing between rods, `rod_mm`, allows:

```pycon
>>> # Under steel, hang the grid from the beams
>>> steel = Layout(Floor("ER 2", rect(0, 0, 6000, 5000), ceiling_mm=4500))
>>> steel.floor.keepouts += [
...     Keepout(f"Beam {i}", rect(x, 0, 200, 5000), "beam", z_min_mm=4100, z_max_mm=4500)
...     for i, x in enumerate((700, 2100, 3500, 4900), 1)
... ]
>>> hung = grid_in(steel, "Grid", box, z_mm=3000, hang_from="beams", rod_mm=1500)
>>> # The rods line up with the beams
>>> sorted({h.x_mm for h in hung.hangers})
[800.0, 2200.0, 3600.0, 5000.0]
```

## Bridge between two beams

When a tray runs along the beams, between them, there is nothing over it at all. `beam_bridge` puts a
channel from one beam to the next and hangs a trapeze under it. This one spans 3 m, with a 600 mm tray
nearer the first beam:

```pycon
>>> from ictdesign.supports.checks import Load
>>> from ictdesign.supports.frames import Tier, cut_list
>>> from ictdesign.supports.grids import beam_bridge
>>> # Between two beams, a bridge of strut carries the rods
>>> bridge = beam_bridge("Bridge 1", 3000, [Tier(3200, 600)], z_mm=4100, at_mm=1000)
>>> held = analyze(bridge, [Load("tier-1", 90, 127, 727, "Tray")])
>>> for problem in held.problems:
...     print(problem)
error (bending): bridge: bending reaches 538.0 N·m, over the 428.8 N·m rating.
```

A single channel is not strong enough over that length, so take two back to back:

```pycon
>>> # A double channel is strong enough
>>> bridge = beam_bridge(
...     "Bridge 1", 3000, [Tier(3200, 600)], z_mm=4100, at_mm=1000, bridge="41x83-12ga-double"
... )
>>> held = analyze(bridge, [Load("tier-1", 90, 127, 727, "Tray")])
>>> held.problems, [(a.name, a.load_kg) for a in held.anchors]
((), [('seat-1', 76.4), ('seat-2', 45.3)])
>>> # What to cut for it
>>> for row in cut_list([bridge]):
...     print(row)
(1, 'Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted', 854)
(1, 'Strut channel, 1-5/8 x 6-1/2 in, 12 gauge, back to back, slotted', 3150)
(2, 'Threaded rod, 3/8 in', 827)
```

When the beams can't take the load either, [racking](pod-racking.md) carries the trays from the floor.

## Compare the makers' ceilings

Most structural ceilings in data centers are bought as a system, and rated as a whole.
[`supports.makers_grids`](../reference/supports/makers_grids.md) has six of them, from
[`data/ceiling_grids.toml`](../reference/data/ceiling_grids.md). One maker prints an ultimate load,
another a load with a safety factor of 2 taken off, so `ratings` brings them all to 2 unless told
otherwise:

```pycon
>>> from ictdesign.supports.makers_grids import ratings
>>> # Compare the makers' ratings for 4 ft by 4 ft
>>> for r in ratings():
...     if r.along_ft == r.across_ft == 4:
...         print(f"{r.name:<34}{r.uniform_lb_per_ft2:>6g} lb/ft2{r.point_lb:>6g} lb")
Tate Strut at 4 x 4 ft               219 lb/ft2  1750 lb
Tate Grid at 4 x 4 ft                 50 lb/ft2   380 lb
Tate Grid+ LEC at 4 x 4 ft            75 lb/ft2   475 lb
Gordon Grid Pro at 4 x 4 ft         34.5 lb/ft2   357 lb
Armstrong DynaMax at 4 x 4 ft       62.6 lb/ft2   380 lb
Armstrong DynaMax Plus at 4 x 4 ft  81.2 lb/ft2  1090 lb
```

Give it the loads. `hung_from` takes them from a layout's own trapezes, each tray at its full rated load,
as a point for each rod:

```pycon
>>> from ictdesign.pathways.grids import hung_from
>>> from ictdesign.spaces.floor import Pathway
>>> # Three ladder trays, and every rod they need
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 9000), ceiling_mm=4200))
>>> for i, y in enumerate((2000, 4500, 7000), 1):
...     hall.pathways.append(
...         Pathway(f"T{i}", ((1000, y), (11000, y)), product="generic:ladder-24x4", elevation_mm=2700)
...     )
>>> hung = hung_from(hall)
>>> print(len(hung), "rods,", round(max(h.kg for h in hung)), "kg on the most loaded")
24 rods, 155 kg on the most loaded
```

`choose` tries every system and spacing, and lists those that hold it all, the fewest hangers first:

```pycon
>>> from ictdesign.supports.makers_grids import choose
>>> # Ratings that carry them, the fewest hangers first
>>> room = (0, 0, 12000, 9000)
>>> for c in choose(hung, room)[:4]:
...     print(f"{c.rating.name:<34}{c.hangers:>4} hangers{c.used_pct:>6} %")
Tate Strut at 8 x 8 ft              30 hangers  54.8 %
Tate Strut at 8 x 6 ft              36 hangers  54.8 %
Tate Strut at 6 x 6 ft              48 hangers  41.1 %
Tate Strut at 8 x 4 ft              54 hangers  54.8 %
```

`check_grid` says what is wrong with one of them:

```pycon
>>> from ictdesign.supports.makers_grids import check_grid
>>> # A wider spacing is too weak for these rods
>>> wide = next(r for r in ratings("armstrong-dynamax-plus") if r.along_ft == 8)
>>> for problem in check_grid(wide, hung, room).problems:
...     print(problem.message)
311 kg hangs at trapeze:pathway:T1:1:support:2 rod-1 and within a bay of it: with what is spread there, 254 % of what Armstrong DynaMax Plus at 8 x 4 ft takes. Hang it from more places, or use a stronger grid.
```

Points closer together than the hangers count as one, and a point and what is spread around it add up.
That is a cautious rule of ours: the makers don't say how the two combine. The ratings are for loads
straight down that don't move, were read from the makers' documents by a program, and need validation.
In [a hall's file](plan-a-hall.md), `[ceiling]` asks for the same list for the best layout.

Where nothing can hang at all, [brackets and stands of strut](strut-frames.md) hold from a wall, the floor
or a cabinet's top.
