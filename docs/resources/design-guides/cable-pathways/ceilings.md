# What holds it all up

A pathway is only as strong as what it hangs from. This page starts at the structure and works down: what may be used, a
trapeze for one route, a grid for a whole room, and the ceilings that makers sell ready to hang things from.

## Four ways to hold a route

| | Use it for | Look out for |
| --- | --- | --- |
| **Its own trapezes** | One route, or a few stacked on the same rods | Rods in the way of the next trade |
| **A wall or one rod** | Narrow trays, and tight rooms | What the wall is made of |
| **A ceiling grid** | Rooms where routes will move: halls and equipment rooms | Everyone's load adds up on it |
| **Racking from the floor** | Structures that can take no more load | Floor load, and room in the aisles |

[Tray supports](tray/details.md), [conduit supports](conduit/supports.md) and [hook fasteners](j-hooks/supports.md) cover the
first two. [Racking](../../../howto/pod-racking.md) covers the last. This page is about the grid.

## What you may hang from

Slabs, beams and purlins, where the structural engineer agrees. Never pipes, ducts, sprinkler lines, or a suspended ceiling's own
wires. Ask early, with numbers: the engineer needs the load on each anchor, not "some cable tray".

## A grid of strut

Main channels hang on threaded rods, and cross channels go under them. A tray, a light or a camera can then hang from anywhere,
and move without a new hole in the slab. This room has a column and a duct in the way:

```pycon
>>> from ictdesign.pathways.grids import grid_in, in_the_way
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> # A room with a column and a duct, both in the way of a ceiling grid
>>> room = Layout(Floor("ER 1", rect(0, 0, 6000, 5000), ceiling_mm=4200))
>>> room.floor.keepouts += [
...     Keepout("Column", rect(2300, 1500, 400, 400), "column"),
...     Keepout("Duct", rect(0, 2700, 6000, 500), "duct", z_min_mm=3600, z_max_mm=4000),
... ]
>>> # Lay a strut grid over an area of the room (left, front, right, back), 3 m up
>>> grid = grid_in(room, "Grid", (600, 600, 5400, 4200), z_mm=3000, anchor="spot-insert")
>>> for problem in in_the_way(room, grid):
...     print(problem.message)
rod-3-1 of Grid runs into Duct (duct).
```

The grid moved a channel beside the column by itself. The duct needs a decision, and stopping short of it is the easy one:

```pycon
>>> # Stop the area short of the duct, and nothing is in the way
>>> grid = grid_in(room, "Grid", (600, 600, 5400, 3300), z_mm=3000, anchor="spot-insert")
>>> in_the_way(room, grid)
[]
>>> print(len(grid.members), "channels on", len(grid.hangers), "rods")
9 channels on 20 rods
```

## Add up what hangs from it

A loaded tray 4.2 m long, and a light:

```pycon
>>> from ictdesign.supports.checks import analyze
>>> from ictdesign.supports.frame_views import plan
>>> from ictdesign.supports.grids import grid_loads
>>> # Two loads on the grid, each with the area it hangs over
>>> tray, light = (900, 900, 5100, 1300), (3300, 2600, 3300, 2600)
>>> loads = grid_loads(grid, tray, 260, "Tray") + grid_loads(grid, light, 12, "Light")
>>> result = analyze(grid, loads)
>>> result.problems
()
>>> # The anchor that carries the most
>>> worst = max(result.anchors, key=lambda anchor: anchor.load_kg)
>>> print(
...     f"{worst.load_kg:.0f} kg on the most loaded anchor, which is rated for {worst.rated_kg:.0f} kg"
... )
59 kg on the most loaded anchor, which is rated for 454 kg
>>> view = plan(grid, result, columns=[(2300, 1500, 2700, 1900)], carried={"Tray": tray})
```

<!-- output: view as ceiling-grid.svg -->
![The grid from above: main channels with cross channels under them, one moved beside the column, the tray shaded across it, and the kilograms on each anchor](images/ceiling-grid.svg)

This drawing is what the structural engineer asks for. [Hang a ceiling grid of strut](../../../howto/ceiling-grid.md) makes the anchor
schedule too, and hangs a grid from beams where there is no slab.

## The ceilings makers sell

Many data halls have a structural ceiling instead: a suspended grid made to carry load, with threaded slots or bosses to hang
things from. Two numbers describe one: the load it takes **spread over its area**, and the load it takes at **one point**. The hanger
spacing decides both. At 4 by 4 ft, all with a safety factor of 2:

```pycon
>>> from ictdesign.supports.makers_grids import ratings
>>> # Compare the makers' ratings for one spacing, 4 ft by 4 ft
>>> for one in ratings():
...     if one.along_ft == one.across_ft == 4:
...         print(
...             f"{one.name}: {one.uniform_lb_per_ft2:g} lb/sq ft spread, {one.point_lb:g} lb at a point"
...         )
Tate Strut at 4 x 4 ft: 219 lb/sq ft spread, 1750 lb at a point
Tate Grid at 4 x 4 ft: 50 lb/sq ft spread, 380 lb at a point
Tate Grid+ LEC at 4 x 4 ft: 75 lb/sq ft spread, 475 lb at a point
Gordon Grid Pro at 4 x 4 ft: 34.5 lb/sq ft spread, 357 lb at a point
Armstrong DynaMax at 4 x 4 ft: 62.6 lb/sq ft spread, 380 lb at a point
Armstrong DynaMax Plus at 4 x 4 ft: 81.2 lb/sq ft spread, 1090 lb at a point
```

Compare them only at the same safety factor. One maker prints the load at which it breaks, and another half of that.

## Choose one from the layout

Let the trays say what they need. Three full 24 in ladders over a hall of 12 by 9 m:

```pycon
>>> from ictdesign.pathways.grids import hung_from
>>> from ictdesign.spaces.floor import Pathway
>>> from ictdesign.supports.makers_grids import choose
>>> # Three ladder trays across a hall, 2.7 m up
>>> hall = Layout(Floor("Hall", rect(0, 0, 12000, 9000), ceiling_mm=4200))
>>> for n, y in enumerate((2000, 4500, 7000), 1):
...     line = ((1000, y), (11000, y))
...     hall.pathways.append(Pathway(f"T-{n}", line, 609.6, 2700, product="generic:ladder-24x4"))
>>> # Every rod the trays need, with its load
>>> hung = hung_from(hall)
>>> print(len(hung), "rods, the most loaded with", round(max(one.kg for one in hung)), "kg")
24 rods, the most loaded with 118 kg
>>> # Ratings that carry those loads, the fewest hangers first
>>> for one in choose(hung, (0, 0, 12000, 9000))[:4]:
...     print(f"{one.rating.name}: {one.hangers} hangers, {one.used_pct} % used")
Tate Strut at 8 x 8 ft: 30 hangers, 41.8 % used
Tate Strut at 8 x 6 ft: 36 hangers, 41.8 % used
Tate Strut at 6 x 6 ft: 48 hangers, 31.3 % used
Tate Strut at 8 x 4 ft: 54 hangers, 41.8 % used
```

Here the point load decides, as it often does. A tray hangs from a few rods, and each rod is a point.

## Watch for

- **Loads that add up.** Trays, lights, containment, busway and people's additions all hang from one grid. Keep a running total on the
  drawing, with who owns each part.
- **Air.** A ceiling that returns air is a plenum, so jackets and tray covers have to suit it.
- **Seismic bracing.** Rods hold weight and not sway. The bracing is the structural engineer's.
- **Movement.** Rods get longer and channels sag under load. Level the tray after it is loaded, or allow for it.
- **The label.** Put the most it may carry where the next person who hangs something will see it.

---

Sources: Makers' published load tables, cited in [`data/ceiling_grids.toml`](../../../reference/data/ceiling_grids.md) and
[`data/strut.toml`](../../../reference/data/strut.md) with the document for each figure.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
