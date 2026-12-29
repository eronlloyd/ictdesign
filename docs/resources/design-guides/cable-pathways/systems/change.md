# Change a system

The review of [the room](analyze.md) found three conduits running through a supply duct. In a crowded ceiling you rarely want to move
a whole run: the trays beside it already work. This page moves only the stretch that is in the way.

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # The hall from the earlier pages: a duct, three cabinets, three trays and three conduits
>>> duct = Keepout("Supply duct", rect(5000, 0, 700, 5000), "duct", 2950, 3350)
>>> room = Floor("North end", rect(0, 0, 12000, 5000), ceiling_mm=3900, keepouts=[duct])
>>> hall = Layout(room)
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for name, x, y in (("MDA", 700, 182), ("A1", 2700, 3700), ("B1", 7700, 3700)):
...     _ = hall.place(Rack(cabinet, name=name), x, y)
>>> def tray(name, *points):
...     return Pathway(name, points, 304.8, 2700, product="generic:ladder-12x4")
>>> def conduit(name, *points):
...     return Pathway(name, points, 55.8, 3100, product="conduit:emt-53")
>>> hall.pathways += [
...     tray("Main", (500, 1000), (11500, 1000)),
...     tray("Tray 12", (8000, 1000), (8000, 4500)),
...     tray("Tray 9", (3000, 1000), (3000, 4500)),
... ]
>>> first = conduit("C", (500, 1700), (10500, 1700), (10500, 4500))
>>> hall.pathways += conduit_array(first, columns=3, rows=1, spacing_mm=120)
>>> trays = systems.create(hall, "Trays", connected_to="Main")
>>> _ = trays.rename_pathways(trays.branch_names())
>>> backbone = systems.create(hall, "Backbone", ["C-A1", "C-A2", "C-A3"])
```

## Move one stretch

`between` picks a stretch between any two places on a pathway, and `elevate` gives it a new height. The conduit is cut there, the bends
at each end are made, and the rest stays where it was. Do it for all three:

```pycon
>>> # Move one stretch of every conduit to a new height, and leave the rest
>>> def dip(layout, start_mm, end_mm, z_mm):
...     run = systems.get(layout, "Backbone")
...     for pathway in run.pathways:
...         y = pathway.points[0][1]
...         run.between((start_mm, y), (end_mm, y)).elevate(z_mm)
...     return run
>>> from copy import deepcopy
>>> from ictdesign.pathways.review import route
>>> # Work on a copy, so the real layout stays as it is
>>> trial = deepcopy(hall)
>>> run = dip(trial, 4300, 6400, 2850)
>>> for finding in route(trial, "Backbone").review():
...     print(finding.problem)
error (pull): Conduit C-A1 runs 13.008 m with 270° of bends from C-A1 start to C-A1~3 end; put a pull box in so each section is at most 30 m and 180°.
error (pull): Conduit C-A2 runs 12.768 m with 270° of bends from C-A2 start to C-A2~3 end; put a pull box in so each section is at most 30 m and 180°.
error (pull): Conduit C-A3 runs 12.528 m with 270° of bends from C-A3 start to C-A3~3 end; put a pull box in so each section is at most 30 m and 180°.
warning (support-clash): A hanger rod of pathway:C-A1~2:1:support:1 runs through Supply duct (duct): move the support along the tray or hang it from a bridge across.
```

An edit changes the layout it is given, so this one works on a copy. The conduits now clear the duct, and the move had two costs that a
drawing wouldn't mention. The four bends of the dip bring each pull to 270 degrees, and one trapeze
landed where its rod would go through the duct.

```pycon
>>> from ictdesign.ifc import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # A 3D view, without the room itself or labels
>>> def look(layout, **options):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=30, elevation_deg=35, labels=False, **options)
>>> first_try = look(trial)
```

<!-- output: first_try as change-first.svg -->
![The three conduits dip under the duct's place between the two branches, on four bends each](images/change-first.svg)

## Try every position

By hand you would nudge the stretch, look, and nudge again. In code, try them all and let the review choose:

```pycon
>>> # Try each start, end and height on a fresh copy, and note what the review finds
>>> tried = {}
>>> for start in range(3300, 4900, 300):
...     for end in (6100, 6700, 7300):
...         for z in (2750, 2850, 2900):
...             trial = deepcopy(hall)
...             run = dip(trial, start, end, z)
...             kinds = {f.problem.kind for f in route(trial, "Backbone").review()}
...             tried[start, end, z] = kinds
>>> len(tried)
54
>>> # Keep the places where only the bends are left to fix
>>> clear = [place for place, kinds in tried.items() if kinds == {"pull"}]
>>> # Of those, the shortest dip
>>> best = min(clear, key=lambda place: place[1] - place[0])
>>> len(clear), best
(18, (4800, 6700, 2750))
```

`clear` holds the positions where the bends are the only problem left. `best` is the shortest of them. Its hangers fall on either side of the duct.

## Put the bends right

```pycon
>>> # Keep the old layout, then make the change for real
>>> before = deepcopy(hall)
>>> run = dip(hall, *best)
>>> for pull in run.pulls():
...     print(f"{pull.start} to {pull.end}: {pull.bends_deg:g} degrees, {pull.status}")
C-A1 start to C-A1~3 end: 270 degrees, too-many-bends
C-A2 start to C-A2~3 end: 270 degrees, too-many-bends
C-A3 start to C-A3~3 end: 270 degrees, too-many-bends
```

A pull box past the dip makes two pulls of each conduit:

```pycon
>>> from ictdesign.pathways.drops import PullBox
>>> # A pull box in each conduit, 600 mm past the dip
>>> for number, name in enumerate(("C-A1~3", "C-A2~3", "C-A3~3"), 1):
...     hall.pathway_items.append(PullBox(f"PB-{number}", best[1] + 600, 1580 + 120 * number, name))
>>> for pull in run.pulls():
...     print(f"{pull.start} to {pull.end}: {pull.bends_deg:g} degrees, {pull.status}")
C-A1 start to PB-1: 180 degrees, ok
PB-1 to C-A1~3 end: 90 degrees, ok
C-A2 start to PB-2: 180 degrees, ok
PB-2 to C-A2~3 end: 90 degrees, ok
C-A3 start to PB-3: 180 degrees, ok
PB-3 to C-A3~3 end: 90 degrees, ok
>>> route(hall, "Backbone").review()
[]
>>> done = look(hall)
```

<!-- output: done as change-done.svg -->
![The same room with a longer dip and a pull box on each conduit past it](images/change-done.svg)

Nothing is left to report. If the duct moves next month, change its line at the top, run the page again, and it finds the new place.

## What else you can do to a pick

| To | Call |
| --- | --- |
| Pick by a condition | `backbone.where("length_mm > 4000")` |
| Pick one pathway's sections | `trays.on("Main-B1")` |
| Pick a stretch | `backbone.between(start, end)` |
| Move, raise or turn it | `move(dx_mm=, dy_mm=)`, `elevate(z_mm)`, `rotate(angle_deg)` |
| Shift it sideways, or mirror it | `offset(distance_mm)`, `mirror(axis)` |
| Make it wider, or another product | `resize(width_mm=)`, `set(product=)` |
| Repeat it, or take it away | `copy(dy_mm=)`, `delete()` |

What meets a moved end follows it, and pull boxes go with the stretch they are on. For a whole pathway,
[`pathways.moves`](../../../../reference/pathways/moves.md) also goes over, under or around an obstacle by itself:
`go_under(pathway, duct)`.

[Style and label it](style.md) comes next.

---

Sources: [`pathways.systems`](../../../../reference/pathways/systems.md), [`pathways.review`](../../../../reference/pathways/review.md). The example is made up. Its limits are defaults
and still to be validated: check them against the code and the standard your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
