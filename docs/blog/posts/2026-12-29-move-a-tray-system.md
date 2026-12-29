---
date: 2026-12-29T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: move-a-tray-system
draft: true
description: "Move, offset and raise any pick of a pathway system: the trays that meet it follow, and a change of level becomes vertical bends, a riser and a vertical tee."
tags:
  - pathways
  - spaces
  - draw
---

# Move a whole tray system, and let the neighbors follow

Trays get moved on every project. A row shifts when the cabinets move, and a run is raised over a duct. In a model where each tray is only a line, every move breaks a joint, and someone then has to find it and fix it by hand. A [pathway system](../../howto/pathway-systems.md) knows which of its pathways meet. When a pick of it moves, the trays that met it follow, and a change of level becomes the vertical fittings a contractor installs.

<!-- more -->

## The hall

The same hall as in [Pick a tray system like a Python list](2026-12-28-pick-a-tray-system.md): three row trays joined to a spine.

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
```

## Move and offset

Row B moves 600 mm north with its cabinets. A section moves with its two end points, so its tee on the spine slides along with it. `offset` moves a pick sideways, square to its own run, whichever way it is drawn:

```pycon
>>> # Move one tray 600 mm
>>> _ = t1.on("Row B").move(dy_mm=-600)
>>> # Shift another one 300 mm to its side
>>> _ = t1.on("Row C").offset(300)
>>> # Where they are now
>>> {w.name: w.points for w in lay.pathways}["Row B"]
((2000, 4535), (14000, 4535))
>>> {w.name: w.points for w in lay.pathways}["Row C"]
((2000, 7835), (14000, 7835))
```

## Raise a run, and the fittings follow

Row C is raised to 3450 mm to clear a duct. It now ends 750 mm above the spine, so [`pathways.components`](../../reference/pathways/components.md) puts the change of level in: a vertical tee on the spine, a riser and a vertical outside bend into Row C. `check_fittings` confirms the riser is long enough for the sweeps at both its ends:

```pycon
>>> # Raise one tray
>>> _ = t1.on("Row C").elevate(z_mm=3450)
>>> # The height of each
>>> [(w.name, w.elevation_mm) for w in lay.pathways]
[('Spine', 2700), ('Row A', 2700), ('Row B', 2700), ('Row C', 3450)]
>>> from ictdesign.pathways.components import check_fittings, components
>>> # The parts that now join it to the spine
>>> sorted(c.kind for c in components(lay) if "Row C:v1+Spine" in c.key)
['riser', 'vertical-outside-bend', 'vertical-tee']
>>> # An empty list: every fitting has room
>>> check_fittings(lay)
[]
```

Raising only part of a pathway first splits that part off as a pathway of its own, `Row C~2`, which stays a member of the same system. The vertical fittings then go where the split is.

The plan after the moves, each system in its own style:

```pycon
>>> from ictdesign.draw import Style
>>> from ictdesign.draw.styles import apply_style
>>> # Give the system a color of its own
>>> t1.record.style = Style(fill="#a5d8ff", stroke="#1971c2", width=25, opacity=0.7)
>>> # Draw it
>>> d = apply_style(floor_plan(lay), ps.style_sheet(lay))
```

<!-- output: d as move-a-tray-system.svg -->
![Hall 2 after the edits: Row B 600 mm north of its first place and Row C 300 mm south, both still joined to the spine, the whole system shaded blue](../images/move-a-tray-system.svg)

The same edits work on any pick: `rotate`, `mirror`, `resize` (width, depth, product, carrier), `copy` and `delete`. Each returns the pick, so the next edit can follow.

## Learn more

See [Work with a pathway system](../../howto/pathway-systems.md) and [`pathways.systems`](../../reference/pathways/systems.md). The first post of the series is [Pick a tray system like a Python list](2026-12-28-pick-a-tray-system.md).
