---
date: 2026-12-27T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: rules-not-if-statements
draft: true
description: "Categorized, graduated and rule-based renderers pick each part's look from its data, in a small expression language, and the legend is written from the same rules."
tags:
  - draw
---

# Rules, not if statements

Drawing code tends to collect branches: if the cable is for security, draw it red; if the link is
over budget, dash it; if the tray is nearly full, make it amber. Each branch is a decision about
the look, buried where only a programmer can change it, and the legend that explains it is
written by hand somewhere else. QGIS puts those decisions in renderers. The library does too,
and the legend comes from the same rules, so it can't drift from the drawing.

<!-- more -->

## A style for each value, a style for each rule

A style file holds renderers. A **categorized** renderer gives a style to each value of a field,
here each cable's `service`. A **rule-based** renderer gives a style to each condition that
holds, here each link's loss against its budget. Conditions are written in a small expression
language ([`draw.expressions`](../../reference/draw/expressions.md)): a bare name is a field,
`'single quotes'` make a string, and it is parsed, never run as Python.

```pycon
>>> from ictdesign.draw import Drawing, Meta, Polyline, Style, Text
>>> from ictdesign.draw.styles import apply_style, legend, loads_style
>>> # A style file: rules for services and for loss
>>> sheet = loads_style("""
... [style]
... name = "Cable review"
...
... [[renderers]]
... name = "Service"
... type = "categorized"
... applies = "kind = 'cable'"
... value = "service"
... categories = [
...   { value = "data", label = "Data", style = { stroke = "#2b6cb0", width = 1.2 } },
...   { value = "voice", label = "Voice", style = { stroke = "#2f855a", width = 1.2 } },
...   { value = "security", label = "Security", style = { stroke = "#c53030", width = 1.2 } },
... ]
... default = { stroke = "#a0aec0", width = 1.2 }
...
... [[renderers]]
... name = "Loss"
... type = "rule-based"
... applies = "kind = 'link'"
...
... [[renderers.rules]]
... name = "pass"
... when = "loss_db <= budget_db"
... label = "Within budget"
... style = { stroke = "#2f855a", width = 1.6 }
...
... [[renderers.rules]]
... name = "fail"
... when = "loss_db > budget_db"
... label = "Over budget"
... style = { stroke = "#c53030", width = 1.6, pattern = [3, 1] }
... """)
>>> # Four cables, each with its service
>>> d = Drawing(view=(0, 0, 150, 76), styles={"line": Style(stroke="#000000", width=1)})
>>> cables = [("C-1", "data"), ("C-2", "voice"), ("C-3", "security"), ("C-4", "building")]
>>> for i, (name, service) in enumerate(cables):
...     y = 8 + 9 * i
...     meta = Meta.of(name, "cable", service=service)
...     d = d.add(
...         Polyline(((5, y), (80, y)), style="line", meta=meta),
...         Text(5, y - 2.5, f"{name}: service = '{service}'", 2.2, anchor="start"),
...     )
>>> # Two links, each with its loss and its budget
>>> for i, loss in enumerate((2.1, 3.4)):
...     y = 52 + 11 * i
...     meta = Meta.of(f"L-{i + 1}", "link", loss_db=loss, budget_db=2.6)
...     d = d.add(
...         Polyline(((5, y), (80, y)), style="line", meta=meta),
...         Text(5, y - 2.5, f"L-{i + 1}: loss {loss} dB, budget 2.6 dB", 2.2, anchor="start"),
...     )
>>> # The rules pick the looks
>>> review = apply_style(d, sheet)
>>> # Add a legend that writes itself
>>> review = review.add(*legend(sheet, review, 92, 4))
```

<!-- output: review as rules-review.svg -->
![Four cables colored by service, blue data, green voice, red security and gray for any other, and two links, one within its loss budget in green and one over it, red and dashed, with a legend of both renderers](../images/rules-review.svg)

The cable for the building system has a service the file doesn't list, so it takes the
`default`. Leave the default out and such a part keeps the look it had.

## Graduated, with computed values

A **graduated** renderer gives a style to each range of a number, as the
[tray fill style](2026-12-26-styles-you-can-share.md) does. Any rule or range can also compute a
value from the part's data. Here each tray's width grows with its cable count:

```pycon
>>> from ictdesign.draw import Drawing, Meta, Polyline, Text
>>> from ictdesign.draw.styles import apply_style, loads_style
>>> # A style file: more cables, a thicker line
>>> sheet = loads_style("""
... [style]
... name = "Trays by count"
... [[renderers]]
... name = "Count"
... type = "single"
... applies = "kind = 'tray'"
... style = { stroke = "#6b5a17" }
... data = { width = "0.4 + cables / 14" }
... """)
>>> # Three trays with their number of cables
>>> d = Drawing(view=(0, 0, 90, 48))
>>> for i, n in enumerate((12, 36, 72)):
...     y = 10 + 14 * i
...     d = d.add(
...         Polyline(((5, y), (85, y)), meta=Meta.of(f"T-{i + 1}", "tray", cables=n)),
...         Text(5, y - 4.5, f"T-{i + 1}: {n} cables, width {0.4 + n / 14:.1f}", 2.5, anchor="start"),
...     )
>>> # Use the style
>>> sized = apply_style(d, sheet)
```

<!-- output: sized as rules-computed.svg -->
![Three trays drawn thicker as their cable count grows: 12, 36 and 72 cables](../images/rules-computed.svg)

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md#a-style-file): the
  four renderers.
- [`draw.styles`](../../reference/draw/styles.md) and
  [`draw.expressions`](../../reference/draw/expressions.md).
- Before this: [*Styles you can share*](2026-12-26-styles-you-can-share.md).
