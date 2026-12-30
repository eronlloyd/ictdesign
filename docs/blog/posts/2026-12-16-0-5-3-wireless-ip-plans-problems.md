---
date: 2026-12-16T09:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-5-3-wireless-ip-plans-problems
card_layout: grid
highlights:
  - The physical channel: ../images/0-5-3-physical-channel.svg crop 0.04 0.06 0.9 0.76
  - DAS design: ../images/das-balance.svg
  - IP address plans: ../images/ipam-plan.svg
  - Hybrid fiber and power cables: ../images/0-5-3-hybrid-breakout.svg
description: "Version 0.5.3 serves the library to AI agents over MCP, models the physical channel from outlet to entrance, and adds DAS design, IP address plans and OTDR acceptance from both ends."
tags:
  - cabling
  - network
  - optical
  - parts
  - pathways
  - spaces
---

# 0.5.3: an MCP server, wireless, IP address plans and one way to report a problem

Version 0.5.3 takes the library past the cable. An MCP server lets AI agents propose a design
and have the library check it. It designs passive DAS trees for in-building public safety and
cellular coverage, grades their coverage floor by floor, and plans IP addresses from the hosts
they serve. And it models the physical channel itself, from the outlet in the work area back
through the telecom room to the entrance. Every check in the library now reports what it finds in one shape, and everything
the library rejects is one kind of error. OTDR traces from a fiber's two ends are paired,
averaged and put on one acceptance sheet.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesign==0.5.3`.

## Objectives

- Treat radio the way the library treats fiber: a chain of parts with real losses, worked
  out in both directions and checked against cited limits.
- Design IP address plans from what each subnet serves, and check any plan for the mistakes
  a reviewer looks for.
- Give every check one problem shape and every rejection one error base, so a script, a web
  form or an agent handles them all the same way.
- Let an AI agent use the library's checks, so what it proposes is verified before a person
  reviews it.
- Model the physical channel itself, from the outlet back to the entrance.
- Read a fiber's OTDR traces from both ends together, as acceptance testing does.

## What's new

- **An MCP server for agents.** `ictdesign-mcp` serves the library over the
  [Model Context Protocol](https://modelcontextprotocol.io), with the `mcp` extra
  (`pip install "ictdesign[mcp]"`). Its twelve read-only tools look up the data, check
  assemblies, channels, racks, cross-connects, power budgets and IP plans written as text,
  and return drawings as SVG, every result with its problems in the shared shape. The same
  functions are plain Python in [`ictdesign.api`](../../reference/api.md), for web APIs and
  scripts. See [*Design with an agent through MCP*](../../howto/mcp-server.md), with its
  security notes.
- **The physical channel, from outlet to entrance.** A new
  [`cabling.horizontal`](../../reference/cabling/horizontal.md) places outlets and faceplates
  on a floor, links each jack to its panel port (directly, through a consolidation point or
  from a MUTOA), estimates every cable's length and checks work area counts and link limits.
  Access points, cameras and other served devices sit on those outlets, with a PoE budget per
  switch, and Wi-Fi coverage is predicted from the placed access points. Pathway drops,
  sleeves and pull boxes; firestop at rated barriers
  ([`pathways.firestop`](../../reference/pathways/firestop.md)); bonding drawn on the plan;
  entrance facilities ([`spaces.entrance`](../../reference/spaces/entrance.md)); enclosures
  and zone boxes ([`cabling.enclosures`](../../reference/cabling/enclosures.md)); room sizing
  ([`spaces.sizing`](../../reference/spaces/sizing.md)); TIA-606 labels
  ([`cabling.labels`](../../reference/cabling/labels.md)); and backbone risers on the plan.
  Each comes with its schedule. See
  [*Place outlets and link them to the telecom room*](../../howto/horizontal-cabling.md).
- **Wireless and DAS.** A new [`network.wireless`](../../reference/network/wireless.md)
  package: RF arithmetic (dBm, EIRP and ERP, noise floors, Friis cascades, SINR, field
  strength), public safety, FirstNet, cellular, CBRS and Wi-Fi bands with the rule that
  defines each, generic 50 Ω coax, splitters, couplers and hybrids with their PIM and power
  ratings, antenna types and MSI pattern files, and passive DAS trees written in one line,
  with downlink and uplink levels at every antenna, couplers balanced for an even spread, and
  the checks a review makes. Indoor propagation through walls, predicted coverage per floor,
  ERCES (formerly ERRCS) grading against the IFC and NFPA profiles, and drawings: a block
  diagram of the tree and a coverage heat map. See
  [*Design a public safety DAS on one floor*](../../howto/public-safety-das.md).
- **IP address plans.** [`network.ipam`](../../reference/network/ipam.md) carves a block into
  subnets sized from their hosts with growth headroom, in IPv4 and IPv6, around any subnets
  already in service, and checks any list of subnets for overlaps, misplaced gateways,
  subnets too small or nearly full, a VLAN given two subnets and IPv6 LANs that aren't /64.
  Sites are planned as nested blocks, so each site's routes summarize to one prefix; a network
  topology's access ports size its subnets and get the plan written back; a plan is drawn as
  a block bar to scale with its address table, and goes to NetBox as prefixes, VLAN groups and
  gateways. See [*Plan a building's IP addresses*](../../howto/ip-address-plan.md).
- **One `Problem` type.** [`ictdesign.problems`](../../reference/problems.md) gives every check
  one shape: a `kind`, a `message` that says what to change, `refs` naming what it concerns,
  a `severity` and a `source`. Each module's problems are that type or a subclass of it, and
  the old field names still read, with a warning, until 0.6.
- **One error base.** No library function raises a bare `ValueError` any more:
  each module raises its own error, and every one is an `ICTDesignError`, so
  `except ICTDesignError` catches everything the library rejects. Each is still a
  `ValueError`, so existing code keeps working.
- **OTDR from both ends.** [`optical.otdr`](../../reference/optical/otdr.md)`.bidirectional()`
  pairs a fiber's traces from its two ends, lines them up by the events they share, and gives
  each event both readings and their mean, with gainers flagged. `average()` makes one trace
  of the two, whose every step is the true loss and every slope the true attenuation;
  `draw.bidirectional_table()` checks each event's mean against the limits; and
  `draw.bidirectional_sheet()` puts both traces and that table on one acceptance sheet. A
  strong end reflection is no longer read as a gain. See
  [*Accept a fiber link from its OTDR traces*](../../howto/otdr-acceptance.md#use-both-directions).
- **Transceiver specifications.**
  [`parts.specifications`](../../reference/parts/specifications.md) tracks 35 MSA and SFF
  documents in three layers (form factor, management interface, optical PMD), with each
  one's latest revision, where to get it and its status. SFP224, SFP-DD, QSFP-DD and their
  faster versions join the pluggable form factors.
- **Hybrid cables are assemblies.** A fiber cable with DC power pairs under its jacket, the
  feed to a remote radio or a camera, is now an [`Assembly`](../../reference/cabling/assemblies.md)
  with `power`, written as one line (`OS2 + 2 × 12 AWG Cu stranded`), with its voltage drop,
  its own drawing and spec sheet, and a fiber cable and a power cable in NetBox. A factory
  cable's breakouts, how far the fiber and the power legs run past the jacket at each end, go
  in the line and the part number. `cabling.hybrids` still works, with a warning, until 0.6.
  See [*Write cabling and racks as text*](../../howto/text.md#a-hybrid-cable).
- **NetBox exports that fill NetBox's pages.** Device type models no longer repeat the maker,
  racked devices get their U position and face, and cables get their length when they are
  routed through a floor layout's pathways.
- **Clearer calls.** Quantities and options are keyword-only on the public calculations and
  drawings, so units can't be swapped by position, and plan quantities in `spaces` carry
  `_mm` in their names. The old forms still work, with a `DeprecationWarning`, until 0.6.
- **How the project works.** Changes now carry a changelog fragment, and the development
  workflow is written down in the [contributing guide](../../contributing.md). Blog posts
  start as drafts and carry link preview cards when shared.

## Sample code

Outlets on a floor, each jack linked to its port on cabinet A01 in the telecom room, and
checked against the work area rules:

```pycon
>>> from ictdesign.cabling.horizontal import Jack, Outlet, check
>>> from ictdesign.spaces.floor import Floor, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A floor with an open office and a telecom room
>>> lay = Layout(
...     Floor("Level 3", rect(0, 0, 24000, 12000)),
...     spaces=[
...         Space("telecommunications-room", "TR-3", rect(18000, 6000, 6000, 6000)),
...         Space("work-area", "Open office", rect(0, 0, 18000, 12000)),
...         Space("work-area", "Office 301", rect(18000, 0, 6000, 6000)),
...     ],
... )
>>> # A rack in the telecom room
>>> rack = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 21000, 7500)
>>> # Number the panel's ports as we go
>>> ports = iter(range(1, 100))
>>> # A jack takes the next free port
>>> def jack(media="cat6a"):
...     return Jack(media, f"3TR.A01-40:{next(ports):02d}")
>>> # Three outlets along the wall
>>> for i, x in enumerate((3000, 9000, 15000)):
...     lay.outlets.append(Outlet(f"3-10{i}", x, 3000, served_from="TR-3", jacks=(jack(), jack())))
>>> # Add one for an access point and one for an office
>>> lay.outlets += [
...     Outlet(
...         "3-AP1",
...         9000,
...         9000,
...         faceplate="2-port-ceiling",
...         use="wireless",
...         served_from="TR-3",
...         jacks=(jack(), jack()),
...     ),
...     Outlet("3-301", 23800, 3000, faceplate="1-port-wall", served_from="TR-3", jacks=(jack(),)),
... ]
>>> # One work area has too few ports
>>> for p in check(lay):
...     print(p)
error (work-area): Work area Office 301 has 1 outlet ports; it needs at least 2.
>>> # Draw the plan with its links
>>> plan = floor_plan(lay, links=True, title="Level 3 outlets and links")

```

<!-- output: plan as 0-5-3-physical-channel.svg -->
![The Level 3 plan: three outlets in the open office, a ceiling outlet for an access point and a one-port outlet in Office 301, each link drawn across the ceiling to cabinet A01 in TR-3](../images/0-5-3-physical-channel.svg)

A 20 km fiber traced from both ends. The splice 8 km from A joins two fibers that backscatter
differently, so it reads as a 0.6 dB loss from A and a 0.2 dB gain from B. Paired, the mean is
the splice's real loss:

```pycon
>>> from ictdesign.optical import otdr
>>> # A test from each end of the fiber
>>> a = otdr.synthesize([otdr.SyntheticEvent(8000.0, 0.6)], 20000.0, seed=1)
>>> b = otdr.synthesize([otdr.SyntheticEvent(12000.0, -0.2)], 20000.0, seed=2)
>>> # Put them together
>>> for line in otdr.bidirectional(a, b).lines():
...     print(line)
Bidirectional at 1310 nm: fiber 20,000 m from A, 20,000 m from B
  8,000 m: A 0.6 dB, B -0.2 dB, mean 0.2 dB (gainer)
>>> from ictdesign.optical.otdr.draw import bidirectional_sheet
>>> # Draw both on one sheet
>>> d = bidirectional_sheet(a, b)

```

<!-- output: d as 0-5-3-otdr-both-ends.svg -->
![A bidirectional OTDR sheet at 1310 nm over a 20 km fiber: the blue A to B trace falls from left to right and the orange B to A trace, mirrored to the A end, rises, the two crossing near the splice at 8 km, which reads 0.60 dB from A and -0.20 dB from B; below the chart, the table of the event from both ends with its 0.20 dB mean](../images/0-5-3-otdr-both-ends.svg)

A campus /20 split between two sites, each site's subnets carved from a block of its own so
its routes summarize to one prefix, and the plan drawn as a bar over its address table:

```pycon
>>> from ictdesign.network.ipam import Need, allocate_sites
>>> from ictdesign.network.ipam.drawing import address_plan
>>> # Addresses for two sites
>>> campus = allocate_sites(
...     "10.30.0.0/20",
...     {
...         "HQ": [Need("Staff", hosts=400, vlan=10), Need("Voice", hosts=200, vlan=20)],
...         "Annex": [Need("Staff", hosts=60, vlan=10), Need("Voice", hosts=20, vlan=20)],
...     },
... )
>>> # The range each site gets
>>> [(b.name, b.network) for b in campus.blocks.subnets]
[('HQ', '10.30.0.0/22'), ('Annex', '10.30.4.0/24')]
>>> # Draw the plan
>>> d = address_plan(campus)

```

<!-- output: d as 0-5-3-ipam-sites.svg -->
![The address plan of 10.30.0.0/20 for two sites: HQ's Staff and Voice subnets in blue in its /22, the Annex's in orange in its /24, the rest of the block free, and a table of the four subnets with their sites](../images/0-5-3-ipam-sites.svg)

Every check returns the same `Problem`, so one filter serves a rack and an address plan
alike:

```pycon
>>> from ictdesign.network.ipam import Subnet, check
>>> from ictdesign.problems import Problem, errors
>>> # A gateway outside its own network
>>> found = check([Subnet("Voice", "10.30.1.0/25", gateway="10.30.2.1", hosts=90)])
>>> # What kind of problem, and where
>>> [(p.kind, p.refs, isinstance(p, Problem)) for p in errors(found)]
[('gateway', ('Voice',), True)]

```

And one `except` catches whatever the library rejects:

```pycon
>>> from ictdesign.errors import ICTDesignError
>>> from ictdesign.network.ipam import Need, allocate
>>> # A mistake in the input says what to do
>>> try:
...     allocate("10.0.0.5/24", [Need("Staff", hosts=10)])
... except ICTDesignError as e:
...     print(type(e).__name__, e)
IpamError '10.0.0.5/24' is not a network: give its first address and prefix, e.g. 10.0.0.0/24.

```

A hybrid feed to a radio, with a short fiber leg and a longer power leg at each end:

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> # Different leg lengths for fiber and power
>>> feed = build.parse(
...     "2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m, "
...     "breakout A fiber 1 m power 3 m, breakout B fiber 0.5 m power 2 m"
... )
>>> # Its part number, and the volts lost at 10 A
>>> feed.part_number, feed.voltage_drop_v(10)
('2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B-F1P3F0.5P2', 6.38)
>>> # Draw it
>>> d = assemblies.assembly_drawing(feed)

```

<!-- output: d as 0-5-3-hybrid-breakout.svg -->

![A hybrid cable: one jacket breaking out at each end into duplex LC/APC fiber legs and a pair of bare 12 AWG power conductors, red and black, with each end's fiber and power leg lengths](../images/0-5-3-hybrid-breakout.svg)

Each pluggable names the document that defines it and its management interface:

```pycon
>>> from ictdesign.parts.specifications import defining, specification
>>> # The documents that define this form factor
>>> [(s.name, s.layer) for s in defining("qsfp28")]
[('SFF-8661', 'form-factor'), ('SFF-8665', 'form-factor'), ('SFF-8679', 'form-factor'), ('SFF-8636', 'management')]
>>> # One of them
>>> s = specification("qsfp-dd-hw")
>>> # Its revision, and whether it is current
>>> s.revision, s.status
('7.1', 'active')

```

## Graphical results

A three-floor DAS riser as drawn, with its couplers balanced, and with a pad on the last
floor:

![A grouped bar chart of EIRP per carrier at six antennas for three designs of a DAS riser: as drawn, floor 1 stands about 9 dB above the others; balanced, the spread is under 5 dB; with a 4 dB pad, all six sit within 2 dB](../images/das-balance.svg)

An address plan for a building's /22:

![A horizontal stacked bar chart of the six subnets of 10.20.0.0/22, each bar its usable addresses split into hosts, routers and free](../images/ipam-plan.svg)

Predicted Wi-Fi coverage from one access point beside a concrete core, at 2442 MHz, from
[*Work an indoor RF link budget*](../../howto/rf-link-budget.md):

![The floor's predicted level at 2442 MHz from one access point west of a concrete core: the west of the floor is above −47 dBm, inside the core it falls to −57 to −67 dBm, and the east third of the floor, behind the core, is under −67 dBm](../../howto/images/rf-link-budget-floor.svg)

The same outlets that feed the access points, at 6 GHz on a floor plan, from
[*Place outlets and link them to the telecom room*](../../howto/horizontal-cabling.md):

![The Level 2 plan at 6 GHz: strong coverage around AP-1 and AP-2 in the open office, weaker past the plasterboard into Office 201, and under -67 dBm in Office 202 and the telecom room behind the walls](../../howto/images/horizontal-wifi-6ghz.svg)

A public safety DAS on one floor, before and after an antenna goes in the stairwell, from
[*Design a public safety DAS on one floor*](../../howto/public-safety-das.md):

![The floor's predicted downlink in bands: most of the floor is −65 dBm or more, and the stairwell in the southeast corner is mostly under −95 dBm, drawn in orange](../../howto/images/public-safety-das-before.svg)

![The same floor with antenna S1 in the stairwell: every cell, the stairwell included, is at −85 dBm or more, and the space between the core and stair walls is weakest](../../howto/images/public-safety-das-after.svg)

## What's next

0.6 comes next, with IFC, PON and the power package, and a series of 0.6 releases refines
wireless design further: RF over fiber and active DAS, Wi-Fi, surveys and RF catalogs. See
the [roadmap](../../roadmap.md).

## Learn more

- [*Place outlets and link them to the telecom room*](../../howto/horizontal-cabling.md)
- [*Design with an agent through MCP*](../../howto/mcp-server.md)
- [*Design a public safety DAS on one floor*](../../howto/public-safety-das.md)
- [*Plan a building's IP addresses*](../../howto/ip-address-plan.md)
- [*Accept a fiber link from its OTDR traces*](../../howto/otdr-acceptance.md)
- [0.5.2: connectors, pluggable form factors and a cleaner OTDR](2026-12-13-0-5-2-connectors-and-form-factors.md)
- [*OTDR traces, read and checked against the design*](2026-12-12-otdr-traces.md)

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
