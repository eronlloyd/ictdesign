# The switches and the addresses

The cabling is now ready for a network. This page joins the three access switches to the building, divides the floor
into VLANs, and gives everything an address in IPv4 and IPv6.

## Two ways out

Each access switch has two uplinks of 10 Gb/s, one to each distribution switch in the equipment room. One uses
backbone path A and the other path B:

```pycon
>>> from ictdesign.network.topology import Device, NetLink, Topology, Vlan, topology_report
>>> # One VLAN for each use of the network
>>> names = {
...     310: "Staff",
...     320: "Voice",
...     330: "Wi-Fi",
...     340: "Meeting rooms",
...     350: "Building",
...     399: "Management",
... }
>>> # Three access switches, each linked to both distribution switches
>>> level = Topology("Level 3", redundant=True, vlans=[Vlan(n, name) for n, name in names.items()])
>>> level.devices += [Device("DIST-1", "distribution"), Device("DIST-2", "distribution")]
>>> for name in ("SW-1", "SW-2", "SW-3"):
...     level.devices.append(Device(name, "access", access_ports=48, access_gbps=1, vlans=tuple(names)))
...     level.links += [NetLink(name, above, 10) for above in ("DIST-1", "DIST-2")]
>>> report = topology_report(level)
>>> # No problems, and the ratio of bandwidth down to up
>>> report.problems, report.capacity["SW-1"].ratio
((), 2.4)
>>> from ictdesign.schematic.models import from_topology
>>> d = from_topology(level)
```

<!-- output: d as network.svg -->
![The logical network of Level 3: three access switches, each with a 10G link to both distribution switches, and the six VLANs](images/network.svg)

If all 48 ports were busy at once, they would ask for 2.4 times what the uplinks carry. Up to 20 is considered normal
for an office, because people are rarely busy at the same moment.

## Six VLANs

A VLAN separates traffic that shares the same switches. The floor needs one for each kind of device:

- **Staff** computers and **voice** phones share a cable at each desk, in two VLANs.
- **Wi-Fi** clients have their own, much larger, network. People bring more than one device.
- **Meeting rooms** hold displays and conference units that visitors use.
- **Building** is for sensors, door controllers and thermostats, which should never reach a staff computer.
- **Management** is for the switches, access points and UPS themselves.

The first digit of each VLAN number is the floor.

## The addresses

Each floor gets one block, so that a floor is a single line in the routing table.
[`network.ipam`](../../../reference/network/ipam/plan.md) sizes each subnet for its hosts and 25 % more:

```pycon
>>> from ictdesign.network.ipam import Need, allocate
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # Hosts on each VLAN, then a subnet large enough for each
>>> hosts = {310: 72, 320: 72, 330: 200, 340: 16, 350: 16, 399: 12}
>>> needs = [Need(names[vlan], hosts=count, vlan=vlan) for vlan, count in hosts.items()]
>>> ipv4 = allocate("10.3.12.0/22", needs)
>>> d4 = address_plan(ipv4, title="Level 3, IPv4")
```

<!-- output: d4 as ipv4-plan.svg -->
![The IPv4 plan of Level 3 in 10.3.12.0/22: Wi-Fi in a /24, staff and voice in a /25 each, and three /27 subnets, with space left](images/ipv4-plan.svg)

In IPv6 there is nothing to size. Every VLAN gets a /64, and the floor a /56 with room for 256 of them:

```pycon
>>> # The same VLANs in IPv6
>>> ipv6 = allocate("2001:db8:0:300::/56", needs)
>>> d6 = address_plan(ipv6, title="Level 3, IPv6")
```

<!-- output: d6 as ipv6-plan.svg -->
![The IPv6 plan of Level 3 in 2001:db8:0:300::/56: a /64 for each of the six VLANs](images/ipv6-plan.svg)

The blocks follow the floor's number: 3 gives `:300::` in IPv6, and 3 × 4 = 12 gives `10.3.12.0` in IPv4, since a floor
takes four /24 networks. An address then tells you where a device is. The addresses here are examples: `2001:db8::/32` is reserved for documentation, so use your own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
