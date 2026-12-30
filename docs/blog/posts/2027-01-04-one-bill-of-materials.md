---
date: 2027-01-04T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: one-bill-of-materials
draft: true
description: "A patch cord, a tray run and a trapeze are all types made of parts, placed as occurrences, so one function counts them all in one bill of materials."
tags:
  - parts
  - cabling
  - pathways
---

# One bill of materials for everything

A design is bought as a list of parts: plugs and cable for the cords, straight sections and fittings for the trays, strut, rods and nuts for the trapezes that hold them. Each discipline usually keeps its own list, and a missed line shows up as a site visit. In ictdesign every one of them has the same shape, so one function counts them all. It is the core of the [assembly framework](https://github.com/eronlloyd/ictdesign/issues/519), in [`parts.assembly`](../../reference/parts/assembly.md).

<!-- more -->

## Types, parts and occurrences

The framework uses three words, named as IFC names them:

- a **part type** is one thing that is bought or counted, such as a splice kit, with its level (an element that is drawn, an accessory placed on it, or hardware that is only counted) and its unit (each, or meters);
- an **assembly type** is a type made of parts, each with a quantity and a role;
- an **occurrence** is a type placed in a design, under a key.

A patch cord is an assembly type too. Its parts are two plugs and a length of cable:

```pycon
>>> from ictdesign.cabling.build import parse
>>> from ictdesign.parts.assembly import Occurrence, explode
>>> # A cord in one line of text
>>> cord = parse("LC/UPC → LC/UPC, OS2, 3 m")
>>> cord.name
'LC/UPC–LC/UPC cord, OS2, 3 m'
>>> # What it is made of
>>> for o in explode(Occurrence("cord:A1-B1", cord)):
...     print(o.key, o.quantity)
cord:A1-B1 1
cord:A1-B1/plug:1 1
cord:A1-B1/plug:2 1
cord:A1-B1/cable:1 3
```

## A tray run is the same shape

[`pathways.assemblies`](../../reference/pathways/assemblies.md) gives an occurrence for each piece that [`pathways.components`](../../reference/pathways/components.md) cuts a pathway into: each straight section, fitting and support. Here is a 12 in ladder along one wall of a telecom room that turns down the next:

```pycon
>>> from ictdesign.pathways.assemblies import occurrences
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A room with a tray
>>> lay = Layout(Floor("TR 1", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(
...     Pathway(
...         "Ladder",
...         ((500, 500), (5500, 500), (5500, 3500)),
...         product="generic:ladder-12x4",
...         elevation_mm=2400,
...     )
... )
>>> # Everything the tray needs
>>> trays = occurrences(lay)
>>> # The kinds of parts
>>> sorted({o.type.kind for o in trays})
['bend', 'segment', 'support']
```

## One count

`bom` takes any occurrences, cords and trays together. It counts the parts at the bottom of each one, elements first, then accessories, then hardware:

```pycon
>>> from ictdesign.parts.assembly import bom
>>> # Two cords
>>> cords = [Occurrence(f"cord:{n}", cord) for n in ("A1-B1", "A2-B2")]
>>> # Cords and tray in one list
>>> for q, unit, slug, name, level in bom(cords + trays):
...     print(f"{q:>5.4g} {unit:<4} {slug:<32} {level}")
    6 m    generic:cable-smf-os2            element
    3 each generic:ladder-12x4-straight     element
    1 each generic:ladder-12x4-bend-90      element
    4 each generic:plug-lc-upc              accessory
    3 each generic:splice-plate-kit         accessory
2.794 m    generic:strut-41x41-12ga-slotted accessory
6.913 m    generic:rod-3-8                  accessory
   10 each generic:hold-down-clip           accessory
   24 each generic:splice-bolt              hardware
   10 each generic:beam-clamp-3-8           hardware
   20 each generic:hex-nut-3-8              hardware
   20 each generic:square-washer-3-8        hardware
```

The two cords add 6 m of cable and four plugs to the tray parts. Each tray count is a typical value from [`tray_assemblies.toml`](../../reference/data/tray_assemblies.md) that needs checking against the product a project buys.

The same list, drawn as a schedule for a sheet:

```pycon
>>> from ictdesign.pathways.assemblies import bom_drawing
>>> # Draw the list
>>> d = bom_drawing(lay, title="TR 1 pathway bill of materials")
```

<!-- output: d as one-bill-of-materials.svg -->
![The TR 1 pathway bill of materials as a schedule: pathway pieces, accessories and hardware, each under a heading, with a note that the counts need validation](../images/one-bill-of-materials.svg)

## Learn more

The how-to [Count what a room's trays are made of](../../howto/pathway-assemblies.md) walks through a room, and the references are [`parts.assembly`](../../reference/parts/assembly.md) and [`pathways.assemblies`](../../reference/pathways/assemblies.md). Cable assemblies came first, in [Cable assemblies in one line of text](2026-12-12-assembly-lines.md).
