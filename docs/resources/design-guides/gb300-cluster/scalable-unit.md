# The scalable unit

A scalable unit (SU) is the block a large cluster is built from: a fixed number of racks, the
switches that join them, and the power and cooling they need. Design one well, and a bigger cluster
is the same block again.

## Why build in blocks

- **It repeats.** One design, one cable schedule, one set of drawings and one test plan serve every
  block. Mistakes are found once.
- **It grows.** You can run the first block while the second is on order, if room was left for it.
- **It matches the plant.** Here a block is also a sensible size for a cooling unit and a pair of
  switchboards, so a failure stays inside it.

## Where its size comes from

The size follows from the ports on a leaf switch:

1. A leaf has 144 ports. For a non-blocking fabric, 72 face down to trays and 72 up to spines.
2. A tray sends one link to a leaf on each of its 4 rails, so a leaf serves 72 trays.
3. A rack has 18 trays, so a leaf serves **4 racks**.
4. Two leaves on each rail serve 8 racks: 4 rails × 2 = **8 leaves**.

One leaf for each rail would give a block of four racks. NVIDIA chose eight, and the library holds
its numbers in [`superpods.toml`](../../../reference/data/superpods.md):

```pycon
>>> from ictdesign.network.rail import superpods
>>> # The reference design's own numbers
>>> gb300 = superpods()["dgx-gb300"]
>>> # Half of a leaf's ports go down to the trays
>>> down = gb300["switch_ports"] // 2
>>> down, down // gb300["nodes_per_rack"], gb300["rails"] * gb300["leaves_per_rail"]
(72, 4, 8)
>>> racks = gb300["nodes_per_su"] // gb300["nodes_per_rack"]
>>> racks, gb300["nodes_per_su"] * gb300["gpus_per_node"]
(8, 576)
```

Eight racks, 576 GPUs, and about 1.2 MW.

## Rails

Which leaf does each of a tray's 4 links go to? GPU 1 of every tray goes to a leaf of rail 1, GPU 2
to a leaf of rail 2, and so on. GPUs in the same position are then as close as they can be, and
training software arranges its exchanges to stay on a rail. When GPU 1 has something for another
rack's GPU 3, it can pass it to its own rack's GPU 3 over NVLink first, which is quicker than
crossing the spines.

For the cabling it means that the 4 links of each tray fan out to 4 different switches, and that all
18 trays of a rack do so in the same way:

![Eight racks and eight leaves: racks 1 to 4 each send 18 links to the first leaf of all four rails, and racks 5 to 8 to the second leaf of all four, with four spines joining the leaves](images/rails.svg)

## GB200 and GB300 are not the same block

The older GB200 NVL72 looks the same from the outside. Its scalable unit is also eight racks, but
the fabric is quite different:

```pycon
>>> from ictdesign.network.rail import fabric_counts, superpod
>>> # Compare the two generations at the same size
>>> for slug in ("dgx-gb200", "dgx-gb300"):
...     c = fabric_counts(superpod(slug, sus=2))
...     links = c.node_links + c.spine_links + c.core_links
...     print(
...         f"{slug} at two SUs: {c.leaves} leaves, {c.spines} spines, {c.cores} cores, {links:,} links"
...     )
dgx-gb200 at two SUs: 64 leaves, 48 spines, 18 cores, 3,456 links
dgx-gb300 at two SUs: 16 leaves, 8 spines, 0 cores, 2,304 links
```

GB200 uses 64-port switches at 400 Gb/s and needs a third switch tier. GB300's 144-port switches do
the same job in two, with a fifth of the switches and two thirds of the links. If you are given a
GB200 design to follow, don't reuse its cable counts.

## What isn't in the block

Some parts belong to the whole cluster, however many SUs it has: the spines, the managers, storage
and the management servers. One SU, as in this guide, has all of them, sized for one. Where they go
when the second arrives is the main question in [From one SU to sixteen](scaling.md).

## Sources

NVIDIA's reference architectures for [DGX GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf)
and [DGX
GB200](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-gb200/latest/network-fabrics.html).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
