---
date: 2027-01-20T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: reference-library
draft: true
description: "One ICT topic to a page, drawn from the library's models and sourced data, free to print and share, with the data behind every sheet to download."
tags:
  - refsheets
---

# A reference library for ICT design

Most of us keep a folder of cheat sheets: a pinout, a color code, a table of tray fill. They
are handy until two of them disagree, and neither says where its numbers came from. The
[Resources](../../resources/index.md) page is a library of new ones, each a single ICT topic on a
page, and every value on them is computed or cited.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Standards values are cited by clause and marked to be verified until they are checked.

## What is in it

The sheets are filed by subject, from fiber and copper to power, wireless and door hardware:

```pycon
>>> from collections import Counter
>>> from ictdesign.refsheets import SHEETS, sheet
>>> # Every sheet in the library
>>> sheets = [sheet(slug) for slug in SHEETS]
>>> # How many of each kind
>>> for category, n in Counter(s.category for s in sheets).most_common():
...     print(n, category)
11 Fiber and optical
11 Pathways and spaces
10 Connectors and pluggables
9 Physical security and A/V
6 Copper
6 Testing and OTDR
6 Wireless and DAS
6 Power
5 Networking
5 Standards and units
5 Outside plant
2 PON and FTTx
```

Each one comes as a PDF for US Letter and A4, a PNG to share and an SVG to edit. They are free
to use under CC BY 4.0, in a training binder or a submittal, with credit to ictdesign.dev.

## How a sheet differs from an infographic

An infographic is drawn once, by hand or by an image generator, and starts to age. A sheet here
is a function. It calls the same models a design is checked with, so its numbers can't drift from
the library's, and drawing it twice gives the same file to the byte:

```pycon
>>> # Pick one
>>> s = sheet("rj45-pinouts")
>>> # The same sheet always gives the same drawing
>>> s.digest("wide") == sheet("rj45-pinouts").digest("wide")
True
>>> # Draw it
>>> d = s.page("wide")
```

<!-- output: d as reference-library-rj45.svg -->
![The RJ45 pinouts sheet: T568A and T568B plug faces with their wires in pin order beside a table of each pin's wire, pair, signal and PoE polarity](../images/reference-library-rj45.svg)

Two lines near the foot are worth reading on any sheet. *Sources* says where its values come
from. *To be verified* names the standards someone still has to check them against, because a
sheet that hides its doubts isn't safe to pin up in a telecom room.

The footer carries a revision. It goes up whenever what the sheet shows changes, so you can tell
whether the copy on the wall is the current one:

```pycon
>>> # How often sheets have changed
>>> sorted({s.revision for s in sheets})
[1, 3, 4, 5]
>>> # What still has to be verified
>>> s.verify
('ANSI/TIA-568.2-D (#136)', 'IEEE 802.3 clauses 14, 25, 33, 40 and 145 (#82)')
```

## Take the data too

The table on a sheet is data, not a picture of data. Every row has its source, and each sheet
gives it as CSV and JSON:

```pycon
>>> # The data behind a sheet
>>> poe = sheet("poe-at-a-glance")
>>> # The first lines of its table
>>> for line in poe.data_csv("classes").decode().splitlines()[:3]:
...     print(line)
id,name,pse_w,pd_w,four_pair,source
class-1,Class 1,4.0,3.84,false,"Ethernet Alliance, Overview of 802.3bt v2.1 (2019), Table 14; needs validation (#82)"
class-2,Class 2,6.7,6.49,false,"Ethernet Alliance, Overview of 802.3bt v2.1 (2019), Table 14; needs validation (#82)"
```

## Learn more

- [Resources](../../resources/index.md): every sheet, to print or download
- [Make a reference sheet](../../howto/reference-sheets.md): draw one of your own
- [`refsheets`](../../reference/refsheets.md): every sheet as a function
