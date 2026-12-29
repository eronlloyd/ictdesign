---
index: 230
group: "Networks and PON"
summary: "subnets sized from their hosts, site by site or from a logical network's access ports, a plan from a spreadsheet checked, the block drawn to scale with its address table, and the plan exported to NetBox."
---

# Plan a building's IP addresses

An address plan gives each VLAN a subnet sized for the devices on it, with room to grow, a
gateway, and no overlap with any other. This recipe designs one with
[`network.ipam`](../reference/network/ipam.md): from host counts, then site by site, then
from a [logical network](network.md)'s access ports. It checks a plan brought from a
spreadsheet, draws the result and exports it to NetBox. The calculator for a single prefix stays in
[`network.subnet`](../reference/network/subnet.md).

## Size the subnets from their hosts

Each [`Need`](../reference/network/ipam/plan.md) names a subnet, the hosts it serves, its
VLAN, and how many addresses its routers take: one gateway by default, three for a VRRP or
HSRP pair and its virtual address, none for a routed link. `allocate` adds 25 % headroom
unless a need sets its own `growth_pct`, picks the smallest prefix that holds the lot, and
places the subnets largest first, each on its own boundary:

```pycon
>>> from ictdesign.network.ipam import Need, allocate, check
>>> # What each group needs, in one block of addresses
>>> plan = allocate(
...     "10.20.0.0/22",
...     [
...         Need("Staff", hosts=180, vlan=10),
...         Need("Voice", hosts=90, vlan=20),
...         Need("Cameras", hosts=40, vlan=30),
...         Need("Building mgmt", hosts=20, vlan=40, reserved=3),
...         Need("Uplink", hosts=2, reserved=0, growth_pct=0),
...     ],
... )
>>> # Each group's part of the block
>>> for s in plan.subnets:
...     print(f"{s.name:14} {s.network:16} {s.gateway or '-':12} {s.hosts:>3} of {s.capacity}")
Staff          10.20.0.0/24     10.20.0.1    180 of 253
Voice          10.20.1.0/25     10.20.1.1     90 of 125
Cameras        10.20.1.128/26   10.20.1.129   40 of 61
Building mgmt  10.20.1.192/27   10.20.1.193   20 of 27
Uplink         10.20.1.224/31   -              2 of 2
>>> # What is left, how much is used, and no problems
>>> plan.free[-1], plan.utilization_pct, check(plan)
('10.20.2.0/23', 47.1, [])
```

The uplink is a /31, as RFC 3021 allows for a point-to-point link, and what is left of the
/22 stays in the largest blocks its boundaries allow: a whole /23 is free for the next floor.
A `Need` with a `network` keeps a subnet that is already in service, and the others are
placed around it.

## Draw the plan

[`address_plan`](../reference/network/ipam/drawing.md) draws the block to scale, a box per
subnet shaded as far as its hosts and routers fill it and the free space left gray, with the
address plan table under it:

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # The block as a drawing
>>> d = address_plan(plan)
```

<!-- output: d as ipam-plan.svg -->
![The address plan of 10.20.0.0/22: a bar of the block to scale with Staff, Voice, Cameras, Building mgmt and Uplink packed into its first half, each shaded as far as its hosts fill it, the second half free, and a table of the five subnets with their VLANs, networks, gateways, hosts, capacity and the share used](images/ipam-plan.svg)

`block_bar` and `address_table` give the two parts on their own, to place on a
[sheet](drawing-sets.md).

## Plan site by site

`allocate_sites` gives each site a block of its own, the smallest that holds its subnets,
and carves the site's subnets from it, so each site's routes summarize to one prefix. Give
`site_prefixlen` to make every site's block one size, with room for the VLANs it will add:

```pycon
>>> from ictdesign.network.ipam import allocate_sites
>>> # One block, split between two sites
>>> campus = allocate_sites(
...     "10.30.0.0/20",
...     {
...         "HQ": [Need("Staff", hosts=400, vlan=10), Need("Voice", hosts=200, vlan=20)],
...         "Annex": [Need("Staff", hosts=60, vlan=10), Need("Voice", hosts=20, vlan=20)],
...     },
... )
>>> # Each site has its own part
>>> [(b.name, b.network) for b in campus.blocks.subnets]
[('HQ', '10.30.0.0/22'), ('Annex', '10.30.4.0/24')]
>>> d = address_plan(campus)
```

<!-- output: d as ipam-sites.svg -->
![The address plan of 10.30.0.0/20 for two sites: HQ's Staff and Voice subnets in blue in its /22, bracketed under the bar, and the Annex's in orange in its /24, with the rest of the block free, and a table of the four subnets with their sites](images/ipam-sites.svg)

The same VLAN ID can serve both sites: each site's VLANs are its own.

## Plan from a logical network

A [`Topology`](../reference/network/topology.md) already says which VLANs each access switch
carries. `needs` counts, for each VLAN, the access ports of every switch that carries it. A
port can be on any VLAN its switch carries, so that is an upper bound: give `hosts` where
you know better. `assign` writes the plan back onto the topology's VLANs:

```pycon
>>> from ictdesign.network.ipam import assign, check_topology, needs
>>> from ictdesign.network.topology import Device, Topology, Vlan
>>> # Start from the network instead: its VLANs and switches
>>> t = Topology("Campus", vlans=[Vlan(10, "Staff"), Vlan(20, "Voice"), Vlan(30, "Cameras")])
>>> t.devices += [
...     Device("ACC-1", "access", access_ports=48, vlans=(10, 20)),
...     Device("ACC-2", "access", access_ports=48, vlans=(10, 20, 30)),
... ]
>>> # Count the hosts from the ports; the cameras we say ourselves
>>> [(n.name, n.hosts) for n in needs(t, hosts={30: 12})]
[('Staff', 96), ('Voice', 96), ('Cameras', 12)]
>>> # Give each VLAN its addresses
>>> t = assign(t, allocate("10.40.0.0/22", needs(t, hosts={30: 12})))
>>> [(v.name, v.subnet) for v in t.vlans]
[('Staff', '10.40.0.0/25'), ('Voice', '10.40.0.128/25'), ('Cameras', '10.40.1.0/27')]
```

`check_topology` checks those subnets against the ports again, so a switch added later shows
up as a subnet too small, and a VLAN that serves ports but has no subnet as `missing`:

```pycon
>>> # One more switch, and the staff no longer fit
>>> t.devices.append(Device("ACC-3", "access", access_ports=48, vlans=(10,)))
>>> [(p.kind, p.refs) for p in check_topology(t, hosts={30: 12})]
[('size', ('Staff',))]
```

`site_needs(t, by=lambda d: d.location)` does the same per site, for `allocate_sites`.

## Check a plan from a spreadsheet

`check` takes any list of subnets, not only a plan the library made, so a table from a
contractor can be reviewed the same way. Each problem says what is wrong and what would fix
it:

```pycon
>>> from ictdesign.network.ipam import Subnet
>>> # A plan somebody else made, with mistakes in it
>>> sheet = [
...     Subnet("Staff", "10.50.0.0/24", vlan=10, gateway="10.50.0.1", hosts=230),
...     Subnet("Voice", "10.50.1.0/25", vlan=20, gateway="10.50.1.1", hosts=90),
...     Subnet("Cameras", "10.50.1.64/26", vlan=30, gateway="10.50.1.65", hosts=40),
...     Subnet("Printers", "10.50.2.0/27", vlan=40, gateway="10.50.2.33", hosts=12),
... ]
>>> # What is wrong with it
>>> for p in check(sheet, parent="10.50.0.0/22"):
...     print(p.severity, p.kind, p.refs)
warning full ('Staff',)
error overlap ('Voice', 'Cameras')
error gateway ('Printers',)
>>> # Each problem says how to fix it
>>> print(check(sheet)[2].message)
Printers' gateway 10.50.2.33 is outside 10.50.2.0/27; hosts can't reach it. Use an address in the subnet.
```

The checks also catch a prefix written with host bits set, a subnet outside its block, a
gateway on the network or broadcast address, one VLAN given two subnets at a site, and an
IPv6 subnet for hosts that is not a /64 ([checks](../reference/network/ipam/checks.md)).

## Export the plan to NetBox

[`network.ipam.netbox.to_netbox`](../reference/network/ipam/netbox.md) gives a plan as
NetBox IPAM objects, in the order a bulk import creates them: the sites, a VLAN group per
site (so a VLAN ID can repeat from site to site), the VLANs, the parent and site blocks as
container prefixes, a prefix per subnet with its VLAN and site, and each gateway as an IP
address. Objects name each other by slug, or by VLAN group and ID:

```pycon
>>> from ictdesign.network.ipam.netbox import to_netbox
>>> # The plan as NetBox records
>>> data = to_netbox(campus)
>>> [g["slug"] for g in data["vlan_groups"]]
['hq-vlans', 'annex-vlans']
>>> for p in data["prefixes"]:
...     vlan = p.get("vlan", {}).get("vid", "-")
...     print(f"{p['prefix']:15} {p['status']:10} {p.get('scope', '-'):6} {vlan}")
10.30.0.0/20    container  -      -
10.30.0.0/22    container  hq     -
10.30.4.0/24    container  annex  -
10.30.0.0/23    active     hq     10
10.30.2.0/24    active     hq     20
10.30.4.0/25    active     annex  10
10.30.4.128/27  active     annex  20
>>> data["ip_addresses"][0]
{'address': '10.30.0.1/23', 'status': 'active', 'description': 'Staff gateway'}
```

NetBox 4.2 and later take a site as a prefix's or VLAN group's scope. Set `status` to
`"reserved"` for a plan not yet in service.
[`scripts/netbox_roundtrip.py`](https://github.com/eronlloyd/ictdesign/blob/main/scripts/netbox_roundtrip.py)
shows how to load the data through NetBox's REST API, resolving each slug to its ID, and CI
loads a two-site plan into a live NetBox and reads it back on every change to the package.
