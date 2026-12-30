---
date: 2027-01-27T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: subnetting-at-a-glance
draft: true
description: "IPv4 prefixes, masks and hosts on one page, with a worked address in binary, the special ranges a plan should avoid, and an IPv6 sheet to go beside it."
tags:
  - network
  - refsheets
---

# Subnetting at a glance, computed

Every network engineer has a subnetting chart, and most were typed by hand from another one.
This one is calculated: each mask, block size and host count comes from the same function the IP
planner uses.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The special-purpose ranges are cited to the RFCs that set them aside.

## One address, taken apart

A prefix length says how many bits name the network. The rest name the host. That is the whole
idea, and it is easiest to see in one address:

```pycon
>>> from ictdesign.network.subnet import calculate
>>> # Any address in the network will do
>>> r = calculate("192.168.10.77/26")
>>> # The network, its mask, and the devices it can hold
>>> r.network, r.netmask, r.usable_hosts
('192.168.10.64/26', '255.255.255.192', 62)
```

The sheet writes the address out in binary with the two parts in different colors, over every
prefix from /8 to /32. It is a portrait page, made to print:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("ipv4-subnetting").page("letter-portrait")
```

<!-- output: d as subnetting-at-a-glance-ipv4.svg -->
![The IPv4 subnetting sheet: 192.168.10.77/26 in binary with its network and host bits, a table of every prefix from /8 to /32, and the special-purpose ranges](../images/subnetting-at-a-glance-ipv4.svg)

## Ranges to stay out of

Some addresses look usable and aren't. The sheet lists the blocks set aside, and the library will
tell you which one an address is in:

```pycon
>>> from ictdesign.network.subnet import special_range
>>> # Addresses with a special use
>>> for address in ("10.0.0.5", "100.70.1.2", "169.254.7.7", "192.0.2.10"):
...     print(address, "-", special_range(address).use)
10.0.0.5 - Private use
100.70.1.2 - Shared address space (carrier-grade NAT)
169.254.7.7 - Link-local (automatic addressing)
192.0.2.10 - Documentation (TEST-NET-1)
```

## And IPv6

IPv6 subnetting is easier, since nearly every LAN is a /64 and the question is only how many you
have. The IPv6 sheet covers the parts that are new:

```pycon
>>> # Draw the sheet
>>> d = sheet("ipv6-addressing").page(sheet("ipv6-addressing").formats[0])
```

<!-- output: d as subnetting-at-a-glance-ipv6.svg -->
![The IPv6 addressing sheet: how an address is written and divided, and the prefixes a site plans with](../images/subnetting-at-a-glance-ipv6.svg)

## From one subnet to a plan

A chart helps with one subnet. For a building full of them, give the planner the hosts each has
to serve and let it do the arithmetic:

```pycon
>>> from ictdesign.network.ipam import Need, allocate
>>> # Give each group a part of the range
>>> plan = allocate(
...     "10.20.0.0/22",
...     [
...         Need("Staff", hosts=200, vlan=10),
...         Need("Voice", hosts=80, vlan=20),
...         Need("Cameras", hosts=24, vlan=30),
...     ],
... )
>>> [(s.name, s.network) for s in plan.subnets]
[('Staff', '10.20.0.0/24'), ('Voice', '10.20.1.0/25'), ('Cameras', '10.20.1.128/26')]
```

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#networking): both sheets, to print or download
- [Plan a building's IP addresses](../../howto/ip-address-plan.md): the planner, step by step
- [IP address plans](2026-12-22-ip-address-plans.md): the post that introduced it
- [`network.subnet`](../../reference/network/subnet.md): the calculator behind both sheets
