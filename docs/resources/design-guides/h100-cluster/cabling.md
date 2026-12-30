# Optics and cabling

The compute fabric of one scalable unit is 508 fiber links, each with a transceiver port at both
ends. This page chooses the transceivers and cords, checks their reach, counts them for an order and
says how to install them so that a fault can be found.

## One link

A 400 Gb/s port here sends its signal over **eight fibers** at once, four each way, at 100 Gb/s on
each. The library's row for it:

```pycon
>>> from ictdesign.network.topology import optic
>>> # The optic decides the connector and the reach
>>> port = optic("ndr-400g-sr4")
>>> port["connector"], port["fibers_per_connector"], port["lit_fibers"], port["reach_m"]
('mpo', 12, 8, 50)
```

The connector holds 12 fibers and lights 8, so a third of the fiber is dark. That is normal for this
kind of optic, and it is why strands and lit fibers are counted apart.

One transceiver holds **two** such ports, side by side in one cage. It is called a twin-port 800G,
or 2×SR4. So a cage has two fiber connectors, and each may go to a different place.

## Does it reach?

These optics reach 50 m over OM4 multimode fiber. [The hall](hall.md) found each cord's route
through the trays, with slack:

```pycon
>>> longest_m = 12.0
>>> # The optic reaches over four times as far as the longest cord
>>> port["reach_m"] / longest_m > 4
True
```

The margin is large with one SU. With several, the leaf-to-spine cords are the ones to watch, as
[scaling](scaling.md) shows. Beyond 50 m the choice is single-mode optics, which reach farther and
cost more.

## Count them

`fiber_runs` adds up the links between each pair of racks. The model keeps an SU's switches in one
network rack and the spines apart, so its rows are the fabric's logic rather than this hall's two
network racks:

```pycon
>>> from ictdesign.network.rail import fabric_counts, superpod
>>> from ictdesign.network.topology import fiber_runs
>>> from ictdesign.schematic.models import from_fiber_runs
>>> # Draw the fibers of every link, grouped by run
>>> su = superpod("dgx-h100", sus=1)
>>> d = from_fiber_runs(fiber_runs(su), "Compute fabric, one SU")
```

<!-- output: d as fiber-runs.svg -->
![The compute fabric's fiber runs for one scalable unit: 256 links from the spines to the leaves, 32 from each full compute rack and 24 from the eighth, with connectors, fibers lit, strands and 144-fiber trunks, and the totals](images/fiber-runs.svg)

Transceivers come out as follows. Two ports share one, in the nodes and in the switches, so 508
links with a port at each end need 508 transceivers:

```pycon
>>> # Links, optics and lit fibers in the whole fabric
>>> c = fabric_counts(su)
>>> c.node_links + c.spine_links, c.modules, c.lit_fibers
(508, 508, 4064)
>>> # Optics in the nodes, and the rest in the switches
>>> c.node_modules, c.modules - c.node_modules
(124, 384)
```

Order the node ones and the switch ones separately. They differ in shape: the DGX takes a
flat-topped module and the switch a finned one, and they aren't interchangeable.

## Order the cords

Factory-made cords come in set lengths. This example stocks 3 m cords for links within a network
rack, and 5, 10 and 15 m for the rest. Each route of the [hall](hall.md) page, in centimeters so
that none is rounded down, goes up to the next of those:

```pycon
>>> from collections import Counter
>>> # Length and number of cords on each route in the hall
>>> routes_m = [
...     (8.13, 34),
...     (8.89, 64),
...     (9.69, 28),
...     (9.94, 128),
...     (10.40, 34),
...     (11.15, 64),
...     (11.96, 28),
... ]
>>> within_a_rack = [(3.0, 128)]
>>> order = Counter()
>>> for length_m, count in routes_m + within_a_rack:
...     # Round each route up to the next stock length
...     order[next(stock for stock in (3, 5, 10, 15) if stock >= length_m)] += count
>>> sorted(order.items()), order.total()
([(3, 128), (10, 254), (15, 126)], 508)
```

The 128 cords of 9.94 m, between the two network racks, have only 6 cm to spare in a 10 m cord.
Measure that route in the finished hall before you order them. Add spares, a few of each length. [The cable assembly
catalog](cable-catalog.md) does all of this for the four networks together, with a specification
sheet for each cord.

Direct cords suit one SU, where every rack is a few meters from the next. From the second SU on,
many designs put **trunks** between the network racks and the spines instead: cables of 96 or 144
fibers, with patch panels at their ends. They fill trays less, go in once, and leave short cords to
change at each end.

## Install them

- **Polarity.** Each transmitting fiber must arrive at a receiver. Direct links of this kind use a
  Type B (crossed) cord. If there are panels between, check the whole channel and not each part.
- **Angled ends.** These connectors have angled faces (APC), which keep reflections down. They must
  never be mated with flat ones: it spoils the link and can damage both.
- **Clean and inspect** every connector before it is mated, new ones too. Dirt is the usual cause of
  a slow link, and here one slow link slows the job.
- **Label both ends** with rack, device and port. Leaf number equals rail number, so a consistent
  port map lets a technician find the other end without a list: for example, node 7 is on port 7 of
  every leaf.
- **Bend radius.** Leave slack in the cabinet's side managers and don't tighten ties on the cords.
- **Test** each link before the nodes are handed over: first light and error counts for each port,
  then a traffic test of all of them together.

## Sources

NVIDIA's DGX H100 [network
fabrics](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/network-fabrics.html)
page for the counts, and its [data center design
guide](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/planning.html)
for cable reach. The optic's row, with its own source, is in
[`transceivers.toml`](../../../reference/data/transceivers.md). Polarity types are those of
ANSI/TIA-568.3.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
