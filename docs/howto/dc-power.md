---
index: 140
group: "Power and bonding"
summary: "rectifiers, a conductor and fuse for each feed checked against the voltage window, battery strings for a runtime, the plant's single line, and what a failure leaves."
---

# Size a −48 V feed and its battery

A telecom room's optical line terminals, routers and DWDM shelves run on −48 V DC. The
designer picks the rectifiers, a conductor and fuse for each feed, and a battery string that
carries the room when the AC goes. This guide does all four with
[`power.dc`](../reference/power/dc.md), [`power.ampacity`](../reference/power/ampacity.md) and
[`power.batteries`](../reference/power/batteries.md), then draws the plant and checks what a
failure leaves. The [power topic guide](../topics/power.md) says where this work sits in an
ICT design.

## The plant and its window

A `Plant` is its rectifiers, with N+1 spares by default, and a string of 24 cells. Its float
voltage is its highest, and its end of discharge, with the rectifiers down and the battery
spent, is its lowest. The equipment must work over the window ETSI EN 300 132-2 sets, which
is −40.5 to −57 V:

```pycon
>>> from ictdesign.power.dc import Load, Plant, feed, plant_check, window
>>> # Four rectifiers, one of them a spare
>>> plant = Plant("PL-1", rectifiers=4, rectifier_a=100)
>>> plant.max_v, plant.min_v, plant.capacity_a
(54.0, 42.0, 300)
>>> # The lowest voltage the equipment accepts at its input
>>> window().min_v
40.5

```

Each feed is checked from the plant's lowest voltage, 42 V, so the run may drop only 1.5 V
to the far end.

## Size a feed

An OLT draws 2.4 kW, 30 m from the battery distribution fuse bay (BDFB). Try 6 AWG on a 70 A
fuse:

```pycon
>>> from ictdesign.power.conductors import conductor
>>> # Try a feed: a 70 A breaker, 6 AWG copper, 30 m one way
>>> olt = [Load("OLT-1", 2400)]
>>> trial = feed(plant, "F-12", 70, conductor("6 AWG Cu"), 30, olt)
>>> trial.current_a
57.14
>>> # What is wrong with it
>>> for problem in trial.problems:
...     print(problem)
F-12: 6 AWG Cu carries 55 A here, under its 70 A protection (NEC 240.4).
F-12 needs 71.43 A (125 % of continuous); 6 AWG Cu carries 55 A (NEC 210.19(A)).
OLT-1 gets 37.5 V at the far end; it needs at least 40.5 V.

```

Each problem says what to change. The fuse must carry 125 % of the continuous load, so it
goes up to the next standard rating, 80 A. The drop decides the conductor: the thinnest one
that loses no more than 1.5 V at 57 A over 30 m is 1 AWG, larger than ampacity alone needs:

```pycon
>>> from ictdesign.power.conductors import size_for_drop
>>> # The size that keeps the voltage up at the far end
>>> size_for_drop(trial.current_a, 30, plant.min_v - window().min_v).text
'1 AWG Cu'
>>> f12 = feed(plant, "F-12", 80, conductor("1 AWG Cu"), 30, olt)
>>> f12.end_v, f12.passes
(40.58, True)

```

## Size the battery

The battery's runtime comes from its maker's constant-power discharge table: the watts each
cell gives for a time, to an end voltage. The table below has example numbers only. Use the
maker's own. `strings_for` sizes the strings for the plant's load and the runtime you need,
at end of life (an aging factor of 1.25), in the coldest room temperature, with a 10 %
margin:

```pycon
>>> from ictdesign.power.batteries import Battery, DischargeTable, runtime_min, strings_for
>>> # How long the battery gives each current, from its data sheet
>>> table = DischargeTable(
...     (15, 30, 60, 120, 240, 480), (1500, 1000, 620, 360, 200, 110), end_v_per_cell=1.75
... )
>>> # All the feeds of the plant
>>> feeds = [
...     f12,
...     feed(plant, "F-14", 40, conductor("4 AWG Cu"), 20, [Load("Router-1", 1200)]),
...     feed(plant, "F-16", 40, conductor("4 AWG Cu"), 15, [Load("DWDM-1", 1500)]),
... ]
>>> # Add up the load, then size the battery for 240 minutes
>>> load_w = sum(ld.draw_w for f in feeds for ld in f.circuit.loads)
>>> strings_for(load_w, 240, cells=24, table=table, temperature_c=20)
2
>>> # How long it lasts when it is old
>>> battery = Battery("PL-1 battery", cells=24, table=table, strings=2)
>>> round(runtime_min(battery, load_w, aged=True, temperature_c=20))
362

```

Two strings carry the 5.1 kW for six hours at end of life, against the four hours
asked for.

## Check the plant and draw it

`plant_check` adds the feeds up against the rectifiers left with the spare out, and checks
the float voltage against the window's top. `from_dc_plant` draws the single line: the
rectifiers, the bus with the battery on it, the BDFB, and each feed with the voltage left at
its far end.

```pycon
>>> from ictdesign.schematic.models import from_dc_plant
>>> # Check the plant and its feeds together
>>> report = plant_check(plant, feeds)
>>> report.load_a, report.passes
(121.42, True)
>>> d = from_dc_plant(plant, feeds, report=report)
```

<!-- output: d as dc-power-plant.svg -->
![A -48 V plant: four rectifiers and the battery on the bus, the BDFB, and three fused feeds with the voltage at each far end](images/dc-power-plant.svg)

## What a failure leaves

[`planning.graphs`](../reference/planning/graphs.md) turns the plant into a graph of its
power paths and fails each part in turn. A rectifier lost is covered by the spare, and every
rectifier lost leaves the battery. The bus, the BDFB and each feed are single points of
failure, which is why critical equipment takes an A and a B feed from two BDFBs:

```pycon
>>> from ictdesign.planning.graphs import dc_n_minus_1
>>> # Lose one part at a time, and list those that take a load down
>>> [f.failed for f in dc_n_minus_1(plant, feeds) if not f.carried]
[('bus',), ('bdfb',), ('feed:F-12',), ('feed:F-14',), ('feed:F-16',)]

```

## Where the numbers come from

The window is from ETSI EN 300 132-2. The NEC rules (protection ratings, ampacity and the
125 % for continuous loads) are from published summaries, and are being checked against the
code in [#434](https://github.com/eronlloyd/ictdesign/issues/434). The battery factors are
being checked against IEEE 485 in [#436](https://github.com/eronlloyd/ictdesign/issues/436).
The cell voltages are planning values for VRLA cells. For a real plant, use the maker's
float and end voltages, discharge table and fuse ratings.
