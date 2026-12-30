# The scalable unit

A scalable unit (SU) is the block a large cluster is built from: a fixed number of nodes, the
switches that join them, and the racks, power and cooling they need. Design one well, and a bigger
cluster is the same block again. This page explains where its size comes from and what is in it.

## Why build in blocks

You could design a 1,000-GPU cluster as one large network. Three things argue for blocks:

- **It repeats.** One design, one cable schedule, one set of drawings and one test plan serve every
  block. The second is quicker to build than the first, and mistakes are found once.
- **It grows.** You can run the first block while the second is on order. Nothing in the first has
  to be recabled if room was left for it.
- **It keeps traffic short.** A job that fits in one block uses the shortest paths there are.

## Where its size comes from

The size isn't a round number someone chose. It follows from the ports on a leaf switch:

1. A leaf has 64 ports.
2. For a non-blocking fabric, half face down to nodes and half face up to spines: 32 and 32.
3. Each node sends one link to each leaf, so a leaf serves up to 32 nodes.
4. A node has 8 GPUs with a port each, so it needs 8 leaves.

So an SU is **32 nodes on 8 leaves**. Another generation, with other switches, comes out
differently. The library holds the published ones in
[`superpods.toml`](../../../reference/data/superpods.md):

```pycon
>>> from ictdesign.network.rail import superpods
>>> # The reference design's own numbers
>>> h100 = superpods()["dgx-h100"]
>>> # Half of a leaf's ports go down to the nodes
>>> down = h100["switch_ports"] // 2
>>> down, h100["nodes_per_su"], h100["rails"]
(32, 32, 8)
```

## Rails

Which leaf does each of a node's 8 links go to? The obvious answer, all to the nearest switch, is
the wrong one. Instead, GPU 1 of every node goes to leaf 1, GPU 2 of every node to leaf 2, and so
on. Each GPU position with its leaf is a *rail*:

![Two nodes and eight leaves: GPU 2 of node 1 reaches GPU 2 of node 2 through leaf 2 alone, while GPU 6 reaches GPU 8 of the other node through leaf 6, a spine and leaf 8](images/rails.svg)

GPUs in the same position on different nodes are one switch apart. Training software knows this, and
arranges its exchanges so that most of them stay on a rail. When GPU 6 does have something for
another node's GPU 8, it can pass it to its own node's GPU 8 over NVLink first, which is quicker
than crossing the spines.

For the cabling, rails mean that the 8 links of each node fan out to 8 different switches. A rack of
four nodes sends four links to every leaf.

## What is in one

`superpod` builds the compute fabric of a generation at a number of SUs, and `fabric_counts` counts
it:

```pycon
>>> from ictdesign.network.rail import fabric_counts, superpod
>>> # Count the devices and links of one unit
>>> su = superpod("dgx-h100", sus=1)
>>> c = fabric_counts(su)
>>> print(f"{c.nodes} nodes, {c.nodes * 8} GPUs, {c.leaves} leaves, {c.spines} spines")
31 nodes, 248 GPUs, 8 leaves, 4 spines
>>> print(f"{c.node_links} links to the leaves, {c.spine_links} from leaves to spines")
252 links to the leaves, 256 from leaves to spines
```

![One scalable unit: 31 DGX H100 in eight racks of four, each with a link to all eight leaves, the eight leaves joined by four spines, and the place the fabric manager takes in the eighth rack](images/scalable-unit.svg)

There are 31 nodes because the fabric manager uses the 32nd one's ports. Its two servers take 4
ports rather than 8, which is why there are 252 links and not 256.

These counts are the ones NVIDIA publishes for a single SU. The library's tests compare them with
the reference architecture's table at every size from one to four.

## What isn't in the block

An SU isn't quite a cluster by itself. Some parts belong to the whole cluster, however many SUs it
has: the spines, the fabric manager, storage and the management servers. A single SU, as in this
guide, has all of them, sized for one. Where they go when the second SU arrives is the main question
in [From one SU to four](scaling.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
