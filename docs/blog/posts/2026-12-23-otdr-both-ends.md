---
date: 2026-12-23T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: otdr-both-ends
description: "Pair a fiber's OTDR traces from its two ends, average them into one true trace, and check every event's mean loss on one acceptance sheet."
tags:
  - optical
---

# New feature: OTDR acceptance from both ends, on one sheet

Shoot a fiber from one end and every splice between two fibers that backscatter differently
reads wrong: too high one way, too low or even a gain the other. That's why acceptance testing
asks for both directions and judges each event on the mean of the two. The library now pairs a
fiber's traces from its two ends by itself, averages them into one trace whose every step is
the true loss, and puts both traces and the pass or fail on one sheet.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The traces are synthetic, made by
    `otdr.synthesize()`, so they are free to publish; `otdr.read()` opens your instrument's
    `.sor` files the same way.

## A splice that reads as a gain

Two traces of a 2 km fiber, from A and from B. From A, the splice at 700 m loses 0.6 dB.
From B, 1,300 m in, the same splice reads as a 0.2 dB gain, because the fiber after it
scatters more light back than the fiber before it. `bidirectional()` mirrors B's events to the
A end, lines up the events the two traces share, and gives each pair its mean:

```pycon
>>> from ictdesign.optical import otdr
>>> # A test from each end of the fiber
>>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
>>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
>>> # Put them together
>>> for line in otdr.bidirectional(a, b).lines():
...     print(line)
Bidirectional at 1310 nm: fiber 2,000 m from A, 2,000 m from B
  700 m: A 0.6 dB, B -0.2 dB, mean 0.2 dB (gainer)

```

The splice really loses 0.2 dB. No design is needed for the pairing, and two traces whose ends
disagree on the fiber's length are refused, since they can't be the same fiber.

## One trace from two

`average()` goes further and makes one trace of the two. At each point it takes half the
difference between the A level and the mirrored B level, which cancels the backscatter, so the
curve falls by exactly the loss up to there. The splice steps down by its mean loss, with no
gain, and each section's slope is its true attenuation. It is a trace like any other, so it
analyzes, compares and draws the same way:

```pycon
>>> from ictdesign.optical.otdr.draw import trace_drawing
>>> # The average of the two as one trace
>>> both = otdr.average(a, b)
>>> # One real event, with its true loss
>>> [(round(e.position_m), e.loss_db) for e in otdr.analyze(both).events][:1]
[(700, 0.2)]
>>> # Draw the average over the first test
>>> d = trace_drawing(both, overlay=a, labels=("Average", "A to B"), window_m=(400, 1000), table=False)

```

<!-- output: d as otdr-both-ends-average.svg -->
![A 600 m stretch of two traces around the splice at 700 m: the orange A to B trace steps down 0.6 dB at the splice, and the blue average of both directions steps down 0.2 dB there](../images/otdr-both-ends-average.svg)

## Pass or fail on the mean

An acceptance report judges each event on the mean of the two directions, never on either one
alone, and takes the higher of the two reflectances. Here the fiber has three events: a splice
at 300 m that only A sees, the splice at 700 m, and a connector at 1.2 km. With a 0.3 dB limit
for splices, the 700 m splice would fail from A alone but passes on its mean. The connector's
loss passes, but its reflectance, seen from B, fails:

```pycon
>>> from ictdesign.optical.otdr.draw import Limits, bidirectional_sheet
>>> # A longer test from end A
>>> a = otdr.synthesize(
...     [
...         otdr.SyntheticEvent(300.0, 0.2),
...         otdr.SyntheticEvent(700.0, 0.6),
...         otdr.SyntheticEvent(1200.0, 0.4, reflectance_db=-50.0),
...     ],
...     2000.0,
...     seed=1,
... )
>>> # and one from end B
>>> b = otdr.synthesize(
...     [otdr.SyntheticEvent(800.0, 0.6, reflectance_db=-45.0), otdr.SyntheticEvent(1300.0, -0.2)],
...     2000.0,
...     seed=2,
... )
>>> # The limits to judge by
>>> limits = Limits(event_loss_db=0.3, reflective_loss_db=0.75, reflectance_db=-48.0)
>>> # Draw both on one sheet
>>> d = bidirectional_sheet(a, b, limits=limits)

```

<!-- output: d as otdr-both-ends-sheet.svg -->
![A bidirectional OTDR sheet at 1310 nm: the blue A to B and orange B to A traces over 2 km on one chart, the B to A trace mirrored, each marker with its own direction's reading; below it a table of the three events from both ends with their means, failing on the connector's -45.0 dB reflectance at 1.2 km](../images/otdr-both-ends-sheet.svg)

The sheet shows both directions' readings, so a reviewer sees the gain from B that the mean
takes in, and `draw.pdf.pdf_file()` makes it a page for the test report. The table on its own
is `bidirectional_table()`, and `check_pairs()` gives the same pass or fail as data.

## Learn more

- [*Accept a fiber link from its OTDR traces*](../../howto/otdr-acceptance.md#use-both-directions),
  the how-to guide, with both directions compared against a design too
- [`optical.otdr`](../../reference/optical/otdr.md): `bidirectional`, `average`, `analyze`
  and `synthesize`
- [`optical.otdr.draw`](../../reference/optical/otdr/draw.md): `bidirectional_sheet`,
  `bidirectional_table`, `trace_drawing` and `Limits`
- [*OTDR traces, read and checked against the design*](2026-12-12-otdr-traces.md), the first
  OTDR post

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
