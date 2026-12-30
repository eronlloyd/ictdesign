# What a failure leaves

This page settles what still runs when one thing stops. The owner decides how much has to. You need the answer for each part of the building that
your network depends on, and for each part of the network that the building depends on.

## One at a time

The method is the same for power, cooling and networks. Take one thing away, look at what is left, and compare it with the load. Then put it back
and take the next.

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, Services, open_places, power_and_cooling
>>> hall = example()
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> # Lay out the hall with places kept for cooling units, and a coolant rise
>>> def cooled(keep, rise_c):
...     pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": keep})
...     best = search(**replace(hall, pods=pods).request()).best
...     places = open_places(best.cabling.plan, kept="SERVICE")
...     return power_and_cooling(best.layout, loads, places, Services(rise_c=rise_c))
>>> # Five pods on a small rise, or six on a larger one
>>> five, six = cooled(16, 10), cooled(10, 14)
```

## A power path

```pycon
>>> # The most loaded row, as its paths fail one by one
>>> row = max(six.rows, key=lambda r: r.load_kw)
>>> for lost in (0, 1, 2):
...     feed_kw = (row.paths - lost) * row.busways_per_path * row.busway_kw
...     print(f"{lost} paths lost: {row.load_kw / feed_kw:.0%} of what is left")
0 paths lost: 54% of what is left
1 paths lost: 72% of what is left
2 paths lost: 108% of what is left
```

With one path lost the fullest row uses 72 % of the other three. With two lost it needs more than is left, and breakers open. So work on one path is
a day on which nothing else may fail, and the owner should know which day that is.

## A cooling unit

The two designs both have a spare unit in every pod. They aren't equal once the spare is used:

```pycon
>>> from ictdesign.spaces.rack_equipment import equipment
>>> unit_lpm = equipment("cdu-2mw").flow_lpm
>>> # The last pod's flow, with some of its units lost
>>> def share_pct(plan, lost):
...     pod = plan.pods[-1]
...     return round(min(100 * (pod.cdus - lost) * unit_lpm / pod.flow_lpm, 100))
>>> for name, plan in (("Five pods, 10 °C", five), ("Six pods, 14 °C", six)):
...     print(name, [share_pct(plan, lost) for lost in (0, 1, 2, 3)])
Five pods, 10 °C [100, 100, 78, 39]
Six pods, 14 °C [100, 100, 55, 0]
```

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> units_lost = BarChart(
...     ("None", "One", "Two", "Three"),
...     (
...         Series("Five pods, 10 °C rise", tuple(share_pct(five, n) for n in range(4))),
...         Series("Six pods, 14 °C rise", tuple(share_pct(six, n) for n in range(4))),
...     ),
...     value_axis=Axis("Flow left (% of what the pod needs)", lo=0, hi=100),
...     category_title="Cooling units lost in one pod",
...     title="What a pod keeps",
...     value_labels=True,
... )
```

<!-- output: units_lost as units-lost.svg -->
![Bar chart of the coolant flow a pod keeps with none to three cooling units lost: the design with four units keeps 100, 100, 78 and 39 percent, the one with three keeps 100, 100, 55 and 0](images/units-lost.svg)

Both ride through the first loss. After the second, the design with four units keeps 78 % of its flow, and the one with three keeps 55 %. Fewer and larger
units mean a larger step when one goes. That is the hidden half of the sixth pod's price.

!!! mep "MEP for ICT: failure and maintenance are the same event"

    Equipment is taken out of service on purpose far more often than it fails. A spare that is being cleaned isn't a spare. So engineers speak of
    **concurrently maintainable**, when any one part can be taken out for work without stopping the load, and of **fault tolerant**, when it also survives
    a failure during that work.

    These words, and the ratings built on them, come from standards such as ANSI/TIA-942 and from the Uptime Institute's tiers. An owner may ask for
    a level by its number. It applies to your pathways and rooms as well as to their plant.

## The network's own failures

| Lost | What the building loses | What to do on your drawing |
| --- | --- | --- |
| A top-of-row management switch | The view of that row's cooling units and meters | Give the cooling units two ports on two switches |
| One MDA | Half of the paths, if the trunks run apart | Keep the two routes apart all the way, at the doors too |
| One tray, to a leak or a fire | Everything in it | Never put both routes over one row |
| The building management network | The alarms, not the cooling | Ask that the pumps run without it |

The last line is a question for the mechanical engineer. A cooling unit should go on pumping at its last setting when the network is gone. Get that in writing.

## Both at once

One failure often brings another. The utility fails, the generators start, and one path's transfer switch sticks. The network's part of the test is to
be there when all of that is happening. In the integrated systems test, ask for these three:

1. One power path is turned off, with every switch and server on.
2. One cooling unit is stopped, while the management network is watched.
3. The building management network is cut, while the pumps run.

## What goes wrong

**The spare is there and nobody can reach it.** The fourth cooling unit is full, tested and shut off, and its valve is behind a tray of trunks. Walk to every valve
and every breaker on the drawing before you hang anything in front of it.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Spares | One path, and one cooling unit in each pod | Owner |
| What the racks do at 78 % or 55 % of their flow | Not known here | The rack's maker |
| What a cooling unit does without its network | Not known here | The cooling unit's maker |

The library takes away paths and spares. A study of a whole hall, one failure after another, is planned.

## Sources

The loads and spares are those of [the price of cooling](price-in-pods.md). ANSI/TIA-942 and the Uptime Institute are named only for their terms.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
