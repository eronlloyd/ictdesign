# From one SU to sixteen

A bigger cluster is the same scalable unit again, up to a point. This page grows the design to
sixteen units, shows what repeats and what doesn't, and lists the decisions to make before the first
pipe is hung.

## What the numbers do

```pycon
>>> from ictdesign.network.frontend import ethernet_counts, superpod_ethernet
>>> from ictdesign.network.rail import fabric_counts, superpod
>>> print("SUs  racks   GPUs  leaves  spines  links  Ethernet switches    MW")
SUs  racks   GPUs  leaves  spines  links  Ethernet switches    MW
>>> # Count both fabrics at each size
>>> for sus in (2, 4, 8, 16):
...     c = fabric_counts(superpod("dgx-gb300", sus))
...     e = ethernet_counts(superpod_ethernet("dgx-gb300", sus))
...     switches = e.spines + e.compute_leaves + e.storage_leaves + e.management_leaves
...     print(
...         f"{sus:3} {8 * sus:6} {c.nodes * 4:6,} {c.leaves:7} {c.spines:7} "
...         f"{c.node_links + c.spine_links:6,} {switches:18} {1.2 * sus:5.1f}"
...     )
  2     16  1,152      16       8  2,304                 16   2.4
  4     32  2,304      32      18  4,608                 28   4.8
  8     64  4,608      64      36  9,216                 50   9.6
 16    128  9,216     128      72 18,432                 98  19.2
```

Leaves grow with the SUs, eight at a time, and the spines nearly do. The power grows exactly with
them, and at sixteen units it is a small power station's worth.

## The spines

Four spines serve one SU, with 18 links from each leaf to each. NVIDIA's table has 8 at two SUs and
18 at four. **Each step moves cords that are already in service**, because a leaf's 72 uplinks have
to be spread evenly over all of the spines:

```pycon
>>> # A leaf's 72 uplinks are shared evenly over the spines
>>> for spines in (4, 8, 18, 36):
...     print(f"{spines} spines: {72 // spines} links from each leaf to each")
4 spines: 18 links from each leaf to each
8 spines: 9 links from each leaf to each
18 spines: 4 links from each leaf to each
36 spines: 2 links from each leaf to each
```

If you know that the cluster will reach four SUs, install 18 spines at the start and leave their
ports empty. It costs more now, and no cord in service ever moves.

## Reach

Every leaf has a link to every spine, so the farthest leaf decides the optics. With 500 m of reach,
the single-mode optics of this guide serve sixteen units in one building, or in two next to each
other. Multimode's 50 m would run short in a hall of several units. That is the reason to choose
single-mode for the first unit, even though its own longest route is under 14 m.

## Power and cooling

```pycon
>>> from ictdesign.spaces.capacity import modules
>>> # Eight racks to a unit, 132 kW each, 90 % to the liquid
>>> for sus in (1, 2, 4):
...     liquid_kw = sus * 8 * 132 * 0.90
...     n, n1 = (modules(liquid_kw, 1300, redundancy=r) for r in ("N", "N+1"))
...     print(f"{sus} SU: {liquid_kw:,.0f} kW to liquid, cooling units: {n}, or {n1} with a spare")
1 SU: 950 kW to liquid, cooling units: 1, or 2 with a spare
2 SU: 1,901 kW to liquid, cooling units: 2, or 3 with a spare
4 SU: 3,802 kW to liquid, cooling units: 3, or 4 with a spare
```

One spare serves several units if they share a loop. Four SUs would need 4 rather than 8. The price
is that a mistake on a shared loop stops all of them. Most designs share the facility water and keep
the technology cooling loops apart.

At this size the building's supply, generators and heat rejection take longer to get than the GPUs.
[Plan a data center](../../../howto/planning.md) works out the whole facility.

## Decide on day one

| Decision | Why it can't wait |
| --- | --- |
| **How many SUs, at most?** | It sets the spines, the pipes and the power for all of them |
| **Single-mode or multimode?** | Changing later replaces every transceiver and cord |
| **Install the final spines at once?** | It spares every later move of a cord |
| **Main pipes for all the SUs** | A header over working racks can't be replaced. Leave valves and capped ends |
| **One loop, or one for each SU?** | It decides how far a leak or a bad fill spreads |
| **Floor rating everywhere, or in some bays?** | The heavy racks can only ever stand on the strong part |
| **The next rack** | Later generations are expected to need more power and more flow in the same place |

## Sources

NVIDIA's [reference architecture for DGX GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf),
Tables 3 and 4, for the counts at each size and 1.2 MW an SU. The advice is this guide's own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
