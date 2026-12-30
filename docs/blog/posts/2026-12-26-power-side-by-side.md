---
date: 2026-12-26T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: power-side-by-side
draft: true
description: "Four reference sheets compare the ways to power ICT at the edge, PoE, Class 2 and 3, fault managed power and -48 V DC, by watts and distance, with DC plants and UPS runtime."
tags:
  - power
  - refsheets
---

# Power for ICT side by side

A camera on a pole, an access point in a ceiling and a radio on a roof all need power, and
there is more than one way to bring it: PoE on the data cable, a Class 2 or 3 circuit, fault
managed power over light cable, or a −48 V DC feed. Four new sheets on the
[Reference sheets](../../resources/reference-sheets.md#power) page compare them, each computed by
[`power`](../../reference/power/poe.md) from the same rows a design checks against.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Code values are marked "to be verified"
    on the sheets until they are checked against their editions.

## Watts at the far end

The power side by side sheet compares the four by what one circuit brings its load over
distance. PoE is assured to the end of a 100 m channel and no farther; its class sets the
power at the device, from [`power.poe`](../../reference/power/poe.md):

```pycon
>>> from ictdesign.power.poe import power_class
>>> # The largest PoE class
>>> c = power_class(8)
>>> # Watts at the device, watts at the switch, on all four pairs
>>> c.pd_w, c.pse_w, c.four_pair
(71.3, 90.0, True)
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("power-side-by-side").page("wide")

```

<!-- output: d as power-side-by-side-compare.svg -->
![The power side by side sheet: a table and a chart of the watts one circuit brings its load over distance for PoE, Class 2 and 3, fault managed power and a -48 V DC feed](../images/power-side-by-side-compare.svg)

The fault managed power sheet covers NEC Class 4: hundreds of volts on light cable, made safe
by checking the line hundreds of times a second, with a reach set by the voltage left at the
receiver.

## The −48 V window

Telecom equipment runs on −48 V DC from rectifiers and a battery string, and every feed must
keep its far end inside the voltage window even with the battery nearly flat.
[`power.dc`](../../reference/power/dc.md) holds the window the DC plants sheet draws:

```pycon
>>> from ictdesign.power.dc import window
>>> # The voltages of a 48 V plant
>>> w = window()
>>> # Lowest, normal, highest, and highest in a fault
>>> w.min_v, w.nominal_v, w.max_v, w.abnormal_max_v
(40.5, 48, 57.0, 60.0)
>>> # Draw the sheet
>>> d = sheet("dc-plants").page("wide")

```

<!-- output: d as power-side-by-side-dc-plants.svg -->
![The -48 V DC plants sheet: a vertical scale of the 40.5 to 57 V window with float and end of discharge marked, and a table of how far each conductor carries a feed at several loads](../images/power-side-by-side-dc-plants.svg)

## UPS modes and runtime

A UPS's mode decides how clean its output is, its redundancy how much of it you can use, and
its battery how long it holds. The UPS sheet gives all three, from
[`power.ups`](../../reference/power/ups.md):

```pycon
>>> from ictdesign.power import ups
>>> # Three kinds of UPS, and their IEC class
>>> [(m.name, m.iec_class) for m in ups.modes()][:3]
[('passive standby', 'VFD'), ('line interactive', 'VI'), ('double conversion', 'VFI')]
>>> # Draw the sheet
>>> d = sheet("ups-topologies").page("wide")

```

<!-- output: d as power-side-by-side-ups.svg -->
![The UPS topologies sheet: tables of UPS modes and their IEC classes, module redundancy and the usable capacity of each, and a chart of battery runtime by load](../images/power-side-by-side-ups.svg)

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#power): the power sheets, to print or download
- [`power.fmp`](../../reference/power/fmp.md): fault managed power links
- [`power.dc`](../../reference/power/dc.md) and [`power.ups`](../../reference/power/ups.md):
  DC plants, UPS load and runtime
