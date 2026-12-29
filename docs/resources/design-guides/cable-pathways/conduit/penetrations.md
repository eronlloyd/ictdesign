# Ends, walls, floors and bonding

A conduit goes through a wall whole. That makes it the neatest way through, and it leaves two gaps to close.

## Through a rated wall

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
>>> from ictdesign.pathways.drops import Sleeve
>>> from ictdesign.pathways.firestop import RatedBarrier, penetrations
>>> from ictdesign.pathways.review import mark, route
>>> level = Layout(Floor("Level 2", rect(0, 0, 12000, 4000), ceiling_mm=3600))
>>> # A conduit through a wall with a 2-hour fire rating, and no sleeve yet
>>> level.pathways.append(conduit("C-1", ((500, 2000), (11500, 2000))))
>>> level.barriers.append(RatedBarrier("Corridor wall", ((7000, 0), (7000, 4000)), rating_h=2))
>>> issues = route(level, "C-1").review()
>>> for issue in issues:
...     print(issue.problem.message)
C-1 crosses the 2 h Corridor wall at (7000, 2000) with no sleeve or opening there.
>>> # Draw the plan, with each finding marked on it
>>> before = mark(pathway_plan(level), issues)
```

<!-- output: before as wall-before.svg -->
![A conduit crossing a two hour wall with no sleeve, marked where it crosses](images/wall-before.svg)

```pycon
>>> # Add a rated sleeve where they cross, and the finding goes away
>>> level.pathway_items.append(Sleeve("S-1", 7000, 2000, diameter_mm=78, rated=True))
>>> route(level, "C-1").review()
[]
>>> # The schedule of openings: what goes through each one, and the rating it needs
>>> for p in penetrations(level):
...     print(f"{p.tag}: {p.penetrant}, {p.category}, F {p.f_rating_h:g} h, in {p.sleeve}")
FS-1: metallic-conduit, W-L-1xxx, F 2 h, in S-1
```

It is **sealed twice**: around the outside of the pipe, and inside it around the cables at the nearest box or end. In a
category, `W-L` is a framed wall and the 1000s are metal pipes. Plastic pipe is in the 2000s, because it melts and leaves a
hole. Its system has a collar that closes the hole as the pipe goes.

[Penetrations and firestop](../tray/penetrations.md) has the ratings, and what a listed system limits.

## Conduits as sleeves

A row of short conduits through a wall is the usual way to take a tray's cables through it. Count them as
[the transitions](../transitions.md) do, and add spares. Each has a bushing on both ends, and a bond to the tray.
[Stop short, and use sleeves](../tray/penetrations.md#stop-short-and-use-sleeves) draws them, beside the firestop devices that take their place.

## Floors

- The sleeve stands a few inches above the floor, so that water doesn't run down it.
- The riser is clamped above and below the slab. The seal carries nothing.
- A bank of sleeves needs the structural engineer's word: a row of holes can cut the steel in the slab.

## Ends

- **Every end has a bushing.** A cut edge strips cable jackets.
- **Conduit through a rated wall is firestopped twice**: around the outside, and inside around the cables. See
  [penetrations and firestop](../tray/penetrations.md).
- **Seal the end** where a conduit comes in from outside, against water, gas and animals.
- **Metal conduit is bonded** at both ends. It is no substitute for the telecom bonding conductor.
- **Leave a pull string** in every empty conduit, and label both ends.

## Bonding

A steel conduit is one conductor only while its couplings are tight. Bond it at both ends, and at each place it stops short of
a tray or a box:

| Where | How |
| --- | --- |
| End at a metal box | The connector, tight, with its locknut |
| End in the open, or by a tray | A bonding bushing, and a jumper to the tray or the busbar |
| Expansion fitting | A jumper across it, inside or out |
| Plastic conduit | Nothing to bond, so what is in it has its own conductor |

## Watch for

- **Sealing one side only.** Air moves through an open conduit, and so does smoke.
- **An outside end** left open. Water from a hand hole runs downhill into the building.
- **Spare conduits** with no plug. In a rated wall an empty pipe is still a hole.

---

Sources: NFPA 70, 300.5(G), 300.7(A), 300.21 and Article 250; UL's system categories; ANSI/TIA-607 (bonding); [`pathways.firestop`](../../../../reference/pathways/firestop.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
