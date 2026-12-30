---
date: 2026-12-28T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: lines-that-say-what-they-are
draft: true
description: "Ladder rungs, direction chevrons, offset rails and custom dashes as symbol layers: one style that follows any path, compared with drawing the same marks by hand."
tags:
  - draw
---

# Lines that say what they are

A ladder tray on a plan is two rails and rungs between them. A cable route has chevrons that
show which way it runs. A conduit for future use is dashed. Each of these is a line that tells
you what it is, and each used to be drawn by hand: a loop that places every rung, worked out
for one straight run, and wrong again as soon as the run turns a corner. Symbol layers
([`draw.symbols`](../../reference/draw/symbols.md)) draw those marks from the line itself.

<!-- more -->

## Before: rungs drawn by hand

Here is a ladder drawn the old way, as two rails and a rung every 3 mm along a straight run:

```pycon
>>> from ictdesign.draw import Drawing, Line, Text
>>> # A tray drawn the hard way
>>> hand = Drawing(view=(0, 0, 90, 20)).add(
...     Text(5, 4, "Ladder tray, drawn by a loop", 2.5, anchor="start")
... )
>>> look = {"stroke": "#4a5568", "width": 0.3}
>>> # Two rails
>>> hand = hand.add(Line(5, 8.5, 85, 8.5, **look), Line(5, 11.5, 85, 11.5, **look))
>>> # and every rung
>>> for x in range(6, 85, 3):
...     hand = hand.add(Line(x, 8.5, x, 11.5, **look))
>>> # All those shapes for one tray
>>> len(hand.items)
30
```

<!-- output: hand as lines-by-hand.svg -->
![A straight ladder tray drawn by hand: two rails and 27 rungs, each placed by a loop](../images/lines-by-hand.svg)

Twenty-nine lines for one straight run, and the loop knows nothing of corners. Turn the run
and every rung has to be worked out again.

## After: one style for any path

The same ladder as a symbol: two `SimpleLine` rails moved sideways by their `offset`, and a
`HashLine` that places rungs across the line at an interval. It follows any polyline, round
corners included. A route takes `MarkerLine` chevrons pointing the way it runs, and a future
conduit a custom dash `pattern`:

```pycon
>>> from ictdesign.draw import Drawing, Polyline, Style, Text
>>> from ictdesign.draw.symbols import HashLine, MarkerLine, SimpleLine
>>> # The look of each line, once
>>> styles = {
...     "ladder": Style(
...         symbol=(
...             SimpleLine("#4a5568", 0.3, offset=1.5),
...             SimpleLine("#4a5568", 0.3, offset=-1.5),
...             HashLine(3.0, "#4a5568", 0.3, interval=3),
...         )
...     ),
...     "route": Style(
...         symbol=(SimpleLine("#2b6cb0", 1.2), MarkerLine("chevron", 1.4, "#ffffff", interval=8))
...     ),
...     "future": Style(symbol=(SimpleLine("#718096", 0.5, pattern=(4, 1.5, 1, 1.5)),)),
... }
>>> # Now a tray is a single line
>>> d = Drawing(view=(0, 0, 120, 64), styles=styles)
>>> d = d.add(
...     Polyline(((5, 10), (60, 10), (60, 40), (100, 40)), style="ladder"),
...     Polyline(((5, 22), (45, 22), (45, 56), (115, 56)), style="route"),
...     Polyline(((70, 10), (115, 10), (115, 30)), style="future"),
...     Text(5, 5, "Ladder tray: rails and rungs", 2.5, anchor="start"),
...     Text(8, 18, "Route: chevrons run its way", 2.5, anchor="start"),
...     Text(70, 5, "Future conduit: dash-dot", 2.5, anchor="start"),
... )
```

<!-- output: d as lines-symbols.svg -->
![A ladder tray with rails and rungs that turns two corners, a blue route with white chevrons pointing the way it runs, and a gray dash-dot future conduit, each named](../images/lines-symbols.svg)

Each style is data, so a [style file](2026-12-26-styles-you-can-share.md) can carry it and a
[rule](2026-12-27-rules-not-if-statements.md) can pick it: ladder for one tray type, wire basket
for another. SVG, PDF and PNG draw the layers, and DXF writes one entity for each layer.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#lines-fills-and-markers):
  every line layer.
- [`draw.symbols`](../../reference/draw/symbols.md): `SimpleLine`, `MarkerLine`, `HashLine`,
  `ArrowLine`.
- Before this: [*Rules, not if statements*](2026-12-27-rules-not-if-statements.md).
