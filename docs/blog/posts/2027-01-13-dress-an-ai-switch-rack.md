---
date: 2027-01-13T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: dress-an-ai-switch-rack
draft: true
description: "Five hundred cables in one leaf rack: split each switch down the middle, bundle by far rack, and number the bundles in the order they go in."
tags:
  - cabling
---

# New feature: five hundred cables in one rack, in order

Eight leaf switches sit in eight rack units, with 64 ports on each. That is 508 cables in
the space of a small suitcase. The first person to replace a switch finds out whether anyone
planned them. [`cabling.dressing`](../../reference/cabling/dressing.md) plans them from the design
and draws the rack.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today.

## Half to each side

The rule is simple. The left half of each switch leaves to the left, and the right half to the
right. Cables to the same far rack share a bundle.

```pycon
>>> from ictdesign.cabling.dressing import dress, dressing_drawing
>>> from ictdesign.network.netbox import superpod_build
>>> # Lay the cables of one rack in bundles
>>> rack = dress(superpod_build("dgx-b200"), "SU1-NET")
>>> # Draw it
>>> d = dressing_drawing(rack)
```

<!-- output: d as rack-dressing-post.svg -->
![The front of a rack of eight leaf switches: bundles to the server racks leave each switch's left half, one thick bundle to the spine rack leaves each right half, and all of them turn up the sides to the top](../images/rack-dressing-post.svg)

## Numbered to install

The numbers are the order of work. Bundles that leave the rack go first, from the lowest switch up,
so nobody threads a new bundle behind an old one. Bundles that stay in the rack go last. Each one
knows its ties and straps:

```pycon
>>> # The first bundle
>>> b = rack.bundles[0]
>>> # Where it goes, its cables, and the length of its strap
>>> b.number, b.switch, b.far, b.count, b.strap_mm
(1, 'su1-r8-leaf1', 'SU1-R01', 4, 49)
```

## It checks the rack too

```pycon
>>> from ictdesign.cabling.dressing import check
>>> # Is there room for the cables?
>>> print(check(rack)[0].message)
SU1-NET has 0U clear at the top: leave about 4U for the cables to turn.
```

Our own sample cluster fails. Its switches fill the top of the rack, where the cables need to turn.
Better to learn that from a design than from a lift.

## Learn more

- [Dress the cables of an AI switch rack](../../howto/rack-dressing.md): bundles, ties, labels and
  checks
- [`cabling.dressing`](../../reference/cabling/dressing.md): the reference
- [Test the fabric you built](2027-01-12-cable-validation.md) once the cables are in
