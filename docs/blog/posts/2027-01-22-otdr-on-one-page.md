---
date: 2027-01-22T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: otdr-on-one-page
draft: true
description: "What a connector, a splice, a bend and the end of the fiber look like on an OTDR trace, why two wavelengths tell a bend from a splice, and what a dead zone hides."
tags:
  - optical
  - refsheets
---

# Reading an OTDR trace on one page

An OTDR trace is a line that slopes down with a few bumps on it. The instrument will label the
bumps for you, and it is sometimes wrong. The *Reading an OTDR trace* sheet shows what each one
should look like, so you can check.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The trace is synthetic: a designed link shot by the library, so the right answer is known.

## The whole trace

The sheet shoots a 2.7 km campus link at 1310 nm, with the designed events marked above it, then
zooms in on each kind of event:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Pick the sheet
>>> s = sheet("reading-an-otdr-trace")
>>> # Draw it
>>> d = s.page("wide")
```

<!-- output: d as otdr-on-one-page-sheet.svg -->
![The Reading an OTDR trace sheet: a 2.7 km trace with its events marked, over zoomed panels of a connection, a splice, a bend at two wavelengths and the end of the fiber](../images/otdr-on-one-page-sheet.svg)

A connection reflects, so it spikes and then steps down. A fusion splice only steps, and often by
so little that it hides in the noise. The end of the fiber spikes and falls to the noise floor.

## Two wavelengths tell a bend from a splice

A bend and a splice make the same shape: a step with no spike. The difference is the wavelength.
Bent glass leaks more at 1550 nm than at 1310 nm, while a splice loses about the same at both.
Shoot both and compare:

```pycon
>>> # Every event on it, with its loss
>>> for item in s.items():
...     table, row = s.item(item)
...     print(item, row["what"], row["loss_db"])
1310-1 Connection 0.375
1310-2 Splice 0.15
1310-3 Bend 0.1
1310-4 Connection 0.375
1310-5 End of the fiber 0.0
1550-1 Connection 0.375
1550-2 Splice 0.15
1550-3 Bend 0.6
1550-4 Connection 0.375
1550-5 End of the fiber 0.0
```

The events near 1,950 m are the ones to look at. If you only shot 1310 nm, you would have written
it down as a splice nobody remembers making.

## What a dead zone hides

The pulse has a length, and the instrument can't separate two events closer together than that.
A longer pulse sees farther and blurs more:

```pycon
>>> from ictdesign.optical import otdr
>>> from ictdesign.refsheets.otdr import link
>>> # A longer pulse covers more fiber
>>> for pulse_ns in (10, 30, 100, 300, 1000):
...     trace = otdr.synthetic(link(), 1310, pulse_ns, seed=1)
...     print(pulse_ns, "ns covers", round(trace.pulse_length_m, 1), "m of fiber")
10 ns covers 1.0 m of fiber
30 ns covers 3.1 m of fiber
100 ns covers 10.2 m of fiber
300 ns covers 30.6 m of fiber
1000 ns covers 102.1 m of fiber
```

On a link with two patch panels in one room, start with the shortest pulse that still reaches
the far end.

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#testing-and-otdr): the testing sheets, to print or
  download
- [OTDR traces](2026-12-12-otdr-traces.md): reading `.sor` files with the library
- [An OTDR from both ends](2026-12-23-otdr-both-ends.md): why a splice can seem to gain
- [`optical.otdr`](../../reference/optical/otdr.md): read, analyze and compare traces
