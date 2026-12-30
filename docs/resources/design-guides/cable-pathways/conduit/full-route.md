# A full route, with every move

The [tray's route](../tray/full-route.md) again, in the same building and past the same things, now in conduit: a branch to a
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
>>> # A 2-hour wall, with a rated sleeve for the conduit
>>> level.barriers.append(RatedBarrier("Riser room wall", ((14500, 0), (14500, 7000)), 2))
>>> level.pathway_items.append(Sleeve("S-1", 14500, 6600, diameter_mm=78, rated=True))
```

## Lay the route, move by move

One 2 in conduit, which holds 16 Cat 6A cables at 40 %. A bank of them follows the same line:

```pycon
>>> def way(name, points, z=2700):
...     od_mm = product("conduit:emt-53").outer_mm
...     return Pathway(name, points, od_mm, z, product="conduit:emt-53")
>>> # Over the duct first, then round the column
>>> before, over, after = go_over(
...     way("Main", ((500, 2000), (11000, 2000))), duct, climb_deg=45, ceiling_mm=4400
... )
>>> # Runs that meet at a point, such as Main and Row, are joined there
>>> level.pathways += [
...     before,
...     over,
...     go_around(after, column),
...     way("Row", ((1500, 2000), (1500, 6500))),
...     way("East", ((11000, 2000), (13000, 2000), (13000, 6600), (16000, 6600))),
...     way("Level 2", ((16000, 6600), (17800, 6600)), 7300),
... ]
```

## Review it

```pycon
>>> # Check all the runs together, as one route
>>> names = [way.name for way in level.pathways]
>>> issues = route(level, names).review()
>>> for issue in issues:
...     print(issue.number, issue.problem)
1 error (pull): Conduit Main runs 27.104 m with 720° of bends from Main start to Level 2 end; put a pull box in so each section is at most 30 m and 180°.
```

A tray may turn as often as it needs. This is the first thing conduit changes: the same line has eight 45s and four 90s, which is
four times what one pull may have. So it takes four boxes, one after each 180 degrees:

```pycon
>>> # Where each pull box goes, and the run it goes in
>>> places = (
...     (1500, 2000, "Main"),
...     (6200, 2000, "Main after Duct"),
...     (10400, 2000, "Main after Duct"),
...     (15100, 6600, "East"),
... )
>>> for n, (x, y, name) in enumerate(places, 1):
...     level.pathway_items.append(PullBox(f"PB-{n}", x, y, name))
>>> route(level, names).review()
[]
>>> from ictdesign.pathways.drops import pull_runs
>>> # Length and bends between the boxes
>>> for start, end, length_m, bends_deg in pull_runs(level)[0][1]:
...     print(f"{start} to {end}: {length_m:.1f} m, {bends_deg:g} degrees")
Main start to PB-1: 1.0 m, 0 degrees
PB-1 to PB-2: 5.0 m, 180 degrees
PB-2 to PB-3: 4.5 m, 180 degrees
PB-3 to PB-4: 9.3 m, 180 degrees
PB-4 to Level 2 end: 7.3 m, 180 degrees
>>> plan = pathway_plan(level)
```

<!-- output: plan as full-route.svg -->
![The conduit route in plan, with four pull boxes](images/full-route.svg)

```pycon
>>> model = ifc_model(level, detail="fine")
>>> model.spaces = []
>>> # Leave the slab out of the picture, so the riser shows
>>> model.elements = [part for part in model.elements if part.name != "Slab"]
>>> view = model_view(model, azimuth_deg=25, elevation_deg=30, labels=False)
```

<!-- output: view as full-route-3d.svg -->
![A conduit from a box over a duct, around a column, around two corners and up a wall, with a pull box after each pair of bends](images/full-route-3d.svg)

`PB-1` is also where the row's conduit leaves.

## Would you draw it this way?

Not quite. Every box is cost, a place to reach, and one more pull. Move the line 1.2 m south from the start and the column is no longer
in the way:

```pycon
>>> # The same ends by another way, with fewer bends
>>> moved = Layout(level.floor)
>>> main = way("Main", ((500, 3200), (12000, 3200), (12000, 6600), (16000, 6600)))
>>> moved.pathways += [
...     *go_over(main, duct, climb_deg=45),
...     way("Up", ((16000, 6600), (17800, 6600)), 7300),
... ]
>>> # The total bends of each run, in degrees
>>> [(names, sum(section[3] for section in sections)) for names, sections in pull_runs(moved)]
[(('Main', 'Main over Duct', 'Main after Duct', 'Up'), 450.0)]
```

That is three pulls and two boxes in place of five and four. In a tray the four bends around the column cost a few fittings. In
conduit they cost a pull, so **straighten a conduit's line before you draw it**.

## Count it

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # Only the conduit and its fittings, not the hangers
>>> for quantity, unit, part, name, sort in bom(level):
...     if "conduit" in part or sort == "element":
...         print(f"{quantity:g} {unit} {name}")
21 each Straight section, conduit:emt-53
4 each Elbow 90°, 15 in radius, conduit:emt-53
8 each Elbow 45°, 15 in radius, conduit:emt-53
4 each Pull box, 16 x 16 in
22 each Conduit strut clamp, conduit:emt-53
28 each EMT coupling, conduit:emt-53
12 each EMT box connector, conduit:emt-53
12 each Insulating conduit bushing, conduit:emt-53
```

## When something is wrong

`route` wraps a run of conduit, runs every check on it, and marks each issue where it is. This one is overfull, goes
through a duct, and is of PVC in a place that warms up:

```pycon
>>> # A run with several mistakes on purpose
>>> duct = Keepout("Duct", rect(7000, 0, 700, 2600), "duct", 2600, 3000)
>>> bad = Layout(Floor("Plant room", rect(0, 0, 18000, 5000), ceiling_mm=3300, keepouts=[duct]))
>>> bad.pathways.append(
...     Pathway(
...         "C-9",
...         ((500, 1500), (16000, 1500), (16000, 4500)),
...         60.3,
...         2800,
...         product="conduit:pvc40-53",
...     )
... )
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.review import Carried
>>> # Say what it carries and how hot and cold it gets, and the review checks those too
>>> carried = Carried(cables={"C-9": [CableLine.of("cat6a", 30)]}, low_c=5, high_c=40)
>>> found = route(bad, "C-9").review(carried)
>>> for issue in found:
...     print(issue.number, issue.problem)
1 error (conduit-obstructed): C-9 runs through Duct (duct): go around, over or under it.
2 error (conduit-fill): C-9 is 64 % full, over the 40 % limit for 30 cables: use PVC40 78.
3 warning (expansion): C-9, straight run 1: 15.5 m of PVC changes by 33 mm from 5 to 40 °C: put in 1 expansion fitting.
4 warning (expansion): C-9, straight run 2: 3 m of PVC changes by 6.4 mm from 5 to 40 °C: put in 1 expansion fitting.
>>> # Draw the plan, with each finding marked on it
>>> marked = mark(pathway_plan(bad), found)
```

<!-- output: marked as review.svg -->
![A conduit in plan with its issues marked where they are](images/review.svg)

## What the drawing still has to say

- The firestop system's number at the wall and at the slab, around the pipe and inside it.
- Which conduits are spare, and that each has a pull string and a plug.
- Where each box is reached from, and its size.
- Where the conduit is bonded.

---

Sources: NFPA 70, 344.26, 352.26 and 358.26; ANSI/TIA-569; [`pathways.drops`](../../../../reference/pathways/drops.md) and [`pathways.review`](../../../../reference/pathways/review.md). The room is made up.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
