# The load

This page settles what the hall draws, rack by rack. The owner has to agree to it, because every busway and
every cooling unit after this is counted from it.

## Three different figures for one rack

A rack rarely has one power figure:

- **Nominal**, what the maker calls it. NVIDIA gives a GB200 NVL72 rack about 120 kW.
- **Operating**, what it draws at work. Supermicro gives 125 to 135 kW for its version of the same rack.
- **Peak**, for moments. The power supplies and their feeds have to ride through it. Cooling is sized for the
  steady load.

!!! mep "MEP for ICT: the plate, the demand and the bill"

    Switch data sheets print the size of the power supply, such as 2 × 3,000 W. That is the **nameplate**, and it says what the supply could give and not what the switch
    draws. Add nameplates up and a network row looks two or three times as hungry as it is. What the equipment really draws at its worst is its **demand**.

    Engineers also use **diversity**: not everything peaks at once, so the whole is less than the sum. That is true of an office. It is not true of a training cluster,
    where all of the racks work on one job and rise and fall together. Say so when somebody proposes a diversity factor for GPU racks.

Use one figure through the whole design and write down which it is. This guide uses 120 kW and tries 135 kW
at the end of the page.

## What a rack puts in

The library has the published figure of each system, with its source:

```pycon
>>> from ictdesign.planning.power_cooling import RackLoad
>>> # Loads by rack name: * stands for any name
>>> gpu = RackLoad.of_system("*-GPU*", "dgx-gb200")
>>> network = RackLoad.network("*")
>>> gpu.it_kw, gpu.liquid_fraction
(120, 0.85)
>>> network.it_kw, network.liquid_fraction
(16.0, 0.0)
```

The names say which racks a load is for: every rack with `-GPU` in its name, then all the others. A network
rack is taken as eight switches of 2 kW, all cooled by air. That is a starting value, to be replaced once the
switches are chosen.

## One pod

A pod is 32 GPU racks and 12 network racks:

```pycon
>>> # One pod: 32 GPU racks and 12 network racks
>>> liquid_kw = 32 * gpu.it_kw * gpu.liquid_fraction
>>> gpu_air_kw = 32 * gpu.it_kw - liquid_kw
>>> network_kw = 12 * network.it_kw
>>> f"{liquid_kw:,.0f} to the coolant, {gpu_air_kw + network_kw:,.0f} to the air"
'3,264 to the coolant, 768 to the air'
>>> f"{liquid_kw + gpu_air_kw + network_kw:,.0f} kW in all"
'4,032 kW in all'
```

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> pod_load = BarChart(
...     ("32 GPU racks", "12 network racks"),
...     (
...         Series("To the coolant", (liquid_kw, 0)),
...         Series("To the air", (gpu_air_kw, network_kw)),
...     ),
...     value_axis=Axis("Heat (kW)", format="{:,.0f}"),
...     title="The heat of one pod",
...     stacked=True,
...     across=True,
...     value_labels=True,
...     height_mm=52,
... )
```

<!-- output: pod_load as pod-load.svg -->
![Bar chart of one pod's heat: the GPU racks give 3,840 kW, of which 3,264 to the coolant, and the network racks 192 kW, all to the air](images/pod-load.svg)

Four megawatts in 44 cabinets. Your part of it is small and awkward: the network racks are a quarter of the cabinets, a twentieth of the load
and a quarter of the heat left to the air.

## Your own racks

The 16 kW is the one load in this guide that is yours to give. The other engineers can't guess it, and it decides more than its size suggests:

- **All of it is air.** Few switches are liquid-cooled yet. A row of network racks needs airflow that the GPU rows don't.
- **Optics count.** Hundreds of high-speed transceivers in one rack can draw as much as the switches around them. Add them from their data sheets.
- **Direction counts.** Switches come with fans that blow either way. Order those whose intake is on the cold aisle, whichever side the ports are on.

Give the electrical and mechanical engineers a table with one line for each kind of network rack: how many there are, their demand in kW, their cords and plugs, and their
airflow direction.

## The hall

Five of these pods, with cooling units in their rows, fit in the example hall. [The page on
their price](price-in-pods.md) shows why five. `power_and_cooling` adds the load up, with the 74 kW that the pumps
of each cooling unit draw:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import open_places, power_and_cooling
>>> # Lay out the example hall, and work out its power and cooling
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> plan = power_and_cooling(found.layout, [gpu, network], places)
>>> plan.heat_kw, plan.feed_kw
(20416.0, 21896.0)
```

About 20.4 MW of racks, and 21.9 MW to feed. The difference is all pumps. The air handlers, the
chillers and the UPS losses come on top of it, and belong to the building's own load.

## Try the larger figure

What if the racks draw 135 kW, as one maker says they may?

```pycon
>>> # What if each GPU rack draws 135 kW?
>>> hotter = power_and_cooling(found.layout, [replace(gpu, it_kw=135), network], places)
>>> first, last = plan.pods[-1], hotter.pods[-1]
>>> first.heat_kw, last.heat_kw
(4032.0, 4512.0)
>>> first.cdus_needed, last.cdus_needed
(3, 3)
>>> first.air_kw, last.air_kw
(768.0, 840.0)
```

Each pod draws 480 kW more and still needs three cooling units and a spare. It is worth asking this early.
An answer that doesn't change with the figure can be built on, and one that does has to wait for the maker.

## What goes wrong

**A kind of rack gets no load.** Leave the network racks out, and the check says so:

```pycon
>>> # Leave the network racks out, and the check asks for them
>>> partial = power_and_cooling(found.layout, [gpu], places)
>>> print(next(p for p in partial.check() if p.kind == "load"))
warning (load): 76 racks have no load given and count as 0 kW, such as MDA-A-01.
```

In a spreadsheet, a missing rack is an empty cell that adds up to a plausible total.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| A GPU rack's load | 120 kW, nominal | The rack's maker, and the owner |
| Its liquid share | 85 %; no maker states it | The rack's maker |
| A network rack's load | 16 kW, a planning default | You |

## Sources

The GPU rack is from NVIDIA's [DGX GB rack scale systems user
guide](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html), and its operating range from
Supermicro's data sheet for the GB200 NVL72. Both are in
[`planning.toml`](../../../reference/data/planning.md) with the planning defaults. The cooling unit's 74 kW is
from the Open Compute Project's [Project
Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf), version 1.0.0.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
