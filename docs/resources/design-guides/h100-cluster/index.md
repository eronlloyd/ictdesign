# Designing an NVIDIA H100 cluster

This guide designs a GPU cluster of NVIDIA DGX H100 systems, from what a cluster is to the length of
its last fiber cord. It starts with the ideas and vocabulary, designs one scalable unit of 248 GPUs
in detail, then grows it to 1,016 GPUs. Every number is worked out by code you can run, and every
plan, diagram and elevation is drawn by it.

![How a cluster is nested: one H100 GPU, a DGX H100 node of 8 GPUs, a scalable unit of 31 nodes and a cluster of four scalable units with 127 nodes and 1,016 GPUs](images/cluster-levels.svg)

## Who it is for

Network, cabling, electrical and facility designers who are meeting their first GPU cluster, and
anyone who has to check someone else's design of one. You don't need to know machine learning. To
run the code, [install ictdesign](../../../intro/install.md); the pages also read well without it.

## The design at a glance

One scalable unit (SU), as the guide designs it:

| What | One SU | Where it is worked out |
| --- | --- | --- |
| Nodes and GPUs | 31 DGX H100, 248 H100 GPUs | [The scalable unit](scalable-unit.md) |
| Compute fabric | 8 leaves, 4 spines, 508 links at 400 Gb/s | [The compute fabric](compute-fabric.md) |
| Other networks | storage, in-band and out-of-band | [The other three networks](other-networks.md) |
| Compute racks | 8, four nodes and 40.8 kW in each | [Racks, power and cooling](racks.md) |
| All racks | 12, in two rows of six | [The hall and its cable routes](hall.md) |
| Longest compute cord route | 12.0 m, against a reach of 50 m | [Optics and cabling](cabling.md) |
| Cable assemblies | 794 links on nine part numbers | [The cable assembly catalog](cable-catalog.md) |

## Contents

1. [Cluster fundamentals](fundamentals.md): what a cluster is, and why it isn't a room full of
   servers.
    - [The key components](components.md): what each part does.
    - [The scalable unit](scalable-unit.md): the block that large clusters are built from.
2. [The compute fabric](compute-fabric.md): rails, leaves, spines and why nothing is oversubscribed.
3. [The other three networks](other-networks.md): storage, in-band and out-of-band.
4. [Racks, power and cooling](racks.md): four nodes in a rack, fed three ways.
5. [The hall and its cable routes](hall.md): where the racks stand, and how full the trays get.
6. [Optics and cabling](cabling.md): transceivers, cords, reach and what to order.
7. [The cable assembly catalog](cable-catalog.md): every cord of the four networks as a part number,
   with specification sheets and what to order, also [as a PDF](files/h100-su-cable-catalog.pdf).
8. [From one SU to four](scaling.md): what repeats, what doesn't, and what to decide on day one.

## What it is based on

The cluster follows NVIDIA's published designs for DGX H100, and each page cites the ones it uses:

- [DGX SuperPOD reference
  architecture](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/index.html):
  the counts of nodes, switches and cables.
- [DGX SuperPOD data center design
  guide](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/planning.html):
  racks, power, cooling and cable lengths.
- [DGX H100 user
  guide](https://docs.nvidia.com/dgx/dgxh100-user-guide/introduction-to-dgxh100.html): the system
  itself.

Where the guide makes a choice of its own, such as the shape of the room, it says so. Check the
current NVIDIA documents and your local codes before you build: this is a worked example, not a
construction document. For what a full drawing package looks like, see [a Division 27 drawing set
for one H100 SU](../../../blog/posts/2026-12-10-h100-su-drawing-set.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
