---
date: 2026-12-30T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: color-the-plan-by-system
draft: true
description: "Give each pathway system a style and the floor plan draws it, with picks highlighted over it; any style file can also pick a system by name."
tags:
  - pathways
  - spaces
  - draw
---

# Color the plan by system

A tray plan is easier to review when each system has its own color: the overhead ladder that feeds Rows A and B in one, the row tray that a second contractor installs in another, and the run a comment is about in red over both. In ictdesign a [pathway system](../../howto/pathway-systems.md) carries its own style, and a [style file](../../howto/style-files.md) can pick any system by name.

<!-- more -->

## Two systems in one hall

The hall from [Pick a tray system like a Python list](2026-12-28-pick-a-tray-system.md), with a power tray between Rows A and B. This time the spine and Rows A and B are system T-1, and Row C is T-2:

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
>>> # One tray for power
>>> lay.pathways.append(
...     Pathway("Power", ((2000, 3400), (14000, 3400)), 304.8, service="power", elevation_mm=3000)
... )
>>> from ictdesign.draw import Style
>>> from ictdesign.pathways import systems as ps
>>> # Two systems, each with a color
>>> t1 = ps.create(
...     lay,
...     "T-1",
...     ["Spine", "Row A", "Row B"],
...     style=Style(fill="#a5d8ff", stroke="#1971c2", width=25, opacity=0.7),
... )
>>> t2 = ps.create(
...     lay, "T-2", ["Row C"], style=Style(fill="#b2f2bb", stroke="#2f9e44", width=25, opacity=0.7)
... )
>>> # Their names, and what they carry
>>> [(s.name, s.service) for s in ps.systems(lay)]
[('T-1', 'telecom'), ('T-2', 'telecom')]
```

A system with no service of its own takes its members', so both are telecom.

## Draw each system in its style

`style_sheet` turns the systems into one style file for `draw.styles.apply_style`: a rule for each system with a style, then a rule for each highlighted pick, laid over its system. Here the long run of the spine is marked red:

```pycon
>>> from ictdesign.draw.styles import apply_style
>>> # Red for long runs
>>> red = Style(fill="#ffc9c9", stroke="#e03131", width=50, opacity=0.7)
>>> # A style with both systems and that rule
>>> sheet = ps.style_sheet(lay, highlight={"long run": (t1.where("length_mm > 12000"), red)})
>>> # The rules it wrote
>>> [(r.name, r.when) for r in sheet.renderers[0].rules][1:]
[('T-2', "id in ('pathway:Row C:1')"), ('long run', "id in ('pathway:Spine:1')")]
>>> # Draw it
>>> d = apply_style(floor_plan(lay), sheet)
```

<!-- output: d as color-the-plan-by-system.svg -->
![Hall 2 in plan: the spine and Rows A and B shaded blue as system T-1, the spine's north run outlined red, Row C shaded green as T-2, and the power tray as drawn by default](../images/color-the-plan-by-system.svg)

The power tray is in no system, so it keeps the plan's own style.

## Pick a system in any style file

Each pathway on a floor plan carries `system` and `service` in its data, so a style file written by hand, or kept with a project, can pick a system by name. This one draws only T-2, for a review of the second contractor's scope:

```pycon
>>> from ictdesign.draw.styles import loads_style
>>> # Another look, for one system only
>>> review = loads_style("""
... [style]
... name = "Review T-2"
...
... [[renderers]]
... name = "Systems"
... type = "categorized"
... applies = "kind = 'pathway'"
... value = "system"
... categories = [
...   { value = "T-2", label = "T-2, under review", style = { fill = "#ffd8a8", stroke = "#e8590c", width = 50, layer = "pathways" } },
... ]
... """)
>>> # Draw it
>>> d = apply_style(floor_plan(lay), review)
```

<!-- output: d as color-the-plan-by-system-review.svg -->
![Hall 2 in plan with Row C shaded orange and outlined, and every other tray as drawn by default](../images/color-the-plan-by-system-review.svg)

Widths are in drawing millimeters, so a tray style needs a width of 25 or more to show at plan scale. A style with no `layer` goes on the plan's pathways layer, over the floor.

## Learn more

[Move a whole tray system, and let the neighbors follow](2026-12-29-move-a-tray-system.md) shows the edits, and [Work with a pathway system](../../howto/pathway-systems.md) covers systems on one page. The references are [`pathways.systems`](../../reference/pathways/systems.md) and [`draw.styles`](../../reference/draw/styles.md).
