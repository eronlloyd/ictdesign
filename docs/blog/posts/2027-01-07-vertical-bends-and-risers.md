---
date: 2027-01-07T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: vertical-bends-and-risers
draft: true
description: "Where one tray ends over another, ictdesign puts in a vertical outside bend, a riser and a vertical inside bend, and counts and draws them in 3D."
tags:
  - pathways
  - ifc
---

# Going up: vertical bends and risers

Trays change level all the time: a row tray drops from the spine to the cabinets, a run climbs over a duct. Each change is three pieces on site: a vertical outside bend at the top, a straight section stood upright, and a vertical inside bend at the bottom. In ictdesign you draw the two trays at their heights, and the [assembly framework](2027-01-04-one-bill-of-materials.md) puts in the three pieces, checks them and counts them.

<!-- more -->

## Two levels

An upper ladder at 3.4 m ends where a lower one at 2.4 m starts, and the lower one turns:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # Two trays at different heights
>>> lay = Layout(Floor("TR 4", rect(0, 0, 8000, 5000), ceiling_mm=3600))
>>> lay.pathways += [
...     Pathway(
...         "Upper",
...         ((500, 1000), (5000, 1000)),
...         304.8,
...         product="generic:ladder-12x4",
...         elevation_mm=3400,
...     ),
...     Pathway(
...         "Lower",
...         ((5000, 1000), (7500, 1000), (7500, 4000)),
...         304.8,
...         product="generic:ladder-12x4",
...         elevation_mm=2400,
...     ),
... ]
>>> from ictdesign.pathways.components import check_fittings, components
>>> # The parts that join them
>>> for c in components(lay):
...     if c.kind not in ("segment", "support"):
...         print(f"{c.kind:<21} {c.key}")
bend                  fitting:Lower:v1
riser                 riser:Lower:v0+Upper:v1
vertical-outside-bend fitting:Lower:v0+Upper:v1:top
vertical-inside-bend  fitting:Lower:v0+Upper:v1:bottom
>>> # An empty list: every fitting has room
>>> check_fittings(lay)
[]
```

`check_fittings` is empty, so the 1 m drop leaves room for both bends at their radius. A drop too short for them is reported, with the length it needs.

## Seen in 3D

The [IFC model](../../howto/ifc.md) has each piece with its own shape, and [`ifc.view`](../../reference/ifc/view.md) draws it from any side. From the south, low:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Draw them in 3D
>>> d = model_view(ifc_model(lay), azimuth_deg=10, elevation_deg=15, labels=False)
```

<!-- output: d as vertical-bends-3d.svg -->
![TR 4 in a 3D view from the south: the upper ladder, a vertical outside bend sweeping down, a short upright riser, a vertical inside bend onto the lower ladder, and its horizontal bend at the far end, all hung from trapezes](../images/vertical-bends-3d.svg)

## What it is made of

Each vertical bend is a fitting with a splice kit where it meets its level tray, and the bolts:

```pycon
>>> from ictdesign.parts.assembly import explode
>>> from ictdesign.pathways.assemblies import occurrences
>>> # The bend at the top
>>> top = next(o for o in occurrences(lay) if o.key.endswith(":top"))
>>> top.type.name
'Vertical outside bend 90°, generic:ladder-12x4'
>>> # What comes with it
>>> [o.key.split("/")[1] for o in explode(top)[1:]]
['vertical-outside-bend:1', 'splice-kit:1', 'bolt:1']
```

In the bill of materials the riser is a straight section, and each bend is its own line:

```pycon
>>> from ictdesign.pathways.assemblies import bom
>>> # What to order
>>> for q, unit, slug, name, level in bom(lay, levels=("element",)):
...     print(f"{q:>2g} {slug}")
 5 generic:ladder-12x4-straight
 1 generic:ladder-12x4-bend-90
 1 generic:ladder-12x4-vertical-outside-bend-90
 1 generic:ladder-12x4-vertical-inside-bend-90
```

## Learn more

The references are [`pathways.components`](../../reference/pathways/components.md), which places the fittings, and [`pathways.assemblies`](../../reference/pathways/assemblies.md), which counts them.
