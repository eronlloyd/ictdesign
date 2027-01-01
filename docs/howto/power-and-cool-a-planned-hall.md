---
index: 181
group: "Spaces and data halls"
summary: "give a planned hall its loads, stand its cooling units and air handlers, run busways, tap boxes and coolant pipes over its rows with mains between them, and check every hose, whip and bundle down to the cabinets."
---

# Power and cool a planned hall

[Plan a hall](plan-a-hall.md) finds the layouts that hold the most pods. A pod of liquid-cooled cabinets
also needs coolant distribution units (CDUs) on the floor, and busways and pipes over its rows. All of that
takes room from cabinets and trays, so it belongs in the same plan. This guide adds it to a hall's file.

It covers what is in the hall: the loads, the cooling units and air handlers, the services over the rows, the
mains between them, and what joins them to each cabinet. Of what feeds
the hall from outside, it places only medium-voltage sources, in
[Feed a hall at medium voltage](feed-a-hall-at-medium-voltage.md).

## Say what the cabinets draw

`[power]` gives each kind of cabinet a load in kW, and `liquid_pct` the share of it that the coolant takes. The
first name that fits a cabinet counts. The loads here are made up, so use your own:

```pycon
>>> from pathlib import Path
>>> from ictdesign.planning.floor.hall_file import example_texts, load
>>> # The power, and what hangs over the rows
>>> services = """[power]
... it_kw = {"GPU*" = 60, "*" = 10}
... liquid_pct = {"GPU*" = 80}
... air_handler_kw = 100
...
... [[service]]
... kind = "coolant-supply"
... back_mm = 850
... elevation_mm = 2900
... size = "dn100"
...
... [[service]]
... kind = "coolant-return"
... back_mm = 1050
... elevation_mm = 2900
... size = "dn100"
...
... [search]"""
>>> folder = Path("powered")
>>> folder.mkdir()
>>> _ = (folder / "hall.toml").write_text(example_texts()[0].replace("[search]", services))
>>> _ = (folder / "rules.toml").write_text(example_texts()[1])
>>> # Read the hall; some positions are kept for cooling units
>>> hall = load("powered/hall.toml")
>>> hall.kept_positions()
9
```

For cabinets that are a rack-scale system the library knows, `rack_systems = {"GPU*" = "dgx-gb200"}` takes
the load from the system.

Each pod keeps that many cabinet positions for its CDUs: two units for its load and a spare, each three
positions wide. The search then counts only pods that have them. `positions` under `[power]` sets another
number, and 0 stands the units outside the rows.

## Run services over the rows

Each `[[service]]` above runs one thing over the rows: a coolant pipe, an AC busway, a DC busbar or a power
tray. `back_mm` is how far its middle is behind the cabinets' front, whichever way the row faces, and
`elevation_mm` is its underside. It runs over the rows that use it, or over those that `rows = "1-4, 9"` lists.

Where each service goes is yours to say. Here the pipes are at the rear, just over the trays. Rows with no busway of
their own in the file get as many as their load needs, over everything else:

```pycon
>>> from ictdesign.planning.floor.hall_results import finish
>>> from ictdesign.planning.floor.search import search
>>> # How many pods fit now
>>> found = search(**hall.request())
>>> best = finish(hall, found.designs)[0]
>>> len(best.design.plan.pods), found.at_most
(6, 6)
```

Six pods fit, and six is the most that could. The same hall holds eight with no places kept, and the notes of
`ictutils hall-plan` say so.

```pycon
>>> from ictdesign.planning.floor.overhead import check_overhead, overhead_section
>>> # An empty list: nothing overhead runs into anything
>>> check_overhead(best.layout)
[]
>>> d = overhead_section(best.layout)
```

<!-- output: d as power-over-rows.svg -->
![A cut across three rows of the hall: telecom trays lowest, two coolant pipes over the rear of the middle row, and busways over them with a tap box under each, all on trapezes, the pod's mains behind, and a table of heights](images/power-over-rows.svg)

An empty list means that nothing runs into anything else: no tray, service, light, column or closed aisle, and no
hanger rod. A clash names both things. [See what hangs over a row](overhead-section.md) explains the drawing.

On a [raised floor](raised-floor-hall.md) a service can also run under the row:
[Power and cool a hall from under its floor](power-and-cool-from-below.md).

## Read the load and the heat

[`power_sheet`](../reference/planning/floor/power_sheet.md) shades each pod by its heat density and lists its
load:

```pycon
>>> from ictdesign.planning.floor.power_sheet import power_sheet
>>> d = power_sheet(best.served, best.layout, hall.name)
```

<!-- output: d as hall-power.svg -->
![The hall's plan with each pod shaded by its heat, its cooling units in blue, the pipes and busways over its rows, and a table of load, coolant, cooling units and heat for each pod, with stars at assumed values](images/hall-power.svg)

A star marks a number that rests on something the file doesn't give. What was assumed is listed under the plan,
such as the coolant's rise and the spare paths. Give those values in `[power]` once someone has confirmed them; [Hand a hall plan
over](hand-a-hall-plan-over.md) prints a sheet to ask for them.

Coolant is checked by row. The flow follows from the row's liquid load and the coolant's rise:

```pycon
>>> # The coolant each row needs
>>> for f in best.served.flows()[:4]:
...     print(f.row, f.liquid_kw, "kW,", f.flow_lpm, "L/min in a", f.size)
Row 2 384.0 kW, 569.1 L/min in a dn100
Row 5 384.0 kW, 569.1 L/min in a dn100
Row 6 768.0 kW, 1138.1 L/min in a dn100
Row 14 384.0 kW, 569.1 L/min in a dn100
>>> # Three rows need more than their pipes should carry
>>> wrong = [p for f in best.served.flows() if (p := f.problem())]
>>> len(wrong), wrong[0].severity
(3, 'warning')
>>> print(wrong[0].message)
Row 7 needs 1,423 L/min of coolant for 960 kW: its supply pipe of dn100 would carry 1,423 L/min, and one is meant for 1,300 L/min; dn150 is the smallest that does.
```

The next size up does for every row:

```pycon
>>> # Use larger pipes, and the list is empty
>>> larger = (folder / "hall.toml").read_text().replace("dn100", "dn150")
>>> _ = (folder / "hall.toml").write_text(larger)
>>> hall = load("powered/hall.toml")
>>> best = finish(hall, search(**hall.request()).designs)[0]
>>> [f.problem() for f in best.served.flows() if f.problem()]
[]
```

## Join the rows to their cooling units

A pod's cooling units stand in one or two of its rows and feed all of them. So the pipes over those rows reach the
units, and mains join the rows across their ends, one for supply and one for return
([`mains`](../reference/planning/floor/mains.md)). A pod with rows on both sides of a main corridor has a pair on each
side, and a link of each over the corridor's trays:

```pycon
>>> # The mains of the first pod, and the rows each one joins
>>> for m in best.served.mains[:6]:
...     print(f"{m.name}: {m.size}, {m.flow_lpm:,.0f} L/min, {[j.row for j in m.joins]}")
Pod 1 coolant supply main 1: dn150, 2,276 L/min, ['Row 5', 'Row 1']
Pod 1 coolant return main 1: dn150, 2,276 L/min, ['Row 5', 'Row 1']
Pod 1 coolant supply main 2: dn150, 2,276 L/min, ['Row 2', 'Row 6']
Pod 1 coolant return main 2: dn150, 2,276 L/min, ['Row 2', 'Row 6']
Pod 1 coolant supply link: dn150, 2,276 L/min, []
Pod 1 coolant return link: dn150, 2,276 L/min, []
```

A main is sized for all of its pod's flow, by the same rule as the pipe over a row. The larger sizes, dn200 to dn300, are
for mains only. Each main keeps clear of the columns, the trays, the busways and what they hang from. A pod with no clear
way for them is named in `best.served.missing`, and so is a row whose pipes are too small for what its units send out to
the others.

Each row's pipe turns up into its main through a short riser. Beside the riser is a shutoff valve, so one row can be
shut off while the others run ([`with_joins`](../reference/planning/floor/main_joins.md)):

```pycon
>>> # How many risers and valves there are, and where one valve is
>>> from collections import Counter
>>> fittings = best.layout.service_fittings
>>> Counter(f.kind for f in fittings)
Counter({'riser': 66, 'valve': 42})
>>> valve = next(f for f in fittings if f.kind == "valve")
>>> valve.name, valve.box_mm, valve.elevation_mm
('Row 5 coolant supply valve', (7290.0, 5815.0, 7370.0, 6031.0), 2876.2)
>>> # A valve that no hand can reach would be listed here
>>> [p.message for p in best.served.missing if p.kind == "valve-reach"]
[]
```

A valve goes in the nearest place along the pipe where nothing is in its way and one side has 300 mm free for a hand.
Its size and that room are ours until a valve is chosen ([`row_services.toml`](../reference/data/row_services.md)). The
risers that a link between two mains stands on need no valve, as every row has its own.

## Plug in the tap boxes

A cabinet's whip starts at a tap box, which plugs into the busway and holds the breaker of one circuit
([`tap_boxes`](../reference/pathways/tap_boxes.md)). Each hangs over its cabinet, clear of the trays and the busway's own
hangers. The size is the smallest that carries the circuit, unless `tap_box` under `[power]` names one:

```pycon
>>> # How many there are of each size
>>> Counter(b.size for b in best.layout.tap_boxes)
Counter({'tap-63a': 768, 'tap-32a': 352})
>>> # A busway with no room for one of its boxes would be listed here
>>> [p.message for p in best.served.missing if p.kind == "tap-box"]
[]
```

The busways hang high enough to leave room for the boxes, and for hands between them and the trays, where the ceiling
allows it.

## Hang more trapezes where a row is heavy

A row's tray, busways and pipes hang from the same trapezes where their hangers line up. Each trapeze gets the largest
rods and clamps it needs. A pipe's hangers stand far apart, so one that falls in with four busways can still be over
what a clamp holds. The hangers over that row then stand closer together
([`closer_hangers`](../reference/planning/floor/hangers.md)), at the widest spacing where each one holds its load and
runs into nothing new:

```pycon
>>> # The rows that need it, and how far apart their hangers are now
>>> for c in best.served.closer:
...     print(
...         f"{c.runs[0]} and {len(c.runs) - 1} more: {c.support_mm:,.0f} mm, "
...         f"{c.before} trapezes become {c.after}"
...     )
Row 3 tray and 6 more: 4,900 mm, 24 trapezes become 25
Row 23 tray and 6 more: 4,900 mm, 24 trapezes become 25
Row 8 busway A1 and 5 more: 2,100 mm, 9 trapezes become 13
Row 20 busway A1 and 5 more: 2,100 mm, 9 trapezes become 13
Row 28 busway A1 and 5 more: 2,100 mm, 9 trapezes become 13
```

None stands closer than 600 mm, so that a person's arms still fit between two: that least spacing is on the list for the
structural engineer to confirm. If a row is still over its rating there, the check names it with its load, and it needs
inserts in the slab.

## Cool what the coolant leaves

The coolant takes 80 % of the GPU cabinets' heat here, and none from the network cabinets. The room's air takes the
rest. `air_handler_kw = 100` stands air handlers of 100 kW along the walls for it, with one to spare
([`air_handlers`](../reference/planning/floor/air_handlers.md)):

```pycon
>>> # The heat left to the air, how many units take it, and how many have a place
>>> air = best.served.air
>>> print(f"{air.heat_kw:,.0f} kW: {air.needed} and {air.spare} spare, {len(air.units)} placed")
3,184 kW: 32 and 1 spare, 33 placed
```

They keep out of the main corridors, away from the doors, and leave the way along the wall open. When too few fit, the
check says so. Without `air_handler_kw` none are placed, for a hall that is cooled from beside or above the room.
`air_handler_spare`, `air_handler_mm` and `air_handler_kg` give yours in place of what we assume.

Their fans draw power too. Give what one unit draws as `air_handler_power_kw`, from its data sheet, and the hall's feed
counts it for each unit that stands there. Until then the results say that it isn't counted.

Where the walls have no room for that many, [cool the hall with rear doors](rear-doors-and-coolant-loops.md): each takes its
cabinet's heat before it gets to the room, and the search counts the floor they stand on.

## Follow each hose, whip and bundle

Each cabinet gets what it needs from what runs over its row: a hose from the supply and the return if the coolant
cools it, a whip from each power path, and its cables from the row's tray. Each goes into an opening in its roof that
takes it, no tighter than its least bend:

```pycon
>>> # How many feeds reach the racks from above
>>> Counter(c.service for c in best.layout.connections)
Counter({'power': 1120, 'telecom': 528, 'coolant': 384})
>>> # What is still wrong, by kind
>>> problems = best.served.check(best.layout, best.design.cabling)
>>> for kind, n in Counter(p.kind for p in problems).items():
...     print(n, kind)
72 no-connection
>>> # What one of them says
>>> print(next(p.message for p in problems if p.kind == "no-connection"))
4 of the 8 bundles from Row 1 tray into P01-SPINE1 fit. They are 57 mm thick: a cabinet at least 713 mm wide has room for all its cables down its front.
```

The network cabinets take several bundles each. Bundles share an opening, or the strip beside the equipment, side by
side and one behind the other. Here two go down each side, and a cabinet 600 mm wide has no room for more, so the check
says how wide one would have to be. Where the bundles go in by openings in the roof, it says how many more openings
would take the rest. Heavier rows need two layers of busways, and a whip from the upper layer may find no way down
between those under it: the same check names each one.
[Connect the services over a row to its cabinets](services-over-a-row.md) says how the openings are used and how to move
the cables to vertical managers.

Once the bundles are in place, each cable is as long as its way through them: along the tray from the cabinet, then down
the bundle. The bill of materials and the assembly schedule use that length:

```pycon
>>> # A cable from the first compute cabinet to the first spine, as the search had it and as it is now
>>> name = next(n for n in best.design.cabling.routes if "SPINE1" in n)
>>> name, [round(x.cabling.routes[name].length_mm) for x in (found.designs[0], best.design)]
('P01-SU01-NET to P01-SPINE1', [7894, 9221])
```

Structured cables that you connect port to port take the same way in the [building model](hall-ifc.md).

## Get it from the command

`ictutils hall-plan` does all of this for the best layout:

- `layout-1-power.svg` is the sheet above.
- `--json` gives the load, the heat and the feed of every pod and row, with what is assumed under `power`.
- `--model` adds the CDUs, air handlers, pipes, valves, busways and tap boxes to the building model with types of their own,
  and the hoses and whips to its parts list.
- `--handoff` prints the mains, shutoff valves, tap boxes and air handlers for the engineers, with every size we assumed and who
  confirms it.

With `[structure]` in the file, the hung load includes every service at its own weight, with the pipes full and the tap boxes on
([Check a hall's structural loads](structural-loads.md)). With `[buildout]`, a row's services go in with the
first pod that uses the row ([Open a hall in phases](open-a-hall-in-phases.md)).
