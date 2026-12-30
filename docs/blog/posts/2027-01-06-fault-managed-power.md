---
date: 2027-01-06T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: fault-managed-power
description: "NEC Class 4 in an ICT design: how far a Class 4 channel carries power, a transmitter feeding a roof, a parking lot, a DAS remote and an IDF, and where it replaces a local circuit."
draft: true
tags:
  - power
  - schematic
---

# Fault managed power in the ICT design

An access point on the roof, a small cell in the parking lot, a DAS remote unit above a
ceiling, an IDF in a building with no power where it is needed: each wants power where an
electrician would have to run a branch circuit, conduit and all. NEC Class 4, *fault managed
power*, sends it down a pair instead. This post works through a Class 4 design with
[`power.fmp`](../../reference/power/fmp.md): how far a channel carries power, a transmitter's
links and its budget, the one-line, and where Class 4 replaces a local circuit.

<!-- more -->

## What Class 4 is

Class 4 is NEC Article 726, new in the 2023 edition, with its equipment listed to UL 1400-1
and its cable to UL 1400-2. A transmitter sends power down each pair in short pulses and
checks the line between them. When it sees a fault, a person touching a conductor or a
short, it cuts the power within milliseconds. That lets a Class 4 channel carry hundreds of
watts at up to 450 V peak over light cable, without the protection a power circuit needs.

A transmitter and its receivers are listed together as one system, so a design pairs one
maker's equipment. The library starts with VoltServer's Digital Electricity:

```pycon
>>> from ictdesign.power.fmp import receiver, receivers, transmitter
>>> # The transmitter in the equipment room
>>> tx = transmitter("voltserver-pcx500e-ac")
>>> # Volts, amps, channels, power, and power with one module out
>>> tx.nominal_v, tx.channel_max_a, tx.channels, tx.total_kw, tx.redundant_kw
(336, 3.0, 24, 12, 9)
>>> # The receivers at the far end
>>> [(r.model, r.channels, r.output_v, r.output_w) for r in receivers()]
[('RX54-300', 1, 55, 300), ('RX54-2K', 8, 54, 2000), ('RXDC-336-2K4-01', 4, 336, 2400)]

```

The transmitter's 24 channels each feed one pair at 336 V. A receiver near the load takes
one or more channels and turns them back into ordinary DC: 55 V for a radio or a PoE
injector, 336 V for a rack.

## How far a channel goes

Each pair drops voltage over its length, and the receiver needs at least 310 V. So the most a
channel delivers falls with distance, and a heavier pair goes further. `link()` works it out
for one run; here it is for 18, 16 and 14 AWG, from 100 m to 2 km:

```pycon
>>> from ictdesign.draw.chart import Axis, LineChart, Series
>>> from ictdesign.power.conductors import conductor
>>> from ictdesign.power.fmp import link, transmitter_check
>>> # One kind of receiver
>>> rx = receiver("voltserver-rx54-300")
>>> # Seven distances, in meters
>>> lengths = (100, 250, 500, 750, 1000, 1500, 2000)
>>> # The most power that reaches the far end
>>> def most_w(gauge, length_m):
...     run = link(
...         "run", tx, rx, "CL4R", conductor(gauge), length_m, load_w=10, space="riser", rated_a=3.0
...     )
...     return run.max_w
>>> # Work it out for three wire sizes
>>> series = [
...     Series(g, tuple(most_w(f"{g} Cu", m) for m in lengths)) for g in ("18 AWG", "16 AWG", "14 AWG")
... ]
>>> # At 500 m
>>> [s.values[2] for s in series]
[384.73, 612.0, 933.39]
>>> # Chart it
>>> chart = LineChart(
...     lengths,
...     series,
...     x_axis=Axis("One-way length (m)"),
...     y_axis=Axis("Most one channel delivers (W)", lo=0),
... )
>>> # Draw the chart
>>> d = chart.drawing()
```

<!-- output: d as fmp-reach.svg -->
![A line chart of the most one Class 4 channel delivers against its one-way length from 100 m to 2,000 m: 18 AWG falls from 970 W to 96 W, 16 AWG from 984 W to 153 W and 14 AWG from 993 W to 243 W; at 500 m 18 AWG delivers 385 W, 16 AWG 612 W and 14 AWG 933 W](../images/fmp-reach.svg)

Close in, every gauge reaches the transmitter's 3 A limit, a little under 1 kW. Past a few
hundred meters the pair's resistance takes over: at 500 m a 16 AWG pair still delivers 612 W,
and at 2 km 153 W, enough for a radio.

## A transmitter and its links

One transmitter in the main building's MDF feeds four loads:

- an access point on the roof, 500 m up a riser on 16 AWG;
- a small cell in the parking lot, 800 m out on 14 AWG;
- a DAS remote unit, 350 m through a plenum ceiling;
- IDF-3, a closet in a wing with no power of its own, on two channels to a 2 kW receiver.

`link()` checks each against the code: the cable type listed for the space it runs through,
the conductor size, the current rating that 18 to 24 AWG Class 4 cable is marked with, other
power circuits in the same raceway, and the voltage left at the receiver.
`transmitter_check()` adds the links up against the transmitter's channels, and against its
power with its spare power module out:

```pycon
>>> # A larger receiver
>>> rx2k = receiver("voltserver-rx54-2k")
>>> # Four links
>>> links = [
...     link(
...         "AP-ROOF",
...         tx,
...         rx,
...         "CL4R",
...         conductor("16 AWG Cu"),
...         500,
...         load_w=250,
...         space="riser",
...         rated_a=3.0,
...     ),
...     link("SC-LOT", tx, rx, "CL4", conductor("14 AWG Cu"), 800, load_w=280, space="general"),
...     link(
...         "DAS-RU-4",
...         tx,
...         rx,
...         "CL4P",
...         conductor("16 AWG Cu"),
...         350,
...         load_w=200,
...         space="plenum",
...         rated_a=3.0,
...     ),
...     link(
...         "IDF-3",
...         tx,
...         rx2k,
...         "CL4P",
...         conductor("16 AWG Cu"),
...         300,
...         load_w=1500,
...         channels=2,
...         space="plenum",
...         rated_a=3.0,
...     ),
... ]
>>> # Volts and watts at the far end, and all pass
>>> [(r.receiver_v, r.max_w, r.passes) for r in links]
[(325.35, 612.0, True), (323.94, 607.84, True), (330.12, 874.19, True), (316.28, 1873.8, True)]
>>> # The load on the transmitter
>>> t = transmitter_check(tx, links)
>>> # Channels, watts used, watts it has, and it passes
>>> t.channels, t.load_w, t.capacity_w, t.passes
(5, 2469.15, 9000, True)

```

The four loads take five of the 24 channels and 2.5 kW of the 9 kW the transmitter keeps with
a power module failed. The rest is room to grow.

## The one-line

`schematic.models.from_fmp` draws the transmitter, each link's cable and receiver, its load,
and the most the link can deliver:

```pycon
>>> from ictdesign.schematic.models import from_fmp
>>> # Draw it
>>> d = from_fmp(tx, links, name="TX-1")
```

<!-- output: d as fmp-four-links.svg -->
![A Class 4 one-line: transmitter TX-1 feeding AP-ROOF over 500 m of CL4R 16 AWG, SC-LOT over 800 m of CL4 14 AWG, DAS-RU-4 over 350 m of CL4P 16 AWG and IDF-3 on two channels over 300 m of CL4P 16 AWG, each with the voltage at its receiver and the most it can deliver](../images/fmp-four-links.svg)

## Where Class 4 replaces a local circuit

IDF-3 needs 1.5 kW. Without Class 4 it would get a 120 V branch circuit from the nearest
panel, and if that panel is 300 m away, the circuit's voltage drop decides its size. Held to
3 %, that is 1 AWG copper, in conduit, for a closet's worth of switches:

```pycon
>>> from ictdesign.power.conductors import size_for_drop
>>> # The wire you would need at 120 V
>>> size_for_drop(1500 / 120, 300, 120 * 0.03).text
'1 AWG Cu'

```

The Class 4 link does it on two 16 AWG pairs in a plenum cable, often a hybrid with the
closet's fiber. There is a second gain: the UPS stays at the transmitter. One UPS in the MDF
backs the roof, the lot, the DAS and the IDF, where a local circuit would need a UPS in every
closet it feeds.

Class 4 is not the answer everywhere. Where a panel is close, a branch circuit is cheaper; a
transmitter, its receivers and listed cable cost more than copper and a breaker. It pays off
on long runs, in closets that are hard to reach with power, and where one central UPS beats
several small ones.

## The code is still moving

NEC 2023 keeps Class 4 out of dwelling units and keeps its circuits apart from other power
circuits in 726.136. The 2026 drafts allow it in dwelling units and move the separation rules
to 722.13 and 722.15. `link(..., nec="2026")` applies the newer rules. The code values come
from published summaries of NFPA 70 and UL 1400, which are paid standards, and are marked for
checking against them. The equipment values are VoltServer's datasheets, and a maker's own
distance tables govern a real design.

## Learn more

- [`power.fmp`](../../reference/power/fmp.md): transmitters, receivers, cable types and the
  link checks.
- [Draw a single line diagram](../../howto/schematics.md): the Class 4 one-line beside the DC
  and UPS ones.
- [Plan an RF over fiber link](../../howto/rf-over-fiber.md): the radio side of a DAS remote like
  DAS-RU-4, from the head-end to its antennas.
- [The power topic guide](../../topics/power.md): PoE, DC plants, UPS and Class 4 in one
  design.

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
