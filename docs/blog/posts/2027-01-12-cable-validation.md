---
date: 2027-01-12T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: cable-validation
draft: true
description: "A GPU cluster's design already knows where every cable goes. Now it can write the workbook NVIDIA's Cable Validation Tool checks the installed fabric against."
tags:
  - network
---

# New feature: test the fabric you built against the one you designed

A 576-GPU cluster has over 1,700 fabric cables. Someone plugs in each one by hand, and a few go in
the wrong port. NVIDIA's Cable Validation Tool finds them by comparing the switches with a
workbook of what should be there. Until now, someone typed that workbook. The design already
holds every line of it, so [`network.cvt`](../../reference/network/cvt.md) writes it.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today.

## From design to workbook

```pycon
>>> from ictdesign.network.cvt import workbook
>>> from ictdesign.network.netbox import superpod_build
>>> # A cabling workbook for one unit of this system
>>> w = workbook(superpod_build("dgx-gb300"), data_hall="DH1")
>>> # Its sheets
>>> [(s.name, len(s.rows)) for s in w.sheets]
[('Nodes', 168), ('Links', 1712), ('DC Floor Layout', 11), ('Server Profile', 6)]
```

Each cable has both its ports, named as the switch's own operating system names them. A Quantum-X800
port is `sw37p1`. A port on a Cumulus Linux switch is `swp1s0`, counted from zero:

```pycon
>>> # One link of each kind of network
>>> for protocol in ("ib", "ethernet"):
...     link = next(r for r in w.sheet("Links").rows if r["Protocol"] == protocol)
...     print(link["A-Node"], link["A-Port"], "to", link["Z-Node"], link["Z-Port"])
su1-r1-leaf1 sw37p1 to spine1 sw1p1
eth-su1-leaf1 swp37s0 to eth-spine1 swp1s0
```

## What a design can't know

A server's operating system names its own network ports, by the slot each card is in. No drawing
has that. `check` asks for what is missing, and the workbook isn't ready until it has it:

```pycon
>>> # What you still have to fill in
>>> print(w.check()[0].message)
Give the operating system's name for server port ib1 (and its RDMA device, for InfiniBand) in nics.
```

`w.to_xlsx()` gives the file. It comes out the same, byte for byte, for the same design, so a change
in the file is a change in the fabric.

## Where it stops

We wrote this from NVIDIA's public description of the format, and it hasn't been loaded into a live
tool yet. Try a few racks first. Two things to confirm there are how compute trays are numbered, and
the port names on Quantum-2 switches. ictdesign is independent of NVIDIA.

## Learn more

- [Check an installed fabric against its design](../../howto/cable-validation.md): the whole recipe
- [`network.cvt`](../../reference/network/cvt.md) and
  [`network.netbox`](../../reference/network/netbox.md): the reference
- [Dress the cables of an AI switch rack](../../howto/rack-dressing.md): getting those cables in
