---
date: 2026-12-30T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: cable-to-subnet
description: "One script from the switch ports to the subnets to NetBox: a logical network, an address plan sized from its ports, a check that finds the switch added later, and the IPAM import."
draft: true
tags:
  - network
  - schematic
---

# One plan from cable to subnet: topology, addresses and NetBox

An address plan is usually drawn up apart from the network it serves: someone counts the
ports on the switch schedule, works out the subnets in a spreadsheet, and types them into
NetBox. When a switch is added later, nobody goes back to the spreadsheet. This post builds
the whole chain in one script: a small campus as a
[`network.topology`](../../reference/network/topology.md), its VLANs sized from the access
ports with [`network.ipam`](../../reference/network/ipam.md), the plan checked against the
ports again after a switch is added, and the result as NetBox IPAM objects.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The addresses are private IPv4 ranges.
    `pip install ictdesign`.

## The network: ports and VLANs

A clinic has a main building and an annex. Two core switches serve three access switches,
each with its own uplinks to both cores. Each access switch says how many ports it has, which
VLANs it carries, and where it stands:

```pycon
>>> from ictdesign.network.topology import Device, NetLink, Topology, Vlan, topology_report
>>> # The clinic's network and its VLANs
>>> t = Topology(
...     "Clinic",
...     redundant=True,
...     vlans=[Vlan(10, "Staff"), Vlan(20, "Voice"), Vlan(30, "Cameras")],
... )
>>> # Its switches
>>> t.devices += [
...     Device("CORE-1", "core"),
...     Device("CORE-2", "core"),
...     Device("ACC-1", "access", access_ports=48, vlans=(10, 20), location="Main"),
...     Device("ACC-2", "access", access_ports=48, vlans=(10, 20, 30), location="Main"),
...     Device("ACC-3", "access", access_ports=24, vlans=(10, 20), location="Annex"),
... ]
>>> # Join the two cores
>>> t.links.append(NetLink("CORE-1", "CORE-2", 40))
>>> # Join each access switch to both
>>> for acc in t.devices[2:]:
...     t.links += [NetLink(acc.name, core, 10, vlans=acc.vlans) for core in ("CORE-1", "CORE-2")]
>>> # Empty: no problems
>>> topology_report(t).problems
()

```

[`schematic.models.from_topology`](../../reference/schematic/models.md) draws it as a
logical diagram, each access switch with its ports and oversubscription and the VLANs it
carries:

```pycon
>>> from ictdesign.schematic.models import from_topology
>>> # Draw it
>>> d = from_topology(t)

```

<!-- output: d as cable-to-subnet-topology.svg -->
![A logical network diagram of the clinic: CORE-1 and CORE-2 joined by a 40G link, each with 10G links to three access switches; ACC-1 and ACC-2 with 48 1G ports at 2.4:1 carry VLANs 10 and 20 and VLANs 10, 20 and 30, ACC-3 with 24 ports at 1.2:1 carries VLANs 10 and 20, and a legend names VLAN 10 Staff, 20 Voice and 30 Cameras](../images/cable-to-subnet-topology.svg)

## The plan, sized from the ports

`site_needs` turns the topology into what each site's subnets must hold: one need for each
VLAN a site's switches carry, with the access ports that carry it as its hosts. A port can sit
on any VLAN its switch carries, so that is an upper bound; the cameras are counted instead.
`allocate_sites` then gives each site a block of its own, so its routes summarize to one
prefix, and carves the site's subnets from it with 25 % headroom:

```pycon
>>> from ictdesign.network.ipam import allocate_sites, site_needs
>>> # How many addresses each place needs
>>> needs = site_needs(t, by=lambda d: d.location, hosts={30: 16})
>>> # Give each one a part of the range
>>> plan = allocate_sites("10.60.0.0/21", needs)
>>> # Every VLAN with its network and gateway
>>> for s in plan.subnets:
...     print(
...         f"{s.site:6} {s.name:8} {s.vlan} {s.network:15} {s.gateway:12} {s.hosts:>2} of {s.capacity}"
...     )
Main   Staff    10 10.60.0.0/25    10.60.0.1    96 of 125
Main   Voice    20 10.60.0.128/25  10.60.0.129  96 of 125
Main   Cameras  30 10.60.1.0/27    10.60.1.1    16 of 29
Annex  Staff    10 10.60.2.0/26    10.60.2.1    24 of 61
Annex  Voice    20 10.60.2.64/26   10.60.2.65   24 of 61
>>> # The range each place gets
>>> [(b.name, b.network) for b in plan.blocks.subnets]
[('Main', '10.60.0.0/23'), ('Annex', '10.60.2.0/25')]

```

[`address_plan`](../../reference/network/ipam/drawing.md) draws the block to scale, each
site's subnets in its own color and shaded as far as they fill, with the table under it:

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # Draw the plan
>>> d = address_plan(plan)

```

<!-- output: d as cable-to-subnet-plan.svg -->
![The address plan of 10.60.0.0/21: a bar of the block to scale with the main building's Staff, Voice and Cameras subnets in blue in its /23 and the annex's Staff and Voice in orange in its /25, the rest free, and a table of the five subnets with their VLANs, sites, networks, gateways, hosts, capacity and the share used](../images/cable-to-subnet-plan.svg)

## A switch added later

`assign` writes a site's plan back onto its VLANs, so the network and its addresses travel
together. The annex then gets a second, larger switch on the staff VLAN, the kind of change
that never makes it back to the spreadsheet. `check_topology` counts the ports again against
the subnets the VLANs carry:

```pycon
>>> from ictdesign.network.ipam import assign, check_topology
>>> # Take the annex alone
>>> annex = Topology("Annex", vlans=t.vlans[:2], devices=[t.devices[4]])
>>> # Put the addresses on its VLANs
>>> annex = assign(annex, plan.site("Annex"))
>>> [(v.name, v.subnet) for v in annex.vlans]
[('Staff', '10.60.2.0/26'), ('Voice', '10.60.2.64/26')]
>>> # Add a switch there
>>> annex.devices.append(Device("ACC-4", "access", access_ports=48, vlans=(10,), location="Annex"))
>>> # Now the network is too small
>>> for p in check_topology(annex):
...     print(p.severity, p.kind, p.refs)
...     print(p.message)
error size ('Staff',)
Staff needs 73 addresses (72 hosts, 1 for routers) and 10.60.2.0/26 has 62; make it a /25 or larger.

```

The annex's block was sized with room for the VLANs it has, and the next /25 is still free in
the plan, so the fix is to move the staff VLAN up to a /25, or to plan the annex again with
the new switch in it.

## Into NetBox

[`network.ipam.netbox.to_netbox`](../../reference/network/ipam/netbox.md) gives the plan as
NetBox IPAM objects, in the order a bulk import creates them: the sites, a VLAN group per
site (so VLAN 10 can be Staff in both buildings), the VLANs, the site blocks as container
prefixes, a prefix per subnet with its VLAN and site, and each gateway as an IP address.
`status="reserved"` marks a plan not yet in service:

```pycon
>>> from ictdesign.network.ipam.netbox import to_netbox
>>> # The records for NetBox
>>> data = to_netbox(plan, status="reserved")
>>> # How many of each kind
>>> {kind: len(objects) for kind, objects in data.items()}
{'sites': 2, 'vlan_groups': 2, 'vlans': 5, 'prefixes': 8, 'ip_addresses': 5}
>>> [g["slug"] for g in data["vlan_groups"]]
['main-vlans', 'annex-vlans']

```

From the ports on the switch schedule to the prefixes in NetBox, nothing was typed twice, and
the check that caught the annex switch can run in CI on every change to the topology.

## Learn more

- [*Plan a building's IP addresses*](../../howto/ip-address-plan.md): the how-to guide, with
  host counts, sites, topologies, a plan brought from a spreadsheet, drawings and NetBox
- [*Draw a logical network diagram*](../../howto/network.md): topologies, their checks and
  their drawings
- [`network.ipam`](../../reference/network/ipam.md), with
  [`topology`](../../reference/network/ipam/topology.md) and
  [`netbox`](../../reference/network/ipam/netbox.md)
- [*IP address plans, sized from the hosts and checked*](2026-12-22-ip-address-plans.md): the
  post that introduced the planner

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
