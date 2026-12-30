---
index: 248
group: "Security"
summary: "access controllers and cameras counted floor by floor, given their own VLANs and subnets in the site's address plan, and written to NetBox."
---

# Put security devices on their own VLANs

Door controllers and cameras share the building's switches, but they shouldn't share its
networks. A camera hangs where anyone can reach its cable, and a controller unlocks doors, so
each gets a VLAN of its own that the firewall can treat differently. This recipe counts the
security devices from the design with [`security.riser`](../reference/security/riser.md), fits
their subnets into the site's address plan, checks it, and hands the devices to NetBox.

## Describe the system

A [`System`](../reference/security/riser.md) stacks the building's floors. Each one has its
panels, a controller with the doors it serves and their lock power supply, and its cameras by
name. The head end is the floor with the servers and recorders:

```pycon
>>> from ictdesign.security.access import Controller, Door
>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> from ictdesign.security.lock_power import Supply
>>> from ictdesign.security.riser import Floor, Panel, System, check, needs, riser, to_netbox
>>> # What is fitted to each door
>>> hardware = HardwareSet(
...     "10",
...     (
...         Hardware("electrified-lock", function="electrified", fail="secure"),
...         Hardware("door-position-switch"),
...         Hardware("request-to-exit"),
...         Hardware("power-supply"),
...     ),
... )
>>> # One controller for each floor's doors
>>> def panel(floor, doors):
...     return Panel(
...         Controller(f"ACP-{floor}", readers=8, inputs=16, outputs=8),
...         [
...             Door(
...                 Opening(f"{floor}{n:02}", width_mm=915, height_mm=2134, hardware_set="10"), hardware
...             )
...             for n in range(1, doors + 1)
...         ],
...         Supply(f"LPS-{floor}", rated_a=6, outputs=4, battery_ah=12),
...     )
>>> # The building, floor by floor
>>> system = System(
...     "Building A",
...     site="campus",
...     floors=(
...         Floor("Level 1", (panel(1, 6),), cameras=("C1-1", "C1-2", "C1-3", "C1-4")),
...         Floor("Level 2", (panel(2, 4),), cameras=("C2-1", "C2-2")),
...         Floor("Level 3", (panel(3, 8),), cameras=("C3-1",)),
...     ),
...     head_end="Level 1",
...     servers=("ACS-1",),
...     recorders=("NVR-1",),
... )
>>> # Doors, cameras, and an empty list: no problems
>>> system.door_count, system.camera_count, check(system)
(18, 7, [])
```

```pycon
>>> # Draw it as a riser
>>> drawing = riser(system)
```

<!-- output: drawing as security-vlans-riser.svg -->
![The security riser of Building A: a controller, lock power supply and camera count on each of three floors, joined by the backbone to the server and recorder on Level 1](images/security-vlans-riser.svg)

## Ask for the VLANs

`needs` turns the devices into address needs: one VLAN for access control, with the controllers
and servers, and one for video, with the cameras and recorders. Readers aren't on the list,
since they talk to their controller, not the network:

```pycon
>>> # The networks this equipment needs
>>> security = needs(system)
>>> # Name, VLAN and number of addresses
>>> [(n.name, n.vlan, n.hosts) for n in security]
[('Access control', 300, 4), ('Video', 310, 8)]
```

## Fit them into the site's plan

They go into the same [address plan](ip-address-plan.md) as everything else on the site, so
nothing overlaps. Growth headroom is part of each subnet's size:

```pycon
>>> from ictdesign.network import ipam
>>> # Add them to the building's other networks
>>> site = [
...     ipam.Need("Staff", hosts=120, vlan=10),
...     ipam.Need("Voice", hosts=60, vlan=20),
...     *security,
... ]
>>> # Give each one a part of the address range
>>> plan = ipam.allocate("10.30.0.0/23", site)
>>> # List the VLANs with their network and gateway
>>> for s in plan.subnets:
...     print(s.vlan, s.name, s.network, s.gateway)
10 Staff 10.30.0.0/24 10.30.0.1
20 Voice 10.30.1.0/25 10.30.1.1
310 Video 10.30.1.128/28 10.30.1.129
300 Access control 10.30.1.144/29 10.30.1.145
>>> # An empty list: nothing overlaps
>>> ipam.check(plan)
[]
```

```pycon
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # Make it a table
>>> table = address_plan(plan)
```

<!-- output: table as security-vlans-plan.svg -->
![The address plan: a bar of the block with a subnet each for staff, voice, video and access control, shaded as far as their hosts fill them, over a table of VLANs, networks and gateways](images/security-vlans-plan.svg)

The same needs give the IPv6 plan, a /64 for each VLAN:

```pycon
>>> # The same plan in IPv6
>>> plan6 = ipam.allocate("2001:db8:30::/56", site)
>>> for s in plan6.subnets:
...     print(s.vlan, s.name, s.network)
10 Staff 2001:db8:30::/64
20 Voice 2001:db8:30:1::/64
300 Access control 2001:db8:30:2::/64
310 Video 2001:db8:30:3::/64
```

## Hand the devices to NetBox

`to_netbox` writes each controller, supply, camera, server and recorder as a device with its
role and floor. The plan's own VLANs and prefixes come from
[`network.ipam.netbox`](../reference/network/ipam/netbox.md):

```pycon
>>> # The records to load into NetBox
>>> devices = to_netbox(system)["devices"]
>>> [(d["name"], d["role"], d["location"]) for d in devices][:3]
[('ACP-1', 'access-controller', 'Level 1'), ('LPS-1', 'lock-power-supply', 'Level 1'), ('C1-1', 'camera', 'Level 1')]
>>> from ictdesign.network.ipam.netbox import to_netbox as plan_to_netbox
>>> # The VLANs, ready for NetBox too
>>> [v["name"] for v in plan_to_netbox(plan)["vlans"]]
['Staff', 'Voice', 'Video', 'Access control']
```

Separate VLANs only help if something stands between them. Allow the controllers to reach their
server and the cameras to reach their recorder, and nothing else, in the firewall between the
gateways above.
