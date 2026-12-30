---
date: 2026-12-12T22:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: otdr-traces
description: "optical.otdr reads .sor files in plain Python and checks each trace against the designed channel: every event found, where it is and what it loses."
tags:
  - optical
  - cabling
---

# OTDR traces, read and checked against the design

An OTDR shot is the best record a fiber link has: every connection, splice and bend, where it
is and what it loses. Yet most traces are read once, by eye, in the vendor's software, and
filed as PDFs. [`optical.otdr`](../../reference/optical/otdr.md) reads the `.sor` files
themselves, in plain Python with no dependencies, and checks each one against the channel you
designed: every designed event found where it belongs and within its limit, nothing the
design doesn't have, and a fiber that ends where it should. It's built as a library, so the
same few calls can run a test pipeline over thousands of files, feed a report or sit behind a
web page.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The traces are synthetic ones, made by
    the library from the design, so they are free to publish. The features came in 0.5.1:
    `pip install ictdesign==0.5.1`.

## Who it's for

Anyone who designs, builds or accepts fiber plant and has a folder of traces to get through:
a designer checking a contractor's test results against the drawings, a contractor checking
their own before handing over, an operator keeping baselines to compare with after a repair.
The checks are the ones a reviewer makes by hand, with the limits taken from the design and
the standards, and every result comes back as values, not only as a picture.

## A clean-room reader

The `.sor` format is Telcordia SR-4731, a standard you buy, and its license reportedly bars
derivative works. So the reader doesn't come from it, or from any existing parser's source.
It knows no byte layout itself: it walks a field table, [`sor.toml`](../../reference/data/sor.md),
where every row cites the open documentation it comes from,
[sor-format](https://github.com/otdrmaster/sor-format) (CC BY 4.0) and
[OpenSOD](https://github.com/BaldrAI/OpenSOD) (Apache-2.0), and says whether a second source
confirms it. A field that isn't confirmed yet is listed on each trace as `unconfirmed`, and
the [contributing guide](../../contributing.md#clean-room-otdr-files) sets out what may and
may not be read while working on it.

Damaged input always raises one error, `OtdrError`, which names the block and the byte where
reading stopped: never another exception, a hang or half a trace. Blocks a vendor adds are
kept as bytes, so `write()` gives the same file back, byte for byte.

## The design

The link is a campus run, designed as a [channel](../../reference/cabling/catalog.md) from
[catalog](2026-12-07-cable-assemblies.md) parts: a 150 m launch cord, the building 1 patch
panel, two 1.2 km lengths of OS2 fusion-spliced midway, the building 2 panel, and a 150 m
receive cord so the OTDR can see the far connection:

```pycon
>>> from ictdesign.cabling.catalog import channel
>>> from ictdesign.optical import otdr, testing
>>> # The link as designed
>>> link = channel(
...     [
...         "2LCU-2LCU-OS2-150M-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-1.2KM-B",
...         "fusion-splice-40",
...         "2LCU-2LCU-OS2-1.2KM-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-150M-B",
...     ],
...     "Building 1 to building 2",
... )
>>> # What the test should show, and where
>>> for e in testing.otdr_events(link, 1310):
...     print(e.position_m, e.kind, e.loss_db)
150.0 connection 0.75
1350.0 splice 0.3
2550.0 connection 0.75

```

[`optical.testing`](../../reference/optical/testing.md) turns the design into the events a
trace should show, each with the most it may lose: the ANSI/TIA-568.3 maxima here, or a
connector grade's if you name one.

## Read a trace

A real trace comes from the instrument. This one is `otdr.synthetic()`, a shot of the design
as it might come back from the field, written to a file and read again as any other `.sor`
file would be:

```pycon
>>> # Make up a test of that link
>>> shot = otdr.synthetic(link, 1310, 30, seed=1)
>>> # Save it in the format testers use
>>> _ = otdr.write(shot, "a-1310.sor")
>>> # Read it back
>>> trace = otdr.read("a-1310.sor")
>>> # It is the same trace
>>> trace == shot
True
>>> # The settings of the test
>>> trace.wavelength_nm, trace.pulse_width_ns, len(trace.samples)
(1310.0, 30.0, 13501)
>>> # What made it
>>> trace.instrument.maker, trace.instrument.model
('ictdesign.dev', 'synthetic')
>>> # The events the tester found
>>> for e in trace.events:
...     print(round(e.position_m, 1), e.kind, e.loss_db, e.reflectance_db)
150.0 reflective 0.375 -55.0
1350.0 non-reflective 0.15 0.0
2550.0 reflective 0.375 -55.0
2700.0 reflective 0.0 -14.7

```

A `Trace` is a frozen value: the settings, the instrument, the event table and the samples,
each quantity with its unit in its name. `to_dict()` and `to_json()` give JSON-safe values,
the same bytes for the same file every time, for a database or a data pipeline.

## Draw it

[`optical.otdr.draw`](../../reference/optical/otdr/draw.md) draws the trace as a chart of dB
against distance, with its events marked and listed, and the designed events in a row above
it:

```pycon
>>> from ictdesign.optical.otdr.draw import Limits, trace_drawing
>>> # Draw it, with the designed events marked
>>> d = trace_drawing(trace, expected=testing.otdr_events(link, 1310))

```

<!-- output: d as otdr-clean.svg -->
![An OTDR trace at 1310 nm over 2.7 km: a level backscatter line falling slowly, a small spike at the 150 m panel, a small step at the 1.35 km splice, a spike at the 2.55 km panel and the end of the fiber at 2.7 km, with the designed events marked above and an event table below](../images/otdr-clean.svg)

The drawing is the library's own `Drawing`, so it writes SVG, PDF or DXF like any other, and
its events carry ids for an interactive page. In a notebook, `plot()` draws the same chart on
matplotlib axes, to pan and zoom.

## Compare it with the design

`compare()` pairs each designed event with the nearest one measured, within the pulse's
length in the fiber, and checks it against its limit. The clean shot passes:

```pycon
>>> # Compare the test with the design
>>> result = otdr.compare(trace, link)
>>> print("\n".join(result.lines()))
OTDR acceptance at 1310 nm: PASS (fiber 2,700 m, design 2,700 m)
  connection at 150 m (LC adapter): 0.38 dB, limit 0.75 dB
  splice at 1350 m (Fusion splice, 40 mm sleeve): 0.15 dB, limit 0.3 dB
  connection at 2550 m (LC adapter): 0.38 dB, limit 0.75 dB

```

Now the shots a reviewer worries about. At 1550 nm the fiber has a 0.6 dB event at 900 m
that the design doesn't have, and the far panel's connector is dirty: it loses 1.1 dB and
reflects -35 dB. One wavelength can't tell a bend from an unplanned splice, but a bend loses
much more at the longer wavelength, so give `compare()` the 1310 nm shot as `other`, and a
return loss grade for a reflectance limit:

```pycon
>>> # A dirty connector
>>> dirty = otdr.SyntheticEvent(2550.0, 1.1, -35.0)
>>> # A test with a missing splice, a bend and that connector
>>> at_1550 = otdr.synthetic(
...     link, 1550, 30, seed=2, omit=[2], extra=[otdr.SyntheticEvent(900.0, 0.6), dirty]
... )
>>> # The same link at another wavelength
>>> at_1310 = otdr.synthetic(
...     link, 1310, 30, seed=3, omit=[2], extra=[otdr.SyntheticEvent(900.0, 0.12), dirty]
... )
>>> # Compare both with the design
>>> result = otdr.compare(at_1550, link, other=at_1310, rl_grade="2")
>>> # It fails
>>> result.passes
False
>>> # What is wrong, and where
>>> for p in result.problems:
...     print(p.kind, "|", p.message)
bend | a bend at 900 m: 0.6 dB at the longer wavelength against 0.12 dB
loss | connection at 2550 m (LC adapter): loses 1.1 dB, over its 0.75 dB limit
reflectance | connection at 2550 m (LC adapter): reflects -35 dB, over its -45 dB limit

```

Each problem also carries its `position_m`, the designed event it `refs` and a `severity`,
and `result.to_dict()` gives the lot as JSON for a test report. Drawn with both wavelengths
and the same limits, the failures are red in the chart and in the table:

```pycon
>>> # Limits to draw on the trace
>>> limits = Limits(event_loss_db=0.3, reflective_loss_db=0.75, reflectance_db=-45.0)
>>> # Draw both tests together
>>> d = trace_drawing(
...     at_1550,
...     overlay=at_1310,
...     labels=("1550 nm", "1310 nm"),
...     limits=limits,
...     expected=testing.otdr_events(link, 1550, rl_grade="2"),
... )

```

<!-- output: d as otdr-faults.svg -->
![The 1550 nm trace in blue with the 1310 nm trace over it in orange. At 900 m the blue line steps down further than the orange, a bend, marked in red; the far panel at 2.55 km is marked red in both, for its loss and its reflectance; the event tables below list each event with pass or fail and the reason](../images/otdr-faults.svg)

## Shoot from both ends

A splice between two fibers that backscatter differently reads high from one end and low,
even as a gain, from the other. That is why acceptance tests shoot from both ends and average
the two. Here the splice reads 0.42 dB from building 1, over its 0.3 dB limit, and a gain of
0.12 dB from building 2:

```pycon
>>> # A test from end A
>>> a_to_b = otdr.synthetic(link, 1310, 30, seed=1, omit=[1], extra=[otdr.SyntheticEvent(1350.0, 0.42)])
>>> # and one from end B
>>> b_to_a = otdr.synthetic(
...     link, 1310, 30, seed=5, omit=[1], extra=[otdr.SyntheticEvent(1350.0, -0.12)]
... )
>>> # From one end the splice looks bad
>>> [p.message for p in otdr.compare(a_to_b, link).problems]
['splice at 1350 m (Fusion splice, 40 mm sleeve): loses 0.42 dB, over its 0.3 dB limit']
>>> # Use both ends
>>> result = otdr.compare(a_to_b, link, b_to_a=b_to_a)
>>> # On average it is fine
>>> result.passes, [(m.expected.position_m, m.loss_db) for m in result.matches]
(True, [(150.0, 0.375), (1350.0, 0.15), (2550.0, 0.375)])

```

The B-to-A events are mirrored to the A end, each event's loss is the mean of the two
readings, and each `Match` keeps both. The chart mirrors the B-to-A trace the same way, so
both directions share the A end's distances. That changes how it reads: the light runs from
right to left, so the B-to-A trace rises toward building 2, and a loss shows as a step *up*
from left to right. Zoomed in on the splice, the A-to-B trace steps down 0.42 dB; the B-to-A
trace steps down about 0.1 dB instead, which, read from its own end, is the gain. With the
event table left out, each marker carries its event's loss, a gain as a negative one:

```pycon
>>> # Draw both around the splice
>>> d = trace_drawing(a_to_b, overlay=b_to_a, reverse_overlay=True, window_m=(1000, 1700), table=False)

```

<!-- output: d as otdr-both-ends.svg -->
![A 700 m stretch of the two traces around the splice at 1.35 km: the blue A to B trace steps down about 0.4 dB at the splice, while the orange B to A trace, mirrored so it rises toward B, steps down slightly there, a gain; the splice's markers read 0.42 dB from A and -0.12 dB from B](../images/otdr-both-ends.svg)

## Find the events yourself

The event table in a `.sor` file is the instrument's own reading of its samples, made with its
own thresholds, so two instruments can list the same fiber differently. `analyze()` reads the
samples again, the same way whoever made the file: it finds each step and reflection, fits
each event's loss by least squares over the whole sections either side of it, and takes each
section's slope as its attenuation. On the 1550 nm shot it finds the bend, the splice and the
dirty connector; the last event is the end of the fiber, whose "loss" is the drop into the
noise:

```pycon
>>> # Find the events from the trace alone
>>> found = otdr.analyze(at_1550)
>>> # Where they are, what kind, and their loss
>>> for e in found.events:
...     print(round(e.position_m), e.kind, e.loss_db)
150 reflective 0.375
900 non-reflective 0.601
1350 non-reflective 0.15
2550 reflective 1.101
2700 reflective 25.005
>>> # The loss of each stretch of fiber
>>> [round(s.db_per_km, 2) for s in found.sections]
[0.4, 0.4, 0.4, 0.4, 0.4]

```

`found.apply(trace)` puts these events in place of the instrument's, so `compare()` and the
drawings can use them, and the same analysis can be checked against any instrument's own.

## In a pipeline

`read_many()` reads a batch, in this process or several, and with `errors="return"` hands
back a bad file as a value in its place instead of stopping the run:

```pycon
>>> # Save another trace
>>> _ = otdr.write(at_1550, "a-1550.sor")
>>> # And a file that isn't one
>>> with open("broken.sor", "wb") as f:
...     _ = f.write(b"not a trace")
>>> # Read them all; a bad file doesn't stop the rest
>>> for name, t in zip(
...     ["a-1310.sor", "a-1550.sor", "broken.sor"],
...     otdr.read_many(["a-1310.sor", "a-1550.sor", "broken.sor"], errors="return"),
... ):
...     print(name, t.wavelength_nm if isinstance(t, otdr.Trace) else type(t).__name__)
a-1310.sor 1310.0
a-1550.sor 1550.0
broken.sor OtdrError

```

From the command line, [`ictutils otdr`](../../howto/command-line.md) runs the same check on
the files and a channel file, exits 0 when every trace passes, 1 when one fails and 2 when a
file can't be read, and prints JSON with `--json`, so it can gate a CI job or a closeout
script.

## Where it stops

Everything above runs on synthetic traces. They exercise the reader, the writer and the
checks thoroughly, and the tests run fifty of them, clean and with planted faults, but they
are the library's own files, not an instrument's. What comes next:

- **Real instruments.** Traces from a VeEX OTDR, with the values its Fiberizer software reads
  from them, will confirm the field table's rows against a second source and check
  `analyze()` against a second instrument's reading. Until then, treat the reader's results
  on another maker's files as unverified, and the fields it lists as `unconfirmed` as
  provisional.
- **PON links.** A splitter's loss and the way it hides the events behind it need a
  comparison of their own; it is planned, not done.
- **Other formats.** Vendor formats such as `.msor`, `.trc` and `.iolm` are out of scope; the
  reader handles SR-4731 `.sor`, versions 1 and 2.

## Learn more

- [*Accept a fiber link from its OTDR traces*](../../howto/otdr-acceptance.md), the how-to
  guide, step by step and from the command line
- [`optical.otdr`](../../reference/optical/otdr.md): `read`, `read_many`, `write`,
  `synthetic`, `compare` and `analyze`
- [`optical.otdr.draw`](../../reference/optical/otdr/draw.md): `trace_drawing`, `plot` and
  `check`
- [`sor.toml`](../../reference/data/sor.md), the field table, with a source on every row
- [`optical.testing`](../../reference/optical/testing.md): the expected events and their limits
- [`ictutils`, the command line](2026-12-07-ictutils.md) and
  [0.5: the library is now ictdesign](2026-12-12-0-5-ictdesign.md)
- [0.4: connections, from port to port](2026-12-11-0-4-connections.md), the design an OTDR
  trace is checked against
