# The price of cooling, in pods

This page settles how many pods the hall holds once each can be cooled. It is the one answer that every
discipline has a hand in, so take it to a meeting with all of them.

## The hall that looks full

Ask [the planner](../../../howto/plan-a-hall.md) for the most pods that fit, with nothing said about
cooling, and then put the cooling units into whatever positions are left:

```pycon
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import (
...     RackLoad,
...     Services,
...     add_heat,
...     open_places,
...     power_and_cooling,
... )
>>> # First the hall with every position given to racks
>>> hall = example()
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> found = search(**hall.request()).best
>>> full = power_and_cooling(found.layout, loads, open_places(found.cabling.plan))
>>> pods = [pod for pod in full.pods if pod.cdus_needed]
>>> len(pods), [pod.cdus for pod in pods]
(8, [3, 3, 3, 3, 2, 0, 0, 0])
```

Each pod needs three units and a spare. Four of the eight have three, one has two, and the last three have
none:

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> eight = add_heat(floor_plan(full.layout, clearances=False, problems=False), full)
```

<!-- output: eight as eight-pods.svg -->
![Plan of the hall with eight pods shaded by heat density and fourteen blue cooling units crowded into the two free rows on the left; three pods have none](images/eight-pods.svg)

The cooling units stand in the only free rows, often far from the pods they serve. This is what happens when
cooling comes last: the floor is already sold.

## Keep the positions first

So make each pod bring its own. A cabinet kind that only keeps a position open, here `SERVICE`, is dealt out
with the pod's racks. At a 10 °C rise a pod needs 12 positions. Some of the runs are broken by network racks,
so 16 are kept:

```pycon
>>> from dataclasses import replace
>>> # Then with places kept for cooling units
>>> def cooled(keep, rise_c):
...     pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": keep})
...     best = search(**replace(hall, pods=pods).request()).best
...     places = open_places(best.cabling.plan, kept="SERVICE")
...     return power_and_cooling(best.layout, loads, places, Services(rise_c=rise_c))
>>> five = cooled(16, 10)
>>> # Units placed, and units needed, in each pod
>>> [(pod.cdus, pod.cdus_needed) for pod in five.pods if pod.cdus_needed]
[(4, 3), (4, 3), (4, 3), (4, 3), (4, 3)]
```

Every pod has its three units and a spare. But there are **five pods, not eight**.

!!! mep "MEP for ICT: the basis of design"

    Before any calculation, engineers write a **basis of design**: the loads, temperatures, redundancy and codes that they will design to. The coolant rise is one line in it.
    That document is where a whole pod is won or lost, months before a plan is drawn, and ICT is often not asked to read it.

    Ask for it by name. Look for four lines: the load of a rack, the coolant rise, the spares, and the clear height under the structure.

## Buy one back

At a 14 °C rise a pod needs two units and a spare, in nine positions. Ten are enough to keep:

```pycon
>>> # A higher rise needs fewer units, so a sixth pod fits
>>> six = cooled(10, 14)
>>> [(pod.cdus, pod.cdus_needed) for pod in six.pods if pod.cdus_needed]
[(3, 2), (3, 2), (3, 2), (3, 2), (3, 2), (3, 2)]
>>> [problem.kind for problem in six.check()]
['air', 'support']
```

Both findings are for other trades. The room's air still has to take the rest of the heat, and some hangers under the
busways need inserts cast in the slab in place of clamps.

```pycon
>>> six_pods = add_heat(floor_plan(six.layout, clearances=False, problems=False), six)
```

<!-- output: six_pods as six-pods.svg -->
![Plan of the hall with six pods shaded by heat density, each with three blue cooling units in its own rows](images/six-pods.svg)

| | Pods | GPUs | IT load | Cooled with a spare |
| --- | --- | --- | --- | --- |
| Cooling left for last | 8 | 18,432 | 32.5 MW | None |
| 10 °C rise, 16 positions kept | 5 | 11,520 | 20.4 MW | All |
| 14 °C rise, 10 positions kept | 6 | 13,824 | 24.4 MW | All |

```pycon
>>> # The heat, then the GPUs, of the three halls
>>> [plan.heat_kw for plan in (full, five, six)]
[32512.0, 20416.0, 24448.0]
>>> [count * 32 * 72 for count in (8, 5, 6)]
[18432, 11520, 13824]
```

Four degrees are worth 2,304 GPUs in this room. No drawing shows that, and nobody who settles the rise
alone would know it.

## What it means for the network

A pod more or less isn't a matter of a few cables. The core switches are sized for the number of pods, and so are the trunks to them and the
MDA's cabinets. If the rise is still open, design the core for six pods and the hall for five, and say so on the drawing. Port counts are cheap to keep in
reserve. A second row of core switches isn't.

Positions kept for cooling also pay you back if they aren't used. A run of three open positions beside a pod's network racks is the best place there is for the next
generation's switches.

## Could six work at 10 °C?

Almost. Keep ten positions and leave the rise where it was:

```pycon
>>> # Six pods without the higher rise: too few units
>>> tight = cooled(10, 10)
>>> [(pod.cdus, pod.cdus_needed) for pod in tight.pods if pod.cdus_needed]
[(4, 3), (3, 3), (4, 3), (4, 3), (4, 3), (4, 3)]
```

Every pod can be cooled, and one has no spare. An owner may accept that for one pod out of six, if it is
written down. It is a decision about risk, and the drawing shouldn't make it.

## Other ways to pay

Cooling units don't have to stand in the rows. Each choice moves the price somewhere else:

| Choice | What it gives | What it costs |
| --- | --- | --- |
| In the rows, as here | Short pipes, and each pod stands alone | Cabinet positions |
| In a gallery beside the hall | The positions back | Building area, long pipes over the rows, and more to spill |
| Larger units | Fewer of them | A larger loss when one stops |
| A larger rise | Fewer units and smaller pipes | Hotter coolant, which the rack's maker has to accept |

The library places units in rows only, so the gallery is one to sketch with the mechanical engineer.

## What goes wrong

**The layout is approved before the cooling is counted.** The check on the first layout says it plainly:

```pycon
>>> print(next(p for p in full.check() if p.severity == "error"))
error (cdu): Pod 5 needs 3 CDUs and 1 spare: the open positions in reach hold 2. Keep 12 positions open for it.
```

By then the columns may be poured. Keep the positions from the first sketch, and give them back later if they
turn out not to be needed.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Coolant rise | 10 or 14 °C | Mechanical engineer and the rack's maker |
| Heat left to the air | 18 kW a rack, over the 15 kW a closed aisle handles | Mechanical engineer |
| Working space around the units | Not checked | The cooling unit's maker |

The one warning left on the six pods is about that air. It needs rear doors, in-row coolers or air handlers,
and those take room too.

## Sources

The hall and its rules are the planner's example ([how to plan a hall](../../../howto/plan-a-hall.md)). The
15 kW is the top of the range that Legrand's data center cooling guide gives for a room with closed aisles, in
[`cooling.toml`](../../../reference/data/cooling.md). 72 GPUs to a rack is NVIDIA's figure.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
