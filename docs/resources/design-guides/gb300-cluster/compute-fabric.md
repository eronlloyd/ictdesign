# The compute fabric

The compute fabric joins the racks, so that the GPUs of one can exchange with those of another. This
page builds it for one scalable unit, checks that nothing in it is oversubscribed, and finds which
rack is cabled to which switch.

## The requirements

| Requirement | Why | How the design meets it |
| --- | --- | --- |
| 800 Gb/s for every GPU | The exchange between racks must keep up with the computing | One ConnectX-8 port per GPU, four in a tray |
| Non-blocking | Every GPU exchanges at once | Each leaf has as much capacity up as down |
| Few switches in a path | Each one adds delay | Two switch tiers, and one switch along a rail |
| Room to grow | The next scalable unit must not disturb this one | Spine positions reserved on day one |

## Build it

NVIDIA's reference architecture gives counts from two scalable units up. `superpod` follows the same
rules down to one, and returns the fabric as a [`Topology`](../../../reference/network/topology.md):

```pycon
>>> from ictdesign.network.rail import by_su, fabric_counts, superpod
>>> from ictdesign.network.topology import group, topology_report
>>> from ictdesign.schematic.models import from_topology
>>> # One scalable unit with its optics, counted
>>> su = superpod("dgx-gb300", sus=1, optic="xdr-800g-dr4", media="smf-os2")
>>> c = fabric_counts(su)
>>> print(f"{c.nodes} trays, {c.leaves} leaves, {c.spines} spines")
144 trays, 8 leaves, 4 spines
>>> print(f"{c.node_links} links to the trays, {c.spine_links} between leaves and spines")
576 links to the trays, 576 between leaves and spines
>>> # Draw it one box per group, not one per device
>>> d = from_topology(group(su, by_su))
```

<!-- output: d as compute-fabric.svg -->
![The compute fabric of one scalable unit: four spines over eight leaves over 144 compute trays, each link labeled with its count, speed and the fibers it lights](images/compute-fabric.svg)

## Check that it doesn't block

A switch is oversubscribed when more can arrive from below than its uplinks can carry:

```pycon
>>> # A leaf's bandwidth down to the trays and up to the spines
>>> report = topology_report(su)
>>> leaf = report.capacity["su1-r1-leaf1"]
>>> leaf.down_gbps, leaf.up_gbps
(57600.0, 57600)
>>> # The worst ratio on any leaf, and any problems
>>> max(c.ratio for name, c in report.capacity.items() if "leaf" in name), report.problems
(1.0, ())
```

A ratio of 1 is non-blocking. The leaf has 144 ports of 800 Gb/s: 72 go down to trays and 72 up to
spines, 18 to each.

## Which leaf does a rack go to?

A tray has four GPUs, so there are four rails. A leaf serves 72 trays and the scalable unit has 144,
so each rail needs two leaves. The links say how the racks are shared between them:

```pycon
>>> from collections import defaultdict
>>> # The rack each device stands in
>>> rack_of = {device.name: device.location for device in su.devices}
>>> # Collect the racks that each leaf serves
>>> racks = defaultdict(set)
>>> for link in su.links:
...     if link.a.startswith("node"):
...         racks[link.b].add(rack_of[link.a].removeprefix("SU1-"))
>>> for leaf in ("su1-r1-leaf1", "su1-r1-leaf2", "su1-r4-leaf1"):
...     print(leaf, sorted(racks[leaf]))
su1-r1-leaf1 ['R01', 'R02', 'R03', 'R04']
su1-r1-leaf2 ['R05', 'R06', 'R07', 'R08']
su1-r4-leaf1 ['R01', 'R02', 'R03', 'R04']
```

The first leaf of every rail serves racks 1 to 4, and the second serves racks 5 to 8. This is worth
knowing before the hall is laid out. Put the four first leaves beside racks 1 to 4 and the four
second leaves beside the others, and no cord from a tray has to leave its row. [The hall](hall.md)
does that.

Each rack sends 18 cords, one from each tray, to each of its four leaves:

```pycon
>>> from collections import Counter
>>> # Count the cords from each rack to each leaf
>>> cords = Counter()
>>> for link in su.links:
...     if link.a.startswith("node"):
...         cords[rack_of[link.a], link.b] += link.count
>>> # One number in the set means every bundle is the same size
>>> set(cords.values()), len(cords)
({18}, 32)
```

## What a failure costs

| What fails | What is lost |
| --- | --- |
| One cord to a tray | One GPU's 800 Gb/s port, 1 of 72 in its rack |
| One leaf | One rail, in four racks |
| One spine | A quarter of the capacity between leaves |
| One NVLink switch tray | A ninth of the rack's NVLink capacity |

None of these cuts a rack off, but a job on every GPU goes at the pace of the slowest, so it slows
or stops. Spare transceivers and cords belong on a shelf on site.

## Sources

The switch counts per scalable unit follow NVIDIA's [DGX SuperPOD reference architecture for DGX
GB300](https://docs.nvidia.com/pdf/dgx-spod-gb300-ra.pdf), Table 3, which starts at two units. The
counts for one, and the sharing of racks between leaves, come from the library's
[`network.rail`](../../../reference/network/rail.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
