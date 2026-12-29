# Turns, arrays and obstacles

Turning is what makes a conduit hard to use. Each degree adds friction, and friction multiplies.

## Bends decide the pull

Two rules shape every telecom conduit:

- **No more than 100 ft (30 m)** and **no more than 180 degrees of bends** between pull points.
- **Wide elbows.** The inside radius is at least 6 times the inside diameter up to 2 in, and 10 times above that.

Most elbows on a shelf are made for power and are tighter than the second rule. The library picks the smallest listed
elbow that is wide enough:

```pycon
>>> from ictdesign.pathways.components import product
>>> from ictdesign.pathways.conduit_parts import elbow
>>> # The same conduit bends wider for telecom than for power
>>> for size in (27, 53, 103):
...     telecom, power = (elbow(product(f"conduit:emt-{size}"), kind) for kind in ("telecom", "power"))
...     print(
...         f"{size}: {telecom.radius_mm / 25.4:.0f} in for telecom, {power.radius_mm / 25.4:.1f} in for power"
...     )
27: 12 in for telecom, 5.8 in for power
53: 15 in for telecom, 9.5 in for power
103: 48 in for telecom, 16.0 in for power
```

Leave room for them. A 4 in elbow with a 48 in radius takes more than 4 ft of both walls at a corner.

Here are two 2 in and two 4 in conduits that turn a corner side by side, on their telecom elbows:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A conduit by its size: 53 is metric size 53, or 2 in
>>> def conduit(name, points, kind="emt-53", z=2700):
...     od_mm = product(f"conduit:{kind}").outer_mm
...     return Pathway(name, points, od_mm, z, product=f"conduit:{kind}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=30):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> corridor = Layout(Floor("Corridor", rect(0, 0, 6000, 4500), ceiling_mm=3300))
>>> # Four conduits side by side, each on its own radius
>>> for n, size in enumerate((53, 53, 103, 103)):
...     off = 160 * n
...     points = ((400, 1000 + off), (4600 - off, 1000 + off), (4600 - off, 4200))
...     corridor.pathways.append(conduit(f"C-{n + 1}", points, f"emt-{size}"))
>>> model = ifc_model(corridor, detail="fine", share=True)
>>> model.spaces = []
>>> view = model_view(model, azimuth_deg=25, elevation_deg=35, labels=False)
```

<!-- output: view as rack.svg -->
![Four conduits side by side that turn a corner together on shared trapezes](images/rack.svg)

Conduits that turn together look best, and take least room, with elbows of growing radius about one center. The next
section draws them that way.

## Add up the bends between two points

The total is every change of direction the cable makes between one pull point and the next, in plan and in elevation. The
sign doesn't matter: a turn left and a turn right add up, they don't cancel. By hand:

1. **Mark the pull points.** The ends of the conduit, and every pull box. The count starts again at each one.
2. **Walk the run** from one to the next and write down every bend, the climbs too.
3. **Take the angle the conduit turns through**, not the angle between its two legs. Straight on is 0, a square corner is 90.
4. **Add them**, and compare the sum with 180.

In a drawing you do this by eye, and the climbs are easy to miss on a plan. In code, make a system of the run and ask it. This one
goes over a duct and then turns a corner:

```pycon
>>> from ictdesign.pathways import systems
>>> from ictdesign.pathways.drops import PullBox, check
>>> from ictdesign.pathways.moves import go_over
>>> # A duct to cross and a corner to turn, all in one run
>>> duct = Keepout("Duct", rect(3000, 0, 700, 3000), "duct", 2550, 2900)
>>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 6000), ceiling_mm=3900, keepouts=[duct]))
>>> hall.pathways += go_over(conduit("C-3", ((500, 1500), (8000, 1500), (8000, 5500))), duct)
>>> # Name the joined conduits as one system, to measure them together
>>> run = systems.create(hall, "Backbone 3", connected_to="C-3")
>>> run.total_bend_deg()
270.0
>>> # Each bend in order, with the total up to there
>>> for bend in run.bends():
...     print(f"{bend.number}: {bend.turn_deg:g} {bend.way}, {bend.total_deg:g} so far")
1: 45 up, 45 so far
2: 45 level, 90 so far
3: 45 down, 135 so far
4: 45 level, 180 so far
5: 90 right, 270 so far
```

It is 90 degrees too many. A pull box between the duct and the corner makes two pulls of it. Then ask for each side of the box:

```pycon
>>> # Split the pull with a box, then measure each side of it
>>> hall.pathway_items.append(PullBox("PB-1", 6500, 1500, "C-3 after Duct"))
>>> run.total_bend_deg(end="PB-1"), run.total_bend_deg(start="PB-1")
(180.0, 90.0)
>>> # An empty list: nothing left to fix
>>> check(hall)
[]
>>> view = look(hall)
```

<!-- output: view as total-bend.svg -->
![A conduit that climbs over a duct on four 45 degree elbows, runs through a pull box and turns a square corner](images/total-bend.svg)

If the drawing doesn't give a bend's angle, measure the direction of the leg before it and of the leg after it, and subtract
one from the other. A leg that runs at 30 degrees and one that runs at 75 meet in a 45 degree bend. For an offset, count both
of its bends: a 30 degree offset costs 60.

[Analyze a system](../systems/analyze.md) goes on to the tension of each pull, and [Style and label a system](../systems/style.md) turns a
conduit red by itself when it is over the limit.

## An array of conduits

A bank of conduits is one conduit, copied. Draw the first one, then say how many columns stand beside it and how many
rows above it. [`pathways.arrays`](https://www.ictdesign.dev/reference/pathways/arrays/) gives every copy the same turns, as
Revit's *Parallel Conduits* tool does:

```pycon
>>> from ictdesign.pathways.arrays import conduit_array
>>> from ictdesign.pathways.detail import pathway_plan
>>> route = ((400, 600), (4200, 600), (6000, 2400), (6000, 5600))
>>> # Bend one conduit, then copy it: the others turn about the same center
>>> first = conduit("C", route, "emt-103", z=2600)
>>> bank = Layout(Floor("Corridor", rect(0, 0, 7200, 6000), ceiling_mm=3500))
>>> bank.pathways += conduit_array(first, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200)
>>> print([w.name for w in bank.pathways])
['C-A1', 'C-A2', 'C-A3', 'C-A4', 'C-B1', 'C-B2', 'C-B3', 'C-B4']
>>> model = ifc_model(bank, detail="fine", share=True)
>>> model.spaces = []
>>> array = model_view(model, azimuth_deg=215, elevation_deg=30, labels=False)
```

<!-- output: array as array.svg -->
![Two rows of four conduits that turn 45 degrees twice about shared centers, on trapezes with a strut for each row](images/array.svg)

The bends are concentric unless you say otherwise: the innermost conduit turns at the radius of its elbow, and each one
outside it at that radius plus its distance. The gaps stay even, and every conduit starts and ends its turn on the same line:

```pycon
>>> plan = pathway_plan(bank, share=True)
```

<!-- output: plan as array-plan.svg -->
![Plan of the array, with the radius of each bend and a trapeze straight across all the conduits](images/array-plan.svg)

`bends="same"` turns them all at one radius, for elbows from stock. Their turns then start at different places, so their
supports don't line up. The array then needs more than twice the trapezes, each as wide as the whole array so that its rods
miss the conduits beside the ones it holds:

```pycon
>>> from ictdesign.pathways.components import check_supports
>>> from ictdesign.pathways.trapezes import trapezes
>>> # The same bank from stock elbows, all of one radius
>>> stock = Layout(bank.floor)
>>> stock.pathways += conduit_array(
...     first, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200, bends="same"
... )
>>> # Count the trapezes: conduits that stay parallel share more of them
>>> for name, one in (("concentric", bank), ("same", stock)):
...     clashes = [p for p in check_supports(one, share=True) if p.kind == "support-clash"]
...     print(f"{name}: {len(trapezes(one, share=True))} trapezes, {len(clashes)} clashes")
concentric: 5 trapezes, 0 clashes
same: 11 trapezes, 0 clashes
```


[One trapeze carries both rows](supports.md#one-trapeze-a-strut-for-each-row), each on a strut of its own.

## Around an obstacle

[`moves`](../../../../reference/pathways/moves.md) works on a conduit too. Going around a column costs four bends, so use 45s:
four of them come to 180 degrees, which is the whole allowance for one pull.

```pycon
>>> from ictdesign.pathways.moves import go_around
>>> # A column in the way, from the floor to the ceiling
>>> column = Keepout("Column B-2", rect(5700, 1700, 600, 600), "column", 0, None)
>>> room = Layout(Floor("Room", rect(0, 0, 12000, 4000), ceiling_mm=3300, keepouts=[column]))
>>> # Four bends of 45 degrees take the conduit round it
>>> room.pathways.append(go_around(conduit("C-2", ((500, 2000), (11500, 2000))), column))
>>> from ictdesign.pathways.review import route as review_of
>>> review_of(room, "C-2").review()
[]
>>> around = pathway_plan(room)
```

<!-- output: around as around.svg -->
![A conduit that steps aside round a column on four 45 degree elbows](images/around.svg)

Often it is better to move the whole run over by the width of the column than to spend a pull's bends on it.

[Common obstacles](../obstacles.md) works through the rest.

## Watch for

- **Bends back to back.** Two elbows with nothing between them pull like one tight one. Leave a straight.
- **Three small offsets** in one pull. At 30 degrees a bend, they already come to 180.
- **An array with different sizes.** `conduit_array` copies one size. Give each size an array of its own.

---

Sources: ANSI/TIA-569 (length, bends and bend radius); Autodesk, [parallel conduits in Revit](https://help.autodesk.com/cloudhelp/2020/ENU/Revit-Model/files/GUID-CDC015AE-ECD6-4635-B2C8-6495AC2EE946.htm); [`data/conduit_fittings.toml`](../../../../reference/data/conduit_fittings.md); [`pathways.moves`](../../../../reference/pathways/moves.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
