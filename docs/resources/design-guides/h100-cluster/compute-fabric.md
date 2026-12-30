# The compute fabric

The compute fabric carries the exchanges between GPUs. This page builds it for one scalable unit,
checks that nothing in it is oversubscribed, counts its links and shows what happens at its limits.
It uses the words from [Cluster fundamentals](fundamentals.md) and [the scalable
unit](scalable-unit.md).

## The requirements

| Requirement | Why | How the design meets it |
| --- | --- | --- |
| 400 Gb/s for every GPU | The exchange must keep up with the computing | One port per GPU, one link per port |
| Non-blocking | All GPUs exchange at once, so there is no quiet link to borrow from | Each leaf has as much capacity up as down |
| Few switches in a path | Each one adds delay | Two layers, and one switch along a rail |
| Room to grow | The next SU must not disturb this one | Spare spine positions, decided on day one |

## Build it

`superpod` returns the fabric as a [`Topology`](../../../reference/network/topology.md): every node,
switch and link. `group` gathers the like ones together to draw it:

```pycon
>>> from ictdesign.network.rail import by_su, fabric_counts, superpod
>>> from ictdesign.network.topology import group, topology_report
>>> from ictdesign.schematic.models import from_topology
>>> # One scalable unit, drawn one box per group
>>> su = superpod("dgx-h100", sus=1)
>>> d = from_topology(group(su, by_su))
```

<!-- output: d as compute-fabric.svg -->
![The compute fabric of one scalable unit: four spines over eight leaves, and 31 nodes and the fabric manager under them, each link labeled with its count, speed and the fibers it lights, with the fiber between switch tiers in a table](images/compute-fabric.svg)

## Check that it doesn't block

A switch is oversubscribed when more can arrive from below than its uplinks can carry. `check`
compares the two for every switch:

```pycon
>>> # A leaf's bandwidth down to the nodes and up to the spines
>>> report = topology_report(su)
>>> leaf = report.capacity["su1-r1-leaf1"]
>>> leaf.down_gbps, leaf.up_gbps
(12800.0, 12800)
>>> # The worst ratio on any leaf, and any problems
>>> worst = max(c.ratio for name, c in report.capacity.items() if "leaf" in name)
>>> worst, report.problems
(1.0, ())
```

A ratio of 1 or less is non-blocking. In an office network 20:1 is normal at the access switches,
because people rarely all send at once. Here all of them do, on every step.

## How the links are spread

Each leaf has 32 uplinks and there are 4 spines, so it sends 8 links to each. The spread must be
even. If one spine got more links than another, traffic for it would arrive unevenly and wait:

```pycon
>>> from collections import Counter
>>> # Count the links from each leaf to each spine
>>> up = Counter()
>>> for link in su.links:
...     if "leaf" in link.a and "spine" in link.b:
...         up[link.a, link.b] += link.count
>>> len(up), set(up.values())
(32, {8})
```

## What a failure costs

With 4 spines, losing one takes a quarter of the capacity between leaves. Nothing is cut off, and
traffic that stays on its rail doesn't notice, since it never reaches a spine. Losing a leaf is
worse: it takes one rail from all 31 nodes. Losing one cord takes one GPU's port:

| What fails | What is lost |
| --- | --- |
| One cord to a node | 1 of the node's 8 ports |
| One leaf | 1 of 8 rails, in every node of the SU |
| One spine | 1 of 4 parts of the capacity between rails |
| One fabric manager | Nothing at once: the other takes over |

There is no second leaf to take over, as there would be in an office network. That would double the
fabric. Instead the job stops or slows, the part is replaced from a shelf on site, and the job
starts again from its last checkpoint. This is why spare transceivers, cords and a spare switch
belong in the order.

## The limits

The SU's size isn't a guideline, and the library refuses to go past it. A 33rd node on a rail would
need a 33rd port facing down:

```pycon
>>> from ictdesign.network.rail import RailError, rail_optimized
>>> # One node too many for a 64-port leaf
>>> try:
...     rail_optimized(33, nodes_per_su=33, leaf_ports=64)
... except RailError as problem:
...     print(problem)
A non-blocking leaf of 64 ports takes at most 32 nodes, not 33.
```

What if the fabric manager goes elsewhere, and all 32 places are nodes? Then the leaves are full, at
exactly 1:1:

```pycon
>>> # 32 nodes fill the leaves exactly
>>> full = rail_optimized(32, nodes_per_su=32, leaf_ports=64, optic="ndr-400g-sr4")
>>> c = fabric_counts(full)
>>> c.nodes, c.node_links, c.spine_links
(32, 256, 256)
```

## Sources

The counts are those of NVIDIA's [network
fabrics](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/network-fabrics.html)
page for DGX H100, compute fabric component counts. For other generations, and the fiber they light,
see [Plan the fiber for a GPU cluster fabric](../../../howto/ai-fabric.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
