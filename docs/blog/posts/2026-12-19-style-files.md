---
date: 2026-12-19T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: style-files
draft: true
description: "Symbols, style files and renderers in the QGIS manner: one portable TOML file restyles any drawing by its data, and colors 3D model views and IFC files too."
tags:
  - draw
  - ifc
---

# New feature: style files for drawings and models

A drawing's look used to live in the code that made it. A tray was gold because the function that drew it said so, and a review that wanted trays shaded by fill needed a function of its own. [QGIS](https://qgis.org) solved this problem for maps long ago. A layer's look is a style: symbols built from layers, and renderers that pick a symbol from each feature's data. A `.qml` file saves that style and applies it to any layer. With 0.6 the library works the same way, for 2D drawings and 3D models alike.

<!-- more -->

## A look kept apart from the drawing

The code that makes a drawing says *what* each part is: a tray with its fill, a rack with its phase. A style file says *how* it looks. Here three trays carry their fill in their data, and the built-in `tray-fill` style shades them by it:

```pycon
>>> from ictdesign.draw import Drawing, Meta, Polyline
>>> from ictdesign.draw.styles import apply_style, builtin_style
>>> # Three trays with their fill
>>> d = Drawing(view=(0, 0, 90, 40), stroke=0.6)
>>> for i, fill in enumerate((22, 44, 61)):
...     d = d.add(
...         Polyline(
...             ((5, 8 + 12 * i), (85, 8 + 12 * i)), meta=Meta.of(f"T-{i + 1}", "tray", fill_pct=fill)
...         )
...     )
>>> # Color them with a style that comes with the library
>>> review = apply_style(d, builtin_style("tray-fill"))
```

<!-- output: review as style-files-fill.svg -->
![Three trays shaded by fill: green under 40 percent, amber from 40 to 50, red and dashed over 50](../images/style-files-fill.svg)

The file is plain TOML, so it can be saved, reviewed in a pull request and shared. It holds four kinds of renderer: single, categorized, graduated and rule-based. Their conditions are written in a small expression language, `fill_pct >= 50 and kind = 'tray'`, which is parsed and never run as Python.

## Symbols built from layers

A style's symbol is a stack of layers:

- Lines, with markers, hashes and arrows along them.
- Fills of patterns, gradients and shapeburst bands.
- Generators that make new geometry, such as a rack's clearance zone or a dot on every bend.
- Effects: drop shadows and glows.

Labels get halos, backgrounds and shadows. A placement engine sets labels clear of each other and of the drawing, with a leader to any label it has to move. Every output draws them: SVG, PDF, PNG and DXF.

## The same file in 3D

A style can carry a material too: a color, a transparency and an edge color. One file then colors the 2D drawings, the 3D model view and the IFC file's surface styles. The built-in `phases` style grays existing work and shows work to be removed see-through:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.draw.styles import builtin_style
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.rackbuild import parse
>>> # A small telecom room
>>> lay = Layout(Floor("TR 1", rect(0, 0, 4000, 3000), ceiling_mm=3000))
>>> # Three cabinets
>>> _ = lay.row(
...     [parse(f"rack A0{i}, generic-cabinet-42u-600x1070") for i in (1, 2, 3)],
...     (1200, 1000),
...     facing="south",
... )
>>> # One in use, one planned and one to be removed
>>> lay.racks[:] = [
...     replace(p, status=s) for p, s in zip(lay.racks, ("active", "planned", "deprecated"))
... ]
>>> # A runway above them
>>> lay.pathways.append(
...     Pathway("Runway", ((500, 1900), (3500, 1900)), elevation_mm=2400, product="generic:runway-12")
... )
>>> # Draw the room, colored by status
>>> d = model_view(ifc_model(lay), style=builtin_style("phases"), labels=False)
```

<!-- output: d as style-files-phases-3d.svg -->
![Three cabinets under a runway in 3D: an existing one light gray, a new one dark, and one to be removed see-through](../images/style-files-phases-3d.svg)

The library's own looks are style files now too. The Revit-like tray look (`pathway_plan(look="revit")`) and the IFC model colors come from built-in files, with their output unchanged. Others make a drawing monochrome or its status colors colorblind-safe.

## Learn more

- [Style drawings and models with style files](../../howto/style-files.md): every layer, renderer and built-in style, with its output.
- [`draw.symbols`](../../reference/draw/symbols.md), [`draw.styles`](../../reference/draw/styles.md), [`draw.expressions`](../../reference/draw/expressions.md) and [`draw.labels`](../../reference/draw/labels.md) in the reference.
- [`ifc.view`](../../reference/ifc/view.md) and the [IFC guide](../../howto/ifc.md) for models.
