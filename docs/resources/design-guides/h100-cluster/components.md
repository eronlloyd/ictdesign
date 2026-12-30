# The key components

A cluster is built from a short list of parts: nodes that compute, four networks that join them,
storage that feeds them, and servers that run the whole. This page says what each one does, why it
is there and what it asks of the room.

## The node

The node is a DGX H100, a server built around its GPUs. Its data is in the library's [device
types](../../../reference/spaces/racks.md), each with its source:

```pycon
>>> from ictdesign.spaces.racks import device_type
>>> # The node, from the device library
>>> dgx = device_type("nvidia-dgx-h100")
>>> dgx.model, dgx.u_height, dgx.weight_kg, dgx.maximum_draw
('NVIDIA DGX H100', 8, 130.45, 10200)
>>> for port in dgx.interfaces:
...     print(f"{port.count} × {port.type}, {port.cage or 'fixed port'}")
8 × 400gbase-x-osfp, osfp{n}
4 × 400gbase-x-qsfp112, qsfp{n}
1 × 1000base-t, fixed port
```

What is inside, and what each part does:

| Part | What it does |
| --- | --- |
| **8 H100 GPUs** | The computing. Each has 80 GB of memory, 640 GB in the node |
| **NVLink and NVSwitch** | Join the 8 GPUs so that each reaches the others' memory at full speed |
| **2 CPUs, 2 TB of memory** | Run the operating system, load the data and hand it to the GPUs |
| **8 ConnectX-7 adapters** | One 400 Gb/s network port for each GPU: the compute fabric |
| **2 more ConnectX-7** | Two ports each, for storage and the in-band network |
| **BMC** | A small computer of its own that manages the node, even when the node is off |
| **Local NVMe drives** | The operating system, and a cache for training data |
| **6 power supplies** | 3.3 kW each. The node runs at full speed on four |

It is 8 rack units high, weighs 130 kg and turns up to 10.2 kW into heat. It needs a lift to
install, and it is cooled by air.

## The four networks

Every node joins four separate networks. They are kept apart because their traffic is so different
that sharing would let one spoil another:

![One DGX H100 and the four networks it joins: eight 400 Gb/s InfiniBand ports to the compute fabric, two to the storage fabric, two 100 Gb/s Ethernet ports to the in-band network and one 1 Gb/s port to the out-of-band network, with what each one reaches](images/cluster-networks.svg)

- **Compute fabric.** The GPUs' exchanges, and nothing else. It is by far the largest: 8 of the
  node's 13 connections. [The compute fabric](compute-fabric.md) designs it.
- **Storage fabric.** Training data in and *checkpoints* out. A checkpoint is a saved copy of the
  model so far, so a job that fails can start again from there. It comes in large bursts, which is
  why it has its own switches.
- **In-band network.** Ordinary Ethernet for logins, job scheduling, software installation and the
  way out to the rest of the organization.
- **Out-of-band network.** Reaches the BMCs, the switches' consoles and the rack PDUs. It is slow,
  simple and separate, because it is how you fix the other three.

[The other three networks](other-networks.md) sizes the last three.

## Switches

A *leaf* is the switch nodes plug into. A *spine* joins the leaves. In the compute and storage
fabrics both are the same product, NVIDIA's Quantum-2 QM9700, an InfiniBand switch one rack unit
high:

```pycon
>>> # The switch used for leaves and spines
>>> leaf = device_type("nvidia-qm9700")
>>> [(p.count, p.type) for p in leaf.interfaces]
[(64, '400gbase-x-osfp'), (1, '1000base-t')]
```

The 64 ports sit behind only 32 cages. Each cage takes a *twin-port* transceiver that carries two
400 Gb/s links, each on its own fiber connector. It is an easy detail to miss when you count
transceivers, and [the cabling page](cabling.md) counts them.

The Ethernet networks use Spectrum switches: SN4600C with 64 ports at 100 Gb/s for in-band, and
SN2201 with 48 ports at 1 Gb/s for out-of-band.

## The fabric manager

InfiniBand switches don't work out routes among themselves. One program, the *subnet manager*, finds
every device, gives it an address and tells every switch where to send what. NVIDIA's is part of the
Unified Fabric Manager (UFM), which also watches the links for errors.

It runs on its own servers, in a pair so that one can fail. They plug into the leaves as the nodes
do, and this has a visible effect on the design: their ports take the place of one node, so the
first scalable unit has 31 nodes rather than 32.

## Storage

All nodes read the same training data and write checkpoints to the same place, so storage is a
*parallel file system*: many storage servers that share out each file and answer together. How much
a job needs depends on its data. Text is small, and video is not. NVIDIA certifies several vendors'
systems for this, and their size, power and port counts differ, so leave them their own rack and get
the figures from the vendor.

## Management servers

A handful of ordinary servers run the cluster: they install the nodes, hold the user accounts, queue
the jobs and hand each job its nodes. NVIDIA's reference architecture has five of them for up to 127
nodes. Users log in here, never on the compute nodes directly.

## The room

Three more parts aren't computing equipment, but a cluster doesn't run without them:

- **Power.** Four nodes in a rack draw up to 40.8 kW, fed over several paths so that one can fail.
- **Cooling.** Every kilowatt that goes in comes out as warm air behind the rack, so the hot and
  cold aisles are kept apart.
- **Cabling.** Hundreds of fiber cords in a few racks. Their length is limited, which decides where
  racks can stand.

[Racks, power and cooling](racks.md) and [the hall](hall.md) design these.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
