---
index: 177
group: "Networks and PON"
summary: "fill a fiber distribution hub from an ODN, check that its splitters and fibers fit, draw its elevation, then write the splitter, ONT and port schedules, a bill of materials, an order list with your part numbers and a NetBox export."
---

# Draw an FDH and schedule a PON

A split plan shows that the light arrives. The crew that builds it needs different sheets: what
goes in the cabinet, which output feeds which home, and what to order. This guide makes those from
the same [`Odn`](../reference/network/pon/odn.md) the budget was checked with, so the schedule and
the design can't disagree. It picks up where
[Plan and check an XGS-PON serving area](pon-serving-area.md) stops.


    The cabinet types in [`data/pon.toml`](../reference/data/pon.md) are typical sizes, marked
    needs validation. Use your cabinet's data sheet for a design.

## The ports in the cabinet

Three G-PON ports each feed a 1:32 splitter in one hub, 4 km from the central office. Every home is
on a drop of its own from the hub. The first two splitters are full and the third has 20 homes so
far:

```pycon
>>> from ictdesign.network.pon import Odn
>>> # Three ports, each with a 1:32 splitter and its homes
>>> ports = {}
>>> for n, homes in enumerate((32, 32, 20), 1):
...     odn = Odn(f"olt-1/{n}", site="CO")
...     sp = odn.splitter(f"SP-{n}", odn.olt, split="1:32", length_m=4000, kind="fdh", site="FDH 7")
...     for h in range(1, homes + 1):
...         _ = odn.ont(f"H{n}{h:02}", sp, length_m=180 + 5 * h)
...     ports[f"OLT-1/{n}"] = odn
```

## Does it fit?

[`fdh`](../reference/network/pon/cabinets.md) collects what every port puts at one site into a
cabinet. `check` says what doesn't fit:

```pycon
>>> from ictdesign.network.pon.cabinets import check, fdh
>>> # Do they fit in this hub, and in a larger one?
>>> for size in ("fdh-144", "fdh-288"):
...     hub = fdh(ports.values(), "FDH 7", fdh_type=size)
...     print(size, hub.feeder_used, hub.distribution_used, hub.parked, check(hub))
fdh-144 3 84 12 []
fdh-288 3 84 12 []
```

Either size holds today's homes. The larger one leaves room for more splitters, so we use it. The
outputs that serve nobody yet are parked, which keeps their connectors clean and easy to find when
the next home signs up.

## The elevation

```pycon
>>> from ictdesign.network.pon.cabinets import elevation
>>> front = elevation(hub)
```

<!-- output: front as pon-schedules-fdh.svg -->
![The front of FDH 7: the feeder panel, three 1:32 splitter modules in their slots, the distribution ports with the used ones filled, and the parking lot holding twelve spare outputs](images/pon-schedules-fdh.svg)

## The schedules

[`network.pon.schedules`](../reference/network/pon/schedules.md) writes one table per question.
Which port feeds what, and which home has the most loss:

```pycon
>>> from ictdesign.network.pon.schedules import ont_table, port_table
>>> # One line for each port
>>> table = port_table(ports, pon_class="gpon-b-plus")
>>> print(table.csv().strip())
OLT port,Splitters,ONTs,Spare outputs,Worst ONT,Its loss (dB)
OLT-1/1,1,32,0,H132,24.64
OLT-1/2,1,32,0,H232,24.64
OLT-1/3,1,20,12,H320,24.61
```

What each home should measure, from the ONT schedule:

```pycon
>>> # One line for each home on a port
>>> onts = ont_table(ports["OLT-1/3"], pon_class="gpon-b-plus")
>>> for line in onts.csv().splitlines()[:4]:
...     print(line)
ONT,Kind,Site,Splitter,Output,Drop (m),Fiber (km),Most loss (dB),ONU receives (dBm),OLT receives (dBm),Passes
H301,premises,,SP-3,1,185,4.18,24.57,-22.66,-24.07,yes
H302,premises,,SP-3,2,190,4.19,24.58,-22.66,-24.08,yes
H303,premises,,SP-3,3,195,4.20,24.58,-22.66,-24.08,yes
```

Each home should read within these numbers, and the last column says whether it stays inside the
class at both ends.

Every schedule is a table you can place on a sheet or save as CSV:

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.network.pon.schedules import bom_table
>>> # Everything to order, without a vendor
>>> parts = bom_table(ports)
>>> d = Drawing(title="Bill of materials").add(*parts.draw(0, 0)).fit(4)
```

<!-- output: d as pon-schedules-bom.svg -->
![The bill of materials table: three OLT PON ports, three 1:32 splitters, 84 ONTs, and the feeder and drop fiber in meters](images/pon-schedules-bom.svg)

The fiber quantities are route lengths. Add slack and waste before you order.

## Order it with your own part numbers

The bill of materials names generic items. [`network.pon.parts`](../reference/network/pon/parts.md)
has a generic part for each: OLT line cards, ONTs, splitters, hubs and drop terminals. Pick the
ones you use and add what only you know, such as your part number, who sells it and what you pay.
The library never fills those in:

```pycon
>>> from ictdesign.network.pon.parts import order, order_table, part
>>> # Now with your vendors' part numbers and prices
>>> chosen = [
...     part("olt-card-gpon-16", part_number="LC-GP16", vendor="Example Networks", price=2400),
...     part("splitter-1x32", part_number="SPL-32", vendor="Example Optics", price=48),
...     part("ont-gpon-4", part_number="ONT-G4", vendor="Example Networks", price=62),
...     part("fdh-288"),
... ]
>>> # How many of each, and what they cost
>>> lines = order(ports, chosen, quantities={"fdh-288": 1})
>>> for line in lines[:3]:
...     print(line.quantity, line.item, line.cost)
1 LC-GP16 2400
3 SPL-32 144
84 ONT-G4 5208
>>> table = order_table(lines)
>>> d = Drawing(title="Order list").add(*table.draw(0, 0)).fit(4)
```

<!-- output: d as pon-schedules-order.svg -->
![The order list: one line card, three splitters and 84 ONTs with their vendors, unit prices and costs, then the feeder and drop fiber in meters and one FDH cabinet with no price](images/pon-schedules-order.svg)

One 16-port line card holds the three ports. The plan doesn't count cabinets or terminals, so
`quantities` says how many.

## Into NetBox

`to_netbox` gives the same ports as NetBox objects, with a rear port and a front port for each
splitter output, so a trace in NetBox runs from the OLT to the home:

```pycon
>>> from ictdesign.network.pon.schedules import to_netbox
>>> # The network as NetBox records
>>> data = to_netbox(ports)
>>> {kind: len(items) for kind, items in data.items()}
{'manufacturers': 1, 'device_roles': 3, 'device_types': 3, 'interface_templates': 1, 'rear_port_templates': 1, 'front_port_templates': 32, 'sites': 1, 'devices': 88, 'interfaces': 3, 'cables': 87}
```

## Learn more

- [Test an installed PON](pon-testing.md): what the OTDR and the power meter should read
- [Plan and check an XGS-PON serving area](pon-serving-area.md): the split, the budget and the reach
- [Split plans and loss](../resources/reference-sheets.md#pon-and-fttx): the reference sheets
