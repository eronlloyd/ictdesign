---
date: 2026-12-24T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: what-plug-is-that
draft: true
description: "Five new reference sheets name the plug in your hand, from N and SMA coax to OSFP, decode a transceiver's name, and show how one parallel port breaks out into several."
tags:
  - parts
  - optical
  - refsheets
---

# What plug is that: connectors and modules from RF to OSFP

A technician holding an unlabeled cord wants one thing: its name. Five new sheets on the
[Reference sheets](../../resources/reference-sheets.md#connectors-and-pluggables) page answer that for every
plug the library draws, from coax connectors on a DAS head end to the parallel modules in an
AI fabric. Each is drawn from the same data the library designs with, so the sheet and the
design never disagree.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today.

## The plug ID card

The plug ID card puts every plug on one portrait page, face on, each with how it latches and
what it carries. It is meant to be printed and kept in a tool bag. It is drawn by
[`refsheets`](../../reference/refsheets.md) from [`parts.plugs`](../../reference/parts/plugs.md):

```pycon
>>> from ictdesign.refsheets import sheet
>>> # Pick the card
>>> s = sheet("plug-id-card")
>>> # It is made for upright paper
>>> s.formats
('letter-portrait', 'a4-portrait')
>>> # Draw it
>>> d = s.page("letter-portrait")

```

<!-- output: d as what-plug-is-that-plug-id-card.svg -->
![The plug ID card: a grid of cards, one for each plug the library draws, its face drawn, with its latch, fiber or contact count and ferrule size](../images/what-plug-is-that-plug-id-card.svg)

## Coax plugs

Coax plugs differ by how they couple, by thread, bayonet or snap-on, and by size: the larger
the connector, the more power it carries. The RF connectors sheet draws N, SMA, RP-SMA, TNC,
QMA, 4.3-10, BNC and F at one scale, face on and from the side. Each comes from a row in
`parts.plugs`, with the coupling thread and the standard it follows:

```pycon
>>> from ictdesign.parts.plugs import rf_plugs
>>> # The radio plugs in the library
>>> sorted(rf_plugs())
['4-3-10', 'bnc', 'n', 'qma', 'rp-sma', 'sma', 'tnc']
>>> # One of them
>>> n = rf_plugs()["n"]
>>> # Its name, how it locks, its thread and its standard
>>> n.name, n.latch, n.thread_mm, n.standard
('N', 'thread', 15.9, 'IEC 61169-16')
>>> # Draw the sheet
>>> d = sheet("rf-connectors").page("letter")

```

<!-- output: d as what-plug-is-that-rf-connectors.svg -->
![The RF and coax connectors sheet: N, SMA, RP-SMA, TNC, QMA, 4.3-10, BNC and F plugs, each face on and from the side at one scale, with its coupling and size](../images/what-plug-is-that-rf-connectors.svg)

The telco and console sheet covers the 6-position jacks, RJ11, RJ14 and RJ25, with the pins
each line uses, and the rollover cable that connects a laptop to a switch's console port.

## A transceiver's name, decoded

An Ethernet module's name says what it does: the rate, then BASE-, then a code for the medium
and reach, then the number of lanes. [`optical.ethernet`](../../reference/optical/ethernet.md)
reads a name the way the sheet explains it:

```pycon
>>> from ictdesign.optical.ethernet import decode
>>> # What a transceiver's name tells you
>>> n = decode("400GBASE-DR4")
>>> n.gbps, n.code, n.lanes, n.medium, n.nominal_reach_m
(400.0, 'DR', 4, 'single-mode fiber', 500)
>>> # Draw the sheet
>>> d = sheet("transceiver-names").page("wide")

```

<!-- output: d as what-plug-is-that-transceiver-names.svg -->
![The transceiver names sheet: 400GBASE-DR4 split into its rate, BASE-, the code DR and its four lanes, then a table of the codes from T to ZR with each one's medium and nominal reach](../images/what-plug-is-that-transceiver-names.svg)

## One port as several

A parallel module sends each lane on its own fiber pair, so a breakout cable splits one port
into several. The breakouts sheet lists each split with its trunk and the connectors at each
end, and `breakouts()` gives the same splits for any parallel module:

```pycon
>>> from ictdesign.optical.ethernet import breakouts
>>> # What an 800G port can split into
>>> [(k, p.name) for k, p in breakouts("800GBASE-DR8")]
[(8, '100GBASE-DR'), (2, '400GBASE-DR4')]
>>> # Draw the sheet
>>> d = sheet("breakouts").page("wide")

```

<!-- output: d as what-plug-is-that-breakouts.svg -->
![The breakouts sheet: a table of parallel modules and the ports each splits into, with the trunk, the fibers per port and the connectors at each end](../images/what-plug-is-that-breakouts.svg)

## Learn more

- [Reference sheets](../../resources/reference-sheets.md#connectors-and-pluggables): the connector and
  pluggable sheets, to print or download
- [`parts.plugs`](../../reference/parts/plugs.md): every plug and its dimensions
- [`optical.ethernet`](../../reference/optical/ethernet.md): Ethernet PMDs, names and breakouts
