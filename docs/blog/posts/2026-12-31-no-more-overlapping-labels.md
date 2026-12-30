---
date: 2026-12-31T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: no-more-overlapping-labels
draft: true
description: "place_labels sets every label where it touches nothing, tries places round a point, along a line or inside an area, and draws a leader to the ones it moves: before and after."
tags:
  - draw
---

# No more overlapping labels

Put a label beside every outlet on a busy plan and some of them land on each other, on the
tray, or on the rack next door. A drafter fixes that by hand, one label at a time, and fixes it
again after every change to the plan. QGIS has a placement engine that does it for maps, and
[`draw.labels.place_labels`](../../reference/draw/labels.md) does it for drawings: every label
goes where it touches nothing, and the ones that can't go near their target get a leader.

<!-- more -->

## Before: every label beside its outlet

Eight wireless outlets cluster along a tray, between two racks. Each label is set the simple
way, just up and to the right of its outlet:

```pycon
>>> from ictdesign.draw import Circle, Drawing, Meta, Polyline, Rect, Style, Text
>>> from ictdesign.draw.symbols import SimpleLine
>>> # How each thing looks
>>> styles = {
...     "tray": Style(symbol=(SimpleLine("#6b5a17", 2.4), SimpleLine("#f3d36b", 1.8))),
...     "rack": Style(fill="#2d3748", stroke="#1a202c", width=0.3),
...     "tag": Style(color="#1a365d", halo="#ffffff", halo_width=0.35),
...     "lead": Style(stroke="#4a5568", width=0.18),
... }
>>> # A tray, and outlets that stand close together
>>> tray = ((5, 30), (115, 30))
>>> outlets = [(38, 27), (42, 33), (44, 27), (50, 33), (50, 27), (70, 32), (73, 27), (95, 33)]
>>> # The plan without labels
>>> def plan():
...     d = Drawing(view=(0, 6, 120, 46), styles=styles)
...     d = d.add(
...         Polyline(tray, style="tray"),
...         Rect(20, 36, 12, 10, style="rack", meta=Meta.of("A01", "rack")),
...         Rect(80, 14, 12, 10, style="rack", meta=Meta.of("A02", "rack")),
...         Text(5, 10, "TR-A 300 × 100 ladder", 2.4, anchor="start"),
...     )
...     return d.add(*(Circle(x, y, 0.9, fill="#c53030") for x, y in outlets))
>>> # Put each label next to its outlet
>>> before = plan().add(
...     *(
...         Text(x + 1.5, y - 1.8, f"WAO-{i + 1}", 2.0, anchor="start", style="tag")
...         for i, (x, y) in enumerate(outlets)
...     )
... )
```

<!-- output: before as labels-before.svg -->
![Eight outlet labels set beside their outlets: five of them run into each other and into the tray](../images/labels-before.svg)

## After: placed

The same labels, given to `place_labels`. Each tries places round its outlet, a little further
off each time, and takes the first that touches no text, no line and no rack (`avoid=("rack",)`
keeps labels off the racks entirely). A label that finds nowhere near moves further off with a
leader back to its outlet:

```pycon
>>> from ictdesign.draw.labels import Label, place_labels
>>> # The same labels, with no fixed place
>>> labels = [Label(f"WAO-{i + 1}", 2.0, p, style="tag", clearance=0.9) for i, p in enumerate(outlets)]
>>> # Find a place for each, away from the rack
>>> placed = place_labels(plan(), labels, avoid=("rack",), leader_style="lead")
>>> # All eight fit
>>> len(placed.placed), len(placed.unplaced)
(8, 0)
>>> # Add them to the plan
>>> after = plan().add(*placed.items)
```

<!-- output: after as labels-after.svg -->
![The same eight outlet labels placed clear of each other, of the tray and of the racks](../images/labels-after.svg)

Nothing is drawn over anything to force it: a label with no room at all is returned in
`unplaced`, so a sheet check can report it. Labels with a higher `priority` are placed first,
so a tray's name wins the best place over an outlet's.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#labels-halos-backgrounds-and-placement).
- [`draw.labels`](../../reference/draw/labels.md): `Label`, `place_labels`, `Placement`.
- Before this: [*Labels that read*](2026-12-30-labels-that-read.md).
