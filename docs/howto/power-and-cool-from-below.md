---
index: 183
group: "Spaces and data halls"
summary: "run a planned hall's coolant pipes and power under its raised floor: between the pedestals, with a hose or whip up through a panel into the bottom of every cabinet that uses them."
---

# Power and cool a hall from under its floor

[Power and cool a planned hall](power-and-cool-a-planned-hall.md) runs pipes and busways over the rows. In a
room with a [raised floor](raised-floor-hall.md) some or all of them can run under it instead, which keeps
water below the equipment and leaves the space over the row to the trays.

You need a hall's file with `[raised_floor]` in it.

## Put a service below

A `[[service]]` whose `elevation_mm` is below 0 runs under the floor. Heights in the file are over the panels, so
-500 is 500 mm under them. `[underfloor]` has to be in the file too. `cables = []` keeps every cable
overhead:

```toml
[raised_floor]
height = 900
weight_kg = {"GPU*" = 1470, "*" = 900}

[underfloor]
cables = []

[[service]]
kind = "coolant-supply"
back_mm = 850
elevation_mm = -500
size = "dn150"

[[service]]
kind = "coolant-return"
back_mm = 1050
elevation_mm = -500
size = "dn150"
```

Every kind of service can go there: pipes, busways, busbars and power trays. Each has its own height, so the coolant
can run below while the power stays overhead, as here.

## Plan the hall

The same in Python, for the example hall. The loads are made up, so use your own:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import finish, plan, results
>>> from ictdesign.planning.floor.hall_services import HallPower, HallService
>>> from ictdesign.planning.floor.raised import HallRaisedFloor
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.floor.underfloor import HallUnderfloor
>>> # The example hall on a 900 mm raised floor, with its power and coolant
>>> hall = replace(
...     example(),
...     raised_floor=HallRaisedFloor(900, weight_kg={"GPU*": 1470, "*": 900}),
...     underfloor=HallUnderfloor(cables=(), heat_kw={"GPU*": 12, "*": 5}),
...     power=HallPower(it_kw={"GPU*": 60, "*": 10}, liquid_pct={"GPU*": 80}),
...     service=(
...         HallService("coolant-supply", 850, -500, "dn150"),
...         HallService("coolant-return", 1050, -500, "dn150"),
...     ),
... )
>>> # Find the layout, then read what goes under the floor
>>> ask = hall.request()
>>> found = search(**{**ask, "keep": 1})
>>> best = finish(hall, found.designs, ask["rules"])[0]
>>> said = results(hall, ask["rules"], found, [best])
>>> print(next(n for n in said["notes"] if "busbar" in n))
under the floor, 524 m of pipe, busway and busbar, and 192 openings for hoses and whips. They stand on the slab, on supports that are not placed or counted.
>>> best.under.ok
True
```

Where a pipe is asked for may be over a line of pedestals. It then moves sideways to the nearest place that is clear
of them and of the trays and services at its height:

```pycon
>>> # The two pipes under row 2
>>> supply, back = (r for r in best.layout.service_runs if r.name.startswith("Row 2 coolant"))
>>> for run in (supply, back):
...     print(f"{run.name}: {run.width_mm:.0f} mm wide, its middle at y = {run.points[0][1]:.0f} mm")
Row 2 coolant supply: 168 mm wide, its middle at y = 3706 mm
Row 2 coolant return: 168 mm wide, its middle at y = 3900 mm
```

Nothing is moved up or down. If no place within a tile is clear, the checks name what it runs into.

## Join the rows to their cooling units

A pod's cooling units feed the pipes of the row they stand in. A supply and a return main across the rows carry
the coolant to the pod's other rows, under the floor as well:

```pycon
>>> # The mains of the first pod, and the rows whose pipes join each
>>> runs = {run.name: run for run in best.layout.service_runs}
>>> for m in best.served.mains[:2]:
...     main = runs[m.name]
...     print(f"{m.name}: {m.size} for {m.flow_lpm:,.0f} L/min, {main.elevation_mm:,.0f} mm")
...     print("  joins", ", ".join(sorted(j.row for j in m.joins)))
Pod 1 coolant supply main: dn150 for 2,276 L/min, -693 mm
  joins Row 1, Row 2, Row 5, Row 6
Pod 1 coolant return main: dn150 for 2,276 L/min, -693 mm
  joins Row 1, Row 2, Row 5, Row 6
```

Each lies in a lane between the pedestals, close under the rows' pipes or over them, clear of columns, trays and
the racking's posts. Where a pod has rows on both sides of a corridor, the mains run in that corridor and the pipes
of both sides come to them. A short riser makes each join, with a shutoff valve on the row's side.

A hand reaches a valve through the panel over it, so the valves go where that panel can be lifted. One with no such
place is named, with what stands on its panel:

```pycon
>>> from collections import Counter
>>> Counter(f.kind for f in best.layout.service_fittings)
Counter({'valve': 42, 'riser': 24})
>>> # Valves under a panel that can't be lifted: none here
>>> [p.message for p in best.served.missing if p.kind == "valve-tile"]
[]
```

## Look at a cabinet from the side

[`underfloor_section`](../reference/pathways/underfloor.md) cuts through the floor. This cut goes under one
cabinet, from its front to its rear:

```pycon
>>> from ictdesign.pathways.underfloor import underfloor_section
>>> from ictdesign.spaces.hall import SectionLine
>>> # Cut the section where a hose comes up into a cabinet
>>> hose = next(c for c in best.layout.connections if c.run == supply.name)
>>> x, y, _ = hose.points[-1]
>>> line = SectionLine("A", (x, y - 1200), (x, y + 900))
>>> d = underfloor_section(best.under.raised.floor, best.layout, line)
```

<!-- output: d as underfloor-services-section.svg -->
![A cut through the raised floor under one cabinet: two pipes side by side between two pedestals, and a hose from the top of each, bending up through one opening in the panel over them](images/underfloor-services-section.svg)

Each hose turns no tighter than its least bend, passes the pedestals and stringers, and comes up at least as far
inside its panel as [the floor's rule for a cutout](underfloor-pathways.md) asks.

[The section over a row](overhead-section.md) shows both spaces at once, the power and trays overhead and the pipes
below:

```pycon
>>> from ictdesign.planning.floor.overhead import overhead_section
>>> d = overhead_section(best.layout, row="Row 5", floor=best.raised.floor)
```

<!-- output: d as underfloor-services-row.svg -->
![A cut across three rows of cabinets on the raised floor: telecom trays and busways overhead, two coolant pipes between the pedestals under the rear of the middle row, and a table of heights](images/underfloor-services-row.svg)

## See every way in

```pycon
>>> # Every connection that starts under the floor
>>> below = [c for c in best.layout.connections if c.points[0][2] < 0]
>>> Counter((c.service, c.opening) for c in below)
Counter({('coolant', 'open base'): 384})
>>> len(best.under.cutouts)
192
```

A cabinet type that lists openings in its floor is entered by one that takes the service. The rest are taken to have
an open bottom, with a rim of 50 mm all round for the frame. The hoses that come up to one cabinet through one panel
share an opening in it.

A cut panel is weaker, so [the check of the floor's loads](raised-floor-hall.md) counts these openings and says
where more pedestals are needed:

```pycon
>>> print(next(n for n in said["notes"] if "pedestals" in n))
More pedestals are needed under 184 tiles (G23, G24, G25, G26 and 180 more): a cabinet stands on a cut panel, or a corner has no pedestal.
```

`best.served.check` names each cabinet that a service doesn't reach, and why. `panel-edge` means that no panel
under it has room far enough from its edges:

```pycon
>>> # Anything wrong with the pipes? An empty list means no
>>> pipes = {run.name for run in best.layout.service_runs}
>>> problems = best.served.check(best.layout, best.design.cabling)
>>> [p.message for p in problems if p.refs[-1] in pipes]
[]
```

Every cabinet is reached here. Bends need depth: with the pipes at -420, the hoses of 72 cabinets have no room to
turn between the pipe and the panel, and each gets a `no-connection` problem.

## Look at the plan

```pycon
>>> d = plan(hall, best.design, best)
```

<!-- output: d as power-and-cool-from-below.svg -->
![The example hall in plan: six pods with their cooling units, telecom trays overhead shaded by their fill, two dashed coolant pipes under the rear of the rows of GPU cabinets and the mains that join them in the corridors, and airflow panels in the cold aisles](images/power-and-cool-from-below.svg)

The dashed bands behind the cabinets are the pipes under the floor. The pipes also count in
[the air's way under the floor](raised-floor-airflow.md): a note says where trays and pipes leave it less than the
advice asks for.

`ictutils hall-plan` draws the same plan. `--model` puts the pipes and hoses in the building model and its parts
list, where the hoses under the floor have a line of their own:

```pycon
>>> from ictdesign.planning.floor.hall_parts import materials
>>> # The pipe and the hoses to order
>>> for quantity, unit, _, name, *_ in materials(best):
...     if "hose" in name or "pipe" in name:
...         print(f"{quantity:,} {unit}: {name}")
523.827 m: 6 in / DN150 stainless pipe, schedule 10S
42 each: Shutoff valve, butterfly, for 6 in / DN150 pipe
24 each: Riser to a main, 6 in / DN150 stainless pipe, schedule 10S
384 each: Coolant hose to a cabinet, 38 mm outside, up to 0.6 m under the floor
```

## What this doesn't check

- What holds the pipes and busways. They stand on the slab, and their stands are not placed or counted. Power trays
  sit on brackets on the pedestals, as [other trays](plan-underfloor.md) do.
- The pipes from the cooling units to the building's own water, what the mains stand on, and leak detection.
- Which wiring and pipe a code allows where the space under the floor carries air. In the United States, look at NEC
  Section 300.22(C) and Article 645 with the engineer of record.
- How the air moves round the pipes. Nothing is simulated.

## Learn more

- [Plan what runs under a hall's raised floor](plan-underfloor.md): cables, airflow panels and the bonding grid.
- [Connect the services over a row to its cabinets](services-over-a-row.md): the same connections from above.
- [Run trays under a raised floor](underfloor-pathways.md).
