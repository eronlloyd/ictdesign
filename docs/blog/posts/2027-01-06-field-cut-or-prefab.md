---
date: 2027-01-06T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: field-cut-or-prefab
draft: true
description: "A wire basket turn can be cut from a straight section in the field or bought as a radius kit: the same layout gives both bills of materials."
tags:
  - pathways
  - parts
---

# Field-cut or prefab: two ways to turn a wire basket tray

Wire basket tray is usually turned in the field: the installer cuts wires out of a straight section, bends it round and closes it with bolted clamps. Some projects buy prefabricated radius kits instead, which are faster to fit and keep a known bend radius. Each way uses different parts, and the choice changes the order. In ictdesign the same layout gives both lists, because each turn is an [assembly](2027-01-04-one-bill-of-materials.md) with two alternative types.

<!-- more -->

## The room

A 12 in wire basket along one wall turns down the next, with a branch off it:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A room with a basket tray
>>> lay = Layout(Floor("TR 3", rect(0, 0, 8000, 6000), ceiling_mm=3000))
>>> lay.pathways += [
...     Pathway(
...         "Basket",
...         ((500, 500), (7500, 500), (7500, 5500)),
...         product="generic:basket-12x4",
...         elevation_mm=2400,
...     ),
...     Pathway(
...         "Branch", ((3000, 500), (3000, 4000)), product="generic:basket-12x4", elevation_mm=2400
...     ),
... ]
```

## Cut in the field

By default a basket turn is made in the field. The bend uses up a straight section of its own, six bend kits close it (a 24 in tray takes eleven), and splice kits join it to the runs:

```pycon
>>> from ictdesign.parts.assembly import explode
>>> from ictdesign.pathways.assemblies import occurrences
>>> # The bend, cut from straight tray on site
>>> bend = next(o for o in occurrences(lay) if o.key == "fitting:Basket:v1")
>>> bend.type.name
'Horizontal bend 90°, generic:basket-12x4, made in the field'
>>> # What it takes
>>> for o in explode(bend)[1:3]:
...     print(o.quantity, o.type.slug)
1 generic:basket-12x4-straight
6 generic:basket-field-bend-kit
>>> # Splice kits, all counted
>>> sum(o.quantity for o in explode(bend) if "splice-kit" in o.key)
8
```

## Bought as a radius kit

`field_turns=()` makes no turn in the field, so a basket turn is a prefabricated radius kit, joined with the same splice kits:

```pycon
>>> # The same bend from a ready-made kit
>>> kit = next(o for o in occurrences(lay, field_turns=()) if o.key == "fitting:Basket:v1")
>>> kit.type.name
'Horizontal bend 90°, generic:basket-12x4'
>>> # What that takes
>>> for o in explode(kit)[1:2]:
...     print(o.quantity, o.type.slug)
1 generic:basket-radius-kit
>>> sum(o.quantity for o in explode(kit) if "splice-kit" in o.key)
8
```

## Side by side

The two lists differ in the straight sections, the bend kits and the radius kits:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # Order lists for both ways
>>> field = {slug: q for q, unit, slug, name, level in bom(lay)}
>>> prefab = {slug: q for q, unit, slug, name, level in bom(lay, field_turns=())}
>>> # Only the lines that differ: cut on site, then ready-made
>>> for slug in sorted(field.keys() | prefab.keys()):
...     if field.get(slug) != prefab.get(slug):
...         print(f"{slug:<32} {field.get(slug, 0):>4g} {prefab.get(slug, 0):>4g}")
generic:basket-12x4-straight        9    7
generic:basket-field-bend-kit      10    0
generic:basket-radius-kit           0    2
```

Each list can go on a sheet as a schedule:

```pycon
>>> from ictdesign.pathways.assemblies import bom_drawing
>>> # Draw the first list
>>> d = bom_drawing(lay, title="TR 3, turns cut in the field")
```

<!-- output: d as field-cut-bom.svg -->
![The TR 3 bill of materials with the turns cut in the field: straight sections, splice kits, bend kits and the support parts](../images/field-cut-bom.svg)

```pycon
>>> # and the second
>>> d = bom_drawing(lay, field_turns=(), title="TR 3, turns from radius kits")
```

<!-- output: d as prefab-bom.svg -->
![The TR 3 bill of materials with prefabricated radius kits: fewer straight sections, radius kits instead of bend kits](../images/prefab-bom.svg)

The counts are typical values from [`tray_assemblies.toml`](../../reference/data/tray_assemblies.md) and need checking against the product a project buys.

## Learn more

[Count what a room's trays are made of](../../howto/pathway-assemblies.md) uses the same room, and the reference is [`pathways.assemblies`](../../reference/pathways/assemblies.md). [What a tray fitting is made of](2027-01-05-what-a-tray-fitting-is-made-of.md) explodes a ladder fitting.
