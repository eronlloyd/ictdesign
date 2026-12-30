---
date: 2026-12-12T23:50:00
authors:
  - eronlloyd
categories:
  - New features
slug: cross-connects-and-splices-in-text
description: "The cables of a cross-connect and the splices in a closure, each written as plain text that reads into the models the library draws."
tags:
  - cabling
---

# New feature: cross-connects and splice plans in text

[Channels, racks and hybrid cables in text](2026-12-12-network-items-in-text.md) gave three
more network items a line each. Two more join them: the cables of a cross-connect, port to
port between racks, and the splices in a closure, run by run. Both read into the models the
library already draws, write themselves back out, and point at the words of a mistake.

<!-- more -->

## A cross-connect, a cable a line

The racks come first, written as [`spaces.rackbuild`](../../reference/spaces/rackbuild.md)
writes them. Then each cable is a line: its A end's ports, `to`, its B end's ports, and what
it is, an assembly by its slug, part number or line, or a plain cable by its type:

```pycon
>>> from ictdesign.cabling.patching import parse
>>> # Two cabinets and the cords between them, as text
>>> xc = parse(
...     """
... cross-connect "Wall cabinets A and B"
... rack A, generic-wall-cabinet-12u
... U11 FP-A1, fiber-enclosure-1u
... U9 FP-A2, fiber-enclosure-1u
... U5 PP-A1, patch-panel-24-1u
... rack B, generic-wall-cabinet-12u
... U11 FP-B1, fiber-enclosure-1u
... U5 PP-B1, patch-panel-24-1u
... FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
... FP-A2 5-6 to FP-B1 5-6, 2 × LC/UPC → 2 × LC/UPC, OM4, 5 m, status planned
... PP-A1 2 to PP-B1 2, cat6a, 5 m, label "Uplink 2"
... """
... )
>>> # Draw it
>>> d = xc.drawing()
```

<!-- output: d as text-cross-connect-post.svg -->
![Two wall cabinets with three cables routed between their ports, drawn from text](../images/text-cross-connect-post.svg)

The cables become a [`connections.Plant`](../../reference/cabling/connections.md), so the
same checks that guard a NetBox import run on the text: a port cabled twice, an LC plug on
an RJ45 port, a duplex cord landed on one port. Each comes back with its line and the end it
is about.

## A splice plan, a run a line

A closure is written the way it is worked: its cables on the A and B sides, then the runs of
splices between them. The plan is the [`SplicePlan`](../../reference/cabling/splices.md)
from [the splice diagrams post](2026-12-07-splice-diagrams.md), so it draws the same sheet:

```pycon
>>> from ictdesign.cabling.splices import splice_diagram
>>> from ictdesign.cabling.splicing import parse
>>> # A splice plan as text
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
>>> # Draw it
>>> d = splice_diagram(plan)
```

<!-- output: d as text-splice-plan-post.svg -->
![The SC-12 splice closure's splice diagram, drawn from eight lines of text](../images/text-splice-plan-post.svg)

Eight lines carry twenty-one splices. A fiber spliced twice, a run of twelve fibers meeting
eight, or a cable written on the wrong side is refused with the words that are wrong and how
to fix them.

## Learn more

- [Write cabling and racks as text](../../howto/text.md#a-cross-connect): every text form,
  these two included.
- [`cabling.patching`](../../reference/cabling/patching.md) and
  [`cabling.splicing`](../../reference/cabling/splicing.md): the reference.
- [Splice diagrams from code](2026-12-07-splice-diagrams.md): the splice plan model and its sheet.
