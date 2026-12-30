---
date: 2026-12-22T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: ip-address-plans
description: "Size an IP address plan from the hosts each subnet serves, and check any plan, designed or brought from a spreadsheet, for overlaps, gateways and headroom."
tags:
  - network
---

# New feature: IP address plans, sized from the hosts and checked

Every building network needs an address plan: a block for each VLAN, sized for the devices
on it with room to grow, a gateway in each, and no two subnets overlapping. It is usually
worked out by hand in a spreadsheet, and the mistakes show up at turn-up: an overlap, a
gateway typed into the wrong subnet, a camera VLAN that ran out of addresses in its first
year. [`network.ipam`](../../reference/network/ipam.md) designs the plan from what each subnet
serves, and checks any plan, designed by the library or brought from a spreadsheet, for the
mistakes a reviewer looks for.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The addresses are private IPv4 ranges
    and the IPv6 documentation prefix. The features come with 0.5.3 and are in the package
    from 0.5.2 on as early work: `pip install ictdesign`.

## Who it's for

Network designers who hand an address plan to an installer or an operator, ICT consultants
who write VLAN and addressing tables into Division 27 specifications, and reviewers who get
those tables from someone else. The plan comes back as values, so it can fill a
specification table, a switch configuration template or an IPAM system.

## Design a plan from the hosts

Each [`Need`](../../reference/network/ipam/plan.md) says what a subnet serves: its hosts, its
VLAN, and how many addresses its routers take (one gateway by default, none for a routed
link). `allocate()` adds 25 % headroom unless told otherwise, picks the smallest prefix that
holds the lot, and places the subnets largest first, each on its own boundary, so the space
left over stays in as few blocks as it can:

```pycon
>>> from ictdesign.network.ipam import Need, Subnet, allocate, check
>>> # How many addresses each group needs
>>> needs = [
...     Need("Staff", hosts=180, vlan=10),
...     Need("Voice", hosts=90, vlan=20),
...     Need("Cameras", hosts=40, vlan=30),
...     Need("Building mgmt", hosts=24, vlan=40),
...     Need("Guest", hosts=200, vlan=50, growth_pct=0),
...     Need("Uplink", hosts=2, reserved=0, growth_pct=0),
... ]
>>> # Give each one a part of the range
>>> plan = allocate("10.20.0.0/22", needs)
>>> # Addresses needed, out of how many it has
>>> for s in plan.subnets:
...     print(f"{s.name:14} {s.network:16} {s.gateway or '-':11} {s.hosts:>4} of {s.capacity}")
Staff          10.20.0.0/24     10.20.0.1    180 of 253
Guest          10.20.1.0/24     10.20.1.1    200 of 253
Voice          10.20.2.0/25     10.20.2.1     90 of 125
Cameras        10.20.2.128/26   10.20.2.129   40 of 61
Building mgmt  10.20.2.192/26   10.20.2.193   24 of 61
Uplink         10.20.3.0/31     -              2 of 2
>>> # How full the range is, and no problems
>>> plan.utilization_pct, check(plan)
(75.2, [])

```

The guest network takes no headroom because its size is set by policy, not by growth, and
the uplink is a /31, as RFC 3021 allows for a point-to-point link. What's left of the /22 is
kept as a list of free blocks, the largest a /25:

```pycon
>>> # The largest piece still free
>>> plan.free[-1]
'10.20.3.128/25'

```

How full each subnet is, drawn with [`draw.chart`](../../reference/draw/chart.md):

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> # Chart it
>>> names = [s.name for s in plan.subnets]
>>> # Addresses in use, kept and free
>>> chart = BarChart(
...     names,
...     [
...         Series("Hosts", [s.hosts for s in plan.subnets]),
...         Series("Routers", [s.reserved for s in plan.subnets]),
...         Series("Free", [s.capacity - s.hosts for s in plan.subnets]),
...     ],
...     stacked=True,
...     across=True,
...     title="10.20.0.0/22: addresses by subnet",
...     value_axis=Axis("Usable addresses"),
...     width_mm=170,
...     height_mm=80,
... )
>>> # Draw the chart
>>> c = chart.drawing()

```

<!-- output: c as ipam-plan.svg -->
![A horizontal stacked bar chart of the six subnets of 10.20.0.0/22, each bar its usable addresses split into hosts, routers and free: Staff and Guest about 254 each with 180 and 200 hosts, Voice 126 with 90 hosts, Cameras and Building mgmt 62 each with 40 and 24 hosts, and the Uplink 2, both used](../images/ipam-plan.svg)

## IPv6 the same way

An IPv6 plan uses the same needs. Each LAN gets a /64, as RFC 7421 advises and SLAAC needs,
and a link gets a /127 (RFC 6164) when its `prefixlen` says so:

```pycon
>>> # The same plan in IPv6
>>> v6 = allocate(
...     "2001:db8:20::/48",
...     [
...         Need("Staff", hosts=180, vlan=10),
...         Need("Voice", hosts=90, vlan=20),
...         Need("Uplink", hosts=2, reserved=0, prefixlen=127),
...     ],
... )
>>> # Each group gets a network of its own
>>> [(s.name, s.network) for s in v6.subnets]
[('Staff', '2001:db8:20::/64'), ('Voice', '2001:db8:20:1::/64'), ('Uplink', '2001:db8:20:2::/127')]

```

A `Need` with a `network` keeps a subnet that already exists, and the others are placed
around it, so a plan can grow a site that is already in service.

## Check a plan from a spreadsheet

`check()` takes any list of subnets, not only a plan the library made. Here is a table as it
might arrive from a contractor, with five mistakes in it:

```pycon
>>> # A plan someone kept by hand
>>> sheet = [
...     Subnet("Staff", "10.30.0.0/24", vlan=10, gateway="10.30.0.1", hosts=230),
...     Subnet("Voice", "10.30.1.0/25", vlan=20, gateway="10.30.1.1", hosts=90),
...     Subnet("Cameras", "10.30.1.64/26", vlan=30, gateway="10.30.1.65", hosts=40),
...     Subnet("Printers", "10.30.2.0/27", vlan=20, gateway="10.30.2.33", hosts=12),
...     Subnet("Lab", "2001:db8:30:5::/80", vlan=60, gateway="2001:db8:30:5::1", hosts=20),
... ]
>>> # What is wrong with it
>>> for p in check(sheet, parent="10.30.0.0/22"):
...     print(p.severity, p.kind, p.refs)
warning full ('Staff',)
error overlap ('Voice', 'Cameras')
error gateway ('Printers',)
warning vlan ('Voice', 'Printers')
error outside ('Lab',)
warning ipv6-prefix ('Lab',)

```

Each finding says what is wrong and what to change:

```pycon
>>> # One problem in words
>>> found = check(sheet, parent="10.30.0.0/22")
>>> print(next(p for p in found if p.kind == "gateway").message)
Printers' gateway 10.30.2.33 is outside 10.30.2.0/27; hosts can't reach it. Use an address in the subnet.

```

Staff is past 80 % of its /24 before the building opens. Voice and Cameras overlap. The
printers' gateway was typed one block over. VLAN 20 was given two subnets. The lab's IPv6 prefix
belongs to another plan and is a /80, which stops SLAAC working. These are the library's one
[`Problem`](../../reference/problems.md) type, so `errors()` and `warnings()` split them, and a
CI job or a web form handles them the same way as a rack or fiber problem.

## What's next

Sites as nested blocks, plans built from a [network topology](../../howto/network.md) and
drawings of the plan and NetBox export are in the how-to guide
[*Plan a building's IP addresses*](../../howto/ip-address-plan.md) (#391). [`network.subnet`](../../reference/network/subnet.md) stays the calculator for a
single prefix.

## Learn more

- [`network.ipam`](../../reference/network/ipam.md): the package, with
  [`plan`](../../reference/network/ipam/plan.md) and
  [`checks`](../../reference/network/ipam/checks.md)
- [*Plan a building's IP addresses*](../../howto/ip-address-plan.md): the how-to guide, with
  sites, topologies, drawings and NetBox export
- [`ictdesign.problems`](../../reference/problems.md): the one `Problem` type every check returns
- [*Introducing `ictdesign`: ICT design as code you can test*](2026-12-13-introducing-ictdesign.md)

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
