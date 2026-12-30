---
date: 2026-12-29T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: fills-for-plans
draft: true
description: "Fill layers for floor plans: a raised floor's tile grid, hatched keepouts crossed out, rooms shaded in from their walls, and inner strokes, each a symbol layer."
tags:
  - draw
---

# Fills for plans

A floor plan says a lot with its fills. A raised floor shows its tile grid, so a reader can count
tiles to a rack. A keepout in front of a cooling unit is hatched and crossed, so nobody plans a
rack there. A room is shaded in from its walls, so its outline reads at a glance. Each of these
is a fill layer ([`draw.symbols`](../../reference/draw/symbols.md)): stack them in a `Style`
and any closed shape takes them.

<!-- more -->

## A computer room in four fills

- The room: a `ShapeburstFill` that runs from a darker band at the walls to white inside, as
  QGIS's shapeburst does, and a wall line drawn just inside the outline, a `SimpleLine` with a
  negative `offset`. That is an inner stroke, kept off the outline that dimensions measure to.
- The raised floor: two `LinePatternFill` layers, across and down, 6 mm apart: 600 mm tiles at
  1:100.
- The keepout: a red `LinePatternFill` hatch and a `CrossOut`.
- A cable vault below the floor: a `PointPatternFill` of dots, staggered.

```pycon
>>> from ictdesign.draw import Drawing, Polygon, Rect, Style, Text
>>> from ictdesign.draw.symbols import (
...     CrossOut,
...     LinePatternFill,
...     PointPatternFill,
...     ShapeburstFill,
...     SimpleFill,
...     SimpleLine,
... )
>>> # How each kind of area looks
>>> styles = {
...     "room": Style(
...         symbol=(
...             ShapeburstFill("#cbd5e0", "#ffffff", 6.0),
...             SimpleLine("#1a202c", 0.6),
...             SimpleLine("#4a5568", 0.25, offset=-1.2),
...         )
...     ),
...     "floor": Style(
...         symbol=(
...             SimpleFill("#f7fafc"),
...             LinePatternFill("#a0aec0", 0.15, 6.0, 0),
...             LinePatternFill("#a0aec0", 0.15, 6.0, 90),
...             SimpleLine("#4a5568", 0.3),
...         )
...     ),
...     "keepout": Style(
...         symbol=(
...             SimpleFill("#fff5f5"),
...             LinePatternFill("#e53e3e", 0.2, 1.5, 45),
...             CrossOut("#c53030", 0.3),
...             SimpleLine("#c53030", 0.35),
...         )
...     ),
...     "vault": Style(
...         symbol=(
...             SimpleFill("#fefcbf"),
...             PointPatternFill("circle", 0.6, "#975a16", spacing=2.5, stagger=True),
...             SimpleLine("#975a16", 0.3, pattern=(2, 1)),
...         )
...     ),
... }
>>> # A room with an odd shape
>>> room = ((0, 0), (150, 0), (150, 90), (95, 90), (95, 70), (0, 70))
>>> # Draw the room and the areas in it
>>> d = Drawing(view=(-6, -10, 162, 108), styles=styles)
>>> d = d.add(
...     Polygon(room, style="room"),
...     Rect(12, 12, 72, 48, style="floor"),
...     Rect(96, 12, 20, 30, style="keepout"),
...     Rect(104, 58, 38, 24, style="vault"),
...     Text(0, -4, "Computer room: shaded in from its walls, an inner wall line", 2.5, anchor="start"),
...     Text(48, 64.5, "Raised floor, 600 mm tiles", 2.5),
...     Text(106, 46, "Keepout: CRAC service", 2.5),
...     Text(123, 86, "Cable vault below", 2.5),
... )
```

<!-- output: d as fills-room.svg -->
![A computer room shaded in from its walls with an inner wall line, a raised floor drawn as a tile grid, a keepout hatched red and crossed out, and a cable vault dotted in brown, each named](../images/fills-room.svg)

A fill layer draws nothing on an open line, so a style that mixes fills and lines can serve
both. Every layer here is plain geometry (bands, lines and markers), so PDF, PNG and DXF draw
the same fills SVG does, with no pattern definitions to lose on the way to CAD.

## What isn't here yet

CAD hatch patterns as a fill layer (ANSI31 and the rest are a `Style.hatch` today, not a
layer) and a fill's opacity per layer are follow-ups of the style engine.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#lines-fills-and-markers).
- [`draw.symbols`](../../reference/draw/symbols.md): every fill layer.
- Before this: [*Lines that say what they are*](2026-12-28-lines-that-say-what-they-are.md).
