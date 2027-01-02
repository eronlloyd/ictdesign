---
date: 2027-01-25T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: will-this-link-pass
draft: true
description: "A loss budget worked line by line for a 2.5 km single-mode link, how much margin is left, and how far each Ethernet application reaches on each fiber type."
tags:
  - optical
  - refsheets
---

# Loss budgets and fiber reach: will this link pass?

Two questions settle most fiber links before anyone pulls a cable: does this application reach that
far on this fiber, and does the light that gets there still have margin? They sound like one
question. They have different answers, and two sheets.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Standards values are cited by clause and marked to be verified until they are checked.

## Add up the loss

A budget is a sum. Here is a 2.5 km single-mode link with a connector at each end and four
splices, against what a 10GBASE-LR pair can take:

```pycon
>>> from ictdesign.optical.budget import (
...     LossInput,
...     PowerInput,
...     calculate_loss,
...     calculate_power,
... )
>>> # 2.5 km of fiber with four splices
>>> link = LossInput(wavelength_nm=1310, length_km=2.5, connector_count=2, splice_count=4)
>>> # Add up its loss
>>> loss = calculate_loss(link)
>>> [(item.label, item.loss_db) for item in loss.items], round(loss.nominal_db, 1)
([('Fiber', 1.0), ('Connectors (mated pairs)', 1.0), ('Splices', 0.4)], 2.4)
>>> # Can these optics take it?
>>> power = calculate_power(PowerInput.from_loss("10gbase-lr", loss))
>>> # The most they can take, and what is left
>>> round(power.max_attenuation_db, 1), round(power.sensitivity_margin_db, 1)
(6.2, 3.8)
>>> # Does it work, and does it keep 3 dB for repairs and aging?
>>> power.passes, power.keeps_margin
(True, True)
```

The parts add up to 2.4 dB, and the optics have 3.8 dB to spare. The library also asks whether that
covers a margin for repairs and aging, 3 dB unless you give another. Here it does. A link that
can't keep the margin still works, so the two answers stay apart.

The sheet shows each line of that sum and where the budget goes:

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> budget = sheet("optical-loss-budget").page("wide")
```

<!-- output: budget as will-this-link-pass-budget.svg -->
![The optical loss budget sheet: the fiber, connector and splice losses added up in equations, a bar of where the budget goes, and the margin left](../images/will-this-link-pass-budget.svg)

These are planning values, the most each part should lose, so a well-built link tests better. When
the margin is thin, look at the connectors first. A pair costs as much as a kilometer or more of
single-mode fiber.

## Check the reach

Loss isn't the only limit. On multimode fiber the pulses spread until they run together, and the
application's reach comes from that. The numbers fall quickly as the rate goes up:

```pycon
>>> from ictdesign.optical.ethernet import pmd
>>> # How far each kind of fiber reaches
>>> for name in ("10GBASE-SR", "100GBASE-SR4", "400GBASE-SR4.2"):
...     print(name, [(fiber, pmd(name).reach_m(fiber)) for fiber in ("OM3", "OM4")])
10GBASE-SR [('OM3', 300), ('OM4', 400)]
100GBASE-SR4 [('OM3', 70), ('OM4', 100)]
400GBASE-SR4.2 [('OM3', 70), ('OM4', 100)]
>>> # Draw the sheet
>>> reach = sheet("fiber-reach").page("wide")
```

<!-- output: reach as will-this-link-pass-reach.svg -->
![The fiber reach sheet: bars of how far each Ethernet application goes on OM3, OM4 and OM5 in meters and on single-mode fiber in kilometers](../images/will-this-link-pass-reach.svg)

A backbone that carried 10 Gb/s over 300 m won't carry 100 Gb/s over the same fiber, however
clean the connectors are. No amount of margin fixes that, so check reach first and loss second.

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#fiber-and-optical): the fiber sheets, to print or download
- [`optical.budget`](../../reference/optical/budget.md): loss and power budgets for your own link
- [Reading an OTDR trace on one page](2027-01-22-otdr-on-one-page.md): what to look for once it
  is built
