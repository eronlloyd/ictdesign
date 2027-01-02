---
date: 2027-01-08T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: tray-parts-you-forget-to-order
draft: true
description: "Hold-down clips, splice bolts, hanger rods by length, beam clamps and waterfall bolts: the small tray parts a takeoff misses, counted from the layout."
tags:
  - pathways
  - parts
---

# The tray parts you forget to order

A tray takeoff from a plan counts the straight sections and the fittings, because those are what the plan shows. The parts that hold them up and join them are not drawn, so they are guessed or forgotten: the hold-down clips on each trapeze, the bolts in each splice, the hanger rods (counted by length, from the ceiling to the tray), the beam clamps, and the bolts on each waterfall. In ictdesign each piece is an [assembly](2027-01-04-one-bill-of-materials.md) of all of them, so the layout counts them.

<!-- more -->

## A data hall

Three rows of cabinets, a 12 in ladder over each row and an 18 in spine:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A hall with three rows
>>> lay = Layout(Floor("Hall 2", rect(0, 0, 16000, 10000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 1600), ("B", 4600), ("C", 7600)):
...     for i in range(8):
...         _ = lay.place(Rack(cab, name=f"{row}{i + 1}"), 2400 + i * 600, y)
>>> # The spine
>>> lay.pathways.append(
...     Pathway(
...         "Spine",
...         ((1200, 600), (14000, 600), (14000, 9400)),
...         457.2,
...         product="generic:ladder-18x4",
...         elevation_mm=2700,
...     )
... )
>>> # A tray over each row
>>> for row, y in (("A", 1600), ("B", 4600), ("C", 7600)):
...     lay.pathways.append(
...         Pathway(
...             f"Row {row}",
...             ((2000, y + 535), (14000, y + 535)),
...             304.8,
...             product="generic:ladder-12x4",
...             elevation_mm=2700,
...         )
...     )
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Draw it
>>> d = pathway_plan(lay)
```

<!-- output: d as tray-parts-hall.svg -->
![Hall 2 in plan with its ladders drawn as installed: the spine, three row trays with a waterfall at the front of each cabinet, the tees and bend, and a trapeze support every few meters](../images/tray-parts-hall.svg)

## What the plan doesn't show

The pieces on the plan:

```pycon
>>> from collections import Counter
>>> from ictdesign.pathways.components import components
>>> # Count the parts
>>> sorted(Counter(c.kind for c in components(lay)).items())
[('bend', 1), ('segment', 20), ('support', 24), ('tee', 3), ('waterfall', 24)]
```

And what holds them up and joins them:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # The small parts to order
>>> for q, unit, slug, name, level in bom(lay, levels=("accessory", "hardware")):
...     print(f"{q:>5.4g} {unit:<4} {name}")
   23 each Splice plate kit (two plates)
15.24 m    Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted
47.58 m    Threaded rod, 3/8 in
   48 each Hold-down clip (tray to support)
  184 each Splice bolt, nut and washer
   48 each Beam clamp, 3/8 in rod
   96 each Hex nut, 3/8 in
   96 each Square washer, 3/8 in
   48 each Waterfall mounting bolt, nut and washer
```

Each trapeze has two rods, so the rod length follows the drop from the ceiling: raise the trays and it shrinks. Each count is a typical value from [`tray_assemblies.toml`](../../reference/data/tray_assemblies.md) or, for the strut, rods and clamps, [`pathways.trapezes`](../../reference/pathways/trapezes.md), with its source, and needs checking against the product a project buys.

## The ones you have to ask for

A plan can't tell whether a run is covered or divided, so a layout counts those parts once you say so. `fitted` names what goes on a pathway, and [`tray_accessories.toml`](../../reference/data/tray_accessories.md) lists what there is, covers among them:

```pycon
>>> from dataclasses import replace
>>> before = {slug: q for q, _, slug, _, _ in bom(lay)}
>>> # A divider down every tray, and a plate over each open end
>>> lay.pathways[:] = [replace(w, fitted=("divider", "blind-end")) for w in lay.pathways]
>>> # What that adds to the list
>>> for q, unit, slug, name, _ in bom(lay):
...     if slug not in before:
...         print(f"{q:>5.4g} {unit:<4} {name}")
17.33 m    Divider, generic:ladder-18x4
 34.4 m    Divider, generic:ladder-12x4
    3 each Divider, reducing horizontal tee, 457 x 457 x 305 mm, generic:ladder-18x4
    1 each Divider, horizontal bend 90°, generic:ladder-18x4
    2 each Blind end, generic:ladder-18x4
    3 each Blind end, generic:ladder-12x4
```

Bonding jumpers depend on the project's grounding design, so they are counted only when you ask, with `bom(lay, bonding=True)`. [`pathways.joints`](../../reference/pathways/joints.md) says where each one goes.

## Learn more

The how-to [Count what a room's trays are made of](../../howto/pathway-assemblies.md) adds floor stands and the schedule, and the reference is [`pathways.assemblies`](../../reference/pathways/assemblies.md). [What a tray fitting is made of](2027-01-05-what-a-tray-fitting-is-made-of.md) explodes one fitting.
