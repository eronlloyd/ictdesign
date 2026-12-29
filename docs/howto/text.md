---
index: 40
group: "Automation and agents"
summary: "assemblies, channels and racks as lines of text that read back into models, with errors that say how to fix them."
---

# Write cabling and racks as text

Cable assemblies, hybrid cables, channels, racks, cross-connects and splice plans can each be written as plain text, a line for each thing
in the words a drawing or a spec sheet prints, and read back into the library's models. Text is
quick to write, easy to review in a pull request, and what an agent writes naturally. Every
form reads back to the same model, and its errors say which words are wrong and how to fix
them.

- An assembly is one line: [`cabling.build`](../reference/cabling/build.md).
- A hybrid cable, fiber and DC power pairs in one jacket, is one assembly line too: [`cabling.build`](../reference/cabling/build.md).
- A channel is a line for each item, port to port: [`cabling.chain`](../reference/cabling/chain.md).
- A rack is a line for the rack and one for each device: [`spaces.rackbuild`](../reference/spaces/rackbuild.md).
- A cross-connect is its racks, then a line for each cable between ports: [`cabling.patching`](../reference/cabling/patching.md).
- A splice plan is a line for each cable in a closure, then one for each run of splices: [`cabling.splicing`](../reference/cabling/splicing.md).

Each form also has a builder that adds one element at a time, in the style of the
[schematics](schematics.md). The [one-line assemblies](../blog/posts/2026-12-12-assembly-lines.md)
post introduces the first form.

Each code block is run as a test, so the output shown here is what you'll see.

## An assembly

End A, an arrow, end B, the cable type and the length, then options such as the polarity
type and the legs of a breakout:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> from ictdesign.cabling.build import parse
>>> # One plug that breaks out into eight
>>> fanout = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> # Its part number
>>> fanout.part_number
'MPO8AM-8LCU-OS2-5M-A-L0.5'
>>> # Draw it
>>> d = assembly_drawing(fanout)
```

<!-- output: d as text-fanout.svg -->
![An MPO-8 to eight LC breakout drawn from its line](images/text-fanout.svg)

The [catalog guide](catalog.md#write-an-assembly-as-a-line) covers colors, labels and
breakouts with mixed plugs.

### Slack on a long assembly

The cable is never drawn to scale, so an assembly longer than 3 m is drawn with its slack
coiled on the cable, one loop for each further 3 m or part of it, up to
[`SLACK_MAX_LOOPS`](../reference/cabling/assemblies.md): the longer the cable, the denser the
coil. `slack_over_m` moves the threshold, and `None` draws the cable straight. A hybrid
cable coils its shared jacket the same way. Each loop, like every other bend on the drawing,
is drawn to scale at no less than the cable's least bend radius, which the drawing notes and
dimensions ([bend radius on a drawing](bend-radius.md#bends-on-an-assembly-drawing)).

```pycon
>>> from ictdesign.cabling.assemblies import SLACK_MAX_LOOPS, assembly_drawing, slack_loops
>>> # A trunk cable
>>> trunk = parse("MPO-12/APC/pinned → MPO-12/APC/unpinned, OS2, 15 m")
>>> # Slack loops drawn for 15 m, for 100 m, and the most
>>> slack_loops(trunk.length_m), slack_loops(100), SLACK_MAX_LOOPS
(4, 8, 8)
>>> # Turn the loops off
>>> slack_loops(trunk.length_m, over_m=None)
0
>>> # Draw it
>>> d = assembly_drawing(trunk)
```

<!-- output: d as text-slack-coil.svg -->
![An MPO-12 trunk, 15 m, its slack drawn as a coil of four loops](images/text-slack-coil.svg)

### The pulling head

An assembly pulled in with its connectors on is as wide as its pulling head, several times its
jacket. `head A 50.8 mm` records the end it is on and the maker's diameter. `head A` alone has
[`cabling.pulling`](../reference/cabling/pulling.md) estimate it from the plugs and the
jacket's diameter (`od`), and its spec sheet and `assembly_drawing` then carry the head too:

```pycon
>>> from ictdesign.cabling.pulling import head_drawing, head_rows, pulling_head
>>> # A trunk with a pulling head on one end
>>> trunk = parse("12 × MPO-12/APC/unpinned → 12 × MPO-12/APC/unpinned, OS2, 20 m, od 10.7 mm, head A")
>>> # How wide the head is, and the room it needs
>>> head_rows(trunk)
[('Pulling head, end A', '51.3 mm, estimated'), ('Clear way to pull it', '68 mm')]
>>> # Sizes that makers publish, to compare
>>> [(g.maker, g.grip_od_mm) for g in pulling_head(trunk).published]
[('Leviton', 50.8), ('Corning', 63.5)]
>>> # Draw the head
>>> d = head_drawing(trunk)
```

<!-- output: d as text-pulling-head.svg -->
![A pulling head from the side, the grip over the trunk's MPO plugs and its eye, and end on with twelve plugs packed in a 51.3 mm circle inside the dashed 68 mm clear way](images/text-pulling-head.svg)

Staggering the plugs along the head makes it narrower: `head A in 3 stations` comes to 41 mm.
It is an estimate to plan by, so order by the maker's figure. In a tray, a pulled assembly's
head sets the fill limit: see
[Follow cables from one rack through every tray branch](tray-branches.md).

## A hybrid cable

A hybrid cable carries fiber and DC power pairs under one jacket, to power a remote radio, a
DAS remote, a small cell or a camera over the same run that carries its signal. Write the fiber
plugs on each end, then the fiber cable type with the power conductors joined to it by `+`: a
count of one conductor, two for each pair, out and back. [`cabling.build`](../reference/cabling/build.md)
reads it as an ordinary assembly with its own plugs and polarity and the conductors as its
`power`, with their size, material and resistance from [`power.conductors`](../reference/power/conductors.md), the
same data PoE and bonding use, so the cable knows its own voltage drop:

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> # Fiber and power wires in one jacket
>>> h = build.parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2 + 4 × 12 AWG Cu stranded, 20 m, legs 0.5 m")
>>> # One part number for both
>>> h.part_number
'MPO8AM-8LCU-OS2+4X12AWGCUSTR-20M-A-L0.5'
>>> # Its layout, its wires and its fiber side
>>> h.profile.slug, h.power[0].text, h.fiber.part_number
('breakout-1c8p-8c1p', '4 × 12 AWG Cu stranded', 'MPO8AM-8LCU-OS2-20M-A-L0.5')
>>> # Draw it
>>> d = assemblies.assembly_drawing(h)
```

<!-- output: d as text-hybrid.svg -->
![A hybrid cable as one jacket: at each end it breaks out into an MPO-8 or eight LC fiber legs and two power pairs ending bare, red and black](images/text-hybrid.svg)

The drawing shows the one jacket breaking out at each end into the fiber's leg and a leg for
each power conductor, red and black for each pair, ending bare where it lands on a terminal
block or a surge protector. A duplex feed to one radio, and its voltage drop at 10 A:

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> # Two fibers and two wires, for a radio
>>> radio = build.parse("2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m")
>>> # Its part number
>>> radio.part_number
'2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B'
>>> # Volts lost along the wires at 10 A
>>> radio.voltage_drop_v(10)
6.38
>>> # Draw it
>>> d = assemblies.assembly_drawing(radio)
```

<!-- output: d as text-hybrid-power.svg -->
![A fiber and power hybrid cable as one jacket: duplex LC/APC legs and one pair of bare 12 AWG conductors, red and black, at each end](images/text-hybrid-power.svg)

A factory hybrid cable is made with its breakouts: past the jacket, the fiber unit runs a short
leg to the radio and the power pairs a longer one to the surge protector. Give them with
`breakout fiber 1 m power 3 m` for both ends, or `breakout A ...` and `breakout B ...` when the
ends differ. The length stays end to end, legs included, so the voltage drop is unchanged, and
the part number gains an `F`/`P` code:

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> # Different leg lengths for fiber and power
>>> feed = build.parse(
...     "2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m, "
...     "breakout A fiber 1 m power 3 m, breakout B fiber 0.5 m power 2 m"
... )
>>> # The legs are in the part number too
>>> feed.part_number
'2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B-F1P3F0.5P2'
>>> # The legs at the far end
>>> feed.breakouts[1]
Breakout(fiber_m=0.5, power_m=2.0)
>>> # Draw it
>>> d = assemblies.assembly_drawing(feed)
```

<!-- output: d as text-hybrid-breakout.svg -->
![A hybrid cable with its breakouts: duplex LC/APC fiber legs and a pair of bare 12 AWG conductors at each end, labeled with each end's fiber and power leg lengths](images/text-hybrid-breakout.svg)

`type`, `legs` and `stagger` are the fiber's; `breakout` is the whole cable's. A copper data cable, twisted pair or coax, is not
part of a hybrid: write it as its own assembly. NetBox has no hybrid cable type, so
`to_netbox()` gives a fiber cable and a power cable, each carrying the hybrid's line. In a
channel it goes in by its line or part number like any assembly, and the light goes through its
fiber. (`cabling.hybrids` and `unit fiber, <line>` still work in 0.5.3, deprecated.)

## A channel

A channel lists its items in order, one item a line: the equipment port at each end, each
assembly by its line, part number or slug, and each join (an adapter, a cassette, a splice)
by its slug from [`parts.joins`](../reference/parts/joins.md). Bulk cable for splicing or
punching down is `bulk`, with its name, cable type and length:

```pycon
>>> from ictdesign.cabling.chain import describe, parse
>>> from ictdesign.cabling.channels import channel_drawing
>>> # A whole channel, from the switch to the desk
>>> ch = parse(
...     """
... channel Desk 12
... equipment Switch, RJ45
... cat6a-8p8c-3m
... part cat6a-jack, panel AD02-01
... bulk Horizontal, Cat6A, 85 m
... part cat6a-jack, label Outlet 12
... RJ45 → RJ45, Cat6A, 2 m, color Blue
... equipment PC, RJ45
... """
... )
>>> # Its length, and an empty list: no problems
>>> ch.length_m, ch.problems()
(90.06, [])
>>> # Draw it
>>> d = channel_drawing(ch)
```

<!-- output: d as text-channel.svg -->
![A copper channel drawn from its text: switch, cord, jack, horizontal cable, outlet, cord, PC](images/text-channel.svg)

`describe` writes the canonical text, which reads back to an equal channel, so text and
model turn into each other without losing anything. Items may also share a line, split by
`|`:

```pycon
>>> from ictdesign.cabling.chain import describe, parse
>>> # The same idea on one line
>>> link = parse(
...     "equipment Switch, 2 × LC/UPC | lc-lc-duplex-om4-2m | lc-adapter | "
...     "2LCU-2LCU-OM4-3M-B | equipment Server, 2 × LC/UPC"
... )
>>> # Write it back as text
>>> print(describe(link))
equipment Switch, 2 × LC/UPC
lc-lc-duplex-om4-2m
part lc-adapter
2 × LC/UPC → 2 × LC/UPC, OM4, 3 m, type B
equipment Server, 2 × LC/UPC
>>> # Reading that text gives the same channel
>>> parse(describe(link)) == link
True
```

## Fix what the checks find

`parse` refuses a channel with a problem, the same problems `Channel.problems()` finds.
`diagnose` lists them all instead, each with the item it is about (`item`, counted from 1),
the item's text, and a hint. A person or an agent can fix each one and try again:

```pycon
>>> from ictdesign.cabling.chain import diagnose
>>> # Two mistakes on purpose
>>> text = """
... equipment Switch, 2 × LC/UPC
... 2 × LC/UPC → 2 × LC/APC, OM4, 2 m
... part lc-adaptor
... """
>>> # Each one says what to fix
>>> for e in diagnose(text):
...     print(e)
Item 2: End B: APC is for single-mode fiber, not mmf-om4. Use PC or UPC, or a single-mode cable (OS2).
  2 × LC/UPC → 2 × LC/APC, OM4, 2 m
               ^^^^^^^^^^
Item 3: “lc-adaptor” is not a part. Did you mean lc-adapter?
  part lc-adaptor
       ^^^^^^^^^^
```

A problem with the channel as a whole, such as its polarity, has `item` 0.

## Build a channel item by item

`Chain` adds the items one at a time, as a schematic adds its elements. An item is a `Port`,
a `Join`, a `Run` of bulk cable, a line of text, an assembly `Build`, or a model object:

```pycon
>>> from ictdesign.cabling.chain import Chain, Join, Port
>>> # Build a channel in code, piece by piece
>>> with Chain("Switch to server") as c:
...     c += Port("Switch", "2 × LC/UPC")
...     c += "2 × LC/UPC → 2 × LC/UPC, OM4, 2 m"
...     c += Join("lc-adapter").panel("AD02-35")
...     c += "2LCU-2LCU-OM4-3M-B"
...     c += Port("Server", "2 × LC/UPC")
>>> # It prints as the same kind of text
>>> print(c)
channel Switch to server
equipment Switch, 2 × LC/UPC
2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
part lc-adapter, panel AD02-35
2 × LC/UPC → 2 × LC/UPC, OM4, 3 m, type B
equipment Server, 2 × LC/UPC
>>> # Its loss at 850 nm
>>> round(c.channel().total_loss(850), 2)
0.77
```

A catalog's channel kits take the same text, in a `text` field (see
[the catalog guide](catalog.md#write-a-kit-as-text)).

## A rack

A rack is its rack line, `rack NAME, RACK_TYPE`, with an optional power budget, then a line
for each device: the unit its bottom sits in, `rear` when it is mounted from the back, an
optional name, and its device type from [`spaces.racks`](../reference/spaces/racks.md).
`0U` is a device off the rails, such as a vertical PDU:

```pycon
>>> from ictdesign.spaces.rackbuild import parse
>>> from ictdesign.spaces.racks import check, elevation
>>> # A rack, one device on each line
>>> rack = parse(
...     """
... rack A01, generic-cabinet-42u-600x1070, power 5 kW
... U42 PP-A01-1, patch-panel-24-1u
... U41 cable-manager-1u
... U40 SW-A01-1, switch-48-1u
... U20 Web-1, server-2u
... U18 Web-2, server-2u
... U10 rear UPS-A01, ups-2u
... 0U PDU-A01-L, pdu-1u
... """
... )
>>> # Check it
>>> report = check(rack)
>>> # It passes, and nine units are in use
>>> report.passes, report.u_used
(True, 9.0)
>>> # Draw it
>>> d = elevation(rack)
```

<!-- output: d as text-rack.svg -->
![Rack A01 drawn from its text, front and rear](images/text-rack.svg)

`parse` refuses a rack that does not pass `check`: a device off the rails, two devices in one
unit, or too much weight or power. Airflow running against the rest of the rack is a warning
that `diagnose` lists but `parse` lets through:

```pycon
>>> from ictdesign.spaces.rackbuild import diagnose
>>> # A device that doesn't fit
>>> for e in diagnose("rack generic-4-post-42u | U42 Web-3, server-2u | U20 server-1u"):
...     print(e)
Line 2: Web-3 at U42 does not fit on the rails (U1–U42). Move it so it sits within the rack's units.
  U42 Web-3, server-2u
  ^^^
```

`RackBuild` mounts devices one by one:

```pycon
>>> from ictdesign.spaces.rackbuild import Mount, RackBuild
>>> # Build a rack in code
>>> with RackBuild("A02", "generic-4-post-42u") as r:
...     r += Mount("patch-panel-48-2u").at(41).named("PP-A02-1")
...     r += Mount("switch-48-poe-1u").at(39).named("SW-A02-1")
...     r += "U37 SW-A02-2, switch-48-poe-1u"
>>> # Print it as text
>>> print(r)
rack A02, generic-4-post-42u
U41 PP-A02-1, patch-panel-48-2u
U39 SW-A02-1, switch-48-poe-1u
U37 SW-A02-2, switch-48-poe-1u
```

An item the catalog lacks is a `type` line: its own slug, its height, and any of its depth,
weight, planned and maximum draw, airflow, role and model name. Device lines then name it by
its slug, and `describe` writes the type lines first:

```pycon
>>> from ictdesign.spaces.rackbuild import describe, parse
>>> # A device type of your own, on the last line
>>> rack = parse(
...     """
... rack A03, generic-cabinet-42u-600x1070, power 2 kW
... U20 Web-1, web-2u
... type web-2u, 2U, full depth, 18 kg, 450 W, front-to-rear, model "Web server"
... """
... )
>>> # The device, and its model
>>> rack.devices[0].label, rack.devices[0].device_type.model
('Web-1', 'Web server')
>>> # Written back, your type is kept
>>> print(describe(rack))
rack A03, generic-cabinet-42u-600x1070, power 2 kW
type web-2u, 2U, full depth, 18 kg, 450 W, front-to-rear, model "Web server"
U20 Web-1, web-2u
```

## A cross-connect

A cross-connect is its racks, each written as above, then a line for each cable: the ports
on its A end, `to`, the ports on its B end, and what the cable is. An end is a device's name,
`rear` for its rear ports or `interface` for its network interfaces, and the ports: one, a
range such as `1-2`, or several joined with `+`. What the cable is can be an assembly (by its slug, part number or line, a hybrid cable
among them), or a plain cable by its NetBox type with a length and a
label. `status planned` goes last. The cables become a
[`connections.Plant`](../reference/cabling/connections.md), and `drawing()` routes them
between the racks with [`cabling.crossconnect`](../reference/cabling/crossconnect.md):

```pycon
>>> from ictdesign.cabling.patching import parse
>>> # Two racks and the cords between them
>>> xc = parse(
...     """
... cross-connect "Wall cabinets A and B"
... rack A, generic-wall-cabinet-12u
... U11 FP-A1, fiber-enclosure-1u
... U9 FP-A2, fiber-enclosure-1u
... U5 PP-A1, patch-panel-24-1u
... U3 PP-A2, patch-panel-24-1u
... rack B, generic-wall-cabinet-12u
... U11 FP-B1, fiber-enclosure-1u
... U5 PP-B1, patch-panel-24-1u
... FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
... FP-A1 3-4 to FP-A2 3-4, 2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
... FP-A2 5-6 to FP-B1 5-6, 2 × LC/UPC → 2 × LC/UPC, OM4, 5 m, status planned
... PP-A1 1 to PP-A2 1, cat6a, 1 m, label "Uplink 1"
... PP-A1 2 to PP-B1 2, cat6a, 5 m
... """
... )
>>> # Five cables, and no problems
>>> len(xc.plant.cables), xc.plant.problems()
(5, [])
>>> # Draw it
>>> d = xc.drawing()
```

<!-- output: d as text-cross-connect.svg -->
![Two wall cabinets drawn from their text, with the patch cords routed between their ports](images/text-cross-connect.svg)

A switch has interfaces rather than front ports, as in NetBox, so an end on a switch names its
interfaces, and needs no `interface` when the device has no front ports. The generic switch
has 48 RJ45 ports, four SFP+ uplinks (`uplink1` to `uplink4`) taking duplex LC optics and a
management port (`mgmt`), so a TR's panels patch straight to it:

```pycon
>>> # A switch wired to panels
>>> tr = parse(
...     """
... cross-connect "TR-2 rack A"
... rack A, generic-2-post-45u
... U44 FP-A1, fiber-enclosure-1u
... U43 PP-A1, patch-panel-24-1u
... U42 cable-manager-1u
... U41 SW-A1, switch-48-poe-1u
... PP-A1 1-6 to SW-A1 1-6, cat6a, 1 m
... FP-A1 1-2 to SW-A1 uplink1, lc-lc-duplex-om4-2m
... """
... )
>>> # An empty list: no problems
>>> tr.plant.problems()
[]
>>> # Where the first cable ends
>>> tr.plant.cables[0].b_terminations[0]
Termination(device='SW-A1', side='interface', port='1')
>>> # Draw it
>>> d = tr.drawing()
>>> d.desc
'8 cable runs between 1 racks, front face.'
```

<!-- output: d as text-cross-connect-switch.svg -->
![A 2-post rack with a patch panel cabled to a PoE switch's RJ45 ports and a fiber enclosure to its first uplink](images/text-cross-connect-switch.svg)

The switch numbers its ports down each column, 1 on top and 2 below it, as switches do, and
the uplink's duplex cord lands in its SFP+ cage. On the rear, `elevation(see_through=True)`
outlines the half-depth panels that NetBox leaves out, so their rear ports can be checked.

`parse` runs the plant's checks, and each problem points at its line and the end it is
about: a port cabled twice, a plug that does not fit the port, or a cord whose plugs do not
match the ports it lands on:

```pycon
>>> from ictdesign.cabling.patching import diagnose
>>> # A rack with two panels, on one line
>>> text = (
...     "rack A, generic-wall-cabinet-12u | U11 FP-A1, fiber-enclosure-1u | U5 PP-A1, patch-panel-24-1u"
... )
>>> # This cord has two plugs but only one port
>>> for e in diagnose(text + " | FP-A1 1 to PP-A1 1-2, lc-lc-duplex-om4-2m"):
...     print(e)
Line 4: The cable has 2 plugs on end A but lands on 1 port. Land it on 2 ports, as 1-2.
  FP-A1 1 to PP-A1 1-2, lc-lc-duplex-om4-2m
  ^^^^^^^
Line 4: A LC/UPC plug does not fit PP-A1 front 1 (8p8c). Use plugs that fit the ports, or land it on ports that take them.
  FP-A1 1 to PP-A1 1-2, lc-lc-duplex-om4-2m
             ^^^^^^^^^
```

## A splice plan

A splice plan is written as a closure is worked: a line for each cable or splitter on its A
and B sides, then a line for each run of splices, A side first. A cable line is its side,
its name and its fiber count; a splitter's is `splitter 1×8`. A splice line names a cable's
fibers, one or a run, and a splitter's `in` or `out` ports; `mechanical` and `tray 3` are
options, and without a tray each run fills the trays in order. The plan is a
[`splices.SplicePlan`](../reference/cabling/splices.md), so it draws as a splice diagram:

```pycon
>>> from ictdesign.cabling.splices import schedule, splice_diagram
>>> from ictdesign.cabling.splicing import parse
>>> # Which fiber is spliced to which
>>> plan = parse(
...     """
... splice plan "SC-12 splice closure"
... a F1, 24 fibers
... a D1, 12 fibers
... b F2, 24 fibers
... b SP1, splitter 1×8
... F1 1-12 to F2 1-12
... F1 13 to SP1 in
... D1 1-8 to SP1 out 1-8
... """
... )
>>> # How many splices, and one row of the splice table
>>> len(plan.splices), schedule(plan)[12]
(21, (2, 1, 'F1', '2 Orange', 13, 'Blue', 'SP1', '', 'IN', 'Blue', 'fusion'))
>>> # Draw it
>>> d = splice_diagram(plan)
```

<!-- output: d as text-splice-plan.svg -->
![The SC-12 splice closure's diagram drawn from its text](images/text-splice-plan.svg)

A fiber spliced twice, a run whose sides differ in length, or a cable on the wrong side is
refused with its line:

```pycon
>>> from ictdesign.cabling.splicing import diagnose
>>> # A small splice plan
>>> text = "a F1, 24 fibers | b F2, 24 fibers | F1 1-12 to F2 1-12"
>>> # The two sides are the wrong way round
>>> print(diagnose(text + " | F2 13 to F1 12")[0])
Line 4: F2 is on the B side. Write the A side first: F1 12 to F2 13
  F2 13 to F1 12
  ^^^^^
>>> # A fiber used twice
>>> print(diagnose(text + " | F1 12 to F2 13")[0])
Line 4: F1 fiber 12 is spliced twice (line 3). Splice each fiber once.
  F1 12 to F2 13
  ^^^^^
```

`describe` writes either back as text, which `parse` reads to an equal plan or plant.

### Detail sheets and the TRACE record

`CrossConnect.trace()` gives the cross-connect as a [TRACE](../standards/trace.md) record, for
its patching schedule and path traces, and `CrossConnect.details()` gives the detail sheets
it calls for ([`cabling.details`](../reference/cabling/details.md)): a port-patch detail of
each cabled panel, and a cassette or breakout detail where it has one:

```pycon
>>> from ictdesign.cabling.patching import parse
>>> # Two panels and a cord
>>> xc = parse(
...     "rack A, generic-wall-cabinet-12u | U11 FP-A1, fiber-enclosure-1u"
...     " | U9 FP-A2, fiber-enclosure-1u | FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m"
... )
>>> # Where the cord starts
>>> xc.trace().schedule()[0]["a"]
'FP-A1 1, FP-A1 2'
>>> # A drawing of each panel's ports
>>> [(title, d.desc) for title, d in xc.details()]
[('Ports of FP-A1', '48 ports, 2 cabled.'), ('Ports of FP-A2', '48 ports, 2 cabled.')]
```

### A network of closures

Several plans one after another, each starting at its `splice plan` line, are a network:
`parse_network` reads them in order, counting lines through the whole text, and
[`splices.bedsheet`](../reference/cabling/splices.md) lays them out on one drawing:

```pycon
>>> from ictdesign.cabling.splicing import parse_network
>>> # Two splice plans in one text
>>> plans = parse_network(
...     """
... splice plan "SC-1" | a F1, 24 fibers | b F2, 24 fibers | F1 1-24 to F2 1-24
... splice plan "SC-2" | a F2, 24 fibers | b D1, 12 fibers | F2 13-24 to D1 1-12
... """
... )
>>> # Their names, and how many splices each has
>>> [(p.name, len(p.splices)) for p in plans]
[('SC-1', 24), ('SC-2', 12)]
```

## Keep the text with the design

The text is a readable view of a model, and the model stays the source of truth: `to_dict`
writes the structured fields, and a rack, channel, cross-connect or splice plan's text can always be made again with
`describe`. An assembly's line also travels on its own: a TRACE connection's `assembly`, a
catalog row's `text` and the NetBox cable custom field `ictdesign_assembly` all take a line
([`cabling.build.resolve`](../reference/cabling/build.md)).
