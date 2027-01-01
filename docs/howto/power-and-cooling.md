---
index: 121
group: "Spaces and data halls"
summary: "coolant distribution units, power racks and busways on a hall's layout, each row and pod checked against its feed, and the heat density of each pod."
---

# Put power and cooling on a hall plan

A hall of racks at 120 kW or more is often short of power and cooling before it is short of floor.
[`planning.power_cooling`](../reference/planning/power_cooling.md) takes a layout from
[the hall planner](plan-a-hall.md) and puts on it what those racks need: coolant distribution units
(CDUs), busways over the rows and, for racks fed with ±400 V DC, power racks. It then says what doesn't
fit.

## What it needs

| Data | Where it goes | When left out |
|---|---|---|
| What each kind of rack draws, and how much of its heat the coolant takes | `RackLoad` | The rack's power budget or its devices' draw |
| Which positions are open | `open_places(plan)` | Nothing is placed; the check says how many to keep open |
| Coolant rise, spares, power paths, voltage | `Services` | [Planning defaults](../reference/data/planning.md), listed as assumed |
| What a row, a pod or the hall is fed | `Services`: `busways_per_path`, `pod_feed_kw`, `hall_feed_kw` | Busways are counted from the load; the pod's and the hall's feeds are not checked |

The sizes and ratings of the CDU and the power rack come from Open Compute Project specifications in
[`rack_equipment.toml`](../reference/data/rack_equipment.md), and the busways from
[`busway.toml`](../reference/data/busway.md).

## See whether the layout can be cooled

The planner's example hall holds eight pods. Its GPU cabinets are taken here as GB200 NVL72 racks:

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, open_places, power_and_cooling
>>> # Find a layout, then say what stands in it
>>> hall = example()
>>> found = search(**hall.request()).best
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> # Where can the cooling units go?
>>> plan = power_and_cooling(found.layout, loads, open_places(found.cabling.plan))
>>> # The heat of one pod, and the units it needs
>>> pod = plan.pods[2]
>>> pod.name, pod.heat_kw, pod.liquid_kw, pod.air_kw, pod.places_needed
('Pod 1', 4032.0, 3264.0, 768.0, 12)
>>> # The pods with too few places for them
>>> [(p.name, p.cdus, p.cdus_needed) for p in plan.pods if p.cdus < p.cdus_needed]
[('Pod 5', 2, 3), ('Pod 6', 0, 3), ('Pod 7', 0, 3), ('Pod 8', 0, 3)]
```

Eight pods fit, but half of them can't be cooled: their rows are full, and the open rows elsewhere
hold too few CDUs. Each pod needs 12 positions: three CDUs and a spare, three positions each.

It is the flow that asks for three CDUs, not the heat. The coolant takes 3,264 kW, which two units of
2 MW could remove, but at a rise of 10 °C it takes 4,837 L/min, and a unit moves 1,893. A larger rise
needs fewer:

```pycon
>>> from ictdesign.planning.power_cooling import Services
>>> # Let the coolant warm up more, and one pod needs fewer
>>> warmer = power_and_cooling(
...     found.layout, loads, open_places(found.cabling.plan), Services(rise_c=16)
... )
>>> warmer.pods[2].flow_lpm, warmer.pods[2].cdus_needed
(3023.2, 2)
```

The rise is for the racks' maker and the mechanical engineer to settle.

## Keep positions open in every pod

Name a kind of cabinet that only keeps positions, here `SERVICE`, among the racks a pod shares. The
planner deals it like the others, and `open_places(..., kept="SERVICE")` gives those positions back:

```pycon
>>> from dataclasses import replace
>>> # Or keep places for them from the start
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> plan = power_and_cooling(found.layout, loads, places)
>>> # Fewer pods, but each has its units
>>> len(found.cabling.plan.pods), [p.cdus for p in plan.pods if p.cdus_needed]
(5, [4, 4, 4, 4, 4])
>>> # What is left to look at
>>> for problem in plan.check():
...     print(problem)
warning (air): 236 racks leave more than 15 kW each to the room's air, up to 18 kW: give them rear doors or in-row coolers.
error (support): 5 trapezes are over their ratings on the largest rods and clamps, such as the one that holds 451 kg under Row 6 tray: hang them from inserts in the slab, or closer together.
```

Five pods, each with its spare CDU. That is the price of cooling in this room: three pods. In a file for
`ictutils hall-plan`, the same line is `network = {SPINE = 4, SERVICE = 16}`. A CDU takes three
positions side by side, and the network racks between them break up some runs, so keep a few more open than
`places_needed` says.

The warning is about the other 15 % of the heat. A GB200 rack leaves 18 kW to the room's air. This function places no
air handlers or rear doors: the plan only says how much they have to take. A hall's file can place both
([Cool a planned hall with rear doors](rear-doors-and-coolant-loops.md)). The error is about what
hangs over the fullest rows: [see what holds the busways](#see-what-holds-the-busways).

## Check each row's power

```pycon
>>> # The busiest row, and how full its busways are
>>> row = max(plan.rows, key=lambda r: r.load_kw)
>>> row.name, row.load_kw, row.paths, row.busways_per_path, row.used_pct
('Row 7', 2480.0, 4, 2, 71.9)
>>> # One busway for each path is too little
>>> short = power_and_cooling(
...     found.layout, loads, places, Services(busway="track-400a", busways_per_path=1)
... )
>>> print(next(p for p in short.check() if p.kind == "row"))
error (row): Row 2 draws 1,098 kW, over the 690 kW of its busways with 1 of 4 paths lost.
```

By default there are four power paths, of which three carry the row. `hung_kg_per_m` is the weight of a
row's busways, for the structural engineer. `pod_feed_kw` and `hall_feed_kw` check the pods and the hall
in the same way.

## See what holds the busways

A busway of the plan names its row in `busway.toml`, so the library knows its weight and how far apart its maker
lets the supports stand. `supports()` hangs every tray and busway of the hall and gives each
[trapeze](pathway-assemblies.md#trays-that-share-a-trapeze) the lightest rods and beam clamps that carry it, with
the trays at their own weight and full rated load:

```pycon
>>> from collections import Counter
>>> # Hang the busways, then count them by rod size
>>> held = plan.supports()
>>> def count(trapeze):
...     return sum("busway" in h.pathway for h in trapeze.holds)
>>> rods = Counter((count(t), t.frame.hangers[0].size) for t, _ in held if count(t))
>>> for (busways, size), trapezes in sorted(rods.items()):
...     print(f"{busways} busways on {size} in rods: {trapezes} trapezes")
4 busways on 3/8 in rods: 111 trapezes
8 busways on 1/2 in rods: 29 trapezes
8 busways on 3/4 in rods: 7 trapezes
8 busways on 3/8 in rods: 10 trapezes
8 busways on 5/8 in rods: 5 trapezes
>>> # The most one anchor carries
>>> max(a.load_kg for _, result in held for a in result.anchors)
239.2
```

That is 239 kg on the fullest clamp, and more than any clamp listed here is rated for. The usual 3/8 in rod in a beam clamp is not enough for most trapezes
under eight busways. `check()` says so when even the largest rods don't hold. For a slab, name the insert cast
into it:

```pycon
>>> from ictdesign.pathways.trapezes import TrapezeParts
>>> # Anchors cast in the slab hold with thinner rods
>>> slab = plan.supports(made_of=TrapezeParts(anchor="channel-insert"))
>>> sorted({t.frame.hangers[0].size for t, _ in slab})
['3/8']
```

The hall's [list of parts](hall-netbox.md) counts what `supports()` picks:

```pycon
>>> from ictdesign.planning.floor.quantities import quantities
>>> # The clamps or inserts to order
>>> def clamps(held):
...     parts = quantities(plan.layout, hung=[t for t, _ in held]).lines
...     return sorted((x.part, x.quantity) for x in parts if "clamp" in x.part or "insert" in x.part)
>>> for part, quantity in clamps(held):
...     print(quantity, part)
58 generic:beam-clamp-1-2
14 generic:beam-clamp-3-4
706 generic:beam-clamp-3-8
10 generic:beam-clamp-5-8
>>> clamps(slab)
[('generic:channel-insert-3-8', 788)]
```

Without `hung=` it picks them itself, for beam clamps. `share=True` hangs what lines up from one trapeze, as
`supports()` does.

Give [the IFC model](ifc.md#the-ifc-model) the same trapezes, and it draws them with every rod at its own size.
Without `hung=` it draws a separate 3/8 in trapeze for each tray and busway:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> # The rods in the building model
>>> model = ifc_model(plan.layout, hung=[t for t, _ in held])
>>> for rod, n in sorted(Counter(e.name for e in model.elements if "rod" in e.name).items()):
...     print(n, rod)
58 Threaded rod, 1/2 in
14 Threaded rod, 3/4 in
706 Threaded rod, 3/8 in
10 Threaded rod, 5/8 in
```

The weights leave out the tap boxes, the trays' own is an estimate, and the ratings need validation: use those of
the busway, clamps and inserts you buy, and have the structural engineer confirm what hangs from the building.

## Racks fed with DC

`supply="dc"` feeds a rack from power racks instead. They take floor, and their cables should be short:

```pycon
>>> # The same racks fed with DC from power racks
>>> dc = [RackLoad.of_system("*-GPU*", "dgx-gb200", supply="dc"), RackLoad.network("*")]
>>> plan = power_and_cooling(found.layout, dc, places)
>>> [(p.power_racks, p.power_racks_needed) for p in plan.pods if p.power_racks_needed]
[(5, 4), (5, 4), (5, 4), (5, 4), (5, 4)]
>>> # One rack is too far from them
>>> print(plan.check()[0])
warning (dc-run): Pod 1 has a rack 10.7 m from its nearest power rack: the drop of its cable is budgeted for 5 m.
```

A GB200 rack takes AC as it is sold; the DC feed here is to show what a later generation asks of the same
floor.

## Feed the DC at medium voltage

A solid state transformer takes the utility's medium voltage and gives 800 V DC, with no switchboard or UPS room
between. [`power.ocp`](../reference/power/ocp.md) has the two that the Open Compute Project specifies: 13.8 kV
at 5 MW and 34.5 kV at 5 or 10 MW. `mv_feed` shares the pods' DC loads among as many as they need:

```pycon
>>> from ictdesign.power.ocp import mv_feed, mv_source
>>> # What each pod's DC-fed racks draw, in kW
>>> pods = {p.name: p.dc_kw for p in plan.pods if p.dc_kw}
>>> pods
{'Pod 1': 3840, 'Pod 2': 3840, 'Pod 3': 3840, 'Pod 4': 3840, 'Pod 5': 3840}
>>> # Share them among 10 MW sources on a 34.5 kV service
>>> feed = mv_feed(mv_source("sst-34.5kv"), pods, rating_mw=10)
>>> # Each source with its pods, how full it is, and its current at 34.5 kV
>>> for block in feed.blocks:
...     print(block.name, list(block.loads_kw), f"{block.used_pct} %", f"{block.input_a} A")
SST-1 ['Pod 1', 'Pod 2'] 76.8 % 133.8 A
SST-2 ['Pod 3', 'Pod 4'] 76.8 % 133.8 A
SST-3 ['Pod 5'] 38.4 % 66.9 A
>>> # How many to find room for, with the spare
>>> feed.count
4
```

`from_mv_feed` draws the single line to send to the electrical engineer:

```pycon
>>> from ictdesign.schematic.models import from_mv_feed
>>> # Sources, buses and pods on one drawing
>>> single_line = from_mv_feed(feed, "Example hall")
```

<!-- output: single_line as medium-voltage-sources.svg -->
![Single line of a hall fed at 34.5 kV: one spare and three 10 MW solid state transformers on a medium-voltage bus, each of the three feeding its own 800 V DC bus with one or two pods, and a reserve bus tied to each through an open switch](images/medium-voltage-sources.svg)

The values nobody gave are listed under the drawing and in `feed.assumed`: here the one spare. So is the
reserve bus, because the specification, a draft (0.3.0), leaves open how a spare takes over. The current leaves out the
sources' own fans and controls, and the loads leave out what is lost in the DC run.

The plan above still has its power racks. Racks that take 800 V DC directly do without them: give
`Services(mv_source="sst-34.5kv")`, and the plan has none, with the same feed as `plan.mv`.
[Feed a hall at medium voltage](feed-a-hall-at-medium-voltage.md) does it from a hall's file and places the sources.

## Draw it

```pycon
>>> from ictdesign.planning.power_cooling import add_heat
>>> from ictdesign.spaces.floor import floor_plan
>>> # Show the heat on the plan
>>> d = add_heat(floor_plan(plan.layout, clearances=False, problems=False), plan)
```

<!-- output: d as power-and-cooling.svg -->
![The example hall with five pods shaded by heat density, blue CDUs and purple power racks in the open positions of their rows, busways over the rows, each pod's load written in its aisle, and the assumed values listed below the plan](images/power-and-cooling.svg)

The line under the plan lists what is assumed. `plan.assumptions` has the same with the source of each value
and who settles it:

```pycon
>>> # A value the library assumed, and who should confirm it
>>> rise = plan.assumptions["rise_c"]
>>> rise.value, rise.owner, rise.status
(10, 'mechanical', 'assumed')
```

A value given in `Services` leaves the list, and so does a `RackLoad(..., assumed=False)`.
`plan.layout` is a layout like any other: [check it](floor-plan.md), or [export it to IFC](ifc.md).
[A section](overhead-section.md) shows the busways over a row with the tray and its supports.
[Check a hall's structural loads](structural-loads.md) adds up what its cabinets and busways weigh.
