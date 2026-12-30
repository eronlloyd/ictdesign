---
date: 2026-12-24T09:00:00
draft: true
authors:
  - eronlloyd
categories:
  - New features
slug: pon-budget-charts
description: "Check a PON port from the split plan to every ONT's power budget in one call, and draw the split plan and the budget charts that show it."
tags:
  - network
  - optical
---

# New feature: every ONT in the window, from split plan to budget chart

A passive optical network has to land every ONT inside a window. Its path from the OLT has
to lose no more than the loss class allows, so the farthest home still hears the OLT and is
heard. It also has to lose no less than the class's minimum, so the nearest home doesn't
overload a receiver. Between those limits sit the return loss, the reach and the wavelengths
shared with other services. A PON designer usually checks each one in a different
spreadsheet and draws the split plan by hand.
[`network.pon`](../../reference/network/pon.md) checks them all from one model of the
port, and draws the split plan and the budget charts from that same model.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The loss classes are paraphrased from
    ITU-T G.9807.1 and the splitter limits from ITU-T G.671, both free to read. These
    features come with 0.6.

## Who it's for

Outside plant and FTTx designers who size split plans before they walk a route, reviewers
who check a contractor's PON design against the class it claims, and anyone who has to show
which home is worst off and why. Every result comes back as values and as the library's
[`Problem`](../../reference/problems.md) type, so the same check can feed a report, a test
or a web form.

## A port of 32 homes

One XGS-PON port feeds a 1:4 cabinet splitter 5.5 km out, then four 1:8 terminal splitters
400 m beyond it, and 32 homes on 100 m drops.
[`cascaded`](../../reference/network/pon/odn.md) builds that tree:

```pycon
>>> from ictdesign.network.pon import cascaded
>>> # A network with two splitters in a row
>>> odn = cascaded([4, 8], 5500, distribution_m=[400], drop_m=100)
>>> odn
Odn('olt', 37 legs)

```

## One check for the whole port

[`network.pon.check`](../../reference/network/pon/checks.md) runs every analysis on the
port against a class: the most and least loss, each receiver's sensitivity and overload, the
return loss, the reach and the differential distance, the splitters left unused and the
wavelengths. Each problem says what to change:

```pycon
>>> from collections import Counter
>>> from ictdesign.network.pon import check
>>> # Check every home
>>> found = check(odn, pon_class="xgs-pon-n1")
>>> # How many problems of each kind
>>> Counter(p.kind for p in found)
Counter({'overload': 64, 'attenuator': 32})
>>> # The first one: too much light arrives
>>> print(found[0].message)
ont-1: the path can lose as little as 13.6 dB, under the class minimum of 14 dB: add an attenuator.

```

The worst case closes in both directions. The least loss is the problem. With no fiber loss
counted, the two splitters' G.671 minimum alone is under class N1's 14 dB floor, so every
ONT could overload its receiver both ways. Counting the cable's lowest attenuation,
0.25 dB/km, the 6 km of fiber lifts every path over the floor:

```pycon
>>> # An empty list, once the fiber's least loss is counted
>>> check(odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)
[]

```

Where the cable's lowest figure isn't known, plan an attenuator. A short feeder is where the
floor bites, as it does in a building's passive optical LAN.

## Draw the split plan

[`split_plan`](../../reference/network/pon/draw.md) draws the port left to right. Each leg is
labeled with its length, each splitter with the most loss at its outputs, and each ONT with
its own loss, with the worst ONT in red:

```pycon
>>> from ictdesign.network.pon import split_plan
>>> # Draw the splits
>>> d = split_plan(odn, pon_class="xgs-pon-n1")
>>> # The title names the home with the most loss
>>> d.title
'Split plan, XGS-PON class N1: worst ONT ont-1, 26.4 dB'

```

<!-- output: d as pon-post-split-plan.svg -->
![The split plan of one XGS-PON port: the OLT, a 1:4 cabinet splitter 5500 m out, four 1:8 terminal splitters 400 m beyond, and 32 ONTs on 100 m drops, the first in red as the worst](../images/pon-post-split-plan.svg)

## Chart every ONT against the window

[`budget_drawing`](../../reference/network/pon/draw.md) charts every ONT in order of most
loss against the class window. It shows the loss between the class's minimum and maximum,
then the power at the ONU downstream and at the OLT upstream between each receiver's
sensitivity (with the path penalty) and its overload. With the cable's lowest attenuation
counted, every line sits inside its window:

```pycon
>>> from ictdesign.network.pon import budget_drawing
>>> # Chart the budget of every home
>>> chart = budget_drawing(odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)
>>> chart.title
'Power budget per ONT, XGS-PON class N1'

```

<!-- output: chart as pon-post-budget-charts.svg -->
![Three charts over 32 ONTs: the most loss near 27 dB and the least near 15 dB, between the class minimum of 14 dB and maximum of 29 dB; downstream receive power between the ONU's sensitivity and overload; upstream receive power between the OLT's sensitivity and overload](../images/pon-post-budget-charts.svg)

## Learn more

- [`network.pon.checks`](../../reference/network/pon/checks.md): the one check for a port.
- [`network.pon.draw`](../../reference/network/pon/draw.md): the split plan and the budget
  charts.
- [`network.pon.budget`](../../reference/network/pon/budget.md),
  [`network.pon.orl`](../../reference/network/pon/orl.md) and
  [`network.pon.reach`](../../reference/network/pon/reach.md): each analysis on its own.
