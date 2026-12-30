# The other networks

Storage, the way in for users, and the management of the hardware don't use the compute fabric. In
this generation they share two networks, not three: one fast Ethernet fabric and one slow management
network. This page sizes both for one scalable unit.

## One Ethernet fabric for storage and in-band

Each compute tray has a BlueField-3, a network adapter with processors of its own, with two 400 Gb/s
ports. They carry storage traffic, logins, job scheduling and the way out of the cluster, kept apart
as virtual networks on the same switches. The switches are Spectrum-4 SN5600, each with 64 cages
that serve as 128 ports of 400 Gb/s.

NVIDIA's table for this fabric begins at two scalable units, with four spines. This guide builds one
unit with the same four, so that the second unit adds leaves and moves no cord:

```pycon
>>> from ictdesign.network.frontend import ethernet_counts, ethernet_fabric
>>> from ictdesign.network.topology import group, topology_report
>>> # 18 trays in each of 8 racks, all in one Ethernet fabric
>>> trays = 18 * 8
>>> ethernet = ethernet_fabric(trays, nodes_per_su=trays, spines=4, optic="400gbase-dr4")
>>> n = ethernet_counts(ethernet)
>>> n.compute_leaves, n.storage_leaves, n.management_leaves, n.spines
(4, 2, 2, 4)
>>> n.node_links, n.storage_links, n.uplinks
(288, 128, 272)
>>> # Bandwidth down to bandwidth up, on one leaf of each kind
>>> capacity = topology_report(ethernet).capacity
>>> for name in ("eth-su1-leaf1", "eth-storage-leaf1", "eth-mgmt-leaf1"):
...     print(f"{name}: {capacity[name].ratio:g}:1")
eth-su1-leaf1: 3:1
eth-storage-leaf1: 1:1
eth-mgmt-leaf1: 1:1
```

A compute leaf has three times as much capacity toward the trays as toward the spines. That is
deliberate. Trays don't all read from storage at full speed at the same moment, so they can share.
The storage leaves are non-blocking, because everything the trays read passes through them.

```pycon
>>> from ictdesign.schematic.models import from_topology
>>> # Give the devices of one kind the same name, to draw them as one box
>>> def kind(device):
...     return "Compute trays" if device.name.startswith("node") else device.name.rstrip("0123456789")
>>> d = from_topology(group(ethernet, kind))
```

<!-- output: d as ethernet-fabric.svg -->
![The Ethernet fabric of one scalable unit: four spines over four compute leaves, two storage leaves and two management leaves, with the trays, the storage system and the management nodes under them](images/ethernet-fabric.svg)

## Out-of-band management

The out-of-band network reaches the small management computers inside the equipment, and works when
the equipment itself is off. A rack has far more of them than one of servers does:

```pycon
>>> # Management ports in each compute rack
>>> per_rack = {
...     "compute tray BMCs": 18,
...     "BlueField-3 BMCs": 18,
...     "NVLink switch trays, a BMC and two management ports each": 9 * 3,
...     "power shelves": 8,
... }
>>> sum(per_rack.values())
71
```

An SN2201 has 48 ports, so one can't serve the rack and two can. The rack comes with two at its top
for this. The cords stay inside the rack, and only the switches' uplinks leave it.

Together they serve the scalable unit. The other racks need one switch each, for their own switches,
servers and power strips:

```pycon
>>> switches = 2 * 8 + 4  # two in each compute rack, one in each of the four others
>>> switches, 2 * switches  # and the uplinks, one to each of the two out-of-band spines
(20, 40)
```

The cooling units and the leak detectors have management ports too. Bring them onto this network: a
leak alarm is the last one that should depend on a working cluster.

## What it adds up to

| Network | Switches in one scalable unit | Ports at each compute tray | Medium |
| --- | --- | --- | --- |
| Compute | 12 × Q3400 | 4 × 800 Gb/s | Single-mode fiber |
| Ethernet | 12 × SN5600 | 2 × 400 Gb/s | Single-mode fiber |
| Out-of-band | 20 × SN2201 and 2 spines | 2 × 1 Gb/s | Copper twisted pair |
| NVLink | 72 trays, inside the racks | At the rear, by blind-mate connectors | Copper, part of the rack |

## Sources

NVIDIA's [DGX SuperPOD reference architecture for DGX
GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf) for the Ethernet fabric (Table 4, from two
units) and the management ports, and the [DGX GB rack scale systems user
guide](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html) for the rack. The counts for
one unit, and the ports in the other racks, are this guide's own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
