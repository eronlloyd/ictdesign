---
index: 190
group: "Power and bonding"
summary: "a feeder from the utility to rack PDUs, with branches, a symbol of your own and a routed link."
---

# Draw a single line diagram

This recipe draws a small power single line with
[`schematic`](../reference/schematic/index.md):

- a utility feed through a meter, a main breaker and a transformer to a panelboard;
- a branch breaker and a rack PDU on each of the panelboard's taps;
- the link between the PDUs, routed around them.

On the way it shows how to chain elements, branch from an anchor, add a symbol of your own,
route a connection and save the result. The whole script is
[`examples/schematic/feeder.py`](https://github.com/eronlloyd/ictdesign/blob/main/examples/schematic/feeder.py).
The [single line diagrams](../blog/posts/2026-12-08-schematics.md) post gives an overview, and
[Schematics](../topics/schematics.md) explains the ideas and shows every element with its
anchors.

![A feeder single line: a utility, a meter, a 400 A breaker and a transformer down to panelboard PP-1, with a 20 A breaker and a rack PDU on each of its two taps, and the link between the PDUs routed below them](images/feeder.svg)

## Chain the feed

Open a `Schematic` and add elements with `+=`. Each starts where the last one ended and keeps
its direction, so the direction is given once, on the first:

```pycon
>>> from ictdesign.schematic import Breaker, Panelboard, Schematic, Transformer, Utility
>>> # Start an empty diagram
>>> d = Schematic("Feeder to PP-1")
>>> # Each part starts where the last one ended
>>> d += (utility := Utility("Utility")).down()
>>> d += Breaker().length(14).label("400 A")
>>> d += Transformer().length(16).label("480–208Y/120 V")
>>> # Keep a name for the parts you need again
>>> d += (pp := Panelboard("PP-1", taps=2))
>>> # Named points on the parts, and where the next one goes
>>> utility.south, pp.north, d.here
((0.0, 9.0), (0.0, 39.0), (0.0, 47.0))
```

<!-- output: d as feeder-start.svg -->
![The start of the feeder schematic drawn from the code: the utility, a 400 A breaker, a 480–208Y/120 V transformer and panelboard PP-1](images/feeder-start.svg)

Lengths are millimeters on the sheet, with y down. A breaker or a transformer sits on a line
and turns with it; the utility and the panelboard are blocks and stay upright. Going down, a
block is entered at its `north` anchor and left from its `south`. A label goes to the right
of a vertical element and above a horizontal one, unless `label(text, loc)` says otherwise.

## Branch from an anchor

The panelboard has an anchor for each tap along its bus. `at()` starts an element at an
anchor instead of where the chain is, so each branch starts at its tap:

```pycon
>>> from ictdesign.schematic import RackPDU
>>> pdus = []
>>> # One breaker and one PDU for each tap
>>> for i in (1, 2):
...     # Start at the panel's tap, not at the last part
...     d += Breaker().down().at(pp.anchors[f"tap{i}"]).length(12).label("20 A")
...     d += (pdu := RackPDU(f"PDU-{i}"))
...     pdus.append(pdu)
>>> # The tap, and the PDU below it
>>> pp.tap1, pdus[0].south
((-10.0, 47.0), (-10.0, 67.5))
```

Anchor names that are Python names can be read as attributes (`pp.tap1`); `anchors` has them
all. To come back to a point without naming an anchor, `d.push()` remembers where the chain is
and `d.pop()` returns to it.

## Add a symbol of your own

When the library has no symbol for something, subclass `Element2Term` for one that sits on a
line, or `Box` for a block. A two-terminal element draws its symbol centered on (0, 0) along
the x axis in `symbol()`, gives its width in `symbol_mm`, and the leads fill the rest of its
length. Here is a meter:

```pycon
>>> from ictdesign.draw import Circle
>>> from ictdesign.schematic import Element2Term
>>> # A symbol of your own
>>> class Meter(Element2Term):
...     kind = "meter"
...     default_layer = "power"
...     symbol_mm = 6.0
...
...     def symbol(self, ctx):
...         return [Circle(0, 0, 3.0, style="wire"), Circle(0, 0, 0.6, style="dot")]
>>> # Use it like any other
>>> m = Schematic().add(Meter(id="m-1").right().length(20))
>>> m.start, m.end, m.placed.group.meta
((0.0, 0.0), (20.0, 0.0), Meta(id='m-1', kind='meter', data=()))
```

The symbol turns with the line, so keep text out of it and use a label, which stays upright.
`symbol_anchors()` adds anchors of its own, such as a transformer's `primary` and
`secondary`. In the script, the meter goes between the utility and the main breaker.

## Route a connection

A connection between two anchors that aren't in line needs a path. `route()` finds one,
across and up or down, keeping clear of the blocks already placed, and draws it by its media
as a `Link` would be:

```pycon
>>> # Join two parts with a cable
>>> link = d.route(pdus[0].south, pdus[1].south, "cat6a")
>>> link.start, link.end
((-10.0, 67.5), (10.0, 67.5))
```

## Save it

`save()` writes by the file's extension: an SVG, a PDF at full size with its layers switchable
in the viewer, or a DXF for CAD. Every element is on a standard layer (power symbols on
*power*, cables on *cabling*) with its labels on that layer's *labels* sublayer:

```pycon
>>> # Power and cabling are on layers of their own
>>> [n.name for n in d.drawing().layer_tree()]
['power', 'cabling']
```

```pycon
>>> # The file's ending picks the format
>>> d.save("feeder.svg").name
'feeder.svg'
>>> d.save("feeder.pdf").name  # needs ictdesign[pdf]
'feeder.pdf'
>>> d.save("feeder.dxf").name  # needs ictdesign[dxf]
'feeder.dxf'
```

## Draw it from a model instead

When the design is already in the library, don't draw it by hand.
[`schematic.models`](../reference/schematic/models.md) draws a rack's power from
[`spaces.racks`](../reference/spaces/racks.md), a switch's PoE budget from
[`power.poe`](../reference/power/poe.md) and a channel from
[`cabling.channels`](../reference/cabling/channels.md), with any problem the model found in
red on the *checks* layer. The diagram is then redrawn whenever the design changes.

## Draw a DC plant, a UPS or fault managed power

[`schematic.models`](../reference/schematic/models.md) draws a −48 V plant from
[`power.dc`](../reference/power/dc.md): the rectifiers and battery on the bus, the battery
distribution fuse bay (BDFB), and each fused feed down to its load, with the voltage left
at the far end of each feed. A feed that leaves its load below the −40.5 V window is shown in
red:

```pycon
>>> from ictdesign.power.conductors import conductor
>>> from ictdesign.power.dc import Load, Plant, feed
>>> from ictdesign.schematic.models import from_dc_plant
>>> # A DC plant with four rectifiers
>>> plant = Plant("PL-1", rectifiers=4, rectifier_a=50)
>>> # What it feeds, on which wire, and how far
>>> feeds = [
...     feed(plant, "F-12", 40, conductor("2 AWG Cu"), 25, [Load("OLT-1", 1200)]),
...     feed(plant, "F-14", 40, conductor("6 AWG Cu"), 40, [Load("OLT-2", 1200)]),
...     feed(plant, "F-16", 20, conductor("10 AWG Cu"), 15, [Load("Router-1", 400)]),
... ]
>>> # Draw it
>>> d = from_dc_plant(plant, feeds)
```

<!-- output: d as dc-plant.svg -->
![A -48 V plant's single line: rectifiers, bus and battery, BDFB and three fused feeds](images/dc-plant.svg)

A UPS one-line comes from [`power.ups`](../reference/power/ups.md). It shows the input, the
UPS with its battery, the static bypass (in a mode that has one), the maintenance bypass, and
the output panel with each load. Under it are the load against the usable capacity, the
efficiency, the heat and the battery runtime, new and at end of life:

```pycon
>>> from ictdesign.power.batteries import Battery, DischargeTable
>>> from ictdesign.power.ups import Ups
>>> from ictdesign.schematic.models import from_ups
>>> # How long the battery lasts at each load, from its data sheet
>>> table = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)
>>> # The UPS and its battery
>>> ups = Ups(
...     "UPS-A01",
...     module_kw=10,
...     module_kva=10,
...     battery=Battery("BAT-A01", cells=40, table=table, strings=2),
...     efficiency=((0.5, 0.945), (1.0, 0.95)),
... )
>>> # Draw it with three racks
>>> d = from_ups(ups, [3000, 2500, 2000], names=("Rack A01", "Rack A02", "Rack A03"))
```

<!-- output: d as ups-one-line.svg -->
![A UPS one-line: input, UPS with battery, static and maintenance bypasses, output panel and three racks](images/ups-one-line.svg)

The discharge table above has example numbers only. Use the battery maker's own table.

A fault managed power one-line comes from [`power.fmp`](../reference/power/fmp.md): NEC
Class 4, with VoltServer's equipment. `link` checks each run from the transmitter to a
receiver: the cable type for the space it runs through, the conductor size, the cable's
current rating, other power circuits in the same cable or raceway, and the voltage left at
the receiver. `from_fmp` draws the transmitter, each link's cable, receiver and load, and the
most each link can deliver. A link that fails a check is shown in red:

```pycon
>>> from ictdesign.power.fmp import link, receiver, transmitter
>>> from ictdesign.schematic.models import from_fmp
>>> # The transmitter, and the remote receivers it feeds
>>> tx = transmitter("voltserver-pcx500e-ac")
>>> links = [
...     link(
...         "AP-ROOF",
...         tx,
...         receiver("voltserver-rx54-300"),
...         "CL4R",
...         conductor("16 AWG Cu"),
...         500,
...         load_w=250,
...         space="riser",
...         rated_a=3.0,
...     ),
...     link(
...         "IDF-3",
...         tx,
...         receiver("voltserver-rx54-2k"),
...         "CL4P",
...         conductor("16 AWG Cu"),
...         300,
...         load_w=1500,
...         channels=2,
...         space="plenum",
...         rated_a=3.0,
...     ),
...     link(
...         "CAM-9",
...         tx,
...         receiver("voltserver-rx54-300"),
...         "CL4",
...         conductor("22 AWG Cu"),
...         900,
...         load_w=280,
...         space="plenum",
...     ),
... ]
>>> # Draw it
>>> d = from_fmp(tx, links, name="TX-1")
```

<!-- output: d as fmp-one-line.svg -->
![A Class 4 one-line: a transmitter feeding three receivers over Class 4 cable, one link failing in red](images/fmp-one-line.svg)

The code limits come from published summaries of NFPA 70 and UL 1400, and the equipment
values from VoltServer's datasheets. VoltServer's own distance tables govern a design.

A voltage drop schedule comes from [`power.circuits`](../reference/power/circuits.md). It
lists each circuit's protection, conductor, length, load, current, drop, far-end voltage and
the conductor's ampacity from [`power.ampacity`](../reference/power/ampacity.md). A
circuit's problems are numbered at the end of its row and listed below the table:

```pycon
>>> from ictdesign.power.circuits import Circuit, Feed, Load
>>> from ictdesign.schematic.models import from_circuits
>>> # Three branch circuits
>>> circuits = [
...     Circuit(Feed("PP-1A-12", 208, 30), conductor("10 AWG Cu"), 30, [Load("A01", 4200)]),
...     Circuit(Feed("PP-1A-14", 208, 30), conductor("12 AWG Cu"), 45, [Load("A02", 5200)]),
...     Circuit(Feed("PP-1B-12", 208, 30), conductor("8 AWG Cu"), 60, [Load("A03", 4000)]),
... ]
>>> # Draw them
>>> d = from_circuits([c.calculate() for c in circuits])
```

<!-- output: d as voltage-drop.svg -->
![A voltage drop schedule of three circuits, one with four problems listed in red](images/voltage-drop.svg)

## Draw terminal strips and point-to-point wiring

A wiring diagram shows where each conductor lands. [`schematic.wiring`](../reference/schematic/wiring.md)
draws a `TerminalStrip` as numbered terminals under its name, each with what it is for, and a
`Conductor` from one landing to another, in its insulation color round a dark core. Colors
are IEC 60757 letter codes, from [`conductor_colors.toml`](../reference/data/conductor_colors.md):
`RD`, `BK`, `WH/BU` for white with a blue stripe. Each end is labeled with the color and the
AWG gauge, so a technician can land it without the rest of the sheet. `via_x` sets where a
conductor turns, so runs stay apart, and `board` draws a panel or power supply round its
strips:

```pycon
>>> from ictdesign.schematic import Schematic
>>> from ictdesign.schematic.wiring import Conductor, TerminalStrip, board
>>> # A wiring diagram
>>> d = Schematic("Door 101 wiring")
>>> # A short way to place a terminal strip
>>> def strip(name, uses, at, **kw):
...     return d.add(TerminalStrip(name, uses, **kw).anchor("nw").at(at))
>>> # The power supply, the panel, the lock and the reader
>>> ps = strip("TB-PS", ("+12V", "-12V", "+24V", "-24V"), (0, 0))
>>> acp = strip("TB-ACP", ("RDR+", "RDR-", "D0", "D1", "DPS", "DPS"), (0, 50), first=11)
>>> lock = strip("DR-101", ("LOCK+", "LOCK-", "DPS", "DPS"), (110, 0), side="west")
>>> reader = strip("RDR-101", ("+12V", "GND", "D0", "D1"), (110, 50), side="west")
>>> # Put a box around the equipment
>>> _ = board(d, "PS-1 lock power supply", [ps])
>>> _ = board(d, "ACP-1 access control panel", [acp])
>>> # The wires to the lock and the door switch
>>> for i, (a, b, color, awg) in enumerate(
...     [
...         (ps.t1, lock.t1, "RD", 18),
...         (ps.t2, lock.t2, "BK", 18),
...         (acp.t15, lock.t3, "WH/BU", 22),
...         (acp.t16, lock.t4, "BU", 22),
...     ]
... ):
...     _ = d.add(Conductor(a, b, color, awg, via_x=60 + 4 * i))
>>> # The wires to the reader
>>> for i, (n, color) in enumerate(zip((11, 12, 13, 14), ("RD", "BK", "GN", "WH"))):
...     _ = d.add(Conductor(acp.terminal(n), reader.terminal(i + 1), color, 22, via_x=84 - 4 * i))
>>> # Two terminals, and where they are
>>> acp.t11, reader.t1
((14.5, 56.75), (110.0, 56.75))
```

<!-- output: d as door-wiring.svg -->
![A door wiring diagram: a lock power supply's +12V and -12V landing on the lock's terminals in red and black 18 AWG, an access control panel's door position terminals wired in white with a blue stripe and blue, and its reader terminals wired to the reader in red, black, green and white 22 AWG, every end labeled with its color and gauge](images/door-wiring.svg)
