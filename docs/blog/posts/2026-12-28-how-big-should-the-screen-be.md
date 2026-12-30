---
date: 2026-12-28T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: how-big-should-the-screen-be
draft: true
description: "A reference sheet sizes a display from its farthest viewer by the DISCAS methods, for reading a slide or inspecting every detail, from av.display."
tags:
  - av
  - refsheets
---

# How big should the screen be?

The question every room design starts with has a computed answer: size the image from the
farthest viewer and what they need to do with it. The display size sheet on the
[Reference sheets](../../resources/reference-sheets.md#physical-security-and-av) page tables it for every
generic flat panel, from [`av.display`](../../reference/av/display.md).

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The methods are cited from ANSI/AVIXA
    V202.01 (DISCAS) and marked "to be verified" on the sheet.

## Read it or inspect it

DISCAS sizes an image two ways. To read it (basic decision making), the viewer may sit up to
200 times the height of the smallest element away. To inspect every detail (analytical
decision making), each pixel row must subtend at least an arcminute. For a farthest viewer
6 m away reading text 4 % of the image high, the image must be 750 mm high, and the smallest
generic panel that gives that is a 65 in:

```pycon
>>> from ictdesign.av import display
>>> # How high must the picture be, seen from 6 m?
>>> h = display.image_height_mm(6000, element_height_pct=4.0)
>>> h
750.0
>>> # The panel that fits
>>> p = display.panel(h)
>>> p.nominal_in, p.height_mm
(65.0, 809.4)
>>> # How far back people may sit with that panel, in mm
>>> round(display.farthest_viewer_mm(p.height_mm, element_height_pct=4.0))
6475

```

Inspecting a 4K image on the same panel is a closer job: the viewer must sit within about
1.3 m to resolve every row.

```pycon
>>> # For fine detail they have to sit much closer
>>> round(display.farthest_viewer_mm(p.height_mm, "adm", vertical_px=2160))
1288
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("display-size").page("wide")

```

<!-- output: d as how-big-should-the-screen-be-display-size.svg -->
![The display size sheet: a table of the farthest viewer in meters for each 16:9 flat panel, with its image height and width, for basic decision making at 3 and 4 percent and analytical decision making at 1080 and 2160 rows](../images/how-big-should-the-screen-be-display-size.svg)

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#physical-security-and-av): the A/V and security sheets,
  to print or download
- [`av.display`](../../reference/av/display.md): image size, viewing distance and contrast
