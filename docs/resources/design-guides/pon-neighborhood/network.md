# The network on the streets

A town, a central office and the rules of [the serving area](serving-area.md) are enough to lay out
the whole network. This page does it, draws it and counts the cable.

## The town

[`spaces.towns`](../../../reference/spaces/towns.md) makes a fictional town of any size: an old
center of narrow lots with alleys, a main road, a railroad, a creek and newer streets that curve. The
same seed always gives the same town:

```pycon
>>> from collections import Counter
>>> from ictdesign.spaces.towns import town
>>> # A made-up town, and what stands on its lots
>>> site = town(500, seed=0)
>>> Counter(lot.use for lot in site.parcels)
Counter({'residential': 449, 'commercial': 48, 'industrial': 3, 'central office': 1})
>>> [lot.address for lot in site.parcels if lot.use == "central office"]
['200 Main St']
```

For a real place, streets and lots come from the county's mapping office in the same form.

## Lay out the network

[`network.pon.ftth.design`](../../../reference/network/pon/ftth.md) works from the homes back to the
central office. That order matters, because each step depends on the one after it on the light's way:

1. **Terminals.** Neighbors on one side of a street share a terminal, up to six of them.
2. **Hubs.** The terminals are divided into areas that fit a hub. Each hub stands where the
   total distance to its terminals is least.
3. **Splice cases.** Neighboring hubs share a feeder, divided at a splice case.
4. **Cables.** Each follows the streets by the shortest way, with 5 % added for slack.
5. **Splitters.** Each hub's homes share out its splitters, and each splitter gets an OLT port.

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> # Homes, terminals, hubs, splitters and OLTs in the design
>>> net = design(site, pon_class="xgs-pon-n1", split=32, spare_pct=15)
>>> len(net.onts), len(net.fats), len(net.fdhs), len(net.splitters), net.olts
(500, 108, 4, 20, 2)
>>> # Homes served by each hub
>>> Counter(ont.fdh for ont in net.onts)
Counter({'FDH-1': 132, 'FDH-2': 128, 'FDH-3': 124, 'FDH-4': 116})
```

That is 500 homes, 108 terminals, four hubs, 20 splitters and two OLTs. The second OLT is there only
because the first keeps three ports spare.

## The plan

```pycon
>>> from ictdesign.network.pon.ftth_views import route_plan
>>> # The whole town, then one hub at a larger scale
>>> d = route_plan(net, scale=5000)
```

<!-- output: d as route-plan.svg -->
![The town at 1:5000: two black feeders leave the central office on Main St, brown feeders lead on to four hubs, and each hub's distribution cables and terminals have a color of their own, with a drop to every lot](images/route-plan.svg)

In a PDF of this plan, the feeders, the distribution cables and the drops are layers that you can
turn on and off.

Here is one serving area closer up, the hub in the southeast. The number in brackets after each terminal is
the count of homes on it:

```pycon
>>> d = route_plan(net, hub="FDH-3", scale=2000)
```

<!-- output: d as serving-area-plan.svg -->
![The serving area of hub FDH-3 at 1:2000, with its 27 terminals along the streets and a drop to each home](images/serving-area-plan.svg)

## The cables

```pycon
>>> from ictdesign.network.pon.ftth import CABLE_HEADER, cable_schedule
>>> # The first cables of the schedule
>>> print(*CABLE_HEADER, sep=" | ")
Cable | Level | From | To | Fibers | Working | Length (m)
>>> for row in cable_schedule(net)[:8]:
...     print(*row, sep=" | ")
F1-1 | F1 | CO | SC-1 | 12 | 10 | 52
F2-2 | F2 | SC-1 | FDH-2 | 12 | 5 | 290
F2-1 | F2 | SC-1 | FDH-1 | 12 | 5 | 0
F1-2 | F1 | CO | SC-2 | 12 | 10 | 117
F2-3 | F2 | SC-2 | FDH-3 | 12 | 5 | 197
F2-4 | F2 | SC-2 | FDH-4 | 12 | 5 | 598
D-2.1 | distribution | FDH-2 | FAT-2.14 | 144 | 112 | 432
D-2.2 | distribution | FDH-2 | FAT-2.25 | 144 | 104 | 695
```

Read a row as a promise. `F2-4` has 12 fibers and needs five, one for each splitter in its hub.
`D-2.1` has 144 and needs 112, one for each port of the 14 terminals on it. Notice `F2-1`: its length
is 0, because the best place for the first hub is the corner where its splice case stands. The two
can share a pad.

Added up for each kind:

```pycon
>>> # Add up the cable by level: feeder, distribution and drop
>>> length_m = Counter()
>>> for cable in net.cables:
...     length_m[cable.level] += cable.length_m
>>> {level: round(total) for level, total in length_m.items()}
{'F1': 169, 'F2': 1085, 'distribution': 10015, 'drop': 22298}
```

There is twice as much drop as all other cable together. That is normal, and it is why the drop is
the part to buy with care: its price and the time to install it are paid 500 times.

## One splitter to a row

The same network without the map, from the OLT port on the left to the homes on the right:

```pycon
>>> from ictdesign.network.pon.ftth_views import pon_tree
>>> d = pon_tree(net)
```

<!-- output: d as pon-tree.svg -->
![The PON tree: 20 OLT ports on two OLTs, each with an attenuator, through two splice cases and four hubs to 20 splitters, with 23 to 27 of the 32 outputs of each in use](images/pon-tree.svg)

The gray squares are the spare outputs. The small boxes beside the OLT ports are attenuators, which [the
next page](loss-budget.md) explains.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
