---
date: 2027-01-01T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: geometry-generators
draft: true
description: "Generator layers draw new geometry from a part's own shape: clearance bands round racks, a dot on every bend, station marks along a run and a highlighted stretch, kept in step with the part."
tags:
  - draw
---

# Geometry generators

Some marks on a plan aren't parts at all. The clearance in front of a rack, a dot on each bend of
a cable run, a station mark every so many meters: each is worked out from a part's shape. Drawn
as shapes of their own, they go stale the moment the part moves. QGIS has geometry generators
for this, symbol layers that make new geometry from the feature as it is drawn. A `Generator`
layer ([`draw.symbols`](../../reference/draw/symbols.md)) does the same from the helpers in
[`geometry.plan`](../../reference/geometry/plan.md).

<!-- more -->

## Zones, bends, stations and a stretch

- Racks take an `offset` generator: their outline moved 4 mm out (400 mm at 1:100), filled pale
  red and dashed, as a clearance zone.
- A cable run takes a `vertices` generator, a white dot on each bend, and a `points` generator,
  a station mark every 10 mm (10 m at 1:1000) from its start.
- A second run, 65 mm long, takes a `substring` generator from 50 mm on: its last 15 mm drawn
  again in orange, as the stretch a change touches. A negative `end` counts back from the end.

```pycon
>>> from ictdesign.draw import Drawing, Polyline, Rect, Style, Text
>>> from ictdesign.draw.symbols import Generator, SimpleFill, SimpleLine, SimpleMarker
>>> # A dashed outline at a distance around a shape
>>> clearance = Generator(
...     "offset", (SimpleFill("#fff5f5"), SimpleLine("#e53e3e", 0.25, pattern=(1.2, 0.8))), distance=4
... )
>>> # How each thing looks
>>> styles = {
...     "rack": Style(symbol=(clearance, SimpleFill("#2d3748"), SimpleLine("#1a202c", 0.3))),
...     "run": Style(
...         symbol=(
...             SimpleLine("#2b6cb0", 0.8),
...             Generator("points", (SimpleMarker("diamond", 2.2, "#1a365d"),), distance=10),
...             Generator("vertices", (SimpleMarker("circle", 1.6, "#ffffff", "#2b6cb0", 0.3),)),
...         )
...     ),
...     "changed": Style(
...         symbol=(
...             SimpleLine("#718096", 0.8),
...             Generator("substring", (SimpleLine("#dd6b20", 1.6),), start=50),
...         )
...     ),
... }
>>> # Draw them: the extra shapes come along
>>> d = Drawing(view=(0, 0, 130, 64), styles=styles)
>>> d = d.add(
...     Rect(10, 14, 12, 24, style="rack"),
...     Rect(34, 14, 12, 24, style="rack"),
...     Polyline(((55, 52), (55, 14), (85, 14), (85, 40), (120, 40)), style="run"),
...     Polyline(((55, 58), (120, 58)), style="changed"),
...     Text(28, 6, "Racks: clearance 4 mm round", 2.5),
...     Text(88, 9, "Run: a dot on each bend, a mark every 10", 2.5),
...     Text(88, 54, "A 65 mm run, its last 15 highlighted", 2.5),
... )
```

<!-- output: d as generators-plan.svg -->
![Two racks with pale red dashed clearance zones round them, a blue cable run with a white dot on each bend and a dark diamond every 10 mm, and a gray run whose last stretch is drawn in orange, each named](../images/generators-plan.svg)

The generated marks are drawn, not modeled: they don't count as parts and don't go into a
schedule, and they follow the part wherever it moves. Scaled to another sheet, a generator's
look scales with the sheet and its geometry stays tied to the part.

## What is still to come

Two things aren't there yet: a generator that buffers a shape with round corners, which waits on
the [geometry work](https://github.com/eronlloyd/ictdesign/issues/529), and generators in the 3D view.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#generated-geometry-and-effects).
- [`draw.symbols`](../../reference/draw/symbols.md): `Generator`, `SimpleMarker`, `DropShadow`,
  `OuterGlow`.
- Before this: [*No more overlapping labels*](2026-12-31-no-more-overlapping-labels.md).
