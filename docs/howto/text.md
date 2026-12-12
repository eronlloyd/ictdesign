# Write cabling and racks as text

Cable assemblies, hybrid cables, channels and racks can each be written as plain text, a line for each thing
in the words a drawing or a spec sheet prints, and read back into the library's models. Text is
quick to write, easy to review in a pull request, and what an agent writes naturally. Every
form reads back to the same model, and its errors say which words are wrong and how to fix
them.

- An assembly is one line: [`cabling.build`](../reference/cabling/build.md).
- A hybrid cable, fiber and copper in one jacket, is one line too: [`cabling.hybrids`](../reference/cabling/hybrids.md).
- A channel is a line for each item, port to port: [`cabling.chain`](../reference/cabling/chain.md).
- A rack is a line for the rack and one for each device: [`spaces.rackbuild`](../reference/spaces/rackbuild.md).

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
>>> fanout = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> fanout.part_number
'MPO8AM-8LCU-OS2-5M-A-L0.5'
>>> d = assembly_drawing(fanout)
```

<!-- output: d as text-fanout.svg -->
![An MPO-8 to eight LC breakout drawn from its line](images/text-fanout.svg)

The [catalog guide](catalog.md#write-an-assembly-as-a-line) covers colors, labels and
breakouts with mixed plugs.

## A hybrid cable

A hybrid cable carries fiber and copper under one jacket. Write its plugs on each end and its
cable types joined by `+`, and [`cabling.hybrids`](../reference/cabling/hybrids.md) gives each
medium its own unit, an ordinary assembly with its own plugs and polarity:

```pycon
>>> from ictdesign.cabling import hybrids
>>> h = hybrids.parse("MPO-8/APC/pinned + RJ45 → 8 × LC/UPC + RJ45, OS2 + Cat6A, 20 m, legs 0.5 m")
>>> h.part_number
'MPO8AM+RJ45-8LCU+RJ45-OS2+C6A-20M-A-L0.5'
>>> [(u.type, u.profile.slug) for u in h.units]
[('smf-os2', 'breakout-1c8p-8c1p'), ('cat6a', 'single-1c1p')]
>>> d = hybrids.hybrid_drawing(h)
```

<!-- output: d as text-hybrid.svg -->
![A hybrid cable drawn unit by unit: an MPO-8 to eight LC fiber breakout above an RJ45 cord](images/text-hybrid.svg)

Power conductors join the cable types as a count and a conductor, bare at both ends. Their
size, material and resistance come from [`power.conductors`](../reference/power/conductors.md),
the same data PoE and bonding use, so the cable knows its own voltage drop:

```pycon
>>> from ictdesign.cabling import hybrids
>>> radio = hybrids.parse("2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m")
>>> radio.part_number
'2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B'
>>> radio.voltage_drop_v(10)
6.38
>>> d = hybrids.hybrid_drawing(radio)
```

<!-- output: d as text-hybrid-power.svg -->
![A fiber and power hybrid cable: a duplex LC/APC unit above two bare 12 AWG conductors, red and black](images/text-hybrid-power.svg)

`type` is the fiber unit's polarity, and `legs` go to the unit that fans out. NetBox has no
hybrid cable type, so `to_netbox()` gives one cable per unit, each carrying the hybrid's line.
In a channel, name the unit the channel follows: `unit fiber, <line>`.

## A channel

A channel lists its items in order, one item a line: the equipment port at each end, each
assembly by its line, part number or slug, and each join (an adapter, a cassette, a splice)
by its slug from [`parts.joins`](../reference/parts/joins.md). Bulk cable for splicing or
punching down is `bulk`, with its name, cable type and length:

```pycon
>>> from ictdesign.cabling.chain import describe, parse
>>> from ictdesign.cabling.channels import channel_drawing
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
>>> ch.length_m, ch.problems()
(90.06, [])
>>> d = channel_drawing(ch)
```

<!-- output: d as text-channel.svg -->
![A copper channel drawn from its text: switch, cord, jack, horizontal cable, outlet, cord, PC](images/text-channel.svg)

`describe` writes the canonical text, which reads back to an equal channel, so text and
model turn into each other without losing anything. Items may also share a line, split by
`|`:

```pycon
>>> from ictdesign.cabling.chain import describe, parse
>>> link = parse(
...     "equipment Switch, 2 × LC/UPC | lc-lc-duplex-om4-2m | lc-adapter | "
...     "2LCU-2LCU-OM4-3M-B | equipment Server, 2 × LC/UPC"
... )
>>> print(describe(link))
equipment Switch, 2 × LC/UPC
lc-lc-duplex-om4-2m
part lc-adapter
2 × LC/UPC → 2 × LC/UPC, OM4, 3 m, type B
equipment Server, 2 × LC/UPC
>>> parse(describe(link)) == link
True
```

## Fix what the checks find

`parse` refuses a channel with a problem, the same problems `Channel.problems()` finds.
`diagnose` lists them all instead, each with the item it is about (`item`, counted from 1),
the item's text, and a hint. A person or an agent can fix each one and try again:

```pycon
>>> from ictdesign.cabling.chain import diagnose
>>> text = """
... equipment Switch, 2 × LC/UPC
... 2 × LC/UPC → 2 × LC/APC, OM4, 2 m
... part lc-adaptor
... """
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
>>> with Chain("Switch to server") as c:
...     c += Port("Switch", "2 × LC/UPC")
...     c += "2 × LC/UPC → 2 × LC/UPC, OM4, 2 m"
...     c += Join("lc-adapter").panel("AD02-35")
...     c += "2LCU-2LCU-OM4-3M-B"
...     c += Port("Server", "2 × LC/UPC")
>>> print(c)
channel Switch to server
equipment Switch, 2 × LC/UPC
2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
part lc-adapter, panel AD02-35
2 × LC/UPC → 2 × LC/UPC, OM4, 3 m, type B
equipment Server, 2 × LC/UPC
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
>>> report = check(rack)
>>> report.passes, report.u_used
(True, 9.0)
>>> d = elevation(rack)
```

<!-- output: d as text-rack.svg -->
![Rack A01 drawn from its text, front and rear](images/text-rack.svg)

`parse` refuses a rack that does not pass `check`: a device off the rails, two devices in one
unit, or too much weight or power. Airflow running against the rest of the rack is a warning
that `diagnose` lists but `parse` lets through:

```pycon
>>> from ictdesign.spaces.rackbuild import diagnose
>>> for e in diagnose("rack generic-4-post-42u | U42 Web-3, server-2u | U20 server-1u"):
...     print(e)
Line 2: Web-3 at U42 does not fit on the rails (U1–U42). Move it so it sits within the rack's units.
  U42 Web-3, server-2u
  ^^^
```

`RackBuild` mounts devices one by one:

```pycon
>>> from ictdesign.spaces.rackbuild import Mount, RackBuild
>>> with RackBuild("A02", "generic-4-post-42u") as r:
...     r += Mount("patch-panel-48-2u").at(41).named("PP-A02-1")
...     r += Mount("switch-48-poe-1u").at(39).named("SW-A02-1")
...     r += "U37 SW-A02-2, switch-48-poe-1u"
>>> print(r)
rack A02, generic-4-post-42u
U41 PP-A02-1, patch-panel-48-2u
U39 SW-A02-1, switch-48-poe-1u
U37 SW-A02-2, switch-48-poe-1u
```

## Keep the text with the design

The text is a readable view of a model, and the model stays the source of truth: `to_dict`
writes the structured fields, and a rack or channel's text can always be made again with
`describe`. An assembly's line also travels on its own: a TRACE connection's `assembly`, a
catalog row's `text` and the NetBox cable custom field `ictdesign_assembly` all take a line
([`cabling.build.resolve`](../reference/cabling/build.md)).
