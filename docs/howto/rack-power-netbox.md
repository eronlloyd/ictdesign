---
index: 136
group: "Power and bonding"
summary: "panels, A and B feeds, PDUs and each server's power supplies as NetBox power cables, the two-feed check, what each feed carries with one lost, and the objects NetBox imports."
---

# Power a rack the way NetBox records it

NetBox keeps a rack's power as a chain: power panels, the feeds on them, a power cable from
each feed to a PDU's inlet, and a power cable from each PDU outlet to a device's power supply.
This guide builds that chain for one rack with
[`power.netbox`](../reference/power/netbox.md), checks that every server really has two feeds,
works out what each feed carries, and writes it all as the objects NetBox imports. The
[power topic guide](../topics/power.md) says where this sits in an ICT design.

## The rack

Rack A03 holds an A and a B PDU and six 1U servers, each with two power supplies, from
[`spaces.racks`](../reference/spaces/racks.md). Its single line from
[`schematic.models`](../reference/schematic/models.md) puts each PDU on its own panel:

```pycon
>>> from ictdesign.schematic.models import from_rack_power
>>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
>>> # A cabinet with two PDUs and six servers
>>> rack = Rack(rack_type("generic-cabinet-42u-600x1070"), name="A03", power_budget_w=5000)
>>> rack.devices += [
...     Device(device_type("pdu-1u"), 1, name="PDU-A03-A"),
...     Device(device_type("pdu-1u"), 2, name="PDU-A03-B"),
... ]
>>> servers = [f"SRV-{i}" for i in range(1, 7)]
>>> rack.devices += [Device(device_type("server-1u"), 10 + i, name=n) for i, n in enumerate(servers)]
>>> # Draw it, with a panel for each side
>>> d = from_rack_power(rack, panels=("PP-2A", "PP-2B"))
```

<!-- output: d as rack-a03-netbox-power.svg -->
![Rack A03's power single line: PDU-A03-A on PP-2A and PDU-A03-B on PP-2B, each through a 30 A breaker, feeding six servers, SRV-1 to SRV-6, from both buses, with the rack's planned draw against its 5,000 W budget](images/rack-a03-netbox-power.svg)

## Panels, feeds and power cables

The feeds are `power.circuits.Feed`s with NetBox's fields: a 208 V, 30 A circuit from each
panel, B marked *redundant*. Each connection joins a feed or a PDU outlet to a power port,
written as TRACE writes them: `feed PP-2A-07`, `PDU-A03-A outlet 1`, `SRV-1 power PSU1`.
Every server takes PSU1 from PDU A and PSU2 from PDU B, on the same outlet number:

```pycon
>>> from ictdesign.power.circuits import Feed
>>> from ictdesign.power.netbox import PowerConnection, PowerPanel, PowerPlan
>>> # The two feeds, and what they plug into
>>> feeds = [
...     Feed("PP-2A-07", 208, 30, power_panel="PP-2A"),
...     Feed("PP-2B-07", 208, 30, power_panel="PP-2B", kind="redundant"),
... ]
>>> conns = [
...     PowerConnection("feed PP-2A-07", "PDU-A03-A power Input"),
...     PowerConnection("feed PP-2B-07", "PDU-A03-B power Input"),
... ]
>>> # Each server takes one cord from each PDU
>>> for i, n in enumerate(servers, 1):
...     conns += [
...         PowerConnection(f"PDU-A03-A outlet {i}", f"{n} power PSU1"),
...         PowerConnection(f"PDU-A03-B outlet {i}", f"{n} power PSU2"),
...     ]
>>> # Put it together as a plan
>>> panels = [PowerPanel("PP-2A", site="hq"), PowerPanel("PP-2B", site="hq")]
>>> devices = {dev.name: dev.device_type for dev in rack.devices}
>>> plan = PowerPlan(panels=panels, feeds=feeds, devices=devices, connections=conns)
>>> # An empty list: nothing is wrong
>>> plan.problems()
[]
>>> # Which feed each supply of one server is on
>>> plan.feeds_of()["SRV-3"]
{'PSU1': 'PP-2A-07', 'PSU2': 'PP-2B-07'}

```

`feeds_of` traces each power supply through its PDU to the feed behind it. That is what
catches the classic mistake, a server with both cords in the same PDU:

```pycon
>>> # Both supplies on one feed is caught
>>> wrong = conns[:-1] + [PowerConnection("PDU-A03-A outlet 7", "SRV-6 power PSU2")]
>>> PowerPlan(panels=panels, feeds=feeds, devices=devices, connections=wrong).problems()
["SRV-6's 2 power supplies all take power from feed PP-2A-07: put them on two feeds."]

```

## What each feed carries

NetBox counts a feed's load as the allocated draw of every power port plugged into the PDU it
feeds. Each server's supplies are allocated 200 W apiece, so each feed carries 1,200 W of the
4,992 W it makes available (208 V × 30 A, at NetBox's default 80 % utilization):

```pycon
>>> # How much of one feed is used
>>> u = plan.utilization()["PP-2A-07"]
>>> u.allocated_w, u.available_w, u.pct
(1200.0, 4992, 24.0)

```

That is the load with both feeds up. When one fails, the other carries the whole rack.
`power.circuits.rack_feeds` gives that case, since feed B is the redundant one:

```pycon
>>> from ictdesign.power.circuits import rack_feeds
>>> # If one feed fails, can the other carry it all?
>>> [(f.feed.name, f.load_w, f.current_a, f.passes) for f in rack_feeds(rack, feeds)]
[('PP-2A-07', 2400.0, 11.54, True), ('PP-2B-07', 2400.0, 11.54, True)]

```

Each feed can take the whole rack at 11.54 A on its 30 A breaker.

## Write it for NetBox

`to_netbox` gives the panels, the feeds and the power cables as NetBox objects, in the order
they are created. Each end names its object type, so the cables land on the right feed,
outlet and power port:

```pycon
>>> # The plan as NetBox records
>>> data = plan.to_netbox()
>>> [len(data[k]) for k in ("power_panels", "power_feeds", "power_cables")]
[2, 2, 14]
>>> data["power_feeds"][1]["type"], data["power_feeds"][1]["available_power"]
('redundant', 4992)
>>> # One cord, from an outlet to a server
>>> cable = data["power_cables"][2]
>>> cable["a_terminations"], cable["b_terminations"]
([{'object_type': 'dcim.poweroutlet', 'device': 'PDU-A03-A', 'name': '1'}], [{'object_type': 'dcim.powerport', 'device': 'SRV-1', 'name': 'PSU1'}])

```

The PDUs' and servers' power port and outlet templates come with each device type's
`to_netbox`, from [`spaces.racks`](../reference/spaces/racks.md).

## Keep it in a TRACE record

The same connections go in a [TRACE](../standards/trace.md) record's optional power plane
([Annex C](../standards/trace.md#annex-c-normative-optional-the-power-plane)), beside the
rack's data connections. `Trace.power_plan()` reads them back as this `PowerPlan`, and the
record's `problems()` reports the two-feed check as rule PW-5.

## Where the numbers come from

The device types' draws are generic planning values from `data/racks.toml`: take the makers'
allocated draws for a real design. The 80 % utilization is NetBox's default for a feed, and
the feed's current is its load over its voltage.
