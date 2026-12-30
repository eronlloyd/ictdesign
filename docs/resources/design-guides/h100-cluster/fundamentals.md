# Cluster fundamentals

A GPU cluster is a group of servers joined so tightly that one program can use all of them as if
they were one machine. This page explains what that means, why it needs its own kind of network and
what it changes for the people who design the room. The next two cover [the key
components](components.md) and [the scalable unit](scalable-unit.md).

## What a cluster is

An ordinary data hall holds many servers doing many separate jobs. If one is slow, its own users
wait and nobody else notices.

A cluster runs one job on many servers. Training a large AI model is the usual example. The model is
too big, or the training would take too long, for one server, so the work is divided over hundreds
or thousands of GPUs. Each GPU does its part of a step, then they all exchange results before any
can begin the next step:

1. **Compute.** Each GPU works through its own share of the training data.
2. **Exchange.** The GPUs combine what they each learned, so that every one ends up with the same
   result. This is called a *collective* operation, and the most common is *all-reduce*.
3. **Repeat**, many thousands of times.

Two consequences shape everything else in this guide:

- **The slowest part sets the pace.** Every GPU waits for the last one to finish the exchange. One
  bad cable slows the whole job, not one user.
- **The network is part of the computer.** Time spent exchanging is time the GPUs, the most
  expensive things in the room, stand idle.

## Why the network is so large

How long does an exchange take? A common way to do an all-reduce passes the data around a ring, and
each GPU sends and receives nearly twice the size of the data. Take a model with 7 billion
parameters, whose results (its *gradients*) are 2 bytes each, over 248 GPUs. This is the best case,
with every link running at full speed:

```pycon
>>> gpus = 248
>>> # 7 billion results of 2 bytes each
>>> gradients_gb = 7e9 * 2 / 1e9  # gigabytes
>>> # Each GPU sends nearly twice the whole set
>>> sent_gb = 2 * gradients_gb * (gpus - 1) / gpus
>>> # Gigabytes to gigabits, over the speed of the port
>>> for gbps in (10, 100, 400):
...     print(f"{gbps:3} Gb/s per GPU: {sent_gb * 8 / gbps:5.2f} s for each exchange")
 10 Gb/s per GPU: 22.31 s for each exchange
100 Gb/s per GPU:  2.23 s for each exchange
400 Gb/s per GPU:  0.56 s for each exchange
```

If a step's computing takes a second or so, the first network would leave the GPUs waiting almost
all the time. That is why each GPU in this cluster has a 400 Gb/s port of its own, where an ordinary
server might share one or two 25 Gb/s ports. Real training software overlaps the exchange with the
computing and splits models in cleverer ways, but the direction holds: the faster the GPUs, the more
network they need.

## Four levels

A cluster is nested. Each level joins copies of the one before it, with a slower, longer connection:

![How a cluster is nested: a GPU with 80 GB of memory; a node of 8 GPUs joined by NVLink; a scalable unit of 31 nodes joined by 8 leaf switches; a cluster of four scalable units joined by 16 spine switches](images/cluster-levels.svg)

| Level | What it is | What joins it |
| --- | --- | --- |
| **GPU** | One H100, with 80 GB of its own fast memory | |
| **Node** | One DGX H100: 8 GPUs in a chassis | NVLink, inside the chassis |
| **Scalable unit** | Up to 32 nodes, about 250 GPUs | One layer of leaf switches |
| **Cluster** | One to four scalable units here, over 1,000 GPUs | A second layer, the spines |

Joining GPUs inside a node is called *scale-up*, and joining nodes with a network is *scale-out*.
The step between them is large. NVIDIA gives NVLink on the H100 as 900 GB/s for each GPU, counting
both directions. A 400 Gb/s port counted the same way:

```pycon
>>> # One GPU's NVLink bandwidth, beside its network port
>>> nvlink_gb_s = 900
>>> port_gb_s = 400 / 8 * 2  # bits to bytes, both directions
>>> port_gb_s, nvlink_gb_s / port_gb_s
(100.0, 9.0)
```

NVLink is nine times faster than the port. Software therefore keeps as much of the exchange as it
can inside the node, and the fabric between nodes is built to add as little delay as possible to the
rest.

## What it changes for the designer

| | Ordinary server hall | GPU cluster |
| --- | --- | --- |
| **Power in a rack** | 5 to 15 kW is common | 40.8 kW with four nodes |
| **Traffic** | Mostly to and from users | Mostly between the servers |
| **Oversubscription** | Usual, 3:1 or more | None in the compute fabric |
| **Cabling** | A few links per server | 8 fiber links per node for compute alone |
| **Rack positions** | Wherever there is room | Fixed by cable reach and the network's order |
| **A failed link** | One server's problem | Slows the whole job |

The ordinary figures are rules of thumb for comparison, not a standard. The H100 ones are worked out
in the pages that follow.

## Words to know

| Word | Meaning |
| --- | --- |
| **Fabric** | A network of switches that gives every pair of ports a path at full speed |
| **InfiniBand** | The kind of network used here for compute and storage. NDR is its 400 Gb/s generation |
| **Leaf, spine** | The switches the nodes plug into, and the switches that join the leaves |
| **Rail** | One GPU position in every node, and the leaf that serves it: rail 1 is all the GPU 1s |
| **Non-blocking** | As much capacity up from a switch as down to its nodes, so no link has to wait for another |
| **Collective** | An exchange that every GPU takes part in, such as an all-reduce |
| **RDMA** | Reading and writing another machine's memory over the network without its processor's help |

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
