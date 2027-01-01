---
date: 2027-01-01T00:00:00
authors:
  - eronlloyd
categories:
  - Milestones
slug: 0-6-2-long-assemblies-pon-orders
card_layout: grid
highlights:
  - A long assembly over pages: ../images/0-6-2-breakout-end.svg crop 0.02 0.12 0.72 0.3
  - Hybrid cables too: ../images/0-6-2-hybrid.svg crop 0.08 0.4 0.66 0.25
  - A PON as an order list: ../images/0-6-2-order.svg crop 0 0 0.5 1
  - Wi-Fi corrected by a survey: ../../howto/images/wifi-survey-after.svg crop 0 0 0.77 0.8
description: "Version 0.6.2 spreads long assemblies and hybrid cables over pages and sheets, turns a PON plan into an order list, clones markups between drawing sets and calibrates a Wi-Fi prediction."
tags:
  - cabling
  - network
  - draw
  - markups
---

# 0.6.2: long assemblies, PON orders and a Wi-Fi survey

Version 0.6.2 finishes work that 0.6.1 started. A long cable assembly now spreads over pages with
its connectors, legs and slack coil whole. A PON plan becomes an order list with your own part
numbers. The markups on one drawing set can be cloned onto others like it. And a new guide shows
how a short survey corrects a Wi-Fi prediction.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Install the release with
    `pip install ictdesign==0.6.2`.

## Objectives

- Draw a long assembly or hybrid cable at a scale people can read, on paper they have.
- Take a PON from a plan to a purchase without typing the quantities again.
- Mark up a repeated building once, not once for every copy of it.
- Say plainly when the library raises an error and when it reports a problem.

## What's new

### Long assemblies over pages and sheets

[Version 0.6.1](2026-12-26-0-6-1-python-3-12-ai-racks.md) spread a channel over pages.
[`assembly_pages`](../../reference/cabling/assemblies.md) does it for a single assembly, and keeps
its end faces, bend radius note and lane map. Here is a 40 m breakout at 1:50:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.cabling.assemblies import assembly, assembly_pages
>>> breakout = replace(
...     assembly("mpo8-lc-breakout-os2-5m"), name="MPO-8 to 8 × LC, OS2, 40 m", length=40
... )
>>> pages = assembly_pages(breakout, "tabloid", orientation="portrait", scale=20)
>>> len(pages)
3
>>> page = pages[2]
```

<!-- output: page as 0-6-2-breakout-end.svg -->
![Page 3 of 3: after match line B the breakout's furcation and its eight LC plugs fanned on legs, with end B's face under them](../images/0-6-2-breakout-end.svg)

A hybrid cable, fiber and DC power in one jacket, works the same way:

```pycon
>>> from ictdesign.cabling.build import parse
>>> hybrid = parse("2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B")
>>> pages = assembly_pages(hybrid, "tabloid", orientation="portrait", scale=20)
>>> page = pages[0]
```

<!-- output: page as 0-6-2-hybrid.svg -->
![Page 1 of 3 of a 30 m hybrid cable: two LC plugs and a red and black power pair gather into one jacket, which goes on past match line A](../images/0-6-2-hybrid.svg)

The pages also go onto the sheets of a set, where the match lines name the next sheet and link to
it. [`fit_problems`](../../reference/draw/paginate.md) says when shrinking a drawing to one page
would make its text too small. See
[*Spread a long cable drawing over pages*](../../howto/long-drawings.md).

### Clone markups to other sets

When one building design is repeated, a comment on the first building's drawings applies to all of
them. [`clone_markups`](../../reference/markups/clone.md) copies the markups on one PDF onto another,
sheet by sheet, with their look, author, status and replies. Here a sample sheet with one cloud is
the first building's set, and building 2 has the same sheet without it:

```pycon
>>> from ictdesign.markups import clone_markups, page_png, sample_pdf
>>> cloned = clone_markups(sample_pdf(), sample_pdf(marked=False))
>>> len(cloned.copied), len(cloned.left)
(1, 0)
>>> building_2 = page_png(cloned.pdf, 0, dpi=80)
```

<!-- output: building_2 as 0-6-2-markups.png -->
![Sheet T-101 of building 2, with the first set's red cloud around rack A01](../images/0-6-2-markups.png)

`ictutils markups clone` does the same for a folder of sets. See
[*Turn a marked-up PDF into a punch list*](../../howto/markups.md#clone-markups-to-other-sets).

### Calibrate a Wi-Fi prediction

A coverage map is only as good as the walls you told it about. A
[new guide](../../howto/wifi-survey.md) reads survey readings from a CSV file, finds a wall that
the plan got wrong, and corrects the map.

### Errors or problems?

[*Errors and problems*](../../topics/errors-and-problems.md) explains the rule: input the library
can't use raises an error, and a design that breaks a rule comes back as an answer you can read.

### Fixed

PVC conduit was supported every 3 m whatever its size, which is too far apart. It now follows its
trade size, from 3 ft (0.9 m) at 1/2 in to 7 ft (2.1 m) at 4 in, so check any layout with PVC conduit
again. Rigid and PVC conduit also take their real outside diameters in drawings, clash checks and IFC.

Match line notes no longer print over each other on a short strip, and a view on a sheet shows
only the clipped part of a clipped drawing. The full list is in the
[release notes](../../releases/0.6.2.md).

## Sample code

[`network.pon.parts`](../../reference/network/pon/parts.md) has generic line cards, ONTs,
splitters, hubs and drop terminals. Add your own part numbers and prices, and `order` counts what
a plan needs. The prices here are made up:

```pycon
>>> from ictdesign.network.pon import centralized
>>> from ictdesign.network.pon.parts import order, order_table, part
>>> plan = {f"OLT-1/{n}": centralized(32, 2000, drop_m=60, onts=28) for n in range(1, 5)}
>>> chosen = [
...     part("olt-card-xgs-pon-8", part_number="LC-X8", vendor="Example Networks", price=3200),
...     part("splitter-1x32", part_number="SPL-32", vendor="Example Optics", price=48),
...     part("ont-xgs-pon-1", part_number="ONT-X1", vendor="Example Networks", price=95),
... ]
>>> lines = order(plan, chosen)
>>> for line in lines[:3]:
...     print(line.quantity, line.item, line.cost)
1 LC-X8 3200
4 SPL-32 192
112 ONT-X1 10640
```

## Graphical results

The same order as a table for a sheet:

```pycon
>>> from ictdesign.draw import Drawing
>>> d = Drawing(title="Order list").add(*order_table(lines).draw(0, 0)).fit(4)
```

<!-- output: d as 0-6-2-order.svg -->
![The order list: one line card, four splitters and 112 ONTs with their vendors, unit prices and costs, then the feeder and drop fiber in meters](../images/0-6-2-order.svg)

## What's next

The work now goes to 0.7: the routing engine in 3D, outside plant, and security and A/V in the
2D and 3D models. See the [roadmap](../../roadmap.md).

## Learn more

- [*Spread a long cable drawing over pages*](../../howto/long-drawings.md)
- [*Draw an FDH and schedule a PON*](../../howto/pon-schedules.md)
- [*Calibrate a Wi-Fi prediction with a survey*](../../howto/wifi-survey.md)
- [*Turn a marked-up PDF into a punch list*](../../howto/markups.md)
- [0.6.1: Python 3.12, AI racks and design guides](2026-12-26-0-6-1-python-3-12-ai-racks.md)

*Text and drawings © 2027 ictdesign.dev · CC BY 4.0*
