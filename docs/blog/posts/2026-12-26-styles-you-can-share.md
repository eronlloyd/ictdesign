---
date: 2026-12-26T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: styles-you-can-share
draft: true
description: "A style file is plain TOML: save it, review it in a pull request, load it on another machine and apply it to any drawing whose parts carry the data it reads."
tags:
  - draw
---

# Styles you can share

A drawing's look used to be part of the code that drew it. If a reviewer wanted the trays shaded
by fill, someone changed that code, and the next project got a copy of the change. A style file
keeps the look apart from the drawing, so the look can be passed around on its own: saved,
reviewed, loaded on another machine and applied to any drawing whose parts carry the data it
reads. This post walks through that round trip. It builds on
[*New feature: style files for drawings and models*](2026-12-19-style-files.md).

<!-- more -->

## Save, load, apply

Three trays carry their fill in their `Meta`. The built-in `tray-fill` style shades them by it.
Here it is saved to a file, read back, and applied, with the legend
([`draw.styles.legend`](../../reference/draw/styles.md)) written from the same file:

```pycon
>>> import tempfile
>>> from pathlib import Path
>>> from ictdesign.draw import Drawing, Meta, Polyline, Style, Text
>>> from ictdesign.draw.styles import apply_style, builtin_style, legend, load_style, save_style
>>> # Three trays with their fill
>>> d = Drawing(view=(0, 0, 140, 44), stroke=0.6, styles={"tray": Style(stroke="#000000", width=1)})
>>> for i, fill in enumerate((22, 44, 61)):
...     y = 10 + 12 * i
...     d = d.add(
...         Polyline(
...             ((5, y), (85, y)), style="tray", meta=Meta.of(f"T-{i + 1}", "tray", fill_pct=fill)
...         ),
...         Text(5, y - 3, f"T-{i + 1}: {fill} % full", 2.5, anchor="start"),
...     )
>>> # Save a style as a file
>>> path = save_style(builtin_style("tray-fill"), Path(tempfile.mkdtemp()) / "tray-fill.toml")
>>> path.name
'tray-fill.toml'
>>> # Someone else opens it
>>> sheet = load_style(path)
>>> # and uses it
>>> review = apply_style(d, sheet)
>>> # Add a legend
>>> review = review.add(*legend(sheet, review, 94, 6))
```

<!-- output: review as share-tray-fill.svg -->
![Three trays shaded by fill, green, amber and red dashed, with a legend beside them written from the same style file](../images/share-tray-fill.svg)

The drawing didn't change: `apply_style` returns a new one, and `d` still draws plain black
trays. The file is the whole look. Open it and you can read every rule, which also makes it
easy to review in a pull request:

```pycon
>>> # It is a text file you can read
>>> print(path.read_text().splitlines()[0])
[style]
```

## Swap one file for another

Because the look is a file, the same drawing can be sent out for print in monochrome. The
built-in `monochrome` style turns every color into the gray of its lightness, and the dashes
keep the over-limit tray apart:

```pycon
>>> from ictdesign.draw.styles import apply_style, builtin_style
>>> # A style for black and white printing
>>> printed = apply_style(review, builtin_style("monochrome"))
```

<!-- output: printed as share-monochrome.svg -->
![The same three trays and legend in grays, the over-limit tray still dashed](../images/share-monochrome.svg)

A style reads data, not drawing code, so one file works on any drawing whose parts carry that
data. The tray fill plan of a whole hall takes the same file.

## Learn more

- [*Style drawings and models with style files*](../../howto/style-files.md), the how-to guide.
- [`draw.styles`](../../reference/draw/styles.md): `save_style`, `load_style`, `builtin_styles`.
- The series goes on with renderers, symbol layers, labels and the 3D view.
