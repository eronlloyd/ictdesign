# A full route, with every move

The same route as the other parts of this guide take, now in raceway: from the end of an equipment room to the floor
above. On its way it feeds a row, climbs over a duct, goes round a column, narrows, turns twice, passes a two hour wall
and rises through the slab.

## Set out the space

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=35):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.drops import Sleeve
>>> from ictdesign.pathways.firestop import RatedBarrier
>>> from ictdesign.pathways.moves import go_around, go_over
>>> from ictdesign.pathways.review import mark, route
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.units import in_to_mm
>>> wide, narrow = in_to_mm(12), in_to_mm(6)
>>> # What stands in the way: a duct and a column
>>> duct = Keepout("Duct", rect(3600, 0, 700, 7000), "duct", 2550, 3000)
>>> column = Keepout("Column", rect(8000, 1900, 500, 500), "column", 0, 4400)
>>> # The slab's opening and the wall's slot move with the riser, so it can be tried in two places
>>> def building(riser_y):
...     hole = rect(15600, riser_y - 350, 800, 700)
...     slab = Keepout("Slab", rect(0, 0, 18000, 7000), "slab", 4400, 4600, openings=(hole,))
...     level = Layout(
...         Floor("Level 1", rect(0, 0, 18000, 7000), ceiling_mm=4400, keepouts=[duct, column, slab])
...     )
...     level.barriers.append(RatedBarrier("Riser room wall", ((14500, 0), (14500, 7000)), 2))
...     level.pathway_items.append(
...         Sleeve("S-1", 14500, riser_y, kind="slot", width_mm=450, depth_mm=250, rated=True)
...     )
...     return level
```

## Lay the route, move by move

```pycon
>>> def lay(riser_y):
...     level = building(riser_y)
...     made = "generic:raceway-12x4"
...     # Over the duct first, then round the column
...     line = ((500, 2000), (11000, 2000))
...     main = Pathway("Main", line, wide, 2700, product=made, fitted=("trumpet-flare",))
...     before, over, after = go_over(main, duct, climb_deg=45, ceiling_mm=4400)
...     row = ((1500, 2000), (1500, 6500))
...     east = ((11000, 2000), (13000, 2000), (13000, riser_y), (16000, riser_y))
...     level.pathways += [
...         before,
...         over,
...         go_around(after, column),
...         Pathway(
...             "Row",
...             row,
...             in_to_mm(4),
...             2700,
...             product="generic:raceway-4x4",
...             fitted=("end-elbow",),
...         ),
...         Pathway("East", east, narrow, 2700, product="generic:raceway-6x4"),
...         Pathway(
...             "Level 2",
...             ((16000, riser_y), (17800, riser_y)),
...             narrow,
...             7300,
...             product="generic:raceway-6x4",
...         ),
...     ]
...     return level
```

## Review it

```pycon
>>> # First try, with the riser out in the open
>>> level = lay(riser_y=5350)
>>> backbone = route(level, [way.name for way in level.pathways])
>>> issues = backbone.review()
>>> for issue in issues:
...     print(issue.number, issue.problem.message)
1 The riser of East and Level 2 is 4.29 m tall with no wall within 24 in to fix it to: move it to a wall, or stand it in a frame.
>>> # Draw the plan, with each finding marked on it
>>> first = mark(pathway_plan(level), issues)
```

<!-- output: first as raceway-route-first.svg -->
![The first layout in plan, with the riser marked](images/raceway-route-first.svg)

The riser stands in the open, with nothing behind it. Moving it beside the south wall gives it something to be fixed
to. The raceway narrows from 12 x 4 to 6 x 4 in after the row has left, and that takes one adapter.

```pycon
>>> # Move the riser, and check again
>>> level = lay(riser_y=6600)
>>> backbone = route(level, [way.name for way in level.pathways])
>>> [issue.problem.kind for issue in backbone.review()]
[]
>>> plan = pathway_plan(level)
```

<!-- output: plan as raceway-route.svg -->
![The finished layout in plan, the riser beside the wall](images/raceway-route.svg)

Without the slab in the way, the whole of it can be seen:

```pycon
>>> open_model = ifc_model(level, detail="fine")
>>> open_model.spaces = []
>>> # Leave the slab out of the picture, so the riser shows
>>> open_model.elements = [part for part in open_model.elements if part.name != "Slab"]
>>> view = model_view(open_model, azimuth_deg=25, elevation_deg=30, labels=False)
```

<!-- output: view as raceway-route-3d.svg -->
![The route in three dimensions: a branch, over the duct, round the column, an adapter, two bends and a riser](images/raceway-route-3d.svg)

## Count it

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> print(f"{backbone.length_mm / 1000:.1f} m of raceway")
26.8 m of raceway
>>> # Only the raceway and its fittings, not the hangers
>>> for quantity, unit, part, name, level_ in bom(level):
...     if level_ == "element":
...         print(f"{quantity:g} {unit} {name}")
11 each Straight section, generic:raceway-12x4
3 each Straight section, generic:raceway-4x4
8 each Straight section, generic:raceway-6x4
1 each Adapter to 6 x 4 in, generic:raceway-12x4
2 each Horizontal bend 90°, generic:raceway-6x4
4 each Horizontal bend 45°, generic:raceway-12x4
1 each Horizontal tee with a 6 x 4 in branch, generic:raceway-12x4
1 each Adapter to 4 x 4 in, generic:raceway-6x4
1 each Vertical outside bend 90°, generic:raceway-6x4
1 each Vertical inside bend 90°, generic:raceway-6x4
2 each Vertical outside bend 45°, generic:raceway-12x4
2 each Vertical inside bend 45°, generic:raceway-12x4
1 each Vertical outside bend 90°, generic:raceway-4x4
```

The row's branch is 4 x 4 in. No one makes a tee that small off a 12 x 4 in run, so the library takes the 6 x 4 in one
and an adapter.

## What the drawing still has to say

- The firestop device at the wall and at the slab, and that the raceway stops on each side of it.
- Which maker's parts, since the two join only through an adapter.
- How many cords each run holds, and how many it may.

The room is made up.

---

Sources: [`pathways.moves`](../../../../reference/pathways/moves.md) and [`pathways.review`](../../../../reference/pathways/review.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. FiberGuide is a trademark of CommScope, and FiberRunner of Panduit.
