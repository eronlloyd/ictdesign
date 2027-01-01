---
index: 290
group: "Networks and PON"
summary: "a rail-optimized fabric after NVIDIA's DGX SuperPOD, checked against its published counts, with the fiber it lights between tiers and racks."
---

# Plan the fiber for a GPU cluster fabric

A GPU cluster's compute fabric lights more fiber than the rest of a building's network put
together, and almost all of it is in a few rows. This recipe builds a rail-optimized fabric
after NVIDIA's DGX SuperPOD reference architectures with
[`network.rail`](../reference/network/rail.md), checks its switch and cable counts against
NVIDIA's published tables, and adds up the fiber it lights between tiers and between racks with
[`network.topology`](../reference/network/topology.md). The whole script is
[`examples/schematic/ai_fabric.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/schematic/ai_fabric.py).
It builds on [drawing a logical network diagram](network.md). If GPU clusters are new to you, start
with [Cluster fundamentals](../resources/design-guides/h100-cluster/fundamentals.md), or with
[those of a rack-scale system](../resources/design-guides/gb300-cluster/fundamentals.md).

![The compute fabric of 127 DGX B200 in four scalable units: sixteen spines, eight leaves per unit and the nodes under them, each link labeled with its count, speed and the fibers it lights, and the fiber between tiers below](images/b200-fabric.svg)

## Build the fabric

A rail-optimized fabric gathers its nodes into scalable units (SUs). Each node has one fabric
port per GPU, its *rails*, and within an SU every node's port on a rail goes to that rail's
leaf. The leaves are non-blocking, half their ports down and half up, and `rail_optimized`
picks the fewest spines that take every uplink with each leaf's spread evenly over them, which
is how NVIDIA's tables come out. The DGX B200 SuperPOD has 32 nodes to an SU and 64-port
400G NDR switches; the fabric manager (UFM) takes one node's place:

```pycon
>>> from ictdesign.network.rail import fabric_counts, rail_optimized
>>> # 127 nodes in units of 32, each port 400 Gb/s
>>> b200 = rail_optimized(
...     127,
...     nodes_per_su=32,
...     gbps=400,
...     leaf_ports=64,
...     management_links=4,
...     optic="ndr-400g-sr4",
... )
>>> # Count switches, links and optics
>>> c = fabric_counts(b200)
>>> c.leaves, c.spines, c.node_links, c.spine_links
(32, 16, 1020, 1024)
>>> c.node_modules, c.modules - c.node_modules
(508, 1536)
```

Those are the leaves, spines, cables and transceivers of NVIDIA's
[B200 reference architecture](https://docs.nvidia.com/dgx-superpod/reference-architecture-scalable-infrastructure-b200/latest/network-fabrics.html).
The 800G XDR generation has 72 nodes to an SU on 144-port switches, and its
[published counts](https://docs.nvidia.com/dgx-superpod/reference-architecture/scalable-infrastructure-b300-xdr/latest/network-fabrics.html)
come out the same way: 64 leaves, 36 spines and 4,608 cables each side for eight SUs.

## Count the fiber

Each link's `optic` is a port of
[`data/transceivers.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/transceivers.toml):
its connector, the fibers the connector holds and the fibers lit. One port of NVIDIA's
twin-port OSFP 2×SR4 takes an MPO-12/APC with four lanes, so 8 fibers lit of 12.
`fiber_runs` adds the links up between places, by tier or by rack, with the trunks they need:

```pycon
>>> from ictdesign.network.topology import fiber_runs
>>> c.lit_fibers, c.strands
(16352, 24528)
>>> # One run is all the cable between two groups of racks
>>> run = fiber_runs(b200)[0]
>>> run.a, run.b, run.links, run.strands, run.trunks(144)
('SPINE', 'SU1-NET', 256, 3072, 22)
```

The XDR optics' fiber use is an assumption (four 200G lanes on the same MPO-12), flagged in
the data until it can be checked
([#189](https://github.com/eronlloyd/ictdesign/issues/189)). The rack placement is
`rail_optimized`'s: `nodes_per_rack` nodes to a rack, each SU's leaves in a network rack of
its own and the spines in one more; place devices yourself by setting their `location`.

## Draw it

`group` gathers the fabric into blocks (each SU's nodes, each SU's leaves, the spines) and
`from_topology` draws them as a logical network diagram, each link labeled with its count,
speed and fibers lit, and a table of the fiber between tiers. `from_fiber_runs` draws the
schedule rack to rack:

```pycon
>>> from ictdesign.network.rail import by_su
>>> from ictdesign.network.topology import group
>>> from ictdesign.schematic.models import from_fiber_runs, from_topology
>>> # One box per group for the topology, one line per run for the fibers
>>> d = from_topology(group(b200, by_su))
>>> schedule = from_fiber_runs(fiber_runs(b200))
>>> d.save("b200-fabric.svg")  # doctest: +SKIP
```

<!-- output: d as b200-fabric-groups.svg -->
<!-- output: schedule as b200-schedule.svg -->
![The B200 fabric drawn from the code with its nodes grouped by scalable unit: 16 spines over the eight leaves of each of four SUs, the nodes of each SU and the UFM below, each link labeled with its count and fibers, and a table of links, connectors, fibers and trunks between tiers](images/b200-fabric-groups.svg)
![The B200 fiber run schedule drawn from the code: one row for each run from the spines to each SU's leaves and from each leaf group to its racks, with links, connectors, fibers lit, strands and 144-fiber trunks, and the totals](images/b200-schedule.svg)

![The DGX B200 fabric's fiber rack to rack: 256 links and 22 trunks from the spines to each SU's network rack, 32 links from each node rack to its leaves, and the totals](images/b200-fiber-runs.svg)

![The compute fabric of 576 DGX B300 in eight scalable units at 800G: thirty-six spines, eight leaves per unit and 72 nodes under each](images/b300-fabric.svg)

## Every generation

`superpod` builds a generation from
[`data/superpods.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/superpods.toml),
DGX H100 to Vera Rubin NVL72, at a number of SUs. For a rack-scale system the nodes are its
compute trays, 18 to a rack. The builder takes the shapes the reference architectures use:

- **Leaves per rail:** where an SU's nodes outgrow one switch, each rail has two or more
  leaves (GB300 and Vera Rubin NVL72 have two; GB200 has one per rack).
- **Planes:** `planes=2` repeats the fabric, each GPU with a port in each (Vera Rubin NVL72).
- **Three tiers:** `tiers=3` gives each rail of each SU its own spines, joined by core groups,
  as the GB200 SuperPOD does.

```pycon
>>> from ictdesign.network.rail import superpod
>>> # The same counts for other reference designs, at their own sizes
>>> c = fabric_counts(superpod("dgx-gb200", 4))
>>> c.leaves, c.spines, c.cores
(128, 96, 36)
>>> c = fabric_counts(superpod("dgx-vera-rubin-nvl72", 8))
>>> c.leaves, c.spines
(128, 72)
```

The tests build each generation at every size its reference architecture tabulates and
compare the counts. One size does not come out by the rule: at two SUs NVIDIA gives Vera
Rubin NVL72 nine spines a plane where eight hold every uplink evenly, so that size is built
with `spines=9`. DGX B300 comes twice: on InfiniBand, one 800G port a GPU, and on Spectrum-4
Ethernet, two 400G ports in two planes. DGX Rubin NVL8 is a single
plane of eight rails, as its Table 4 has it: eight leaves and four spines an SU.

![The GB200 NVL72 fabric at two SUs in three tiers: eighteen core switches over each SU's twenty-four spines and thirty-two leaves, and 144 compute trays under each](images/gb200-fabric.svg)

![The Vera Rubin NVL72 fabric at four SUs on two planes: each plane's spines, each SU's leaves in each plane, and the compute trays with a port in both](images/vera-rubin-fabric.svg)

### Larger than the published sizes

Each generation's tiers hold only so many SUs: eight of DGX B200, sixteen of GB200. For more,
`superpod(..., extend=True)` builds three tiers and lets several SUs share each rail's spines,
in the grouping that takes the fewest switches. The fabric stays non-blocking:

```pycon
>>> # extend=True goes past the sizes the reference design covers
>>> t = superpod("dgx-b200", 32, extend=True)
>>> c = fabric_counts(t)
>>> c.nodes, c.leaves, c.spines, c.cores
(1023, 256, 256, 128)
>>> t.name
'DGX SuperPOD with DGX B200, compute fabric, extended'

```

NVIDIA publishes no counts for these sizes, so treat the result as an estimate until the
network's designer confirms it. The [planning case](planning.md#run-a-study-from-a-case-file)
extends the fabric by itself when a hall needs it, and notes that on the network racks' values.

Side by side at four SUs, the generations show how the fiber has grown: 16 fibers lit per GPU
on a single 400G or 800G plane, 24 with GB200's third tier, and 32 with two planes:

![Every DGX SuperPOD generation at four SUs: GPUs, leaves, spines, cores, cables, transceivers, fibers lit, strands and fibers per GPU](images/superpod-generations.svg)

## Storage, in-band and out-of-band

The compute fabric is one of four. [`network.frontend`](../reference/network/frontend.md)
builds the other three as NVIDIA lays them out from DGX GB300 on:

- **Converged Ethernet:** storage and in-band management share two tiers of Spectrum-4
  switches. Each SU has four compute leaves, each compute tray with a 400G port on two of
  them; a group of storage leaves takes the storage appliances, non-blocking; a pair of
  management leaves takes the management nodes. Every leaf has uplinks to every spine,
  shared by weighted ECMP, so they need not split evenly.
- **Out-of-band:** a 1 GbE switch at the top of every rack, for the BMCs, the NVLink switch
  trays and the switches' management ports, under a pair of OOB spines.

`superpod_ethernet` and `superpod_oob` build them for the generations whose reference
architecture tabulates them: GB300 NVL72, Vera Rubin NVL72 and Rubin NVL8. The spines and
storage leaves come from NVIDIA's table at the smallest size that holds the SUs, as NVIDIA
sizes them for growth rather than for the fewest that fit:

```pycon
>>> from ictdesign.network.frontend import ethernet_counts, superpod_ethernet, superpod_oob
>>> # The Ethernet fabric beside it, then the out-of-band one
>>> c = ethernet_counts(superpod_ethernet("dgx-vera-rubin-nvl72", 8))
>>> c.spines, c.compute_leaves, c.storage_leaves, c.management_leaves
(12, 32, 4, 2)
>>> oob = superpod_oob("dgx-vera-rubin-nvl72", 8)
>>> sum(1 for d in oob.devices if d.tier == "leaf")
91
```

The tests check every row of those tables, and that each compute leaf runs at NVIDIA's 1:3
(1.5:1 on Rubin NVL8). Two columns do not reconcile: Table 4's storage bandwidth for two SUs
(64 x 400GbE) and for sixteen (1,024) do not follow from its storage leaves, so only four and
eight SUs are checked. The OOB ports per rack, and how many 400G links each storage leaf
takes, are assumptions the `eth_source` of each row names. NVIDIA publishes no counts for
these fabrics before GB300, so the earlier generations have none.

## Build it in NetBox

[`network.netbox`](../reference/network/netbox.md) takes the fabrics down to every port.
`superpod_build` puts each device on a device type from
[`data/racks.toml`](https://github.com/eronlloyd/ictdesign/blob/main/src/ictdesign/data/racks.toml),
with its interfaces and transceiver cages, and every link on a named interface the way
NVIDIA assigns them: a node's port on rail *r* is its `ib`*r*, a leaf's downlinks take its
first ports in node order and its uplinks the ports after them. Storage and in-band links land
on the nodes' `eth` ports, and the out-of-band network on each device's BMC or management
port, through an SN2201 in its rack. Each cabled cage gets a transceiver of the link's optic.

```pycon
>>> from ictdesign.network.netbox import counts, superpod_build, to_netbox
>>> # Which switch port does this node port go to?
>>> b = superpod_build("dgx-b200")
>>> next(str(c) for c in b.cables if c.a == ("node1", "ib3"))
'node1:ib3 -- su1-r3-leaf1:p1'
>>> # What an import into NetBox would hold
>>> c = counts(to_netbox(b, site="B200 lab"))
>>> c["devices"]["nvidia-dgx-b200"], c["interfaces"], c["modules"]
(31, 1976, {'ndr-400g-sr4': 512})
```

`to_netbox` gives the objects in the order a bulk import creates them: manufacturers, roles,
device types with interface and module bay templates, transceiver module types, the site,
racks, devices, modules and cables. `scripts/netbox_roundtrip.py` loads each generation into a
live NetBox through its REST API and reads it back, comparing devices by type, interfaces,
transceivers, cables by fabric and type, and both ends of every cable. CI runs it against a
fresh NetBox for every generation nightly and before each release, and for Vera Rubin NVL72
on pull requests that change the build
([#194](https://github.com/eronlloyd/ictdesign/issues/194),
[#303](https://github.com/eronlloyd/ictdesign/issues/303)); the
[contributing guide](../contributing.md#netbox-round-trips) says how to run it yourself.
Devices go in their racks unpositioned, and the NVLink switch trays and power shelves of the
rack-scale systems are not yet devices.

To find a record's rack, device or cable on a drawing later, give each its id before you import.
[`netbox.with_ids`](../reference/netbox.md) does that for any of the library's NetBox exports, and
puts the definition of the custom field it uses first:

```pycon
>>> from ictdesign.netbox import with_ids
>>> # Every rack, device and labeled cable gets its id in the custom field part_id
>>> data = with_ids(to_netbox(b, site="B200 lab"))
>>> data["devices"][0]["custom_fields"], data["cables"][0]["custom_fields"]
({'part_id': 'device:su1-r1-leaf1'}, {'part_id': 'cable:compute-1'})
>>> # Create the field first: NetBox refuses an object whose custom field it doesn't know
>>> data["custom_fields"][0]["name"], data["custom_fields"][0]["object_types"]
('part_id', ['dcim.rack', 'dcim.device', 'dcim.cable'])
```

## Fiber per GPU, generation to generation

Counted per GPU, the fiber held at 16 lit fibers from DGX H100 to GB300 NVL72: each step in
speed came from faster lanes, not more of them. GB200's third tier takes it to 24. A second
plane takes it to 32: for DGX B300 on Ethernet, at the same 0.8 Tb/s per GPU as on InfiniBand, and for
Vera Rubin NVL72, with 1.6 Tb/s.

![Lit fibers and scale-out Tb/s per GPU for every generation at four SUs: 16 from H100 to GB300 on InfiniBand, 24 for GB200, 32 for B300 on Ethernet and Vera Rubin NVL72, and 144 for AMD Helios, the provisional row pale](images/fiber-per-gpu.svg)

## AMD Helios

The `amd-helios` row models AMD's Helios rack: 72 MI455X GPUs in 18 compute trays of one EPYC
and four GPUs, with up to three 800 Gb/s scale-out ports per GPU (43 TB/s a rack). The rack's
scale-up fabric, six UALink-over-Ethernet switch trays on copper, stays inside the rack and is
not counted here.

AMD has published no scale-out reference architecture yet, so the row is provisional and its
network is assumed
([#191](https://github.com/eronlloyd/ictdesign/issues/191)):

- each GPU's three 800G NICs are three rails, twelve to a tray;
- switches have 128 ports at 800G;
- a scalable unit is eight racks (576 GPUs), with three leaves per rail, in three tiers;
- links use 800GBASE-DR8 (`data/transceivers.toml`), lighting all 16 fibers of an MPO-16.

```pycon
>>> # AMD's design, counted the same way
>>> c = fabric_counts(superpod("amd-helios", 4))
>>> c.leaves, c.spines, c.cores, c.lit_fibers
(144, 144, 72, 331776)
```

On those assumptions Helios lights 144 fibers per GPU, four and a half times Vera Rubin
NVL72: three times the bandwidth, a third tier, and optics with twice the fibers a link.
With 200G-lane optics lighting eight fibers a link it would be 72. Sixteen SUs do not build,
since no spine count spreads 48 uplinks evenly over 128-port switches.

## Next: the tray it takes

The same counts size the cable tray: [plan cable tray per MW for a GPU cluster](tray-capacity.md)
turns a generation and its IT load into the tray each route class needs, and checks routed
lengths against reach.
