---
date: 2026-12-27T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: pon-split-plans
draft: true
description: "Two PON reference sheets: wavelengths and loss classes at a glance, and split plans to 32 and 64 homes, centralized or cascaded, with the margin the farthest home has left."
tags:
  - network
  - refsheets
---

# PON at a glance, and split plans that fit their class

A passive optical network shares one OLT port among 32 or 64 homes through splitters, and its
optics' loss class sets how much loss the path to the farthest home may have. Two sheets on
the [Reference sheets](../../resources/reference-sheets.md#pon-and-fttx) page cover that: PON at a glance, with
the wavelengths and the loss classes, and a new one on split plans, both computed by
[`network.pon`](../../reference/network/pon/tree.md).

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Class limits are marked "to be verified"
    on the sheets until they are checked against their recommendations.

## Wavelengths and classes

GPON and XGS-PON can share one fiber once GPON's upstream keeps to its narrow band, clear of
XGS-PON's. The PON at a glance sheet draws the bands on one scale and the loss windows of each
class, and works one split against class B+:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("pon-at-a-glance").page("wide")

```

<!-- output: d as pon-split-plans-at-a-glance.svg -->
![The PON at a glance sheet: GPON and XGS-PON wavelength bands on one scale from 1250 to 1600 nm, the loss window of each class, and a 1:32 split worked against class B+](../images/pon-split-plans-at-a-glance.svg)

## Centralized or cascaded

A split plan divides one port in one splitter or in a cascade. The splits cost nearly the same
either way; what decides the plan is the margin the farthest home has left in its class.
[`network.pon.tree`](../../reference/network/pon/tree.md) builds a plan and gives each ONT's
loss. Here are a centralized 1:32 and a 1:4 cascaded into 1:8, each 5 km to the farthest home
over the feeder, the distribution and a 150 m drop, against GPON B+:

```pycon
>>> from ictdesign.network.pon import tree
>>> # The most loss of a plan, and what is left of the budget
>>> def worst(splits, pon_class):
...     plan = tree.gpon(
...         splits,
...         feeder_m=6000.0 if len(splits) == 1 else 5000.0,
...         distribution_m=[1000.0] * (len(splits) - 1),
...         drop_m=150.0,
...     )
...     losses = tree.ont_losses(plan, pon_class=pon_class, write=False)
...     ont = max(losses.values(), key=lambda o: o.loss.nominal_db)
...     return round(ont.loss.nominal_db, 2), round(ont.margin_db, 2)
>>> # One splitter for 32 homes
>>> worst([32], "gpon-b-plus")
(21.75, 6.25)
>>> # Two in a row, 4 then 8: still fine
>>> worst([4, 8], "gpon-b-plus")
(23.45, 4.55)
>>> # 64 homes: it works, with little to spare
>>> worst([8, 8], "gpon-b-plus")
(26.64, 1.36)
>>> # A stronger class leaves room for repairs
>>> worst([8, 8], "gpon-c-plus")
(26.64, 5.36)

```

A 1:64 cascade works on class B+ at that distance, but leaves less than the 3 dB most designs keep
for repairs and aging. C+ keeps it. The split plans sheet tables
the plans to 32 and 64 against GPON B+, C+ and XGS-PON N1, and charts each one's loss:

```pycon
>>> # Draw the sheet
>>> d = sheet("split-plans").page("wide")

```

<!-- output: d as pon-split-plans-plans.svg -->
![The PON split plans sheet: a table of centralized and cascaded plans to 32 and 64 ONTs with the worst ONT's loss and its margin against GPON B+, GPON C+ and XGS-PON N1](../images/pon-split-plans-plans.svg)

50G-PON joins both sheets once its rows are in the library's PON data.

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#pon-and-fttx): the PON sheets, to print or download
- [`network.pon.tree`](../../reference/network/pon/tree.md): split trees, ONT losses and margins
