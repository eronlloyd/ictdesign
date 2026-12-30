# Tray against busway

This page settles what happens where your trays cross the busways and pipes, and how far data stays from power. You and the
electrical engineer settle it together, and it is mostly your drawing that has to move, because a busway can't climb.

## Where they meet

Along a row, everything runs side by side and [one section](over-a-row.md) settles it. The trouble is at right angles: the trays that cross
from row to row. Here is one over the same five cabinets, tried at five heights:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.services import RowService, check_services, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Five racks of the row, with pipes and busways over them
>>> cabinet, group = rack_type("generic-cabinet-42u-600x1070"), RackGroup("row-7", "Row 7")
>>> racks = [
...     PlacedRack(Rack(cabinet, name=f"GPU{n}"), 600 * n, 1500, "south", group) for n in range(1, 6)
... ]
>>> part = Layout(Floor("Part of row 7", rect(0, 0, 4800, 4200), ceiling_mm=4000), racks=racks)
>>> services = [
...     RowService("coolant-supply", back_mm=620, elevation_mm=2700, size="dn150"),
...     RowService("coolant-return", back_mm=880, elevation_mm=2700, size="dn150"),
... ]
>>> for layer, elevation_mm in enumerate((3160, 3495), start=1):
...     for path, back_mm in zip("ABCD", (235, 435, 635, 835)):
...         name = f"Busway {path}{layer}"
...         services.append(
...             RowService("ac-busway", back_mm, elevation_mm, size="track-1000a", name=name)
...         )
>>> row = over_row(part, "Row 7", services)
>>> # The same row, with a tray across it at any height
>>> def crossing(elevation_mm):
...     tray = Pathway("Cross tray", ((2400, 300), (2400, 3900)), 304.8, elevation_mm, depth_mm=101.6)
...     return replace(row, pathways=[*row.pathways, tray])
>>> # Try the tray at five heights
>>> for elevation_mm in (2400, 2700, 2950, 3200, 3780):
...     problems = check_services(crossing(elevation_mm))
...     print(elevation_mm, sorted({p.kind for p in problems}) or "fits")
2400 ['pipe-above']
2700 ['service-clash']
2950 fits
3200 ['service-clash']
3780 fits
```

- At **2.4 m** the tray passes under the pipes, and needs a drip pan over it. It is also only 0.4 m over the racks, where the hoses turn.
- At **2.7 m** it runs into the pipes, and at **3.2 m** into the lower busways.
- At **2.95 m** it goes between the pipes and the busways, with a hand's width on each side.
- At **3.78 m** it goes over everything, with its top at 3.88 m under the 4 m ceiling. Nobody will ever add a cable to it.

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Draw the one that goes between the layers
>>> model = ifc_model(crossing(2950))
>>> model.spaces = []
>>> between = model_view(model, azimuth_deg=60, elevation_deg=12, labels=False)
```

<!-- output: between as crossing-between.svg -->
![Five cabinets with a tray that crosses over them between two pipes below and eight busways above](images/crossing-between.svg)

The better answer is often to cross somewhere else. The busways end where the row ends. A cross tray in the corridor beside the rows
meets only their feeders, and those can be asked to come down a wall.

!!! mep "MEP for ICT: why a busway doesn't bend"

    A busway is made of straight lengths with solid bars inside. It turns with **elbows** and splits with **tees** that are ordered to
    size, and an elbow costs height and weeks. It hangs from its own supports at a spacing its maker gives. It is fed by an **end
    feed** or a **center feed**, a box where cables from the switchboard are bolted on, and that box is bigger than the busway.

    So a tray moves and a busway stays. Ask early where the end feeds are: they sit at the end of the row, which is just where your
    trays come in.

## How far data stays from power

The question has two parts, and they are often mixed up.

**Interference.** A busway with a thousand amps in it has a magnetic field around it. It falls off quickly with distance, and it is small
when all phases carry the same current, since they cancel. What it does depends on the cable:

| Cable | Minds it? |
| --- | --- |
| Fiber | No. It has no current for a field to disturb |
| Shielded twisted pair | Little, if both ends are bonded |
| Unshielded twisted pair | Most. Run it farthest off, and cross at a right angle |
| Direct attach copper in a rack | Little: it is short and shielded |

**Safety.** Codes also keep communications cables apart from power conductors, whatever the interference, unless a barrier or an enclosure
stands between them. A busway's housing is such an enclosure. The tap boxes and whips may not be.

The distances are in ANSI/TIA-569 for telecommunications pathways and in the electrical code. This guide gives none, because the library's
clause for them hasn't been confirmed yet. Take them from your own copy of the standard and write them on the section.

## Bond the tray

A metal tray over a row of busways will some day be touched by a damaged whip. It has to be bonded, so that a breaker trips and nobody
finds out by hand. Put the bonding jumpers across every joint and the connection to the room's busbar on your drawing. [The recipe on
bonding](../../../howto/bonding.md) sizes them.

## What goes wrong

**The two are checked on two plans.** On your plan the cross tray is one line, and on the electrical plan the busway is another. Each is right.
Heights are where they collide, and heights are in neither. Put both in one model or on one section, with the underside **and the top** of
each.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Distance from data to power | None given | You, from ANSI/TIA-569 and the electrical code |
| Gap to work in between services | 25 mm at least, the library's own choice | The makers' installation manuals |
| End feeds and tap boxes | Not drawn | Electrical engineer |

## Sources

The crossings are found by [`pathways.services`](../../../reference/pathways/services.md). What hangs over a whole hall is checked tray
against tray today, and tray against the busways of every row is planned.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
