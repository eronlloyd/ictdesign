---
date: 2027-01-26T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: anatomy-of-a-copper-channel
draft: true
description: "What the 100 m of a twisted-pair channel is made of, how it differs from the permanent link you test, and why thin patch cords shorten the horizontal run."
tags:
  - copper
  - refsheets
---

# Anatomy of a copper channel

"Copper goes 100 meters" is true of the whole channel, patch cords included. The cable in the wall
gets 90 of them. Mixing those up is how a run passes on the day it is tested and drops packets
once someone plugs in a long cord.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Standards values are cited by clause and marked to be verified until they are checked.

## Two lengths, two tests

The channel runs from the switch to the device with every cord in it. The permanent link is what
the installer leaves behind, from the patch panel to the outlet. Each has limits of its own:

```pycon
>>> from ictdesign.copper.transmission import limits
>>> # With cords, and without
>>> for link in ("channel", "permanent-link"):
...     x = limits("Cat 6A", link)
...     print(f"{link}: {x.max_length_m:g} m, {x.max_connections} connections")
channel: 100 m, 4 connections
permanent-link: 90 m, 3 connections
```

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("copper-channel").page("wide")
```

<!-- output: d as anatomy-of-a-copper-channel-sheet.svg -->
![The copper channel sheet: every part from the switch to the device with the permanent link marked, a table of limits, and insertion loss over frequency for each category](../images/anatomy-of-a-copper-channel-sheet.svg)

Certify the permanent link, since the cords will change over the years and the cable won't.

## Thin cords cost distance

Stranded cord loses more per meter than solid cable, and the thinner its wire, the more it loses.
With the full 90 m in the wall, 24 AWG cords can add up to 10 m and 26 AWG cords only 8 m. With a
shorter run in the wall there is room for more cord:

```pycon
>>> from ictdesign.copper.transmission import combined_cord_length_m
>>> # A shorter cable in the wall leaves more for the cords
>>> for horizontal_m in (90, 80, 70):
...     print(horizontal_m, [combined_cord_length_m(horizontal_m, awg) for awg in (24, 26)])
90 [10.0, 8.0]
80 [18.33, 14.67]
70 [26.67, 21.33]
```

This matters most where a floor uses slim 28 AWG cords to save space in the rack. Check what the
cord's maker allows, and shorten the horizontal run before the walls close, not after.

## What frequency does

The chart on the sheet shows the loss each category's channel may have. It climbs with frequency,
and the higher categories run to higher frequencies, which is how they carry 10 Gb/s:

```pycon
>>> # The highest frequency of each category
>>> [(c, limits(c, "channel").max_mhz) for c in ("Cat 5e", "Cat 6", "Cat 6A")]
[('Cat 5e', 100.0), ('Cat 6', 250.0), ('Cat 6A', 500.0)]
```

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#copper): the copper sheets, to print or download
- [Place outlets and link them to the telecom room](../../howto/horizontal-cabling.md): the same
  limits applied to a floor
- [The physical channel](2026-12-21-physical-channel.md): a channel drawn from its parts
- [`copper.transmission`](../../reference/copper/transmission.md): the limits by category
