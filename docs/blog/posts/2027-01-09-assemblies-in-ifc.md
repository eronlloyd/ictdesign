---
date: 2027-01-09T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: assemblies-in-ifc
draft: true
description: "In IFC each tray piece is written once as a type and placed as occurrences, with its splice kits and clips aggregated under it and its bolts counted."
tags:
  - ifc
  - pathways
---

# Assemblies in IFC: types, occurrences and aggregation

A BIM model of a tray system is only useful to the people who buy and install it if it says what each piece is made of. IFC has the words for it: a **type** written once and shared by every piece of that kind, and **aggregation**, which makes smaller parts part of a bigger one. In ictdesign the [assembly framework](2027-01-04-one-bill-of-materials.md) writes both.

<!-- more -->

## The room

A 12 in ladder along one wall of a telecom room turns down the next:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A room with a ladder tray
>>> lay = Layout(Floor("TR 1", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(
...     Pathway(
...         "Ladder",
...         ((500, 500), (5500, 500), (5500, 3500)),
...         product="generic:ladder-12x4",
...         elevation_mm=2400,
...     )
... )
>>> from ictdesign.ifc import to_ifc
>>> # Turn it into an IFC file
>>> f = to_ifc(lay)
```

`to_ifc` gives an `ifcopenshell` file, so any IFC tool can read what it holds.

## Types, written once

Each kind of piece is one type, and every piece of that kind points at it:

```pycon
>>> # Each type of part, and how many there are
>>> for t in f.by_type("IfcTypeObject"):
...     if t.is_a("IfcCableCarrierSegmentType") or t.is_a("IfcCableCarrierFittingType"):
...         print(t.is_a(), t.Name, len(t.Types[0].RelatedObjects) if t.Types else 0)
IfcCableCarrierFittingType generic:ladder-12x4 bend 1
IfcCableCarrierSegmentType generic:ladder-12x4 cableladdersegment 3
```

## Parts under each piece

A piece's accessories, such as its splice kits and hold-down clips, are `IfcDiscreteAccessory` parts aggregated under it, at its placement:

```pycon
>>> # One bend
>>> bend = next(e for e in f.by_type("IfcCableCarrierFitting"))
>>> bend.Name
'Bend, Ladder'
>>> # The parts it comes with
>>> [p.Name for r in bend.IsDecomposedBy for p in r.RelatedObjects]
['Splice plate kit (two plates)', 'Splice plate kit (two plates)']
```

Hardware, such as bolts, is counted on the piece rather than placed, in the `ICT_Hardware` property set, and the assembly type is named in `ICT_Assembly`:

```pycon
>>> import ifcopenshell.util.element as ue
>>> # The facts it carries
>>> props = ue.get_psets(bend)
>>> # The type it is, and the number of bolts
>>> props["ICT_Assembly"]["AssemblyType"], props["ICT_Hardware"]["generic:splice-bolt"]
('generic:ladder-12x4-bend-90-assembly', 16)
```

## Seen in 3D

[`ifc.view`](../../reference/ifc/view.md) draws the model as a viewer shows it, each piece with its own shape:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> # Draw the model
>>> d = model_view(ifc_model(lay), labels=False)
```

<!-- output: d as assemblies-ifc-3d.svg -->
![TR 1 in a 3D view: a ladder tray along the north wall turning south down the east wall, on trapezes hung from the ceiling by threaded rods](../images/assemblies-ifc-3d.svg)

## Learn more

The how-to [Model a telecom room in IFC](../../howto/ifc.md) covers the rest of the model, and the references are [`ifc.model`](../../reference/ifc/model.md) and [`pathways.assemblies`](../../reference/pathways/assemblies.md). [Going up: vertical bends and risers](2027-01-07-vertical-bends-and-risers.md) shows vertical fittings in 3D.
