---
date: 2026-12-13T18:00:00
authors:
  - eronlloyd
categories:
  - Announcements
slug: introducing-ictdesign
description: "An open-source Python library for ICT design: describe pathways, cabling, optical links and data halls once, then calculate, check, draw and send them to NetBox."
card: ../../howto/images/data-hall.svg
tags:
  - pathways
  - cabling
  - network
  - spaces
  - draw
---

# Introducing `ictdesign`: ICT design as code you can test

Today I'm sharing `ictdesign`, an open-source Python library for ICT design engineering: the
pathways, cabling, optical links, racks, data halls and networks that every building and data
center depends on. You describe a design once, in metric units, and the library calculates
it, checks it against the published standards with a source cited for every value, draws it,
and hands it to NetBox.

<!-- more -->

!!! info "Update, December 26, 2026"

    Two things have changed since this post. The MCP server and the single `Problem` type,
    listed under [What's next](#whats-next), shipped in 0.5.3: see
    [the MCP server post](2026-12-17-mcp-server.md) and the
    [how-to guide](../../howto/mcp-server.md). Since
    [0.6.1](2026-12-26-0-6-1-python-3-12-ai-racks.md) the library runs on Python 3.12 and later.

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, and
    every drawing under a block is the drawing that block makes. Install the library with
    `pip install ictdesign`; it needs Python 3.12 or later.

## Why it exists

Most ICT design still happens in spreadsheets, PDFs of standards and hand-drafted CAD. A fill
calculation lives in one workbook, a loss budget in another, and the drawings are redrawn by
hand whenever the design changes. Nothing checks that they agree, and few of the numbers say
where they came from. The article [*ICT design as code*](2026-12-13-infrastructure-as-code.md)
makes the longer case.

`ictdesign` takes a different approach. From one description of a design, the library:

- **calculates** it: conduit and tray fill, pulling tension, optical loss and power budgets,
  PoE, fiber counts for GPU clusters;
- **checks** it against the published standards, with a source cited for every reference
  value in plain TOML files;
- **draws** it as SVG, PDF, DXF or PNG, from rack elevations and splice diagrams to full
  construction-document sheet sets;
- **hands it off** to NetBox, to JSON files with published schemas, and to the `ictutils`
  command line for CI pipelines.

The core has no runtime dependencies, so the same code runs in a notebook, a pipeline or
behind a website, and it's released under the Apache 2.0 license.

## A first look

The smallest example is a conduit fill check with
[`pathways.conduit`](../../reference/pathways/conduit.md): twelve Category 6A cables and three
of 7.1 mm in a 53 mm (trade size 2) EMT conduit.

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import conduit
>>> # Twelve Cat 6A cables, and three of your own size
>>> cables = [CableLine.of("cat6a", 12), CableLine.custom(7.1, 3)]
>>> # Do they fit this conduit?
>>> result = conduit.calculate("emt", 53, cables)
>>> f"{result.fill_pct:.1f}% of {result.limit_pct:.0f}% allowed"
'30.8% of 40% allowed'
```

A cable assembly can be written the way you'd say it, and
[`cabling.build`](../../reference/cabling/build.md) gives back its part number and its NetBox
cable profile:

```pycon
>>> from ictdesign.cabling.build import parse
>>> # A cable in one line of text
>>> fanout = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> # Its part number
>>> fanout.part_number
'MPO8AM-8LCU-OS2-5M-A-L0.5'
>>> # Its layout: one plug to eight
>>> fanout.profile.slug
'breakout-1c8p-8c1p'
```

At the other end of the scale, [`network.rail`](../../reference/network/rail.md) models the
network fabric of a 127-node NVIDIA DGX B200 SuperPOD, tested against the switch and cable
counts NVIDIA publishes:

```pycon
>>> from ictdesign.network.rail import fabric_counts, superpod
>>> # Count what a 127-server network needs
>>> c = fabric_counts(superpod("dgx-b200", nodes=127))
>>> # Leaves, spines, links, and fibers in use and pulled
>>> c.leaves, c.spines, c.node_links, c.lit_fibers, c.strands
(32, 16, 1020, 16352, 24528)
```

## Graphical results

A rack is a typed object that checks itself and saves to JSON. Here is cabinet AD02 with a
24-port patch panel at the top, checked with
[`spaces.racks`](../../reference/spaces/racks.md) and drawn with its ports:

```pycon
>>> from ictdesign.spaces.racks import Device, Rack, device_type, elevation, rack_report, rack_type
>>> # A rack with one panel
>>> rack = Rack(
...     rack_type("generic-cabinet-42u-600x1070"),
...     [Device(device_type("patch-panel-24-1u"), 42, name="PP-A")],
...     name="AD02",
... )
>>> # It passes every check
>>> rack_report(rack).passes
True
>>> # Ready to save
>>> rack.to_dict()["format"]
'ictdesign.rack'
>>> # Draw it
>>> d = elevation(rack, ports=True)
```

<!-- output: d as introducing-rack-elevation.svg -->
![Front and rear elevations of cabinet AD02, a 42U cabinet 600 mm wide and 1070 mm deep, with the 24-port patch panel PP-A at U42 drawn with its ports](../images/introducing-rack-elevation.svg)

The same drawing model scales up to whole sets: the
[23-sheet Division 27 set for an H100 scalable unit](2026-12-10-h100-su-drawing-set.md) is
drawn from Python, title blocks and revisions included.

## What's in it today

`ictdesign` has had eleven releases since 2026-12-05, renamed from `ictdesigntools` in
[0.5](2026-12-12-0-5-ictdesign.md). It covers:

- **Pathways:** conduit and tray fill, pulling tension, duct banks and microtrenches.
- **Structured cabling:** assemblies, channels and loss budgets, TIA-568.3 polarity, TIA-606
  identifiers, TIA-598 colors, splice plans, cross-connects and catalogs.
- **Optical links:** loss and power budgets, dispersion, OSNR, DWDM and CWDM grids, ROADM
  paths, transceivers, and OTDR trace files read, written and accepted against the design
  ([0.5.1](2026-12-13-0-5-1-traces-power-sheets.md)).
- **Copper and power:** twisted-pair and coaxial media, PoE budgets, branch circuits, −48 V
  DC plants, batteries and rack-scale UPS.
- **Racks, rooms and data halls:** space, weight, power and airflow checks, clearances, floor
  plans and halls in height, cable routes and a round trip to NetBox.
- **Networks:** subnets, GPON split plans, leaf-spine and rail-optimized GPU fabrics.
- **Drawings and documents:** sheets with title blocks, schematics,
  [reference sheets](../../resources/reference-sheets.md) and charts; 0.5.2 adds every common fiber connector and the pluggable form factors from SFP to
  OSFP-XD ([0.5.2](2026-12-13-0-5-2-connectors-and-form-factors.md)).

## Press kit

For writers and anyone sharing the project, the press kit has the overview, a one-page
product sheet and a feature catalog with the code behind each drawing:

- [Overview][press-overview] (PDF): purpose, features and roadmap
- [Product sheet][press-product-sheet] (PDF): one page
- [Feature catalog][press-feature-catalog] (PDF): each feature with its code and drawing

## What's next

The next steps make the library a verifier for designs proposed by people and AI agents
alike: one `Problem` type across every check, and an MCP server so an assistant can design
with the library's checks as its guardrails (#128, #58). The order is open for discussion on
the [roadmap](../../roadmap.md) and in
[its issue](https://github.com/eronlloyd/ictdesign/issues/149).

I'd especially like to hear from RCDDs, data center and AI infrastructure engineers, and
anyone who keeps their designs in NetBox. Which calculation or drawing costs you the most
time today? [Open an issue](https://github.com/eronlloyd/ictdesign/issues) and it may shape
the next release.

## Learn more

- [Installation](../../intro/install.md) and the [tutorial](../../intro/tutorial01.md)
- [The API reference](../../reference/index.md), one page per module
- [*ICT design as code: why the physical layer needs it*](2026-12-13-infrastructure-as-code.md)
- [The 0.5 milestone post](2026-12-12-0-5-ictdesign.md)

<!-- Press kit links: point these at the reviewed files. -->
[press-overview]: ../../press/ictdesign-overview.pdf
[press-product-sheet]: ../../press/ictdesign-product-sheet.pdf
[press-feature-catalog]: ../../press/ictdesign-feature-catalog.pdf
