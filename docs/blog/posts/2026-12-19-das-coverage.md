---
date: 2026-12-19T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: das-coverage
description: "Predict a DAS's coverage across a floor, grade it the way the fire code does, and draw it as a block diagram and a heat map, from the same design."
tags:
  - network
  - schematic
---

# New feature: DAS coverage, graded and drawn

A public safety DAS is accepted floor by floor. A tester walks a grid of about twenty areas
with a radio, and the fire code says how many may fail and how much of each stairwell must
reach the threshold. The [DAS post](2026-12-18-das-trees.md) worked out the level at each
antenna. This post carries that design onto the floor plan: it predicts the signal in every
square meter, grades the floor the way the fire code does, and draws the riser as a block
diagram and the floor as a heat map, all from the same tree.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The parts and the walls' losses are
    generic, and the code values are cited but still need validation against the edition
    your authority adopted. The features come with 0.5.3: `pip install ictdesign`.

## Who it's for

Designers of emergency responder communication enhancement systems (ERCES, formerly called
ERRCS) who want a prediction before the site walk, reviewers who need to see where a design
is thin, and anyone who has to explain a stairwell antenna to a fire marshal. The prediction
comes back as numbers per cell, so a report, a test or a web form can use it.

## The design and its block diagram

A booster feeds three ceiling antennas through a coupler and a splitter, written as one line
and balanced by [`network.wireless.das`](../../reference/network/wireless/das.md).
[`schematic.rf.block_diagram`](../../reference/schematic/rf.md) draws it from its levels: the
composite power at each block's input, the loss of each coax run, and the EIRP per channel at
each antenna.

```pycon
>>> from ictdesign.network.wireless.das import balance, parse
>>> from ictdesign.schematic.rf import block_diagram
>>> # The amplifier, the cables and three antennas, as text
>>> tree = parse(
...     "BDA 6dBm/4 > coax:1/2:20 > tap:6(coax:1/2:15 > ant:ceiling-omni:A1 | "
...     "coax:1/2:25 > split:2(coax:1/2:20 > ant:ceiling-omni:A2 | "
...     "coax:1/2:30 > ant:ceiling-omni:A3))"
... )
>>> # Choose the taps so each antenna gets much the same
>>> b = balance(tree, mhz=869)
>>> # Draw it as a block diagram
>>> diagram = block_diagram(b.tree, mhz=869, uplink_mhz=824)

```

<!-- output: diagram as das-coverage-block.svg -->
![The DAS as a block diagram: a BDA at 6 dBm with four carriers, a 7 dB coupler whose tap feeds antenna A1, and a 2-way splitter feeding A2 and A3, with the input level of every block and the EIRP of every antenna](../images/das-coverage-block.svg)

An amplifier that is an RF over fiber link is drawn as one, with its converters and fiber, when
its position is passed as `optical`. A problem `check()` finds is numbered in red beside the
block it concerns.

## The floor

[`network.wireless.placement`](../../reference/network/wireless/placement.md) puts the antennas
on the plan, and [`network.wireless.materials`](../../reference/network/wireless/materials.md)
gives each wall its loss (made-up measured values here). The stairwell in the corner, behind
a building core, is a critical area:

```pycon
>>> from ictdesign.network.wireless.materials import Wall
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> # The floor and the stair
>>> floor = ((0, 0), (48_000, 0), (48_000, 30_000), (0, 30_000))
>>> stair = ((40_000, 22_000), (48_000, 22_000), (48_000, 30_000), (40_000, 30_000))
>>> walls = [  # made-up measured losses at 869 MHz, for this example
...     Wall((40_000, 22_000), (48_000, 22_000), loss_db=20, name="Stair wall"),
...     Wall((40_000, 22_000), (40_000, 30_000), loss_db=20, name="Stair wall"),
...     Wall((34_000, 18_000), (48_000, 18_000), loss_db=10, name="Core wall"),
...     Wall((34_000, 18_000), (34_000, 30_000), loss_db=10, name="Core wall"),
...     Wall((0, 15_000), (32_000, 15_000), loss_db=6, name="Corridor wall"),
... ]
>>> # Where the antennas hang
>>> placed = Placement(
...     (
...         PlacedAntenna("A1", 10_000, 8_000),
...         PlacedAntenna("A2", 34_000, 8_000),
...         PlacedAntenna("A3", 20_000, 23_000),
...     )
... )

```

## Predicted, then graded

[`network.wireless.coverage`](../../reference/network/wireless/coverage.md) predicts the
downlink in 1 m cells. With walls drawn, it uses free space plus each wall's loss; P.1238's
indoor model is never the default below 1 GHz, where it is too kind.
[`network.wireless.erces`](../../reference/network/wireless/erces.md) grades the floor against
the IFC 2021 profile:

```pycon
>>> from ictdesign.network.wireless.coverage import coverage
>>> from ictdesign.network.wireless.erces import acceptance_grid, grade, profile, shares
>>> # The signal over the whole floor
>>> cov = coverage(b.tree, placed, mhz=869, outline=floor, walls=walls, critical=[stair], cell_mm=1000)
>>> # What the fire code asks for
>>> ifc = profile("ifc-2021")
>>> # Enough on the floor, but not in the stair
>>> shares(cov, ifc)
Shares(general=0.96, critical=0.17, general_ok=True, critical_ok=False)
>>> # Grade it by the grid the code asks for
>>> r = grade(acceptance_grid(floor, ifc), cov, ifc)
>>> # It passes, but square 20 fails
>>> r.passed, r.failures
(True, (20,))

```

The floor passes its test grid with one failed area, which the code allows, but the stairwell
does not: 17% of it reaches −95 dBm where the code asks for 99%. A prediction is not the
acceptance test: the AHJ accepts on measured readings, and a predicted pass only shows that
the design has margin.

## The heat map

[`network.wireless.heatmap`](../../reference/network/wireless/heatmap.md) draws the cells in
bands from the threshold up. Under the threshold is orange, the color of a problem; over it,
steps of one blue, darker for stronger, so the map reads in grayscale and to color-blind
readers too. Cells of one band are merged into strips, and the legend finds an open corner or
sits beside the plan.

```pycon
>>> from ictdesign.network.wireless.heatmap import heat_map
>>> # Show the signal as colors
>>> before = heat_map(
...     cov,
...     floor,
...     threshold_dbm=-95,
...     walls=walls,
...     placement=placed,
...     critical=[stair],
...     title="As designed",
... )

```

<!-- output: before as das-coverage-before.svg -->
![The floor's predicted downlink in bands: most of the floor is −65 dBm or more, and the stairwell in the southeast corner is mostly under −95 dBm, in orange](../images/das-coverage-before.svg)

## One more antenna

An antenna in the stairwell, fed from a 10 dB coupler on A3's branch, closes the gap. The
stairwell needs the same threshold as the floor, but its antenna covers a small enclosed space
at short range, so it gets there with less EIRP and leaks less onto the floor when it runs
lower. It takes an offset of −6 dB, and balance aims for that instead of a level spread:

```pycon
>>> # Add an antenna in the stair
>>> fixed = parse(
...     "BDA 6dBm/4 > coax:1/2:20 > tap:6(coax:1/2:15 > ant:ceiling-omni:A1 | "
...     "coax:1/2:25 > split:2(coax:1/2:20 > ant:ceiling-omni:A2 | "
...     "coax:1/2:30 > tap:10(coax:1/2:15 > ant:ceiling-omni:S1:-6 | ant:ceiling-omni:A3)))"
... )
>>> # Balance the taps again
>>> b2 = balance(fixed, mhz=869)
>>> placed2 = Placement((*placed.antennas, PlacedAntenna("S1", 44_000, 26_000)))
>>> cov2 = coverage(
...     b2.tree, placed2, mhz=869, outline=floor, walls=walls, critical=[stair], cell_mm=1000
... )
>>> # Now the stair is covered too
>>> shares(cov2, ifc)
Shares(general=1.0, critical=1.0, general_ok=True, critical_ok=True)
>>> # The same map, after
>>> after = heat_map(
...     cov2,
...     floor,
...     threshold_dbm=-95,
...     walls=walls,
...     placement=placed2,
...     critical=[stair],
...     title="With S1",
... )

```

<!-- output: after as das-coverage-after.svg -->
![The same floor with antenna S1 in the stairwell: every cell, the stairwell included, is at −85 dBm or more, and the space between the core and stair walls is weakest](../images/das-coverage-after.svg)

The same bands lay over a data hall's plan: `spaces.floor.floor_plan(layout, coverage=...)`
takes `heat_layer(cov, outline, ...)`.

## What the prediction doesn't grade

A prediction grades signal strength. Delivered audio quality is graded from measurements
only, and the uplink needs the carrier-to-noise ratio that the radio system's owner or the AHJ
sets for its modulation (TIA TSB-88): the library seeds none. The
[how-to guide](../../howto/public-safety-das.md) shows both, and how passive intermodulation
between combined bands is checked against an uplink.

## What's next

RF over fiber links, active and hybrid DAS, and Wi-Fi follow in 0.6 (#448, #373), with
measured surveys read from CSV and the antenna, passive and cable schedules.

## Learn more

- [Design a public safety DAS on one floor](../../howto/public-safety-das.md): the how-to
  guide, with the uplink and intermodulation
- [`network.wireless`](../../reference/network/wireless.md): the package, with
  [`coverage`](../../reference/network/wireless/coverage.md),
  [`erces`](../../reference/network/wireless/erces.md) and
  [`heatmap`](../../reference/network/wireless/heatmap.md)
- [*New feature: a passive DAS in one line, balanced and checked*](2026-12-18-das-trees.md): the
  tree this post starts from

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
