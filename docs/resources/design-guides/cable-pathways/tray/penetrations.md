# Through walls and floors: penetrations and firestop

A rated wall or floor holds back fire for a set time. A tray through it makes a hole, and the hole has to be closed with
a **listed system**: a tested set of opening, tray, cables and sealing. The system's limits are often tighter than
the tray's.

## Through, or stop short?

| | Tray goes through | Tray stops, sleeves go through |
| --- | --- | --- |
| Opening | Large, one | Several small round ones |
| Adding cables later | Reopens the seal, each time | Re-enterable sleeves need no sealing |
| Fill | The system's limit, often well under the tray's | The sleeve's limit |
| Bonding | The tray runs on | A jumper across the gap |
| Use for | Power and large cables, few changes | Data cables, which always change |

For telecom, stop short unless there is a reason not to.

## What limits a system

These figures are from two published systems, to show what to look for. The one you use will have its own:

| Limit | Ladder through concrete, C-AJ-4047 | Center-spine tray through a framed wall, W-L-4021 |
| --- | --- | --- |
| Largest tray | 18 in wide, 4 in deep | 24 in wide, 4 in deep |
| Cables in the opening | 21 % of the tray, at 3 in of depth | 40 % of the tray, at 3 in of depth |
| Space round the tray | 3 to 10 in | 1 in above and below, 1/2 in at the sides |
| Opening | 576 sq in, 24 in at most | 540 sq in in steel studs |
| Supports | Rigid, both sides | Rigid, both sides |
| Rating | F 3 h, T 0 h | F 2 h, T 0 h |

The **F rating** is how long it stops flames, and it has to match the barrier. The **T rating** is how long the far
side stays cool enough. Metal tray conducts heat, so its T rating is commonly 0, and some floors require more.

The fill is the surprise. In an 18 in ladder 4 in deep:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.units import in_to_mm
>>> # Cables that fill a given share of an opening 18 in wide
>>> cable_mm2 = CableLine.of("cat6a", 1).area_each_mm2
>>> def most(share, depth_in):
...     return int(share * in_to_mm(18) * in_to_mm(depth_in) / cable_mm2)
>>> print(f"The tray may hold {most(0.50, 4)} cables. This wall system allows {most(0.21, 3)}.")
The tray may hold 509 cables. This wall system allows 160.
```

So size the opening first where a tray must go through, or let the cables spread over two.

## Draw the barrier, and let the check find the hole

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.firestop import RatedBarrier, penetrations
>>> from ictdesign.pathways.review import Carried, mark, route
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A tray through a wall with a 2-hour fire rating, and no opening yet
>>> level = Layout(Floor("Level 2", rect(0, 0, 12000, 5000), ceiling_mm=3600))
>>> level.pathways.append(
...     Pathway("T-1", ((500, 2500), (11500, 2500)), 304.8, 2700, product="generic:ladder-12x4")
... )
>>> level.barriers.append(RatedBarrier("Corridor wall", ((7000, 0), (7000, 5000)), rating_h=2))
>>> planned = Carried(kg_per_m={"T-1": 40})  # the cables it is to hold
>>> issues = route(level, "T-1").review(planned)
>>> for issue in issues:
...     print(issue.problem.message)
T-1 crosses the 2 h Corridor wall at (7000, 2500) with no sleeve or opening there.
>>> # Draw the plan, with each finding marked on it
>>> before = mark(pathway_plan(level), issues)
```

<!-- output: before as wall-before.svg -->
![A ladder crossing a two hour wall with no opening, marked where it crosses](images/wall-before.svg)

Give the wall an opening that is marked as rated. The schedule then names the category of system to look for:

```pycon
>>> from ictdesign.pathways.drops import Sleeve
>>> # Add a rated slot where they cross, and the finding goes away
>>> level.pathway_items.append(
...     Sleeve("S-1", 7000, 2500, kind="slot", width_mm=450, depth_mm=250, rated=True)
... )
>>> route(level, "T-1").review(planned)
[]
>>> # The schedule of openings: what goes through each one, and the rating it needs
>>> for p in penetrations(level):
...     print(f"{p.tag}: {p.penetrant}, {p.category}, F {p.f_rating_h:g} h, in {p.sleeve}")
FS-1: cable-tray, W-L-4xxx, F 2 h, in S-1
```

In a category, `W-L` is a framed wall, `C-AJ` is concrete, floor or wall, and the 4000s are cable trays. The library names
the category and never a maker's system. That choice, and its number on the drawing, are yours.

## Stop short, and use sleeves

For data cables this is the usual answer. The tray stops at the wall, the cables go through in **sleeves** or **firestop
devices**, and the tray starts again.

- A **sleeve** is a short conduit with a bushing on each end. It is sealed with firestop round the outside and inside it,
  and the inside seal is opened and made again for each new cable.
- A **firestop device** has the seal inside it, and it closes round the cables by itself. Several sit side by side behind one
  plate. It costs more, and it saves a visit from the firestop crew at every change.

Here are the full 12 in ladder's 339 cables through a wall, in each:

```pycon
>>> from ictdesign.pathways.sleeves import choose, openings_drawing, place
>>> # How many of each device a full tray's cables need
>>> full = CableLine.of("cat6a", 339)
>>> for name in ("conduit:emt-103", "sti-ez-path-33", "sti-ez-path-44", "hilti-cp-653-4in"):
...     found = choose(name, [full])
...     print(f"{name}: {found.ways}, each holds {found.each_holds[0]}")
conduit:emt-103: 5, each holds 83
sti-ez-path-33: 10, each holds 35
sti-ez-path-44: 4, each holds 90
hilti-cp-653-4in: 6, each holds 57
```

Ask for spare ways on the first day. A hole in a rated wall costs far more later:

```pycon
>>> # Two ways through the same wall, each with one spare
>>> wall = Layout(Floor("Corridor", rect(0, 0, 4000, 3000), ceiling_mm=3300))
>>> where = dict(lines=[full], facing_deg=90, barrier_mm=150)
>>> device = choose("sti-ez-path-44", [full], spare_ways=1)
>>> pipes = choose("conduit:emt-103", [full], spare_ways=1)
>>> wall.pathway_items += place(device, "FS-1", (2000, 1500), elevation_mm=2700, **where)
>>> wall.pathway_items += place(pipes, "SL-1", (2000, 1500), elevation_mm=2350, **where)
>>> openings = openings_drawing(wall.pathway_items)
```

<!-- output: openings as sleeve-openings.svg -->
![The openings to cut, square to the wall: firestop devices side by side behind their plates, over a row of round holes for conduit sleeves](images/sleeve-openings.svg)

```pycon
>>> from dataclasses import replace
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Keep only the sleeves and devices, for a close look
>>> model = ifc_model(wall)
>>> parts = [part for part in model.elements if part.key.startswith("sleeve:")]
>>> closeup = model_view(
...     replace(model, spaces=[], elements=parts), azimuth_deg=25, elevation_deg=20, labels=False
... )
```

<!-- output: closeup as sleeve-model.svg -->
![The same in three dimensions: firestop devices held between plates, over conduit sleeves with a bushing on each end](images/sleeve-model.svg)

Count the devices from their maker's table for your cable, as `choose` does, and leave the listing to decide the rest: the wall,
the opening and the fill have to be the ones that were tested. The tray's bond goes across the gap on a jumper.
[Take cables through a wall](../../../../howto/cable-sleeves.md) has the parts list, and `transitions.through_sleeves`, which
cuts a tray at a wall and places the row for you.

## Floors

- The slab's opening needs room for the seal all round, so it is larger than the tray.
- Support the tray above and below the slab. The seal carries nothing.
- Keep a curb or a sleeve lip above the floor, so that water doesn't run down the riser.
- Leave the opening out and [`check_moves`](risers.md) reports the slab.

## Watch for

- **Covers.** Stop them short of the wall, or use a system tested with one.
- **Dividers and liners** in the opening. The system has to include them.
- **Movement.** No expansion splice in or beside the wall. The tray is fixed there.
- **Empty openings.** Seal the spare ones the day the wall is finished.
- **A label on each side**, with the system's number, and a photo before the ceiling closes.

---

Sources: UL systems [C-AJ-4047](https://apps.rectorseal.com/fsg/systems/XHEZ.C-AJ-4047) and
[W-L-4021](https://apps.rectorseal.com/fsg/systems/XHEZ.W-L-4021), as published by a maker; NFPA 70, 300.21;
[`pathways.firestop`](../../../../reference/pathways/firestop.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
