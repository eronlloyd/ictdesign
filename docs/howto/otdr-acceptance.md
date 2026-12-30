---
index: 130
group: "Cabling and fiber"
summary: "installed traces checked against the design, event by event, with bends told from splices and both directions averaged, in Python or with `ictutils otdr`."
---

# Accept a fiber link from its OTDR traces

An OTDR trace shows every connection, splice and bend along a fiber, where it is and what it
loses. This guide checks installed traces against the channel you designed: each designed
event found where it belongs and within its limit, nothing the design doesn't have, and a
fiber that ends where it should. It uses [`optical.otdr`](../reference/optical/otdr.md) to
read and compare traces, and the same check runs from the command line as `ictutils otdr`
([command-line guide](command-line.md)). The post
[*OTDR traces, read and checked against the design*](../blog/posts/2026-12-12-otdr-traces.md)
introduces the package, with drawings of each check.

Real traces come from your instrument as `.sor` files
([the format, explained](../topics/sor-format.md)), which `otdr.read()` opens. Here,
`otdr.synthetic()` makes license-clean traces of the design with faults planted in them, so
every block runs as written. Each code block is run as a test, so the output shown here is
what you'll see.

## Describe the link

The design is a channel, as in the [`ictutils` guide](command-line.md): a 3 m launch cord,
the building 1 patch panel, 1.2 km of OS2 and the building 2 panel, with a 3 m tail cord
behind it so the OTDR can see the far connection:

```pycon
>>> from ictdesign.cabling.catalog import channel
>>> from ictdesign.optical import otdr
>>> # The link as it was designed
>>> link = channel(
...     [
...         "2LCU-2LCU-OS2-3M-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-1.2KM-B",
...         "lc-adapter",
...         "2LCU-2LCU-OS2-3M-B",
...     ],
...     "Building 1 to building 2",
... )
>>> round(link.length_m, 2)
1206.04
```

## Compare a trace with the design

`compare()` pairs each designed event with the nearest measured one, within the pulse's
length in the fiber (5 m at least). A clean shot passes:

```pycon
>>> # A trace of it, made up here, and compared
>>> shot = otdr.synthetic(link, 1310, 10, seed=1)
>>> result = otdr.compare(shot, link)
>>> result.passes
True
>>> # Each event against its limit
>>> print("\n".join(result.lines()))
OTDR acceptance at 1310 nm: PASS (fiber 1,206 m, design 1,206 m)
  connection at 3 m (LC adapter): 0.38 dB, limit 0.75 dB
  connection at 1203 m (LC adapter): 0.38 dB, limit 0.75 dB
```

The limits come from `testing.otdr_events()`: the ANSI/TIA-568.3 maxima unless you pass a
connector `grade`, and a reflectance limit when you pass a return loss `rl_grade`. A dirty
connector at the far panel fails on both:

```pycon
>>> # A dirty connector: it loses and reflects too much
>>> dirty = otdr.synthetic(
...     link, 1310, 10, seed=4, omit=[1], extra=[otdr.SyntheticEvent(1203.0, 1.2, -35.0)]
... )
>>> for p in otdr.compare(dirty, link, rl_grade="2").problems:
...     print(p.kind, p.position_m, "|", p.message)
loss 1203.0 | connection at 1203 m (LC adapter): loses 1.2 dB, over its 0.75 dB limit
reflectance 1203.0 | connection at 1203 m (LC adapter): reflects -35 dB, over its -45 dB limit
```

Each problem has a `kind`, a `message`, a `position_m`, the event it `refs` and a
`severity`. A warning, such as a designed splice too good to show, doesn't fail the link.

## Allow for fiber longer than its cable

An OTDR measures fiber, and a design counts cable. In a stranded loose-tube cable the tubes
wind around the center, so the fiber is a percent or two longer than the cable it lies in.
Over an outside-plant route that is more than the length tolerance, and the trace of a sound
link fails on its length and on every event past the first few hundred meters:

```pycon
>>> from ictdesign.cabling.channels import Bulk, Channel, End, Equipment
>>> # Outside, the fiber is longer than the route
>>> feeder = Bulk("Feeder", "smf-os2", 4000.0, a=End("lc"), b=End("lc"), outside_plant=True)
>>> route = Channel((Equipment("Hut A", "lc"), feeder, Equipment("Hut B", "lc")))
>>> osp = otdr.synthesize([], 4080.0, pulse_width_ns=100, seed=5)
>>> [p.message for p in otdr.compare(osp, route).problems]
["the fiber ends at 4,080 m, 80 m past the design's 4,000 m"]
```

Give `compare()` the cable's meters of fiber per meter of cable as `fiber_length_factor`
(the datasheet states the excess, or the helix factor the instrument is set to), and it
scales every designed position and the designed length before it compares:

```pycon
>>> # Say how much longer, and it passes
>>> print("\n".join(otdr.compare(osp, route, fiber_length_factor=1.02).lines()))
OTDR acceptance at 1310 nm: PASS (fiber 4,080 m, design 4,080 m)
```

Leave it at 1 for patch cords and tight-buffered cable, where the two lengths are the same.

## Measure a span

An instrument's two markers give the loss between any two points of the fiber.
[`otdr.span()`](../reference/optical/otdr.md) does the same: it fits a line to the backscatter
just inside each end, clear of the events there, and takes the difference. Between two events
it leaves their own losses out, and takes in every event between them. Pass two designed
events, or two positions in the design's meters, to `compare()` as `span`, and it checks the
span against what the design lets it lose: its fiber at the cabling maximum, and the limits of
the designed events between. Here is the 1.2 km of cable between the two panels, which as
inside plant OS2 may lose 1.0 dB/km at 1310 nm:

```pycon
>>> # The loss between the two connections
>>> near, far = (m.expected for m in otdr.compare(shot, link).matches)
>>> spanned = otdr.compare(shot, link, span=(near, far))
>>> print(spanned.lines()[-1])
  span 3 m to 1,203 m: 0.48 dB (0.403 dB/km), limit 1.2 dB
```

The trace drawing brackets the span and states it:

```pycon
>>> from ictdesign.optical.otdr.draw import trace_drawing
>>> d = trace_drawing(shot, span=spanned.span, table=False)
```

<!-- output: d as otdr-span.svg -->
![The clean shot with the span between the two panels bracketed along the foot of the chart, its loss and attenuation stated](images/otdr-span.svg)

A span must be long enough for a line at each end, some six pulse lengths: a shorter one
raises `OtdrError`. `otdr.span(trace, start, stop)` measures one on its own, from positions
in meters or the trace's events.

## Tell a bend from a splice

An event the design doesn't have is either an unplanned splice or a bend. A bend loses more
at the longer wavelength, so one trace can't say which:

```pycon
>>> # A loss in the middle, where nothing should be
>>> bent = otdr.synthetic(link, 1550, 10, seed=2, extra=[otdr.SyntheticEvent(600.0, 0.8)])
>>> [p.kind for p in otdr.compare(bent, link).problems]
['extra-event']
```

Give it the 1310 nm shot as `other` and it can:

```pycon
>>> # Much less at the shorter wavelength: a bend
>>> short = otdr.synthetic(link, 1310, 10, seed=3, extra=[otdr.SyntheticEvent(600.0, 0.15)])
>>> [p.message for p in otdr.compare(bent, link, other=short).problems]
['a bend at 600 m: 0.8 dB at the longer wavelength against 0.15 dB']
```

## Use both directions

A splice between two fibers that backscatter differently reads high from one end and low,
even as a gain, from the other. Shoot from the B end too and pass it as `b_to_a`: its events
are mirrored to the A end, and each event's loss is the mean of the two directions, as
`testing.bidirectional_loss_db()` gives it. `Comparison.matches` keeps both readings:

```pycon
>>> # Test from the other end too, and take the mean
>>> from_b = otdr.synthetic(link, 1310, 10, seed=5)
>>> result = otdr.compare(shot, link, b_to_a=from_b)
>>> [(m.expected.position_m, m.loss_db) for m in result.matches]
[(3.0, 0.375), (1203.0, 0.375)]
```

Without a design, `bidirectional()` pairs the two directions by themselves: it mirrors the
B-to-A events about that trace's own end of fiber, lines them up with A's by the events they
share, and gives each its mean loss. Here a splice joins fibers that backscatter differently,
so it reads 0.6 dB from A and a gain of 0.2 dB from B:

```pycon
>>> # A splice that seems to gain from one side
>>> a = otdr.synthesize([otdr.SyntheticEvent(700.0, 0.6)], 2000.0, seed=1)
>>> b = otdr.synthesize([otdr.SyntheticEvent(1300.0, -0.2)], 2000.0, seed=2)
>>> print("\n".join(otdr.bidirectional(a, b).lines()))
Bidirectional at 1310 nm: fiber 2,000 m from A, 2,000 m from B
  700 m: A 0.6 dB, B -0.2 dB, mean 0.2 dB (gainer)
```

An event seen from one end only keeps that end's reading, and two traces whose ends disagree
on the fiber's length aren't paired, as they can't be the same fiber.

`otdr.average()` makes one trace of the two. At each point, it takes half the difference between
the A-to-B level and the mirrored B-to-A level. That cancels the fiber's backscatter, so the
curve falls by exactly the loss up to each point: the splice steps down by its mean loss with no
gain, and each section's slope is its true attenuation. Its events are the pairs, so it draws,
analyzes and compares like any trace. Drawn with the A-to-B trace, the A trace steps 0.6 dB at
the splice and the average 0.2 dB:

```pycon
>>> from ictdesign.optical.otdr.draw import trace_drawing
>>> # The average of both traces
>>> both = otdr.average(a, b)
>>> [(round(e.position_m), e.loss_db) for e in otdr.analyze(both).events][:1]
[(700, 0.2)]
>>> d = trace_drawing(both, overlay=a, labels=("Average", "A to B"), window_m=(400, 1000), table=False)

```

<!-- output: d as otdr-average.svg -->
![A 600 m stretch of two traces around the splice at 700 m: the orange A to B trace steps down 0.6 dB at the splice, and the blue average of both directions steps down 0.2 dB there, its markers reading 0.20 dB on the average and 0.60 dB from A](images/otdr-average.svg)

For a test report, [`otdr.draw.bidirectional_table()`](../reference/optical/otdr/draw.md)
lists the pairs with both readings and their mean side by side. Given limits, it checks the
mean, as `check_pairs()` does, never either direction alone, and takes the higher of the two
reflectances. The splice would fail 0.3 dB from A alone, and the connector at 1.2 km fails
its reflectance:

```pycon
>>> from ictdesign.optical.otdr.draw import Limits, bidirectional_table
>>> # A longer list, tested from both ends
>>> a = otdr.synthesize(
...     [
...         otdr.SyntheticEvent(300.0, 0.2),
...         otdr.SyntheticEvent(700.0, 0.6),
...         otdr.SyntheticEvent(1200.0, 0.4, reflectance_db=-50.0),
...     ],
...     2000.0,
...     seed=1,
... )
>>> b = otdr.synthesize(
...     [otdr.SyntheticEvent(800.0, 0.6, reflectance_db=-45.0), otdr.SyntheticEvent(1300.0, -0.2)],
...     2000.0,
...     seed=2,
... )
>>> # What one event may lose and reflect
>>> limits = Limits(event_loss_db=0.3, reflective_loss_db=0.75, reflectance_db=-48.0)
>>> d = bidirectional_table(otdr.bidirectional(a, b), limits=limits)

```

<!-- output: d as otdr-bidirectional-table.svg -->
![A table of three events from both ends at 1310 nm: a 0.2 dB splice at 0.3 km seen from A only, a splice at 0.7 km reading 0.60 dB from A and -0.20 dB from B, a gainer whose mean of 0.20 dB passes, and a connector at 1.2 km whose mean loss of 0.50 dB passes but whose -45.0 dB reflectance fails, in red](images/otdr-bidirectional-table.svg)

For the fiber's acceptance report, `bidirectional_sheet()` puts the two traces on one chart over
that table, the B-to-A trace mirrored to the A end. Each marker carries its own direction's
reading, so the sheet shows the gain from B that the mean takes in. `draw.pdf.pdf_file()` makes
it a page:

```pycon
>>> from ictdesign.optical.otdr.draw import bidirectional_sheet
>>> # The table with the traces above it
>>> d = bidirectional_sheet(a, b, limits=limits)

```

<!-- output: d as otdr-bidirectional-sheet.svg -->
![A bidirectional OTDR sheet at 1310 nm: a chart of the blue A to B and orange B to A traces over 2 km, the B to A trace mirrored, with each direction's markers and readings, the splice at 0.7 km reading 0.60 dB from A and -0.20 dB from B; below it the table of the three events from both ends, failing on the connector's -45.0 dB reflectance at 1.2 km](images/otdr-bidirectional-sheet.svg)

## Find the events yourself

The events in a `.sor` file are the instrument's reading of its own samples, made with its
own thresholds. `analyze()` reads the samples again, the same way for every instrument: it
finds each step and reflection, fits each event's loss by least squares over the whole
sections either side of it, and takes each section's slope as its attenuation:

```pycon
>>> # Find the events in a trace that has none marked
>>> found = otdr.analyze(bent)
>>> [(round(e.position_m, 1), e.kind, e.loss_db) for e in found.events]
[(599.8, 'non-reflective', 0.8), (1203.0, 'reflective', None), (1206.0, 'reflective', 25.357)]
>>> # The loss per kilometer of each part, and the noise
>>> [round(s.db_per_km, 2) for s in found.sections[:2]], found.noise_db
([0.4, 0.4], 0.0194)
```

The far panel's connection is only 3 m from the end of the fiber, closer than a section
can be fitted, so its loss is part of the end's and reads None. An event closer to the start
than three pulses can't be found at all, which is what a launch cord is for: this design's
3 m one is too short. `apply()` puts the events found in place of the instrument's, so
`compare()` (and [`optical.otdr.draw`](../reference/optical/otdr/draw.md)) can use them:

```pycon
>>> # Too close to the start to be told apart, so one is missing
>>> [(p.kind, round(p.position_m)) for p in otdr.compare(found.apply(bent), link).problems]
[('missing', 3), ('extra-event', 600)]
```

A fall of the end-of-fiber threshold (3 dB by default) ends the fiber, as an instrument's
threshold says, so a trace through a passive optical network stops at its first splitter.
Pass `splitters=True`, as an instrument's PON mode does, and such a fall ends the fiber only
when the curve past it no longer falls as fiber does: a 1:8 splitter 2 km out, and the drop
fiber on to 3.5 km.

```pycon
>>> # A splitter looks like the end of the fiber
>>> pon = otdr.synthesize(
...     [otdr.SyntheticEvent(2000.0, 10.5, name="1:8 splitter")], 3500.0, pulse_width_ns=100, seed=2
... )
>>> [round(e.position_m) for e in otdr.analyze(pon).events]
[2000]
>>> # Unless you say there are splitters
>>> [(round(e.position_m), round(e.loss_db, 1)) for e in otdr.analyze(pon, splitters=True).events]
[(2000, 10.5), (3500, 25.0)]
```

A trace can also run out before the fiber does: far enough along, the backscatter sinks into
the receiver's noise, and what the curve does from there is noise, not events. `analyze()`
reports nothing past that point but a reflection that stands clear of the noise, which ends the
fiber. Here a 100 km fiber is shot with too little dynamic range, and its end doesn't reflect:

```pycon
>>> # A fiber too long for the tester
>>> far = otdr.synthesize(
...     [otdr.SyntheticEvent(25_000, 0.3)],
...     100_000,
...     pulse_width_ns=20_000,
...     sample_spacing_m=18.3,
...     noise_db=0.0005,
...     noise_floor_db=22.0,
...     end_reflectance_db=-70.0,
...     seed=3,
... )
>>> # No end found: the trace runs into noise at 62 km
>>> lost = otdr.analyze(far)
>>> lost.end_m, round(lost.noise_m / 1000, 1), lost.lost_in_noise
(None, 62.0, True)
```

The trace is lost in the noise at 62 km, so the end of the fiber is unknown: shoot again with
a longer pulse, more averaging or from the other end. An event found where the noise is already
growing carries `low confidence` among its kinds, and one that gains carries `gain`, as only
both directions measure it.

Such a trace can't accept a link, whatever its events read: the far part of the fiber was
never measured. `compare()` reports it as an error, so the link fails until it is shot again:

```pycon
>>> from ictdesign.cabling.channels import Bulk, Channel, End, Equipment
>>> trunk = Bulk("Trunk", "smf-os2", 100_000.0, a=End("lc"), b=End("lc"), outside_plant=True)
>>> haul = Channel((Equipment("A", "lc"), trunk, Equipment("B", "lc")))
>>> # So it can't pass
>>> result = otdr.compare(lost.apply(far), haul)
>>> result.passes, [(p.kind, p.severity) for p in result.problems if p.kind == "no-end"]
(False, [('no-end', 'error')])
```

On a long pulse a splice isn't a sharp step: the curve takes one pulse length to move from one
level to the other. `analyze()` fits that ramp and reports where it starts, which is where the
splice is and where an instrument puts its marker, so a 20 µs shot and a 1 µs shot of the same
fiber place the same splice far closer to each other than a threshold on the curve would.

## Hand the result on

`to_dict()` gives JSON-safe values for a pipeline or a test report:

```pycon
>>> # The result as data
>>> data = otdr.compare(bent, link, other=short).to_dict()
>>> data["passes"], data["problems"][0]["kind"], round(data["problems"][0]["position_m"], 1)
(False, 'bend', 600.0)
```

From the command line, give the A-to-B traces (one per wavelength, which pairs them for the
bend check), the channel file and, if you have them, the B-to-A traces:

```console
$ ictutils otdr a-1310.sor a-1550.sor --channel link.toml --b-to-a b-1310.sor b-1550.sor
```

It exits 0 when every trace passes, 1 when one fails, and 2 when a file can't be read; add
`--json` for the values above, `--analyze` to find the events in the samples, and
`--fiber-length-factor 1.02` for a cable whose fiber is that much longer than it is. To see a trace, its events and the designed ones together,
draw it with [`optical.otdr.draw`](../reference/optical/otdr/draw.md).
