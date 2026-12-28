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
>>> from ictdesign.pathways.review import mark, route
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> level = Layout(Floor("Level 2", rect(0, 0, 12000, 5000), ceiling_mm=3600))
>>> level.pathways.append(
...     Pathway("T-1", ((500, 2500), (11500, 2500)), 304.8, 2700, product="generic:ladder-12x4")
... )
>>> level.barriers.append(RatedBarrier("Corridor wall", ((7000, 0), (7000, 5000)), rating_h=2))
>>> issues = route(level, "T-1").review()
>>> for issue in issues:
...     print(issue.problem.message)
T-1 crosses the 2 h Corridor wall at (7000, 2500) with no sleeve or opening there.
>>> before = mark(pathway_plan(level), issues)
```

<!-- output: before as wall-before.svg -->
![A ladder crossing a two hour wall with no opening, marked where it crosses](images/wall-before.svg)

Give the wall an opening that is marked as rated. The schedule then names the category of system to look for:

```pycon
>>> from ictdesign.pathways.drops import Sleeve
>>> level.pathway_items.append(
...     Sleeve("S-1", 7000, 2500, kind="slot", width_mm=450, depth_mm=250, rated=True)
... )
>>> route(level, "T-1").review()
[]
>>> for p in penetrations(level):
...     print(f"{p.tag}: {p.penetrant}, {p.category}, F {p.f_rating_h:g} h, in {p.sleeve}")
FS-1: cable-tray, W-L-4xxx, F 2 h, in S-1
```

In a category, `W-L` is a framed wall, `C-AJ` is concrete, floor or wall, and the 4000s are cable trays. The library names
the category and never a maker's system. That choice, and its number on the drawing, are yours.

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
