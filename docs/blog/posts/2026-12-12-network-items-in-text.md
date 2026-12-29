---
date: 2026-12-12T23:30:00
authors:
  - eronlloyd
categories:
  - New features
slug: network-items-in-text
description: "Channels, racks and hybrid cables, each written as one line of plain text that reads back into the library's model and writes itself out again."
tags:
  - cabling
  - spaces
---

# New feature: channels, racks and hybrid cables in text

[Cable assemblies in one line of text](2026-12-12-assembly-lines.md) showed that a line in
the words of a spec sheet is quick for people to write and natural for agents. The same idea
now covers three more things: channels, port to port; racks, device by device; and hybrid
cables that carry fiber, copper and power under one jacket. Each reads back into the
library's own model, writes itself out again, and explains its mistakes with the words they
are about and how to fix them.

<!-- more -->

## A channel, one item a line

A channel lists the port at each end, each cord or trunk by its line, part number or slug,
and each join (an adapter, a cassette, a splice) by its slug.
[`cabling.chain`](../../reference/cabling/chain.md) reads it into a `Channel`, with the same
checks, loss budgets and drawings as one built in code:

```pycon
>>> from ictdesign.cabling.chain import parse
>>> from ictdesign.cabling.channels import channel_drawing
>>> # A channel as text
>>> link = parse(
...     """
... channel Switch to server
... equipment Switch, 2 × LC/UPC
... 2 × LC/UPC → 2 × LC/UPC, OM4, 2 m
... part lc-adapter, panel AD02-35
... 2 × LC/UPC → 2 × LC/UPC, OM4, 3 m
... equipment Server, 2 × LC/UPC
... """
... )
>>> # Its loss at 850 nm
>>> round(link.total_loss(850), 2)
0.77
>>> # Draw it
>>> d = channel_drawing(link)
```

<!-- output: d as text-channel-post.svg -->
![A switch-to-server channel drawn from its text: two duplex cords through an LC adapter](../images/text-channel-post.svg)

## A rack, one device a line

[`spaces.rackbuild`](../../reference/spaces/rackbuild.md) does the same for a rack: a rack
line, then each device by the unit it sits in, its face, its name and its device type. A
device off the rails, such as a vertical PDU, is `0U`:

```pycon
>>> from ictdesign.spaces.rackbuild import parse
>>> from ictdesign.spaces.racks import elevation
>>> # A rack as text
>>> rack = parse(
...     """
... rack TR-1, generic-wall-cabinet-12u, power 1 kW
... U12 PP-1, patch-panel-24-1u
... U11 cable-manager-1u
... U10 SW-1, switch-48-poe-1u
... U2 UPS-1, ups-2u
... 0U PDU-1, pdu-1u
... """
... )
>>> # Draw its front
>>> d = elevation(rack, faces=("front",))
```

<!-- output: d as text-rack-post.svg -->
![A wall cabinet's front drawn from its text: patch panel, cable manager, PoE switch and UPS](../images/text-rack-post.svg)

## Hybrid cables, with power from the power package

A hybrid cable carries fiber and DC power pairs under one jacket, to a remote radio or a small
cell. Its line joins the power conductors to the fiber's cable type with `+`. The fiber is an
ordinary assembly, and the power conductors come from
[`power.conductors`](../../reference/power/conductors.md), the same data PoE and bonding use,
so the cable knows its own voltage drop. (Since 0.5.3 a hybrid cable is an assembly with
`power`, read by `cabling.build` and drawn by `assembly_drawing`; this example uses that.)

```pycon
>>> from ictdesign.cabling import assemblies, build
>>> # A cable with fiber and power
>>> radio = build.parse("2 × LC/APC → 2 × LC/APC, OS2 + 2 × 12 AWG Cu stranded, 60 m")
>>> # Its part number, and the volts lost at 10 A
>>> radio.part_number, radio.voltage_drop_v(10)
('2LCA-2LCA-OS2+2X12AWGCUSTR-60M-B', 6.38)
>>> # Draw it
>>> d = assemblies.assembly_drawing(radio)
```

<!-- output: d as text-hybrid-post.svg -->
![A fiber and power hybrid cable as one jacket: duplex LC/APC legs and one pair of bare 12 AWG conductors at each end](../images/text-hybrid-post.svg)

## Errors that say what to change

All three forms share one reader, [`ictdesign.lines`](../../reference/lines.md), so they split,
quote and report problems the same way. `diagnose` lists every problem, with the line it is
on, the words it is about and a fix:

```pycon
>>> from ictdesign.cabling.chain import diagnose
>>> # It guesses what you meant
>>> for e in diagnose("equipment Switch, 2 × LC/UPC | part lc-adaptor"):
...     print(e)
Item 2: “lc-adaptor” is not a part. Did you mean lc-adapter?
  part lc-adaptor
       ^^^^^^^^^^
```

## Learn more

- [Write cabling and racks as text](../../howto/text.md): each form, its builder and its
  options.
- [`cabling.chain`](../../reference/cabling/chain.md),
  [`cabling.assemblies`](../../reference/cabling/assemblies.md) and
  [`spaces.rackbuild`](../../reference/spaces/rackbuild.md): the reference.
- [Cable assemblies in one line of text](2026-12-12-assembly-lines.md): the first form.
- [Cross-connects and splice plans in text](2026-12-12-cross-connects-and-splices-in-text.md):
  the next two forms.
