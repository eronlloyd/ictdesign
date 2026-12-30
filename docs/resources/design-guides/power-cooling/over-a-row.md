# Services over a row

This page settles what hangs where over a row of GPU racks: tray, busways and pipes. Nobody owns this space, so somebody has to draw it.
It should be you. You have the most crossings, the tightest bends and the last chance to say that it doesn't fit.

## Rules for sharing

1. **Water never over data or power without a pan.** Put pipes beside the tray, or below it.
2. **Power highest.** Busways are straight, seldom touched and don't mind being out of reach. Their tap boxes do have to be reached, so
   check the ladder.
3. **Data where hands go.** The tray is opened for every change. It belongs at the front and low.
4. **Every service has a way down.** Leave room for hoses to turn and for whips to pass the pipes.
5. **Leave the rods a gap.** Whatever hangs lowest sends its rods up between everything else.

## Put it all in

Five cabinets of the fullest row. The tray is over the front, the two 6 in pipes are behind it, and the eight busways are above both:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.services import RowService, check_services, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cabinet, group = rack_type("generic-cabinet-42u-600x1070"), RackGroup("row-7", "Row 7")
>>> # Five racks of the row
>>> racks = [
...     PlacedRack(Rack(cabinet, name=f"GPU{n}"), 600 * n, 1500, "south", group) for n in range(1, 6)
... ]
>>> part = Layout(Floor("Part of row 7", rect(0, 0, 4800, 4200), ceiling_mm=4000), racks=racks)
>>> # Each service has a distance behind the rack's front and a height
>>> services = [
...     RowService("telecom-tray", back_mm=200, elevation_mm=2700, size="generic:ladder-18x4"),
...     RowService("coolant-supply", back_mm=620, elevation_mm=2700, size="dn150"),
...     RowService("coolant-return", back_mm=880, elevation_mm=2700, size="dn150"),
... ]
>>> # Two layers of four busways, one for each path
>>> for layer, elevation_mm in enumerate((3160, 3495), start=1):
...     for path, back_mm in zip("ABCD", (235, 435, 635, 835)):
...         name = f"Busway {path}{layer}"
...         services.append(
...             RowService("ac-busway", back_mm, elevation_mm, size="track-1000a", name=name)
...         )
>>> # An empty list: nothing collides
>>> full = over_row(part, "Row 7", services)
>>> check_services(full)
[]
>>> # The top of the highest one
>>> max(run.elevation_mm + run.height_mm for run in full.service_runs)
3726.9
```

No problems, and the top is at 3.73 m under a 4 m ceiling. On a section, this row is finished.

## Now bring it into the cabinets

A section shows what runs along the row. It doesn't show what comes down. Each cabinet has four openings in its roof, 100 by 225 mm:

```pycon
>>> from ictdesign.pathways.connections import check_connections, connect
>>> # Now join every service to the racks below it
>>> all_in = connect(full)
>>> problems = check_connections(all_in)
>>> len([p for p in problems if p.severity == "error"])
15
>>> print(problems[0].message)
No way was found from Busway A2 into GPU1: something is in the way, or its bends have no room.
```

Eight whips, two hoses and a bundle of cables don't go through four openings. It fits **over** the row and not **into** the racks. But no
rack needs all eight busways. Each needs one from every path, so let the racks take turns: the first from the lower layer, the next from
the upper. A rack on the lower layer then has four whips:

```pycon
>>> # Leave the upper busways out, and every connection fits
>>> lower = [run for run in full.service_runs if not run.name.endswith("2")]
>>> joined = connect(replace(full, service_runs=lower))
>>> check_connections(joined)
[]
>>> # The drops to one rack
>>> for c in joined.connections:
...     if c.rack == "GPU3":
...         print(f"{c.run} into {c.opening}: {c.length_mm / 1000:.2f} m")
Row 7 coolant supply into rear left: 0.86 m
Row 7 coolant return into rear left: 0.76 m
Busway A1 into rear right: 1.66 m
Busway B1 into rear right: 1.46 m
Busway C1 into front left: 2.10 m
Busway D1 into rear right: 1.29 m
Row 7 telecom tray into over the front: 1.08 m
```

It works, with nothing to spare. Three whips share one opening, both hoses share another, and the cables go over the front.

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Draw only the row, not the room round it
>>> model = ifc_model(replace(joined, service_runs=full.service_runs))
>>> model.spaces = []
>>> from_behind = model_view(model, azimuth_deg=215, elevation_deg=28, labels=False)
```

<!-- output: from_behind as over-a-row.svg -->
![Five cabinets from behind with a tray over the front, two blue pipes behind it and eight red busways above; black whips and blue hoses come down into the openings of each roof](images/over-a-row.svg)

```pycon
>>> section = model_view(model, azimuth_deg=90, elevation_deg=0, labels=False)
```

<!-- output: section as row-section.svg -->
![The same row from its end: the tray at the front, two pipes beside it, two layers of four busways above, and the whips and hoses that bend down into the roof](images/row-section.svg)

Look at the end view before you agree to a section. The whips from the busways have to pass the pipes, and one of the tray's rods goes up
between two busways with a few centimeters on each side. The check doesn't look at rods against busways, so look yourself.

!!! mep "MEP for ICT: working space"

    Electrical codes ask for clear space in front of anything that may be opened while it is live. That space is for a person: about
    the width of their shoulders, taller than they are, and around a meter deep, more at higher voltages. No tray, pipe or rack may
    stand in it, and it isn't a storage place.

    A tap box over a row is a special case that each authority sees in its own way. Ask the electrical engineer which of their
    equipment over the racks needs working space, and draw the box. An empty box on a section stops more mistakes than a note.

## With DC, the space comes back

[Racks fed with DC](power-racks.md) need one busbar where the eight busways were:

```pycon
>>> # One DC busbar in place of eight AC busways
>>> dc_services = [*services[:3], RowService("dc-busbar", back_mm=620, elevation_mm=3160)]
>>> dc_row = connect(over_row(part, "Row 7", dc_services))
>>> check_services(dc_row), check_connections(dc_row)
([], [])
>>> max(run.elevation_mm + run.height_mm for run in dc_row.service_runs)
3391.9
```

A third of a meter comes back over the GPU racks, and most of the whips are gone. The busbar's size is a stand-in.

## What goes wrong

**The pipes go over the tray, because the tray was there first.**

```pycon
>>> # The pipes and the tray too close together, on purpose
>>> wrong = [
...     RowService("telecom-tray", back_mm=535, elevation_mm=2700, size="generic:ladder-24x4"),
...     RowService("coolant-supply", back_mm=350, elevation_mm=2900, size="dn150"),
...     RowService("coolant-return", back_mm=700, elevation_mm=2900, size="dn150"),
... ]
>>> for problem in check_services(over_row(part, "Row 7", wrong)):
...     print(problem.message)
Row 7 coolant supply runs over Row 7 telecom tray with no drip pan.
Row 7 coolant return runs over Row 7 telecom tray with no drip pan.
```

A pan can fix it. Moving the tray forward costs nothing on the day you draw it.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Openings in the roof | A generic cabinet's, 100 by 225 mm | The rack's maker |
| Height of the cabinets | 2,000 mm; a GB200 rack is taller | The rack's maker |
| Whips and hoses | Stand-ins, with 1 in hoses drawn where [2 in](pipes.md) are needed | Their makers |
| Tap boxes, clamps and flanges | Not drawn | Electrical and mechanical engineers |
| Working space | Not drawn | Electrical engineer |

A section of a whole hall is planned in the library, and so are tap boxes.

## Sources

The services are placed with [`pathways.services`](../../../reference/pathways/services.md) and joined to the cabinets with
[`pathways.connections`](../../../reference/pathways/connections.md). [The recipe for a row](../../../howto/services-over-a-row.md) shows
how to set other openings and links.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
