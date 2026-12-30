---
date: 2027-01-29T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: private-5g-cbrs
draft: true
description: "How much power a CBRS small cell may radiate, how many share 150 MHz, and what one covers behind concrete, predicted on a floor plan."
tags:
  - network
---

# Private 5G and CBRS in a building

In the United States a building can run its own cellular network without buying spectrum. The
Citizens Broadband Radio Service (CBRS) shares 150 MHz around 3.6 GHz, and a phone or scanner with
band n48 can use it. The price is a power limit, and a database you have to ask first.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The power limits are cited to 47 CFR Part 96 and still need checking against the current text; CBRS rules apply in the United States.

## The band and its limits

```pycon
>>> from ictdesign.network.wireless.bands import band
>>> # Look up the band
>>> n48 = band("n48")
>>> # Its frequencies, sent and received in turn
>>> n48.mhz, n48.duplex
((3550.0, 3700.0), 'tdd')
```

Radar has first claim on it. Next come licensed users, who hold up to 100 MHz of it, and everyone
else shares the rest. A Spectrum Access System (SAS) keeps them apart: each base station, a CBSD
in the rule's words, registers its location and antenna, then transmits on what the SAS grants.

An indoor small cell is normally a Category A device, limited to 30 dBm EIRP in any 10 MHz. The
higher Category B limit of 47 dBm is for outdoor sites (47 CFR 96.41). Our cell uses a 20 MHz
carrier, so it may radiate 33 dBm in all:

```pycon
>>> import math
>>> # The strength allowed on a 20 MHz carrier
>>> carrier_mhz = 20
>>> eirp_dbm = 30 + 10 * math.log10(carrier_mhz / 10)
>>> round(eirp_dbm, 1)
33.0
```

## From EIRP to what a phone reports

A phone doesn't report the carrier's power. It reports the power in one subcarrier, the RSRP. An
NR carrier 20 MHz wide has 51 blocks of 12 subcarriers at 30 kHz spacing, so each one gets a
small share:

```pycon
>>> # That is spread over 612 small carriers
>>> per_subcarrier_dbm = eirp_dbm - 10 * math.log10(51 * 12)
>>> round(per_subcarrier_dbm, 1)
5.1
```

That 28 dB is why an RSRP of −95 dBm is a good signal while the same number on Wi-Fi is nothing.
Compare like with like when you put the two on one plan.

## What one cell covers

Now predict it on a 60 by 30 m floor with a concrete core wall. The antenna's gain is already in
the EIRP, so take it back out of the level we feed it:

```pycon
>>> from ictdesign.network.wireless.antennas import antenna
>>> from ictdesign.network.wireless.coverage import Coverage, Source, predict
>>> from ictdesign.network.wireless.materials import Wall
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> # The antenna
>>> omni = antenna("ceiling-omni")
>>> # A long hall with two concrete walls
>>> floor = ((0, 0), (60_000, 0), (60_000, 30_000), (0, 30_000))
>>> walls = [
...     Wall((24_000, 0), (24_000, 30_000), "concrete", 0.2),
...     Wall((42_000, 0), (42_000, 30_000), "concrete", 0.2),
... ]
>>> # The signal with small cells at these places
>>> def cells(*points):
...     placed = [PlacedAntenna(f"SC{i}", x, y) for i, (x, y) in enumerate(points, 1)]
...     sources = [Source(p.name, omni, p, per_subcarrier_dbm - omni.gain_dbi) for p in placed]
...     found = predict(sources, mhz=3625, outline=floor, walls=walls)
...     return Coverage(3625, 1000, "multi-wall", tuple(found)), Placement(tuple(placed))
>>> # One cell at the left
>>> cov, placed = cells((12_000, 15_000))
>>> # It covers 70 % of the floor
>>> round(cov.share(-95), 2)
0.7
```

```pycon
>>> from ictdesign.network.wireless.heatmap import heat_map
>>> # Show it as colors
>>> d = heat_map(
...     cov, floor, threshold_dbm=-95, walls=walls, placement=placed, title="One CBRS small cell, RSRP"
... )
```

<!-- output: d as private-5g-cbrs-map.svg -->
![The floor in bands of RSRP from one small cell at the west end: strong in its own room, weaker past each of the two concrete walls](../images/private-5g-cbrs-map.svg)

Concrete is hard on 3.6 GHz. Moving the cell to the middle of the floor puts one wall, not two,
between it and either end:

```pycon
>>> # Move it to the middle
>>> middle, at = cells((33_000, 15_000))
>>> # Now it covers all of it
>>> round(middle.share(-95), 2)
1.0
>>> # The weakest place, before and after
>>> min(c.dbm for c in cov.cells), min(c.dbm for c in middle.cells)
(-115.01, -92.49)
```

## Should you?

CBRS suits things that move through a big building and must not drop: scanners, carts, voice
handsets. For laptops at desks, Wi-Fi is cheaper and faster. If the carriers' own phones have to
work indoors, ask about a neutral host arrangement before you design anything, because their
agreement decides the radio.

## Learn more

- [Radio in buildings](2026-12-25-radio-in-buildings.md): which bands a building carries
- [Count, channel and power a floor's Wi-Fi access points](../../howto/wifi-floor.md): the Wi-Fi
  side of the same question
- [`network.wireless.coverage`](../../reference/network/wireless/coverage.md): the prediction
