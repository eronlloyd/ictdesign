---
date: 2027-01-03T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: a-revit-look-as-a-file
draft: true
description: "The library's built-in styles are style files too: how the Revit-like tray look moved out of the drawing code into a file, with the output kept byte for byte."
tags:
  - draw
  - pathways
---

# A Revit look, as a file

Teams that coordinate in Revit expect cable trays to look the way Revit's default tray types
draw them in plan: thin black lines on white, a ladder's rails as double lines with its rungs,
a wire basket as its mesh. The library has offered that look since tray detailing landed, as
`pathway_plan(look="revit")`. It used to be code: a function that knew every style name and
set each one. With the style engine it became a file, `revit`, one of the built-in styles, and
the drawings it makes didn't change by a single byte.

<!-- more -->

## Two looks for one plan

A small hall with a ladder tray and a wire basket, drawn in the library's own look, where each
carrier takes its material's color:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A small hall with a row of cabinets
>>> lay = Layout(Floor("Hall 2", rect(0, 0, 9000, 5000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for i in range(6):
...     _ = lay.place(Rack(cab, name=f"A{i + 1}"), 1800 + i * 600, 1330)
>>> # Two trays
>>> lay.pathways += [
...     Pathway(
...         "Row A", ((1200, 1865), (6000, 1865), (6000, 4000)), 609.6, product="generic:ladder-24x4"
...     ),
...     Pathway("Spine", ((6000, 4000), (8400, 4000)), 457.2, product="generic:basket-18x4"),
... ]
>>> # Draw them as they look
>>> material = pathway_plan(lay, title="Hall 2: material look")
```

<!-- output: material as revit-material.svg -->
![A small hall's ladder tray and wire basket drawn in their materials' colors, with supports and waterfalls over the cabinets](../images/revit-material.svg)

And the same plan in the `revit` look:

```pycon
>>> # Draw them as Revit would
>>> revit = pathway_plan(lay, look="revit", title="Hall 2: Revit look")
```

<!-- output: revit as revit-look.svg -->
![The same hall's trays in thin black lines: the ladder with double-line rails and rungs, the wire basket as its mesh](../images/revit-look.svg)

## What the file holds

`look="revit"` now loads `data/styles/revit.toml` and applies it. The file restyles the plan's
styles by name, with patterns: `[styles."rail-*"]` covers the rails of every tray material at
once, so the file works on any drawing that names its styles the same way, not only the ones
`pathway_plan` makes. Its `merge = "replace"` makes each style take the place of the drawing's
whole, rather than lay over it:

```pycon
>>> from ictdesign.draw.styles import builtin_style, builtin_styles
>>> # The styles that come with the library
>>> builtin_styles()
('colorblind', 'fill-labels', 'ifc', 'monochrome', 'phases', 'plan-labels', 'revit', 'tray-fill')
>>> # Open one of them
>>> sheet = builtin_style("revit")
>>> sheet.name, sheet.merge
('Revit-like cable trays', 'replace')
```

The IFC colors went the same way, into the built-in `ifc` style. Moving each look into a file
was checked against the drawings it made before: the SVG and IFC output stayed byte for byte
the same. A team with its own standard can copy the file, change it and pass it on, as in
[*Styles you can share*](2026-12-26-styles-you-can-share.md).

The look follows what Revit's default tray types show in plan; no file of Revit's is
reproduced.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#built-in-styles).
- [*Route cables through a data hall's trays*](../../howto/tray-routing.md): pathway plans and
  their looks.
- [`draw.styles`](../../reference/draw/styles.md) and
  [`pathways.detail`](../../reference/pathways/detail.md).
- Before this: [*One style, 2D and 3D*](2027-01-02-one-style-2d-and-3d.md).
