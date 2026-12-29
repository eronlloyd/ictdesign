---
date: 2026-12-25T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: radio-in-buildings
draft: true
description: "Four reference sheets for in-building radio: the bands a DAS carries on one axis, coax and passive loss, dB rules of thumb, and a public safety link budget worked end to end."
tags:
  - network
  - refsheets
---

# Radio in buildings: bands, coax loss and dB rules of thumb

An in-building radio system is a chain of decibels: a booster's output, less the coax, the
couplers and the splitters, plus the antenna's gain, less the path to a radio at the edge of
the floor. Four new sheets on the [Reference sheets](../../resources/reference-sheets.md#wireless-and-das) page
put that chain on paper, each computed by
[`network.wireless`](../../reference/network/wireless/rf.md) from the same data a design uses.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. Band edges, coax loss and fire code
    levels are marked "to be verified" on the sheets until they are checked against their
    sources.

## The bands on one axis

The radio bands sheet puts every band an in-building system carries on one log frequency
axis, from VHF land mobile radio at 150 MHz to Wi-Fi at 7 GHz, with which way each half runs.
Each band is a row in [`network.wireless.bands`](../../reference/network/wireless/bands.md):

```pycon
>>> from ictdesign.network.wireless.bands import band
>>> # Look up a radio band
>>> b = band("ps-800")
>>> # Its frequencies down and up
>>> b.name, b.downlink_mhz, b.uplink_mhz
('800 MHz public safety and SMR', (851.0, 869.0), (806.0, 824.0))
>>> from ictdesign.refsheets import sheet
>>> # Draw the sheet
>>> d = sheet("radio-bands").page("wide")

```

<!-- output: d as radio-in-buildings-bands.svg -->
![The radio bands sheet: public safety, cellular, CBRS and Wi-Fi bands on one log frequency axis from 150 MHz to 7 GHz, each with its downlink and uplink halves](../images/radio-in-buildings-bands.svg)

## dB rules of thumb

Every 3 dB doubles or halves the power, and every 10 dB multiplies it by ten, so a link adds
and subtracts in dB. In free space, doubling the distance costs 6 dB, and 5 GHz loses about
7 dB more than 2.4 GHz over the same path, before any wall.
[`rf`](../../reference/network/wireless/rf.md) and
[`propagation`](../../reference/network/wireless/propagation.md) give the numbers the RF
basics sheet prints:

```pycon
>>> from ictdesign.network.wireless import rf
>>> from ictdesign.network.wireless.propagation import free_space_db
>>> # 46 dBm in watts, and one watt in dBm
>>> round(rf.dbm_to_w(46), 1), rf.w_to_dbm(1.0)
(39.8, 30.0)
>>> # Twice the distance costs 6 dB
>>> round(free_space_db(20, 2437) - free_space_db(10, 2437), 1)
6.0
>>> # 5 GHz loses 7 dB more than 2.4 GHz
>>> round(free_space_db(10, 5500) - free_space_db(10, 2437), 1)
7.1
>>> # Draw the sheet
>>> d = sheet("rf-basics").page("wide")

```

<!-- output: d as radio-in-buildings-rf-basics.svg -->
![The RF basics sheet: a table of power levels from +46 dBm to the noise floor with what each is, then free-space path loss by distance and band](../images/radio-in-buildings-rf-basics.svg)

The DAS passives sheet does the same for the parts in the riser: coax loses more as frequency
rises, a splitter costs 3 dB a doubling, and a coupler taps a little off and passes the rest
on.

## A link budget, worked

The DAS link budget sheet follows one passive public safety tree at 800 MHz from the booster
through its coax, a coupler and a splitter to three ceiling antennas, then to a radio at the
edge of the weakest antenna's area and back. The tree is one line of text that
[`network.wireless.das`](../../reference/network/wireless/das.md) reads, and its downlink gives
each antenna's power per channel:

```pycon
>>> from ictdesign.network.wireless.das import downlink, parse
>>> # The amplifier, the cables and three antennas, as text
>>> tree = parse(
...     "BDA 27dBm/4 > coax:7/8:40 > tap:7(coax:1/2:15 > ant:ceiling-omni:A1 | "
...     "coax:7/8:30 > split:2(coax:1/2:20 > ant:ceiling-omni:A2 | "
...     "coax:1/2:30 > ant:ceiling-omni:A3))"
... )
>>> # What each antenna sends out
>>> for a in downlink(tree, mhz=869.0).antennas:
...     print(a.name, a.eirp_per_channel_dbm)
A1 14.4
A2 15.77
A3 15.11
>>> # Draw the sheet
>>> d = sheet("das-link-budget").page("wide")

```

<!-- output: d as radio-in-buildings-das-link-budget.svg -->
![The DAS link budget sheet: a block diagram of the BDA, coax, coupler, splitter and three antennas, then the downlink to a radio at the weakest antenna's edge graded against the fire code's least level, and the talk-back uplink against the noise floor](../images/radio-in-buildings-das-link-budget.svg)

A1, behind the coupler, radiates least, so the sheet follows it to the edge of its area and
grades the level there against the fire code's least signal.

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#wireless-and-das): the wireless and DAS sheets, to
  print or download
- [`network.wireless.das`](../../reference/network/wireless/das.md): DAS trees, downlink and
  uplink
- [`network.wireless.bands`](../../reference/network/wireless/bands.md): the bands and their
  sources
