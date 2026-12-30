---
date: 2027-01-28T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: active-das
draft: true
description: "A DAS remote 1.5 km from its head-end: the RF over fiber link, the power it needs over PoE or fault managed power, and the noise its neighbors add to the uplink."
tags:
  - network
  - optical
  - power
---

# Active DAS: remotes on fiber, powered and checked

Coax runs out of reach quickly. Past a few hundred meters it loses too much, so an active DAS
sends its RF to the far buildings as light and turns it back into RF at a remote. That moves the
problem. Now the remote needs power, in a place chosen for its antennas and not for its outlets.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The RF over fiber parts are generic planning values, and the power equipment's are from its maker's data sheets.

## The fiber leg

The fiber in the middle is nearly free. The lasers at its ends aren't. Alone, this 1.5 km link
costs 28 dB of RF and adds a lot of noise:

```pycon
>>> from ictdesign.network.wireless.rfof import link
>>> # 1.5 km of fiber with four splices, and no amplifiers
>>> bare = link("dfb-1310", length_km=1.5, mhz=869.0, splices=4)
>>> # Light lost, gain and noise, in dB
>>> bare.optical_loss_db, bare.intrinsic_gain_db, bare.intrinsic_noise_figure_db
(2.0, -27.96, 35.44)
```

So an amplifier goes in front of the laser to set the noise figure, and another at the remote
makes up the gain:

```pycon
>>> from ictdesign.network.wireless.rf import Stage
>>> # The same link with amplifiers at both ends
>>> k = link(
...     "dfb-1310",
...     length_km=1.5,
...     mhz=869.0,
...     splices=4,
...     input_stage=Stage("Head-end amplifier", gain_db=25.0, noise_figure_db=3.0, iip3_dbm=15.0),
...     output_stage=Stage("Remote amplifier", gain_db=35.0, noise_figure_db=5.0, iip3_dbm=10.0),
... )
>>> # Now it has gain, and much less noise
>>> k.gain_db, k.noise_figure_db
(32.04, 12.39)
```

## One diagram, head-end to antenna

The whole link, amplifiers and all, goes into the DAS tree as one element. The coax and
splitters after the remote are written as they always were:

```pycon
>>> from ictdesign.network.wireless.das import Source, Tree, parse
>>> from ictdesign.schematic.rf import block_diagram
>>> # The antennas at the far end, as text
>>> garage = parse(
...     "Remote 0dBm/1 > coax:1/2:20 > split:2(coax:1/2:20 > ant:ceiling-omni:A1 | "
...     "coax:1/2:30 > ant:ceiling-omni:A2)"
... ).root
>>> # Put the fiber link in front of them, as one amplifier
>>> tree = Tree(Source("Head-end", -29.0, 4), k.as_amp(garage))
>>> # Draw it, with the fiber link marked
>>> d = block_diagram(tree, mhz=869.0, optical=("1",))
```

<!-- output: d as active-das-block-diagram.svg -->
![The block diagram: the head-end, an optical converter at each end of the fiber, the remote amplifier, a two-way splitter and two ceiling antennas with their EIRP](../images/active-das-block-diagram.svg)

## Power it: PoE, or something with more reach

A small remote may draw what a PoE port can give. PoE stops at 100 m of cable, though, so the
switch has to be close by. Ask what Class 8 delivers at that distance:

```pycon
>>> from ictdesign.copper.poe import power_class
>>> # The largest PoE class
>>> c = power_class(8)
>>> # Watts at the switch, and watts at the device
>>> c.pse_w, c.pd_w
(90.0, 71.3)
```

A remote that draws 250 W, 500 m away, is past all of that. Fault managed power, Class 4 in the
NEC, sends it down one pair at 336 V and shuts off when something touches the line. Run in a
hybrid cable, it can share the route with the fiber:

```pycon
>>> from ictdesign.power import fmp
>>> from ictdesign.power.conductors import conductor
>>> # Power the remote from far away
>>> feed = fmp.link(
...     "REMOTE-1",
...     fmp.transmitter("voltserver-pcx500e-ac"),
...     fmp.receiver("voltserver-rx54-300"),
...     "CL4R",
...     conductor("16 AWG Cu"),
...     500,
...     load_w=250,
...     space="riser",
...     rated_a=3.0,
... )
>>> # Amps, volts at the far end, the most power, and it passes
>>> feed.current_a, feed.receiver_v, feed.max_w, feed.passes
(0.81, 325.35, 612.0, True)
```

The pair could carry more than twice that, so this remote's limit is the receiver, not the
distance. [*Fault managed power in the ICT design*](2027-01-06-fault-managed-power.md) follows one
transmitter to four loads, a DAS remote among them.

A remote in a telecom room with a −48 V plant needs neither: feed it from the plant, and
[size the feed and the battery](../../howto/dc-power.md) as for any other shelf.

## Don't forget the uplink

Every remote sends its noise back to the same head-end. Adding remotes for coverage makes the
head-end a little deafer each time:

```pycon
>>> from ictdesign.network.wireless.rfof import noise_rise_db
>>> # Noise added as more remotes share one receiver
>>> [(n, noise_rise_db(n)) for n in (2, 4, 8, 16)]
[(2, 3.01), (4, 6.02), (8, 9.03), (16, 12.04)]
```

Each doubling costs about 3 dB, and a handheld radio at the edge of the building pays for it.
Turn up only the remotes a building needs.

## Learn more

- [Plan an RF over fiber link](../../howto/rf-over-fiber.md): each step of the link, with the
  laser's limits
- [`power.fmp`](../../reference/power/fmp.md): the checks behind the Class 4 link
- [Fault managed power in the ICT design](2027-01-06-fault-managed-power.md): how far Class 4
  goes, and where it replaces a local circuit
- [Size a −48 V feed and its battery](../../howto/dc-power.md): the DC choice, for a remote near
  the plant
- [A passive DAS in one line](2026-12-18-das-trees.md): the tree this one extends
