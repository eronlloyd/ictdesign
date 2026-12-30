# The finished hall

This page puts the pieces together: one layout, its power, its cooling and its closed aisles, with the checks run and what is still open written down. It is what you would take to the
last design meeting.

## The choice

Six pods, at a coolant rise of 14 °C, with ten positions kept in each pod. That is one pod more than at 10 °C, with one unit fewer behind each pod
([the price](price-in-pods.md), [the risk](failures.md)). It holds only if the rack's maker signs for the rise.

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import (
...     RackLoad,
...     Services,
...     add_heat,
...     open_places,
...     power_and_cooling,
... )
>>> # The example hall, with ten positions kept in each pod
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 10})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> # The choices this guide has made
>>> chosen = Services(rise_c=14, busway="track-800a")
>>> plan = power_and_cooling(found.layout, loads, places, chosen)
>>> # What is left to settle
>>> for problem in plan.check():
...     print(problem)
warning (air): 280 racks leave more than 15 kW each to the room's air, up to 18 kW: give them rear doors or in-row coolers.
```

The busways are of the 800 A size, which are as many as the 1,000 A ones and [54 kg lighter for each meter](busways.md). One warning is left, and it is about air.

## On one plan

```pycon
>>> from ictdesign.spaces.containment import close_aisles
>>> from ictdesign.spaces.floor import floor_plan
>>> # Close the cold aisles, then color the plan by heat
>>> closed = close_aisles(plan.layout, "cold")
>>> finished = add_heat(floor_plan(closed, clearances=False, problems=False), plan)
```

<!-- output: finished as finished-hall.svg -->
![Plan of the hall with six pods shaded by heat density, their blue cooling units, the busways and trays over the rows, and the closed cold aisles](images/finished-hall.svg)

## In numbers

```pycon
>>> # Leave out the pods with no liquid-cooled racks
>>> served = [pod for pod in plan.pods if pod.cdus_needed]
>>> gpu_racks = len(served) * 32
>>> print(f"{len(served)} pods, {gpu_racks} GPU racks, {gpu_racks * 72:,} GPUs")
6 pods, 192 GPU racks, 13,824 GPUs
>>> print(f"{plan.heat_kw:,.0f} kW of racks, {plan.feed_kw:,.0f} kW to feed")
24,448 kW of racks, 25,780 kW to feed
>>> print(f"{sum(pod.cdus for pod in served)} cooling units, {len(served)} of them spare")
18 cooling units, 6 of them spare
>>> print(f"{sum(pod.flow_lpm for pod in served):,.0f} L/min of coolant")
20,730 L/min of coolant
>>> print(f"{sum(pod.air_kw for pod in plan.pods):,.0f} kW left to the air")
4,864 kW left to the air
>>> print(
...     f"{sum(row.paths * row.busways_per_path for row in plan.rows)} busways over {len(plan.rows)} rows"
... )
148 busways over 28 rows
```

## What to hand over

| Sheet | From | Made in |
| --- | --- | --- |
| Floor plan with cooling units and closed aisles | You | This page |
| Heat density by pod | You, for the mechanical engineer | [Heat density](heat-density.md) |
| Section over the fullest row, with undersides and tops | You, agreed by all | [Services over a row](over-a-row.md) |
| Cross trays and where they pass | You | [Tray against busway](tray-and-busway.md) |
| Weight over each row | You, for the structural engineer | [Weight overhead](weight-overhead.md) |
| Cord schedule: which paths each switch uses | You | [Paths and redundancy](paths.md) |
| Ports for the building's own systems | You, from the engineers' counts | [Inside the rack](inside-the-rack.md) |
| List of assumptions, signed | Everyone | [Assumptions and sign-off](sign-off.md) |

`plan.layout` is a layout like any other, so it goes to [IFC](../../../howto/ifc.md) for the building model and to [the planner's other checks](../../../howto/plan-a-hall.md).

## Before you call it finished

- [ ] The rack's maker has signed for a rise of 14 °C and for the liquid share.
- [ ] Every pod has its spare cooling unit, and someone can reach its valves.
- [ ] The fullest row fits under the ceiling with tap boxes, hangers and flanges drawn.
- [ ] The heat left to the air has equipment to take it, with a place on the plan.
- [ ] Every switch has its two cords on two paths, and both are in the schedule.
- [ ] The pumps, the controls and the network that watches them are on UPS power.
- [ ] The structural engineer has the weight for each meter, with full trays.
- [ ] Flushing and cable pulling aren't in the same week.
- [ ] The next rack has been tried on this floor, and what is reserved for it has a name.

## Still to confirm

All of [the list](sign-off.md). The library doesn't place air handlers, tap boxes or the pipes between the rows yet, so the plan here is short of them.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
