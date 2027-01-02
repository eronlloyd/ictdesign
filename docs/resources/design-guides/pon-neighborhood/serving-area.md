# The serving area

One hub and the homes it feeds make a **serving area**. It is the block a network of any size is
built from: design one well, and the rest are copies on other streets.

![A terminal, a splitter, a serving area and the neighborhood, one inside the next](images/network-levels.svg)

## Keep some of everything

A part that is full on the first day has nothing left for a new house or a broken fiber. This guide
keeps 15 % of each part:

```pycon
>>> from ictdesign.network.pon.ftth import usable
>>> # Keep 15 % spare in every part
>>> for part, capacity in (
...     ("terminal ports", 8),
...     ("splitter outputs", 32),
...     ("OLT ports", 16),
...     ("hub's fibers", 288),
... ):
...     print(f"{part:16} {usable(capacity, 15):3} of {capacity}")
terminal ports     6 of 8
splitter outputs  27 of 32
OLT ports         13 of 16
hub's fibers     244 of 288
```

So a terminal takes 6 homes, and a splitter 27.

## How many homes to a hub

Every port of every terminal gets its own fiber from the hub, and those fill the hub first:

```pycon
>>> # Terminals on one hub, and the homes they serve
>>> terminals = usable(288, 15) // 8
>>> terminals, terminals * usable(8, 15)
(30, 180)
```

A hub could serve 30 terminals and 180 homes. Streets don't divide so neatly: a terminal serves the
homes near it, and there may be only four. In this guide's town, 27 terminals serve about 125 homes.
At 27 homes to a splitter, that takes five:

```pycon
>>> from math import ceil
>>> # Splitters for 125 homes
>>> ceil(125 / usable(32, 15))
5
```

## How far to split

A larger splitter shares each OLT port among more homes. It costs less and leaves less, both in light
and in speed. [`network.pon.planner`](../../../reference/network/pon/planner.md) compares the
choices for 125 homes, the farthest 1.9 km away:

```pycon
>>> from ictdesign.network.pon import plan_area
>>> # Every split for 125 homes, with the margin and the speed each leaves
>>> area = plan_area("One hub", 125, distance_m=1900, take_rate_pct=60, pon_class="xgs-pon-n1")
>>> for o in area.options:
...     print(
...         f"1:{o.split:<2}  {o.splitters:2} splitters, "
...         f"margin {o.margin_db:4.1f} dB, at least {10_000 / o.split:5.0f} Mb/s each"
...     )
1:8   18 splitters, margin 15.1 dB, at least  1250 Mb/s each
1:16   9 splitters, margin 11.6 dB, at least   625 Mb/s each
1:32   5 splitters, margin  8.2 dB, at least   312 Mb/s each
1:64   3 splitters, margin  4.8 dB, at least   156 Mb/s each
```

The margin is the light left over at the farthest home. It is a first estimate, and [the loss
budget](loss-budget.md) counts every splice and connector. All four work here, and 1:64 would halve the
number of OLT ports. This guide chooses **1:32**, for three reasons:

1. **It leaves room for repairs.** Every cut cable adds splices. A margin of 8 dB survives years of
   them. One of 4.8 dB has little left once 3 dB is kept for repairs and aging.
2. **It leaves room for distance.** At 1:64, a home 10 km away is left with 1 dB.
   [Scaling](scaling.md) works that out.
3. **It gives each home twice the share** when everyone is busy.

Both numbers are the guide's own choice. An operator in a dense city, with short cables and a tight
budget, may well choose 1:64.

## Who buys the service

At a take rate of 60 %, only 75 of the 125 homes connect. Centralized splitting gains from this. The
hub can start with fewer splitters and fill them completely:

```pycon
>>> area.subscribers, area.options[2].olt_ports  # for 1:32, the fewest and the most
(75, (3, 5))
```

Three splitters are enough at first, and five if every home connects. The slots wait empty, and a
technician adds a module later without splicing. The rest of the guide designs for all five, because
the cables have to be right on the first day.

## What repeats

| One serving area | Count |
| --- | --- |
| Homes and businesses | about 125 |
| Terminals of 8 ports | 27 |
| Splitters of 1:32 | 5 |
| Feeder fibers, one for each splitter | 5 working in a cable of 12 |
| OLT ports | 5 |
| Hub | 1 cabinet of 288 ports |

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
