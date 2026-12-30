# How many cooling units

This page settles how many coolant distribution units (CDUs) a pod needs. The mechanical engineer decides it,
together with the maker of the racks, because the answer hangs on one number they have to agree: how much
warmer the coolant comes back.

## What a cooling unit does

A cooling unit has pumps, which push coolant through the racks, and a heat exchanger, which hands the heat to
the building's water. The two liquids never mix. Each part has a limit of its own, so a cooling unit has two
ratings:

```pycon
>>> from ictdesign.spaces.rack_equipment import equipment
>>> # A cooling unit has two limits: heat and flow
>>> cdu = equipment("cdu-2mw")
>>> cdu.cooling_w / 1000, cdu.flow_lpm
(2000.0, 1892.7)
```

It takes 2,000 kW of heat **and** moves 1,893 L/min. A pod needs enough units for both.

!!! mep "MEP for ICT: a switch with two bottlenecks"

    A switch has a limit in bits a second and another in packets a second, and small packets reach the second one first. A cooling unit is the same.
    Heat is its bits and flow is its packets. A small rise means that every liter carries little, so the pumps run out while the heat exchanger is half idle.

    Data sheets quote the first limit, at a large rise. The curve of flow against pressure, further back in the document, is the second.

## Count it twice

The pod gives 3,264 kW to the coolant, from [the page on the load](load.md). By heat, two units are enough:

```pycon
>>> from math import ceil
>>> # Counted by heat alone
>>> liquid_kw = 3264
>>> ceil(liquid_kw / 2000)
2
```

The flow depends on the rise. At 10 °C:

```pycon
>>> from ictdesign.spaces.cooling import flow_lpm, fluid
>>> # Counted by flow, for a rise of 10 °C
>>> coolant = fluid("pg25")
>>> need_lpm = flow_lpm(liquid_kw, 10, coolant)
>>> need_lpm, ceil(need_lpm / cdu.flow_lpm)
(4837.0, 3)
```

By flow it takes three. **The larger count wins, and here it is the flow.** The pumps run out before the heat
exchanger does.

## What the rise is worth

```pycon
>>> # A higher rise needs less flow, and so fewer units
>>> rises_c = (6, 8, 10, 12, 14, 16, 18, 20)
>>> by_flow = [ceil(flow_lpm(liquid_kw, rise, coolant) / cdu.flow_lpm) for rise in rises_c]
>>> by_flow
[5, 4, 3, 3, 2, 2, 2, 2]
```

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> by_rise = BarChart(
...     [f"{rise} °C" for rise in rises_c],
...     (
...         Series("For the flow", by_flow),
...         Series("For the heat", [ceil(liquid_kw / 2000)] * len(rises_c)),
...     ),
...     value_axis=Axis("Cooling units", ticks=(0, 1, 2, 3, 4, 5)),
...     category_title="Coolant rise",
...     title="Cooling units one pod needs, without a spare",
...     value_labels=True,
... )
```

<!-- output: by_rise as units-by-rise.svg -->
![Bar chart of the cooling units one pod needs at each coolant rise from 6 to 20 °C: for the flow five, four, three, three and then two, and for the heat always two](images/units-by-rise.svg)

From 10 to 12 °C nothing is gained, because half a cooling unit can't be bought. The third unit goes
away at this rise:

```pycon
>>> # The rise at which two units are enough
>>> rise_for_two = 10 * need_lpm / (2 * cdu.flow_lpm)
>>> f"{rise_for_two:.1f} °C"
'12.8 °C'
```

And one unit gives its full 2,000 kW only from this rise up:

```pycon
>>> # The rise at which one unit reaches both limits at once
>>> full_at = 10 * flow_lpm(2000, 10, coolant) / cdu.flow_lpm
>>> f"{full_at:.1f} °C, and at 10 °C it carries {2000 * 10 / full_at:,.0f} kW"
'15.7 °C, and at 10 °C it carries 1,277 kW'
```

So a "2 MW" unit is a 1.3 MW unit in this design. Ask for the rating at your own rise, never the one on the
cover of the brochure.

## Why not simply raise it

A larger rise means less flow through every rack and hotter coolant at its end:

```pycon
>>> # What the higher rise means at the rack
>>> for rise in (10, 14):
...     print(f"{rise} °C: {flow_lpm(102, rise, coolant)} L/min in a rack, back at {40 + rise} °C")
10 °C: 151.2 L/min in a rack, back at 50 °C
14 °C: 108.0 L/min in a rack, back at 54 °C
```

These are for coolant that goes in at 40 °C. Whether the chips are still cool enough at 108 L/min is for the
rack's maker to say. Ask for the least flow at your supply temperature, in writing. The couplings are not
the limit: the Open Compute Project's work at up to 65 °C.

Plain water carries a little more than glycol, and here it doesn't save a unit:

```pycon
>>> # Water carries more heat than PG25, so it needs less flow
>>> water_lpm = flow_lpm(liquid_kw, 10, fluid("water"))
>>> water_lpm, ceil(water_lpm / cdu.flow_lpm)
(4699.3, 3)
```

## The spare, and the floor

A rack with no flow overheats long before anyone reaches it, so one unit more stands ready. Each is 1.66 m
wide and takes three cabinet positions:

```pycon
>>> # Floor positions, with one spare unit
>>> per_unit = ceil(cdu.width_mm / 600)
>>> for rise, need in ((10, 3), (14, 2)):
...     print(f"{rise} °C: {need} + 1 units, {(need + 1) * per_unit} positions")
10 °C: 3 + 1 units, 12 positions
14 °C: 2 + 1 units, 9 positions
```

Those positions have to come from somewhere, and [the price of cooling, in pods](price-in-pods.md) finds out where.

## What it does to your design

- **Trunks get longer.** Racks move out to make room, and the length limit of a copper or multimode link doesn't move with them.
- **A cooling unit isn't a cabinet.** It is wider, it may be deeper, and its hoses come out at the top or the bottom. Nothing of yours should depend on opening it.
- **Its doors need space.** Pumps and filters are changed while the hall runs. Keep the drops of the cabinets beside it clear of its doors.
- **It is on your network.** Two ports for each unit, on two switches, and the leak detection besides.

## What goes wrong

**The units are counted by heat alone.** Two units of 2 MW against 3.3 MW look generous. At a 10 °C rise
they move three quarters of the coolant the pod needs:

```pycon
>>> # The share of the flow left when only two units run
>>> f"{2 * cdu.flow_lpm / need_lpm:.0%}"
'78%'
```

Nothing trips. The coolant comes back warmer than planned, the chips may slow themselves down to stay safe, and
the hall quietly delivers less than was paid for.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Coolant rise | 10 °C, a planning default; 14 °C as the alternative | Mechanical engineer and the rack's maker |
| Supply temperature | 40 °C, this page's own | Mechanical engineer |
| Liquid share | 85 %, an assumption | The rack's maker |
| Spares | One unit for each pod | Owner and mechanical engineer |

The pressure the pumps have to overcome isn't checked here. It can lower a unit's flow below its rating.

## Sources

The cooling unit is the 2 MW unit of the Open Compute Project's [Project
Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf), version 1.0.0, sections
3.1 and 3.2, in [`rack_equipment.toml`](../../../reference/data/rack_equipment.md). The coolant's properties
and the couplings' limit are rows of [`cooling.toml`](../../../reference/data/cooling.md), from the project's
*Thermal Boundaries in AI Infrastructure* and its Universal Quick Disconnect specification, version 2.0.0.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
