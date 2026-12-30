# Cluster fundamentals

A GPU cluster is a group of computers joined so tightly that one program can use all of them as if
they were one. This page explains what that means, and why the newest clusters are built from whole
racks rather than servers. The next two cover [the key components](components.md) and [the scalable
unit](scalable-unit.md).

## What a cluster is

An ordinary data hall holds many servers doing many separate jobs. A cluster runs one job on many
servers. Training a large AI model is the usual example, and running a very large one for its users
is another. The model doesn't fit in one GPU, so it is divided over many. Each does its part of a
step, then they exchange results, and only then can any of them begin the next step.

Two consequences shape everything else:

- **The slowest part sets the pace.** Every GPU waits for the last to finish. One bad cable slows
  the whole job, not one user.
- **The network is part of the computer.** While GPUs wait for each other, the most expensive things
  in the room stand idle.

## Two kinds of connection

GPUs can be joined in two ways, and a cluster uses both:

- **Scale-up** makes a small group of GPUs act as one very large GPU. Each can read the others'
  memory directly. The connection is NVLink. It is extremely fast, and it works only over a meter or
  two of copper.
- **Scale-out** joins those groups with an ordinary kind of network: switches, transceivers and
  fiber. It is slower, and it can be as large as you like.

For a rack of 72 GPUs, NVIDIA gives NVLink as 130 TB/s in all, counting both directions. Each GPU
also has one 800 Gb/s port to the network outside the rack. Counted the same way:

```pycon
>>> # One GPU's share of a rack's NVLink bandwidth, beside its network port
>>> nvlink_gb_s = 130_000 / 72
>>> port_gb_s = 800 / 8 * 2  # bits to bytes, both directions
>>> round(nvlink_gb_s), port_gb_s, round(nvlink_gb_s / port_gb_s)
(1806, 200.0, 9)
```

NVLink is nine times faster than the port, so software keeps as much of the exchange as it can on
NVLink. The more GPUs that share it, the more of the work can stay there.

## Why the rack became the computer

In a DGX H100, NVLink joins the 8 GPUs of one chassis. The NVL72 joins 72, and that single change
decides the rest of this guide:

1. NVLink reaches only as far as copper does, so all 72 GPUs must be **within a meter or two**.
2. So they are in **one rack**, joined by thousands of copper wires at its back.
3. So the rack draws **132 kW**, three times what a rack of air-cooled servers does.
4. So it is cooled by **water**, because air can't carry that much heat out of one rack.
5. So it weighs **1.5 tonnes** and arrives in one piece.

You don't choose the density. It comes from the physics of the connection.

## How long an exchange takes

A common way to combine results passes them around a ring, and each GPU sends nearly twice the size
of the data. Take a model with 70 billion parameters whose results are 2 bytes each. This is the
best case, with every link at full speed:

```pycon
>>> # 70 billion results of 2 bytes each
>>> results_gb = 70e9 * 2 / 1e9  # gigabytes
>>> # Every GPU sends and receives nearly twice the whole set
>>> def exchange_s(gpus, gb_s):
...     return 2 * results_gb * (gpus - 1) / gpus / gb_s
>>> for name, gpus, gb_s in (
...     ("NVLink, one rack", 72, 900),
...     ("800 Gb/s ports, eight racks", 576, 100),
...     ("100 Gb/s ports, eight racks", 576, 12.5),
... ):
...     print(f"{name}: {exchange_s(gpus, gb_s):.1f} s")
NVLink, one rack: 0.3 s
800 Gb/s ports, eight racks: 2.8 s
100 Gb/s ports, eight racks: 22.4 s
```

Those speeds are for one direction. Real software divides the work so that most exchanges happen
inside a rack and only smaller ones between racks. The direction holds: a cluster on an ordinary
network would spend most of its time waiting.

## Four levels

![How a rack-scale cluster is nested: a tray of 4 GPUs; a rack of 18 trays and 72 GPUs joined by NVLink; a scalable unit of 8 racks joined by 8 leaf switches; a cluster of 16 scalable units joined by 72 spine switches](images/cluster-levels.svg)

| Level | What it is | What joins it |
| --- | --- | --- |
| **Compute tray** | 4 GPUs and 2 CPUs, one rack unit high | Its own circuit board |
| **Rack** | 18 trays, 72 GPUs: one GB300 NVL72 | NVLink, by copper at the rear |
| **Scalable unit** | 8 racks, 576 GPUs | One layer of leaf switches |
| **Cluster** | Up to 16 scalable units here, 9,216 GPUs | A second layer, the spines |

## What it changes for the designer

| | Air-cooled servers | A rack-scale system |
| --- | --- | --- |
| **You choose** | How many servers go in a rack | Where the rack stands |
| **Power in a rack** | 10 to 40 kW | 132 kW |
| **Heat leaves by** | Air | Water for nine tenths, air for the rest |
| **Trades over the racks** | Trays and power | Trays, power and pipes |
| **Floor load** | Usually within the rating | Has to be engineered |
| **Fiber** | From every server | 108 cords from every rack |
| **Management ports** | A few in a rack | 71 in a rack |

The figures for the rack are worked out in the pages that follow. Those for ordinary servers are
rules of thumb.

## Words to know

| Word | Meaning |
| --- | --- |
| **NVL72** | 72 GPUs in one rack that share NVLink. GB200 and GB300 are two generations of it |
| **Fabric** | A network of switches that gives every pair of ports a path at full speed |
| **InfiniBand** | The kind of network used here for compute. XDR is its 800 Gb/s generation |
| **Leaf, spine** | The switches the trays plug into, and the switches that join the leaves |
| **Rail** | One GPU position in every tray, and the leaves that serve it |
| **Non-blocking** | As much capacity up from a switch as down, so no link has to wait for another |
| **Cold plate** | A metal block with fine water channels, clamped on a chip |
| **CDU** | Coolant distribution unit: pumps and a heat exchanger between the racks' water and the building's |
| **Busbar** | A copper bar down the rear of the rack that feeds 50 V DC to every tray |

## Sources

The NVLink figure is from NVIDIA's [GB300
NVL72](https://www.nvidia.com/en-us/data-center/gb300-nvl72/) page. The rack's weight and power are
from [the rack page](rack.md), with their sources.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
