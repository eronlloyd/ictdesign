# Pull boxes and branches

A tray divides at a tee. A conduit has no tee a cable could be pulled through, so it divides in a box, and changes size in
one too.

## Pull boxes

Where a run is too long or turns too often, a pull box starts a new pull. Three rules:

1. **Put it in a straight part.** A box is not a bend. Cables go in one end and out of the other.
2. **Make it long enough.** For a straight pull the usual rule is 8 times the conduit's trade size.
3. **Put it where a person can reach it**, with a ladder and both hands.

Here is one run with three bends, and the same run with a box after the first:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import product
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
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.drops import PullBox
>>> from ictdesign.pathways.review import Carried, mark, route
>>> # A run with four turns of 90 degrees, and no pull box yet
>>> floor = Layout(Floor("Level 1", rect(0, 0, 16000, 7000), ceiling_mm=3300))
>>> floor.pathways.append(
...     conduit("C-1", ((500, 1000), (9000, 1000), (9000, 3500), (14500, 3500), (14500, 6500)))
... )
>>> before = route(floor, "C-1").review()
>>> for issue in before:
...     print(issue.problem)
error (pull): Conduit C-1 runs 19.5 m with 270° of bends from C-1 start to C-1 end; put a pull box in so each section is at most 30 m and 180°.
>>> # Draw the plan, with each finding marked on it
>>> plan = mark(pathway_plan(floor), before)
```

<!-- output: plan as three-bends.svg -->
![A conduit in plan with three bends, marked as too many for one pull](images/three-bends.svg)

```pycon
>>> # A pull box in the middle makes it two pulls of 180 degrees
>>> floor.pathway_items.append(PullBox("PB-1", 11500, 3500, "C-1"))
>>> route(floor, "C-1").review()
[]
```

A conduit body, such as an LB, looks like a neat way to turn. Its cover comes off, but the cables inside turn through a
few inches. Many owners forbid them on telecom, and the library warns.

## A branch

Two conduits leave, one arrives, and a person stands at the box to send each cable its way:

```pycon
>>> # One conduit in, two smaller ones out, all meeting at the box
>>> split = Layout(Floor("Level 1", rect(0, 0, 9000, 5000), ceiling_mm=3300))
>>> split.pathways += [
...     conduit("C-1", ((400, 1500), (4500, 1500)), "emt-78"),
...     conduit("C-1 on", ((4500, 1500), (8600, 1500)), "emt-53"),
...     conduit("C-2", ((4500, 1500), (4500, 4600)), "emt-53"),
... ]
>>> split.pathway_items.append(PullBox("PB-1", 4500, 1500, "C-1"))
>>> route(split, ["C-1", "C-1 on", "C-2"]).review()
[]
>>> view = look(split)
```

<!-- output: view as branch.svg -->
![A 3 in conduit that ends in a box, and two 2 in conduits that leave it](images/branch.svg)

A box is also where a conduit changes size. There is no reducer: a cable would catch on its edge.

## How large a box

For a straight pull, eight times the trade size of the largest conduit. Where cables turn in the box, the code's rule for
angle pulls asks for more, and the largest cable's bend radius may ask for more still:

```pycon
>>> from ictdesign.pathways.conduit_parts import box_length_mm
>>> # The shortest box for a straight pull, for each conduit size
>>> for size in (27, 53, 78, 103):
...     print(size, round(box_length_mm(size)), "mm")
27 203 mm
53 406 mm
78 610 mm
103 813 mm
```

## Crossing

Conduits cross like pipes: one steps over the other, or runs a level higher from the start. Each step costs 180 degrees, so
sort the levels out on the drawing and not on the ladder.

## Watch for

- **A box above a closed ceiling.** It needs an access door, or it doesn't exist.
- **A box used as a corner.** Bends belong outside the box, in elbows.
- **Splices in a pull box.** For telecom cable, none.

---

Sources: NFPA 70, 314.28 (pull boxes); ANSI/TIA-569; [`data/conduit_fittings.toml`](../../../../reference/data/conduit_fittings.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
