---
date: 2027-01-05T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: what-a-tray-fitting-is-made-of
draft: true
description: "A horizontal tray bend is a bend, a splice kit on each arm and their bolts: explode it, draw it in detail and count it with the rest of the run."
tags:
  - pathways
  - parts
---

# What a tray fitting is made of

On a plan, a tray bend is one symbol. On site it is a bend, a splice kit on each arm where it meets the straight sections, a bag of bolts, and the supports that have to be close to it. A bill of materials that counts only the symbol leaves the installer short. In ictdesign a fitting is an [assembly](2027-01-04-one-bill-of-materials.md) of its parts, so every one of them is counted.

<!-- more -->

## The run

An 18 in ladder runs along a wall, turns, and has a branch off it:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A room with a tray and a branch
>>> lay = Layout(Floor("TR 2", rect(0, 0, 9000, 6000), ceiling_mm=3200))
>>> lay.pathways += [
...     Pathway(
...         "Main",
...         ((600, 800), (8200, 800), (8200, 5400)),
...         457.2,
...         product="generic:ladder-18x4",
...         elevation_mm=2600,
...     ),
...     Pathway(
...         "Branch",
...         ((4000, 800), (4000, 4800)),
...         457.2,
...         product="generic:ladder-18x4",
...         elevation_mm=2600,
...     ),
... ]
>>> from ictdesign.pathways.detail import pathway_plan
>>> # Draw it
>>> d = pathway_plan(lay)
```

<!-- output: d as tray-fitting-plan.svg -->
![TR 2 in plan: an 18 in ladder along the north wall turning south down the east wall, with a branch south from the middle, drawn with rungs, splices, supports and each bend's radius](../images/tray-fitting-plan.svg)

## Explode a fitting

`explode` gives a piece and every part under it, each keyed under the piece:

```pycon
>>> from ictdesign.parts.assembly import explode
>>> from ictdesign.pathways.assemblies import occurrences
>>> # Every part, by its name
>>> pieces = {o.key: o for o in occurrences(lay)}
>>> # The bend
>>> bend = pieces["fitting:Main:v1"]
>>> bend.type.name
'Horizontal bend 90°, generic:ladder-18x4'
>>> # What comes with it
>>> for o in explode(bend)[1:]:
...     print(f"{o.key:<34} {o.quantity:>3g}  {o.type.name}")
fitting:Main:v1/bend:1               1  Horizontal bend 90°, generic:ladder-18x4
fitting:Main:v1/splice-kit:1         1  Splice plate kit (two plates)
fitting:Main:v1/splice-kit:2         1  Splice plate kit (two plates)
fitting:Main:v1/bolt:1              16  Splice bolt, nut and washer
```

A tee is the same, with a splice kit on each of its three arms:

```pycon
>>> # The tee
>>> tee = pieces["fitting:Branch:v0+Main:r1"]
>>> # It takes three splice kits
>>> tee.type.name, len([o for o in explode(tee) if "splice-kit" in o.key])
('Horizontal tee, generic:ladder-18x4', 3)
```

## Supports near the fittings

A fitting needs a support close to it, within 2 ft by common practice, on each arm. [`check_supports`](../../reference/pathways/components.md) says where one is missing, and the supports the library places already keep to it:

```pycon
>>> from ictdesign.pathways.components import check_supports, components
>>> # All the parts again
>>> parts = components(lay)
>>> # An empty list: enough supports
>>> check_supports(lay, parts)
[]
>>> # How many supports
>>> sum(1 for c in parts if c.kind == "support")
8
```

## Count it

The fittings' parts join the run's in one list. Only the pieces and accessories are shown here:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # What to order
>>> for q, unit, slug, name, level in bom(lay, levels=("element", "accessory")):
...     print(f"{q:>5.4g} {unit:<4} {slug}")
    5 each generic:ladder-18x4-straight
    1 each generic:ladder-18x4-tee
    1 each generic:ladder-18x4-bend-90
 5.69 m    generic:strut-41x41-12ga-slotted
11.06 m    generic:rod-3-8
   16 each generic:hold-down-clip
    6 each generic:splice-plate-kit
```

## Learn more

[Count what a room's trays are made of](../../howto/pathway-assemblies.md) goes further, with stands and the schedule. The references are [`pathways.assemblies`](../../reference/pathways/assemblies.md) and [`pathways.detail`](../../reference/pathways/detail.md).
