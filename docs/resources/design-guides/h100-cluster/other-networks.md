# The other three networks

Beside the compute fabric, every node joins a storage fabric, an in-band network and an out-of-band
network. They are smaller, but forgetting one is a common and expensive mistake, because the
switches, ports and rack units have to come from somewhere. This page sizes all three for one
scalable unit.

NVIDIA's reference architecture gives counts for these at four SUs and not for one. The counts here
are therefore this guide's own, following the same rules. Treat them as a worked example.

## Storage fabric

Each node has two 400 Gb/s ports for storage, on two different leaves, so that losing a leaf leaves
the node with the other. Storage may be oversubscribed a little toward the nodes, since they don't
all read at full speed at the same moment. The reference architecture's rule is about 4:3.

This example allows 16 ports for the storage system. The number is a placeholder, so replace it with
your vendor's:

```pycon
>>> from ictdesign.network.topology import Device, NetLink, Topology, topology_report
>>> nodes, storage_ports = 31, 16
>>> # Two leaves and two spines, so one of either can fail
>>> storage = Topology("Storage fabric", redundant=True)
>>> storage.devices += [Device(f"ST-SPINE-{n}", "spine") for n in (1, 2)]
>>> # Each leaf has 12 links to each spine
>>> for n in (1, 2):
...     leaf = f"ST-LEAF-{n}"
...     storage.devices.append(Device(leaf, "leaf"))
...     storage.links += [
...         NetLink(leaf, f"ST-SPINE-{s}", gbps=400, count=12, media="mmf-om4", optic="ndr-400g-sr4")
...         for s in (1, 2)
...     ]
>>> storage.devices += [
...     Device("DGX nodes", "server", quantity=nodes),
...     Device("Storage system", "server"),
... ]
>>> # Every node and the storage have a port on both leaves
>>> for name, ports in (("DGX nodes", nodes), ("Storage system", storage_ports // 2)):
...     storage.links += [
...         NetLink(name, f"ST-LEAF-{n}", gbps=400, count=ports, media="mmf-om4", optic="ndr-400g-sr4")
...         for n in (1, 2)
...     ]
>>> report = topology_report(storage)
>>> # Nodes for each port up, the leaf's true ratio, and any problems
>>> round(nodes / 24, 2), round(report.capacity["ST-LEAF-1"].ratio, 2), report.problems
(1.29, 1.62, ())
```

The nodes alone are 31 ports down to 24 up, 1.29:1. With the storage system's 8 ports on the same
leaf it is 1.62:1, but traffic between a node and storage on one leaf never goes up. Each leaf uses
31 + 8 + 24 = 63 of its 64 ports.

```pycon
>>> from ictdesign.schematic.models import from_topology
>>> d = from_topology(storage, report)
```

<!-- output: d as storage-fabric.svg -->
![The storage fabric of one scalable unit: two spines over two leaves, with 31 nodes and the storage system each joined to both leaves, every link labeled with its count, speed and fibers](images/storage-fabric.svg)

## In-band network

The in-band network is ordinary Ethernet: logins, the job scheduler, software installation and the
way out to the rest of the building. Each node has two 100 Gb/s ports, one to each of a pair of
switches, bonded so that either switch can fail. The management servers are joined the same way:

```pycon
>>> # Ports used on each in-band switch, and ports left of 64
>>> management_servers = 5
>>> per_switch = nodes + management_servers
>>> per_switch, 64 - per_switch
(36, 28)
```

Each of the two 64-port switches keeps 28 ports free for its links to the other, for the uplinks to
the building's network and for growth.

## Out-of-band network

Every device with a management port needs a 1 Gb/s copper link: nodes, switches, servers and rack
PDUs. It is easy to undercount, so make a list. A compute rack has three PDUs, as [the racks
page](racks.md) explains, and this guide allows two for each of the other four:

```pycon
>>> # Every device with a management port
>>> oob = {
...     "DGX nodes": nodes,
...     "compute fabric switches": 8 + 4,
...     "storage fabric switches": 2 + 2,
...     "in-band switches": 2,
...     "management servers": management_servers,
...     "fabric managers": 2,
...     "rack PDUs": 8 * 3 + 4 * 2,
... }
>>> # Round up to whole switches of 48 ports
>>> ports = sum(oob.values())
>>> ports, -(-ports // 48)
(88, 2)
```

Those are ports on SN2201 switches, with 48 each. Two would hold them with 8 to spare. The storage
system's own management ports will use most of those, so plan for a third.

This network should not depend on anything it is used to repair. Give it its own switches, its own
way out of the room, and power from more than one path.

## What it adds up to

| Network | Switches | Ports at each node | Medium |
| --- | --- | --- | --- |
| Compute | 12 × QM9700 | 8 × 400 Gb/s | Multimode fiber |
| Storage | 4 × QM9700 | 2 × 400 Gb/s | Multimode fiber |
| In-band | 2 × SN4600C | 2 × 100 Gb/s | Fiber or short copper |
| Out-of-band | 3 × SN2201 | 1 × 1 Gb/s | Copper twisted pair |

The next page finds [racks, power and cooling](racks.md) for them.

## Sources

NVIDIA's DGX H100 [network
fabrics](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/network-fabrics.html)
and
[components](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-h100/latest/dgx-superpod-components.html)
pages, for the arrangement of each network and the counts at four SUs.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
