---
date: 2027-01-02T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: one-style-2d-and-3d
draft: true
description: "A style's material gives a color, a transparency and an edge color, so one style file colors the 2D drawings, the 3D model view and the IFC file's surface styles alike."
tags:
  - draw
  - ifc
---

# One style, 2D and 3D

A coordination review looks at the same room three ways: on the plan, in a 3D view, and in the
IFC file the architect loads into their own software. If each is colored by its own code, they
drift: the trays are orange on the plan and gray in the model. A style can carry a `material`
as well as its 2D look, so one style file colors all three.

<!-- more -->

## A review style for the model view

The file below colors the trays orange and shows the cabinets see-through, by the kind of each
element (its style in the model, such as `telecom-carrier` or `cabinet`).
[`ifc.view.model_view`](../../reference/ifc/view.md) takes the sheet:

```pycon
>>> from ictdesign.draw.styles import loads_style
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
>>> # A runway over them
>>> lay.pathways.append(
...     Pathway("Runway", ((500, 1900), (3500, 1900)), elevation_mm=2400, product="generic:runway-12")
... )
>>> # A style file for the review
>>> review = loads_style("""
... [style]
... name = "Pathway review"
... [styles.telecom-carrier]
... stroke = "#dd6b20"
... material = { color = "#f6ad55", edges = "#9c4221" }
... [styles.cabinet]
... material = { color = "#cbd5e0", transparency = 0.7, edges = "#4a5568" }
... """)
>>> # Draw the room in 3D with it
>>> view = model_view(ifc_model(lay), style=review, labels=False)
```

<!-- output: view as one-style-3d.svg -->
![A telecom room in 3D: an orange runway over three see-through gray cabinets](../images/one-style-3d.svg)

## The same file in the IFC file

The IFC writer takes the same sheet. Each styled kind gets an `IfcSurfaceStyle` with the
material's color and transparency, so the architect's model viewer shows the room as the review
does:

```pycon
>>> from ictdesign.ifc.write import to_ifc
>>> # The same style in the IFC file
>>> model = to_ifc(lay, style=review)
>>> # The colors in that file
>>> styles = {s.Name: s.Styles[0] for s in model.by_type("IfcSurfaceStyle")}
>>> # The cabinets are nearly clear
>>> styles["cabinet"].Transparency
0.7
>>> # All the styles it holds
>>> sorted(styles)
['cabinet', 'space', 'support', 'telecom-carrier']
```

A part with no rule in the file keeps the library's own IFC colors, the built-in `ifc` style.
Phases work the same way: the built-in `phases` style grays existing work and shows work to be
removed see-through, on the plan, in the model view and in the file.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#the-same-style-in-3d).
- [`ifc.view`](../../reference/ifc/view.md) and [`ifc.write`](../../reference/ifc/write.md).
- The feature post: [*New feature: style files for drawings and models*](2026-12-19-style-files.md).
- Before this: [*Geometry generators*](2027-01-01-geometry-generators.md).
