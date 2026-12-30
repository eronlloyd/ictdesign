---
date: 2026-12-30T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: labels-that-read
draft: true
description: "Halos, background boxes and shadows set a label apart from the plan under it, and text along a line follows a curved tray, letter by letter."
tags:
  - draw
---

# Labels that read

A plan is busy under its labels: tile grids, hatching, trays, the next room's walls. A label set
straight on top of that is hard to read, and on a print it can vanish. Map makers solved this
long ago with halos, the thin band of paper color round each letter, and with boxes and
shadows behind the text. A `Style` carries all three, and
[`draw.labels.text_along`](../../reference/draw/labels.md) sets a label along a curved line.

<!-- more -->

## Before and after, on the same grid

Four labels on a raised floor's tile grid: plain, with a halo, in a background box, and with a
shadow. The look is the label's style, so a [style file](2026-12-26-styles-you-can-share.md)
can set it for every label of a kind:

```pycon
>>> from ictdesign.draw import Drawing, Rect, Style, Text, TextBackground, TextShadow
>>> from ictdesign.draw.symbols import LinePatternFill, SimpleFill
>>> # A busy background
>>> grid = Style(
...     symbol=(
...         SimpleFill("#edf2f7"),
...         LinePatternFill("#4a5568", 0.25, 2.0, 0),
...         LinePatternFill("#4a5568", 0.25, 2.0, 90),
...         LinePatternFill("#a0aec0", 0.2, 1.0, 45),
...     )
... )
>>> # Three ways to keep text clear of it
>>> styles = {
...     "grid": grid,
...     "halo": Style(halo="#ffffff", halo_width=0.9),
...     "box": Style(color="#ffffff", background=TextBackground("round", "#2b6cb0")),
...     "shadow": Style(
...         background=TextBackground("rect", "#ffffff", "#4a5568", 0.2), shadow=TextShadow()
...     ),
... }
>>> # Draw the background
>>> d = Drawing(view=(0, 0, 140, 46), styles=styles)
>>> d = d.add(Rect(0, 0, 140, 46, style="grid"))
>>> # The same words in each look
>>> looks = [("", "Plain"), ("halo", "Halo"), ("box", "Box"), ("shadow", "Shadow")]
>>> for i, (look, name) in enumerate(looks):
...     d = d.add(Text(35 + 70 * (i % 2), 14 + 18 * (i // 2), f"{name}: RACK A07", 3.5, style=look))
```

<!-- output: d as labels-looks.svg -->
![Four labels on a busy tile grid: plain and hard to read, with a white halo, in a blue rounded box, and in a white box with a shadow](../images/labels-looks.svg)

A halo is drawn under the letters, as a stroke of the paper color, so it never covers the next
label's letters. Every output draws it: SVG, PDF, PNG and DXF.

## A label along a curved tray

`text_along` sets a label a letter at a time along a line, each letter turned to the line where
it stands, lifted clear of it and kept upright:

```pycon
>>> import math
>>> from ictdesign.draw import Drawing, Polyline, Style
>>> from ictdesign.draw.labels import text_along
>>> from ictdesign.draw.symbols import SimpleLine
>>> # A curved tray
>>> bend = tuple(
...     (60 + 45 * math.cos(math.radians(a)), 60 - 45 * math.sin(math.radians(a)))
...     for a in range(170, 9, -5)
... )
>>> tray = Style(symbol=(SimpleLine("#6b5a17", 3.0), SimpleLine("#f3d36b", 2.3)))
>>> d = Drawing(view=(0, 6, 120, 58), styles={"tray": tray})
>>> # Text that follows it
>>> d = d.add(
...     Polyline(bend, style="tray"),
...     text_along(bend, "TR-A 300 × 100 ladder, 42 % full", 3, distance=2.4, color="#1a365d"),
... )
```

<!-- output: d as labels-along.svg -->
![A curved cable tray with its name and fill set along the curve, letter by letter, above it](../images/labels-along.svg)

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#labels-halos-backgrounds-and-placement).
- [`draw.labels`](../../reference/draw/labels.md): `text_along`, `scale_label`.
- Before this: [*Fills for plans*](2026-12-29-fills-for-plans.md).
