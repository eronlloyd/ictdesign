# Busways over a row

This page settles how many busways hang over a row and what size they are. The electrical engineer decides
the voltage, the paths and the rating. The structural engineer has to agree to the weight, and everyone
else with something overhead has to agree to the space.

## Why a busway

A GPU rack takes several heavy circuits. A row of twenty would need a thick bundle of cables from the
panels, and every change to the row would mean pulling more. A **busway** is one set of bars in a housing that
runs the length of the row. Each rack takes its power from a **tap box** plugged into it, and a tap box can be
added while the row runs, if its maker and the site's safety rules allow it.

!!! mep "MEP for ICT: the parts of a busway"

    - The **end feed** is the box where the busway's supply cables arrive. It is much larger than the bars, and it needs a place at the end of the row, where your cross trays run.
    - **Tap boxes** hang under or beside the bars and stick out 200 mm or more. They can be opened, so someone needs to reach them.
    - **Joints** join the lengths, and are checked for heat with a camera. They have to be seen.
    - A **meter** sits in the end feed, and often in every tap box. Each one is a device on your management network.

    For ICT, the nearest relative is a fiber raceway with exits where you want them. The difference is that this one can kill.

## Paths first

The first choice isn't the size. It is how many paths there are, and how many of them can be lost:

| | Two paths, one spare | Four paths, one spare |
| --- | --- | --- |
| Each path must carry | All of the row | A third of the row |
| Built for each kW of load | 2 kW | 1.33 kW |
| Each rack needs | Two feeds | Feeds from all four |

This hall uses four paths, A to D, and any three carry the load. It is called four to make three.

## What one busway carries

A busway of 1,000 A at 415 V, kept to 80 % of its rating because the load is continuous:

```pycon
>>> from math import ceil, sqrt
>>> # 80 % of a 1,000 A busway at 415 V, three-phase
>>> busway_kw = 0.80 * sqrt(3) * 415 * 1000 / 1000
>>> f"{busway_kw:.0f} kW"
'575 kW'
```

The fullest row in the hall has 20 GPU racks and five network racks:

```pycon
>>> # 20 GPU racks and 5 network racks in one row
>>> row_kw = 20 * 120 + 5 * 16
>>> path_kw = row_kw / 3  # with one of four paths lost
>>> row_kw, round(path_kw), ceil(path_kw / busway_kw)
(2480, 827, 2)
```

One busway isn't enough for a path, so each path takes two. **Eight busways hang over one row.**

## Ask the hall

`power_and_cooling` does the same for every row. Here is the fullest one with each size of busway:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, Services, open_places, power_and_cooling
>>> # Lay out the example hall
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> # The most loaded row, for any choice of busway
>>> def fullest(**services):
...     plan = power_and_cooling(found.layout, loads, places, Services(**services))
...     return max(plan.rows, key=lambda row: row.load_kw)
>>> # Try each size: fewer amps means more busways to hang
>>> for amps in (250, 400, 600, 800, 1000):
...     row = fullest(busway=f"track-{amps}a")
...     count = row.paths * row.busways_per_path
...     print(f"{amps:5} A: {count:2} busways, {row.used_pct} % used, {row.hung_kg_per_m} kg/m")
  250 A: 24 busways, 95.8 % used, 189.3 kg/m
  400 A: 16 busways, 89.9 % used, 160.0 kg/m
  600 A: 12 busways, 79.9 % used, 194.7 kg/m
  800 A:  8 busways, 89.9 % used, 168.0 kg/m
 1000 A:  8 busways, 71.9 % used, 221.7 kg/m
```

The 800 A busway needs no more runs than the 1,000 A one, and hangs 54 kg less from every meter. The larger
one buys room to grow instead: 28 % of it is free with a path lost, against 10 %. That is a choice to make
with the owner, not a detail.

Two paths would hang more over the row, not less:

```pycon
>>> # Two paths, one of them spare: each must carry the whole row
>>> two = fullest(paths=2, spare_paths=1)
>>> two.paths * two.busways_per_path, two.hung_kg_per_m
(10, 277.1)
```

## What it looks like

Five of the row's cabinets, with the telecommunications tray at 2.7 m and the eight busways above it in two
layers:

```pycon
>>> from ictdesign.pathways.services import RowService, check_services, over_row
>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, RackGroup, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # Five racks of the row, enough to see what hangs over it
>>> cabinet, group = rack_type("generic-cabinet-42u-600x1070"), RackGroup("row-7", "Row 7")
>>> racks = [
...     PlacedRack(Rack(cabinet, name=f"GPU{n}"), 600 * n, 1500, "south", group) for n in range(1, 6)
... ]
>>> part = Layout(Floor("Part of row 7", rect(0, 0, 4800, 4200), ceiling_mm=4000), racks=racks)
>>> services = [RowService("telecom-tray", back_mm=535, elevation_mm=2700, size="generic:ladder-24x4")]
>>> # Two layers of four busways, one for each path
>>> for layer, elevation_mm in enumerate((3160, 3495), start=1):
...     for path, back_mm in zip("ABCD", (235, 435, 635, 835)):
...         services.append(
...             RowService(
...                 "ac-busway",
...                 back_mm,
...                 elevation_mm,
...                 size="track-1000a",
...                 name=f"Busway {path}{layer}",
...             )
...         )
>>> part = over_row(part, "Row 7", services)
>>> # An empty list: nothing over the row collides
>>> check_services(part)
[]
```

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Draw only the row, not the room round it
>>> model = ifc_model(part)
>>> model.spaces = []
>>> eight = model_view(model, azimuth_deg=60, elevation_deg=12, labels=False)
```

<!-- output: eight as eight-busways.svg -->
![Five cabinets with a ladder tray over them and, above it, eight red busways in two layers of four](images/eight-busways.svg)

They fill the width of the cabinets, and the tops of the upper layer are at 3.7 m, under a ceiling of 4 m.
With the tray in the middle of the row, nothing else fits: no pipes and no second tray. The drawing leaves out the tap
boxes and the busways' own hangers, which need still more room. [Services over a row](over-a-row.md) moves the tray to make
place for the pipes.

## What it does to your design

- **There is one level left for trays along the row**, under the busways. Trays that cross the row have to pass below the busways too, or above
  all of them ([tray against busway](tray-and-busway.md)).
- **The tap boxes come before your drops.** They hang where cables want to come down. Agree a side for each: power at the rear of the cabinet, say, and data at the front.
- **Every busway is metered.** Eight for a row, over the whole hall, is well over a hundred meters that want a port.
- **The count can change late.** A different rating turns 8 busways into 12. Ask for the outside size of the whole bundle, and draw that as a box.

The weight adds up as well:

```pycon
>>> # The weight over each meter, then over the whole row of 25 racks
>>> kg_per_m = sum(run.kg_per_m for run in part.service_runs)
>>> row_m = 25 * 0.6
>>> f"{kg_per_m:.0f} kg/m, {kg_per_m * row_m / 1000:.1f} t over the row"
'222 kg/m, 3.3 t over the row'
```

Give that figure to the structural engineer early, before the ceiling's hanging points are fixed.

## What goes wrong

**One busway on each path, because it looks like enough.** With all four paths running, a row of
1,984 kW has 2,300 kW to draw on. The check takes a path away first:

```pycon
>>> # One busway to a path is too few, and the check says so
>>> short = power_and_cooling(found.layout, loads, places, Services(busways_per_path=1))
>>> print(next(p for p in short.check() if p.kind == "row"))
error (row): Row 6 draws 1,984 kW, over the 1,725 kW of its busways with 1 of 4 paths lost.
```

The way out isn't always more busways. A row that is shared by GPU racks and network racks draws less than
one of GPU racks alone, so moving racks between rows can take a layer off the ceiling.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Busway sizes and weights | One maker's data sheet, not yet checked against the document | The busway's maker |
| Voltage | 415 V, a planning default | Electrical engineer |
| Loading | 80 % of the rating; some breakers are rated for 100 % | Electrical engineer |
| Power factor | 1.0 | The rack's maker |
| Paths | Four, one spare | Owner and electrical engineer |

## Sources

The sizes are rows of [`busway.toml`](../../../reference/data/busway.md), from [Vertiv's Powerbar
iMPB data sheet](https://www.vertiv.com/4ad770/globalassets/shared/vertiv-powerbar-impb-data-sheet-sl-70397_en_na.pdf).
The 80 % rule is that of the NEC for continuous loads (NFPA 70, 210.20(A) and 215.3). Four feeds of which three
carry the load is also how the Open Compute Project's [Project
Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf), version 1.0.0, feeds a
rack.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
