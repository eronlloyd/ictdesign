---
date: 2026-12-24T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: parts-catalog
description: "Transceivers that know what they plug into, DAC and AOC cables as assemblies, and a parts catalog built from standards data, priced with your own vendor rows."
draft: true
tags:
  - parts
  - optical
  - cabling
---

# New feature: a parts catalog generated from standards, filled with your SKUs

Every optical link ends in a part someone has to order: a transceiver in a switch cage, a
cord between two ports, a cassette in a panel. Each part has to fit the cage, mate the cord,
reach the far end on that fiber and appear on a bill of materials. The parts catalog in
[`optical.transceivers`](../../reference/optical/transceivers.md) and
[`cabling.catalog`](../../reference/cabling/catalog.md) starts every part from published
data: IEEE 802.3 PMDs, the optical MSAs and the SFF, QSFP-DD and OSFP form factor
specifications. You then add the vendor fields only you know.

<!-- more -->

## Transceivers that know what they plug into

A transceiver is a form factor and a PMD: its ports, its fiber, its reach on each fiber
category, its optical connector and polish. The library reads those values from the
standards' own tables, cited row by row in `data/transceivers.toml`:

```pycon
>>> from ictdesign.optical.transceivers import transceiver
>>> # Pick a transceiver
>>> lr4 = transceiver("qsfp28-100gbase-lr4")
>>> # What it is, in one line
>>> lr4.describe()
'100GBASE-LR4 QSFP28, 100G, single-mode 1310 nm, LC/UPC duplex, 10 km'
>>> lr4.part_number
'XCVR-QSFP28-100GBASE-LR4'
```

Because it knows these facts, it can say what won't work: the wrong fiber, a link that's too
long, the wrong cage, or a cord with the wrong polish.

```pycon
>>> # Would it work with this fiber, cage and plug?
>>> for p in lr4.check(fiber="om4", cage="sfp28", polish="apc"):
...     print(p.kind, p.message)
fiber 100GBASE-LR4 QSFP28 is not specified for OM4 fiber; it takes single-mode.
cage A QSFP28 module doesn't fit a SFP28 cage.
polish An APC cord can't mate the UPC port of 100GBASE-LR4 QSFP28: angled and flat end faces don't meet.
```

Its drawing is to scale, from the form factor's MSA dimensions, with an anchor on each
optical port for the cord that plugs into it:

```pycon
>>> from ictdesign.optical.transceivers import transceiver_drawing
>>> # Draw it
>>> d = transceiver_drawing(lr4)
```

<!-- output: d as parts-catalog-lr4.svg -->

![A 100GBASE-LR4 QSFP28 drawn to scale from the top and side, with its pull tab, edge connector and dimensions, and its optical face with an LC duplex receptacle](../images/parts-catalog-lr4.svg)

## DAC and AOC cables are assemblies

A direct-attach copper cable or an active optical cable is a cable assembly whose ends are
modules instead of plugs. It is written as a line, gets a part number that parses back, and
is drawn like any cord:

```pycon
>>> from ictdesign.cabling.build import parse
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> # A copper cable that splits into four
>>> dac = parse("QSFP28 → 4 × SFP28, dac-passive, 3 m, legs 0.5 m")
>>> dac.name, dac.part_number
('QSFP28 to 4 × SFP28 passive DAC breakout, 3 m', 'QSFP28-4SFP28-DAC-3M-L0.5')
>>> # Draw it
>>> d = assembly_drawing(dac)
```

<!-- output: d as parts-catalog-dac.svg -->

![A QSFP28 to four SFP28 passive DAC breakout: the QSFP28 module on the left, its cable splitting into four legs that end in SFP28 modules](../images/parts-catalog-dac.svg)

## A catalog from the standards, priced with your rows

`standards_catalog()` puts every transceiver, a set of DAC and AOC cables and every fiber
adapter, cassette and splitter in one catalog, with no vendor data at all. You read your own
rows into it, and the purchasing fields go only where you gave them:

```pycon
>>> from ictdesign.cabling import catalog
>>> # A catalog of your own, with one part added
>>> cat = catalog.read(
...     """
... [catalog]
... title = "Optics for hall 1"
... [[transceiver]]
... slug = "qsfp28-100gbase-lr4"
... vendor = "Example Optics"
... vendor_part = "EX-100LR4"
... price = 199
... lead_time_days = 14
... """,
...     catalog=catalog.standards_catalog(),
... )
>>> # The parts in it, by kind
>>> len(cat.transceivers), len(cat.assemblies), len(cat.passives), len(cat.vendors)
(31, 5, 14, 1)
>>> # A page for each part
>>> pages = catalog.sheets(cat)
>>> # The page of that transceiver
>>> d = next(p for p in pages if p.title == lr4.part_number)
```

<!-- output: d as parts-catalog-sheet.svg -->

![The spec sheet for the 100GBASE-LR4 QSFP28: its top, side and optical face views, its specification, a purchasing table with the vendor, part number, price and lead time, and the title block](../images/parts-catalog-sheet.svg)

`catalog.write()` turns the same catalog into an index as CSV and HTML, an SVG per sheet and
one PDF. The library never scrapes or ships vendor data. The vendor, price and lead time on
these sheets are the ones you typed.

## Learn more

- [Build a parts catalog from your own vendor data](../../howto/parts-catalog.md), the
  how-to guide for transceiver, cable and passive rows.
- [Specify DAC, AOC and breakout cables](../../howto/dac-aoc.md), on module ends, lanes and
  part numbers.
- [Generate a cable assembly catalog](../../howto/catalog.md), for cords, trunks and kits.
- The reference pages for [`optical.transceivers`](../../reference/optical/transceivers.md),
  [`cabling.catalog`](../../reference/cabling/catalog.md) and
  [`parts.formfactors`](../../reference/parts/formfactors.md).
