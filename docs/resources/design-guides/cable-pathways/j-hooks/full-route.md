# A full route, with every move

The [tray's route](../tray/full-route.md) once more, in the same building and past the same things, in J-hooks: a branch to a
row, over a duct, around a column, around two corners, through a two hour wall and up through the slab.

## Set out the space

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import product
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.drops import PullBox, Sleeve
>>> from ictdesign.pathways.firestop import RatedBarrier
>>> from ictdesign.pathways.moves import go_around, go_over
>>> from ictdesign.pathways.review import mark, route
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # What stands in the way: a duct, a column, and the slab above with one opening
>>> duct = Keepout("Duct", rect(3600, 0, 700, 7000), "duct", 2550, 3000)
>>> column = Keepout("Column", rect(8000, 1900, 500, 500), "column", 0, 4400)
>>> hole = rect(15600, 6250, 800, 700)
>>> slab = Keepout("Slab", rect(0, 0, 18000, 7000), "slab", 4400, 4600, openings=(hole,))
>>> level = Layout(
...     Floor("Level 1", rect(0, 0, 18000, 7000), ceiling_mm=4400, keepouts=[duct, column, slab])
... )
>>> # A 2-hour wall, with a rated sleeve for the cables
>>> level.barriers.append(RatedBarrier("Riser room wall", ((14500, 0), (14500, 7000)), 2))
>>> level.pathway_items.append(Sleeve("S-1", 14500, 6600, diameter_mm=103, rated=True))
```

## Lay the route, move by move

A line of 4 in hooks, for up to 98 Cat 6A cables:

```pycon
>>> def way(name, points, z=2700, kind="generic:jhook-4"):
...     return Pathway(name, points, product(kind).outer_mm, z, product=kind)
>>> # Over the duct first, then round the column
>>> before, over, after = go_over(way("Main", ((500, 2000), (11000, 2000))), duct, ceiling_mm=4400)
>>> main = [before, over, go_around(after, column), way("Row", ((1500, 2000), (1500, 6500)))]
>>> east = way("East", ((11000, 2000), (13000, 2000), (13000, 6600), (16000, 6600)))
>>> upstairs = way("Level 2", ((16000, 6600), (17800, 6600)), 7300)
>>> level.pathways += [*main, east, upstairs]
```

## Review it

```pycon
>>> # Check all the lines together, as one route
>>> names = [way.name for way in level.pathways]
>>> for issue in route(level, names).review():
...     print(issue.number, issue.problem)
1 error (climb): East to Level 2 goes straight up 4600 mm: a hook holds cable from below, not cable that hangs past it. Take the cables up in a conduit or a tray.
```

The duct, the column and the corners cost nothing but a few hooks. The riser is what hooks can't do. So the last hook hands the
cables to conduits, close to the riser, and they come out again above:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.transitions import conduits_for
>>> # How many 3 in conduits would the riser need?
>>> full = [CableLine.of("cat6a", 96)]
>>> len(conduits_for(full, "emt-78"))
2
>>> # Stop the hooks before the wall, and take two conduits through it and up
>>> level.pathways[:] = [
...     *main,
...     way("East", ((11000, 2000), (13000, 2000), (13000, 6600), (14900, 6600))),
...     *(
...         way(f"C-{n} {part}", points, z, "conduit:emt-78")
...         for n, y in ((1, 6530), (2, 6670))
...         for part, z, points in (
...             ("low", 2700, ((15000, y), (16000, y))),
...             ("high", 7300, ((16000, y), (17200, y))),
...         )
...     ),
... ]
>>> # Check the hooks and the conduits, each as a route of their own
>>> hooked = [way.name for way in level.pathways if "jhook" in way.product]
>>> piped = [way.name for way in level.pathways if "emt" in way.product]
>>> route(level, hooked).review(), route(level, piped).review()
([], [])
>>> plan = pathway_plan(level)
```

<!-- output: plan as full-route.svg -->
![The J-hook route in plan, with two conduits at the riser](images/full-route.svg)

```pycon
>>> model = ifc_model(level, detail="fine", share=True)
>>> model.spaces = []
>>> # Leave the slab out of the picture, so the riser shows
>>> model.elements = [part for part in model.elements if part.name != "Slab"]
>>> view = model_view(model, azimuth_deg=25, elevation_deg=30, labels=False)
```

<!-- output: view as full-route-3d.svg -->
![A line of J-hooks over a duct, around a column and around two corners, that changes to two conduits to rise through the slab](images/full-route-3d.svg)

## Count it

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> for quantity, unit, part, name, sort in bom(level):
...     if sort == "element" or "hook" in part:
...         print(f"{quantity:g} {unit} {name}")
27 each J-hook, generic:jhook-4
6 each Straight section, conduit:emt-78
4 each Elbow 90°, 36 in radius, conduit:emt-78
27 each J-hook fastener (beam clamp, screw or anchor)
```

## When something is wrong

`route` wraps a run of hooks, runs every check on it, and marks each issue where it is. Here is a run with too many
cables that also goes through a duct:

```pycon
>>> from ictdesign.pathways.review import Carried
>>> # A line with several mistakes on purpose
>>> duct = Keepout("Duct", rect(6000, 0, 700, 2600), "duct", 2600, 3000)
>>> bad = Layout(Floor("Level 3", rect(0, 0, 12000, 4000), ceiling_mm=3300, keepouts=[duct]))
>>> bad.pathways.append(way("H-9", ((500, 2000), (11500, 2000)), kind="generic:jhook-2"))
>>> # Say what it carries, and the review checks the load as well
>>> found = route(bad, "H-9").review(Carried(cables={"H-9": [CableLine.of("cat6a", 60)]}))
>>> for issue in found:
...     print(issue.number, issue.problem)
1 error (hook-obstructed): H-9 runs through Duct (duct): go around, over or under it.
2 error (hook-count): H-9: 60 cables, and the 2 in hook holds 25: use a larger hook or add a parallel run.
>>> # Draw the plan, with each finding marked on it
>>> marked = mark(pathway_plan(bad), found)
```

<!-- output: marked as review.svg -->
![A run of J-hooks in plan with its two issues marked where they are](images/review.svg)

## Before you issue it

- **Counts** are checked for the cable you specify, not Cat 5e, with room for growth.
- **Every fastener** is named, and suits the structure it is fixed to.
- **Nothing hangs** from the ceiling grid, its wires, pipes or ducts.
- **Firestop**: hooks stop at a rated wall, and the cables go through in a sleeve. See
  [penetrations and firestop](penetrations.md).
- **Air spaces**: hooks and ties above a ceiling used for return air are listed for it, as the cable is.
- **Power** has its own supports, and the distance from it is on the drawing.

---

Sources: ANSI/TIA-569; Belden, [installing J-hooks](https://www.belden.com/blog/installing-j-hooks-avoid-these-mistakes-to-maintain-network-uptime); [`pathways.review`](../../../../reference/pathways/review.md). The room is made up.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
