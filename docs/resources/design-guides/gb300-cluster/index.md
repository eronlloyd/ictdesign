# Designing a GB300 NVL72 cluster

This guide designs a GPU cluster whose building block is a whole rack: NVIDIA's GB300 NVL72, with 72
GPUs, 132 kW and water in it. It starts with the ideas and vocabulary, designs one scalable unit of
eight racks and 576 GPUs in detail, and grows it to 9,216. Every number is worked out by code you
can run, and every plan, diagram and elevation is drawn by it.

![How a rack-scale cluster is nested: a tray of 4 GPUs, a rack of 18 trays and 72 GPUs joined by NVLink, a scalable unit of 8 racks and 576 GPUs, and a cluster of 16 scalable units and 9,216 GPUs](images/cluster-levels.svg)

## Who it is for

Network, cabling, electrical, mechanical and facility designers who are meeting liquid-cooled,
rack-scale equipment for the first time. You don't need to know machine learning, and you don't need
another guide first: everything it relies on is explained here. To run the code, [install
ictdesign](../../../intro/install.md); the pages also read well without it.

## The design at a glance

One scalable unit (SU), as the guide designs it:

| What | One SU | Where it is worked out |
| --- | --- | --- |
| Racks and GPUs | 8 GB300 NVL72, 144 compute trays, 576 GPUs | [The scalable unit](scalable-unit.md) |
| Compute fabric | 8 leaves, 4 spines, 1,152 links at 800 Gb/s | [The compute fabric](compute-fabric.md) |
| Ethernet fabric | 12 switches, 736 links at 400 Gb/s | [The other networks](other-networks.md) |
| Power | 1.2 MW, eight 60 A feeds to each NVL72 rack | [The rack and its power](rack.md) |
| Heat to liquid | 950 kW, through two cooling units of 1.3 MW | [Liquid cooling](cooling.md) |
| Heat to air | 250 kW, more than most rooms expect | [Liquid cooling](cooling.md) |
| Floor | 25 kN/m² under the rows | [The hall](hall.md) |
| Cables | Six part numbers | [Optics, cords and their catalog](cabling.md) |

## Contents

1. [Cluster fundamentals](fundamentals.md): what a cluster is, and why the rack became the computer.
    - [The key components](components.md): what each part does.
    - [The scalable unit](scalable-unit.md): the block that large clusters are built from.
2. [The compute fabric](compute-fabric.md): rails, leaves, spines, and which rack goes to which.
3. [The other networks](other-networks.md): one Ethernet fabric, and 71 management ports in a rack.
4. [The rack and its power](rack.md): what it weighs, what it draws and how it survives a failure.
5. [Liquid cooling](cooling.md): two loops, flow, pipes and the heat that still goes to air.
6. [The hall, its pipes and its cable routes](hall.md): where everything stands, and at what height.
7. [Optics, cords and their catalog](cabling.md): what to order, [as a
   PDF](files/gb300-su-cable-catalog.pdf).
8. [From one SU to sixteen](scaling.md): what repeats, what doesn't, and what to decide on day one.

## What it is based on

- NVIDIA's [DGX SuperPOD reference architecture for DGX
  GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf), for the counts of racks and switches.
- NVIDIA's [DGX GB rack scale systems user
  guide](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html), for what is in the rack.
- HPE's [QuickSpecs](https://www.hpe.com/us/en/collaterals/collateral.a50009244enw.html) and
  Lenovo's [product
  guide](https://lenovopress.lenovo.com/lp2357-lenovo-nvidia-gb300-nvl72-rack-scale-ai) for their
  versions of the rack, for weight, power and cooling. NVIDIA gives its own data center design guide
  only on request.

Several makers build this rack, and their figures differ. Where the guide makes a choice of its own,
it says so. Get the final numbers from the maker of the rack you buy, and check your local codes:
this is a worked example, not a construction document.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
