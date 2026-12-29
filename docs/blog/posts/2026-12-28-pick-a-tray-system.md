---
date: 2026-12-28T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: pick-a-tray-system
draft: true
description: "A pathway system's straight runs are a Python sequence: index, slice, key, where and on pick them, and picks combine as sets with |, & and -."
tags:
  - pathways
  - spaces
  - draw
---

# Pick a tray system like a Python list

In Revit, you select cable tray by clicking it, or with a filter you build in a dialog. A review comment such as "every row tray longer than 9 m, but not the spine" means a lot of clicking. In ictdesign a [pathway system](../../howto/pathway-systems.md) is a Python sequence of its straight runs, so you pick parts of it the way you pick items of a list. Picks combine as sets, so the comment above is one line of code.

<!-- more -->

## A hall and its system

Three rows of cabinets, a 12 in ladder over each row and an 18 in spine that the rows join:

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
>>> from ictdesign.pathways import systems as ps
>>> # Everything joined to the spine is one system
>>> t1 = ps.create(lay, "T-1", connected_to="Spine")
>>> # Its trays, and how many pieces it has
>>> t1.pathway_names, len(t1)
(('Spine', 'Row A', 'Row B', 'Row C'), 5)
```

`create` with `connected_to` takes every pathway joined to the spine. The system has five **sections**: one for each straight run of its pathways, vertex to vertex, member by member, in drawing order. Each is keyed as drawings, IFC and NetBox key it:

```pycon
>>> # Each piece and its length, in mm
>>> [(s.key, round(s.length_mm)) for s in t1]
[('pathway:Spine:1', 12800), ('pathway:Spine:2', 8800), ('pathway:Row A:1', 12000), ('pathway:Row B:1', 12000), ('pathway:Row C:1', 12000)]
```

## Index, slice, key

A pick works as it does on a list. A slice gives a `Selection`, and a key picks a section by name:

```pycon
>>> # Pick pieces like items in a list
>>> t1[0].key, t1[-1].key
('pathway:Spine:1', 'pathway:Row C:1')
>>> # or a few in a row
>>> [s.key for s in t1[1:3]]
['pathway:Spine:2', 'pathway:Row A:1']
>>> # or one by name
>>> t1["pathway:Row B:1"].length_mm
12000.0
```

## Conditions: where and on

`where` takes a condition on a section's fields, written as a style file writes one, and `on` takes the sections of named pathways:

```pycon
>>> # or by a rule
>>> [s.key for s in t1.where("length_mm > 9000")]
['pathway:Spine:1', 'pathway:Row A:1', 'pathway:Row B:1', 'pathway:Row C:1']
>>> # or by tray
>>> [s.key for s in t1.on("Spine")]
['pathway:Spine:1', 'pathway:Spine:2']
```

## Sets: |, & and -

Picks combine as sets do, and keep the system's order. "Every row tray longer than 9 m, but not the spine" becomes:

```pycon
>>> # Take some away
>>> rows = t1.where("length_mm > 9000") - t1.on("Spine")
>>> [s.key for s in rows]
['pathway:Row A:1', 'pathway:Row B:1', 'pathway:Row C:1']
>>> # Put some together
>>> pick = t1.on("Spine") | t1["pathway:Row B:1"]
>>> # Or keep what two picks share
>>> [s.key for s in pick], [s.key for s in pick & t1.where("length_mm < 10000")]
(['pathway:Spine:1', 'pathway:Spine:2', 'pathway:Row B:1'], ['pathway:Spine:2'])
```

A pick can be drawn too. `style_sheet` highlights it over the floor plan:

```pycon
>>> from ictdesign.draw import Style
>>> from ictdesign.draw.styles import apply_style
>>> # A color for the pick
>>> red = Style(fill="#ffc9c9", stroke="#e03131", width=40, opacity=0.8)
>>> # Draw it
>>> d = apply_style(floor_plan(lay), ps.style_sheet(lay, highlight={"pick": (pick, red)}))
```

<!-- output: d as pick-a-tray-system.svg -->
![Hall 2 in plan: the spine along the north wall and down the east side, and Row B across the middle, highlighted red; Rows A and C as drawn by default](../images/pick-a-tray-system.svg)

## Learn more

Every pick can be moved, raised, rotated, mirrored, offset, resized, copied or deleted, and the neighbors follow; later posts in this series show how. The how-to [Work with a pathway system](../../howto/pathway-systems.md) covers all of it on one page, and the reference is [`pathways.systems`](../../reference/pathways/systems.md).
