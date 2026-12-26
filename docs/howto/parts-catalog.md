---
index: 36
group: "Cabling and fiber"
summary: "transceivers, cables and passives with your own vendor fields, drawn as spec sheets and an index."
---

# Build a parts catalog from your own vendor data

A catalog in [`cabling.catalog`](../reference/cabling/catalog.md) holds more than cords and
trunks. It lists transceivers from
[`optical.transceivers`](../reference/optical/transceivers.md), DAC and AOC cables (see
[Specify DAC, AOC and breakout cables](dac-aoc.md)) and passive parts from
[`parts.joins`](../reference/parts/joins.md): adapters, cassettes and splitters. Every part
starts from standards data, and you add what only you know: who sells it, their part
number, the price you pay and how long it takes to arrive. The library never fills those in.
For assemblies, part numbers and kits, start with
[Generate a cable assembly catalog](catalog.md).

Each code block is run as a test, so the output shown here is what you'll see.

## Start from the standards

`standards_catalog()` builds a sample catalog from the library's data alone: every
transceiver, a set of DAC and AOC cables, and every fiber adapter, cassette and splitter.
It has no vendor fields:

```pycon
>>> from ictdesign.cabling import catalog
>>> std = catalog.standards_catalog()
>>> len(std.transceivers), len(std.assemblies), len(std.passives), std.vendors
(31, 5, 14, {})
>>> std.transceivers[0].part_number
'XCVR-SFP+-10GBASE-SR'
```

## Add your rows

A `[[transceiver]]` row names a module by its slug or its generic part number; a `[[cable]]`
row is a SKU row, written as a line; a `[[passive]]` row names a part by its slug and may give
your own part number. Any of them can add `vendor`, `vendor_part`, `price`, `currency`
(default USD) and `lead_time_days`:

```pycon
>>> mine = catalog.read("""
... [catalog]
... title = "Optics and cords"
... company = "Example Integrators"
... [[transceiver]]
... slug = "qsfp28-100gbase-lr4"
... vendor = "Example Optics"
... vendor_part = "EX-100LR4"
... price = 199
... lead_time_days = 14
... [[cable]]
... text = "QSFP28 → 4 × SFP28, dac-passive, 3 m, legs 0.5 m"
... vendor = "Example Cables"
... price = 42.5
... [[passive]]
... slug = "cassette-mpo12-lc12"
... part_number = "CAS-12LC"
... price = 85
... lead_time_days = 21
... """)
>>> mine.problems
[]
>>> [t.part_number for t in mine.transceivers], [p.part_number for p in mine.passives]
(['XCVR-QSFP28-100GBASE-LR4'], ['CAS-12LC'])
>>> mine.vendors["XCVR-QSFP28-100GBASE-LR4"].rows()
[('Vendor', 'Example Optics'), ('Vendor part number', 'EX-100LR4'), ('Unit price', '199.00 USD'), ('Lead time', '14 days')]
```

To price parts the standards catalog already lists, read your rows into it: a row for a part
it has adds your fields without listing the part twice.

```pycon
>>> priced = catalog.read(
...     """
... [[transceiver]]
... slug = "qsfp28-100gbase-sr4"
... price = 89
... """,
...     catalog=catalog.standards_catalog(),
... )
>>> len(priced.transceivers), priced.vendors["XCVR-QSFP28-100GBASE-SR4"].price
(31, 89.0)
```

## Catch bad rows

A row the library can't use becomes a problem with its row number, and the rest are kept:

```pycon
>>> bad = catalog.read("""
... [[transceiver]]
... slug = "qsfp28-100gbase-zr"
... [[passive]]
... slug = "lc-adapter"
... price = "call us"
... """)
>>> for p in bad.problems:
...     print(p.kind, *p.refs, p.message[:60])
transceiver 1 qsfp28-100gbase-zr No transceiver 'qsfp28-100gbase-zr'; use one of sfp-plus-10g
passive 1 lc-adapter price is a number and lead_time_days a whole number of days.
```

## Read the index

The index gives a row for every SKU. A transceiver shows its form factor, optical connector
and reach; a passive part its kind and its two sides. When the catalog has your purchasing
fields, four columns follow:

```pycon
>>> catalog.header(mine)[-4:]
('Vendor', 'Vendor part number', 'Unit price', 'Lead time')
>>> for row in catalog.index(mine):
...     print(row[0], row[2], row[3], row[-2])
QSFP28-4SFP28-DAC-3M-L0.5 dac-passive breakout-1c4p-4c1p 42.50 USD
XCVR-QSFP28-100GBASE-LR4 transceiver qsfp28 199.00 USD
CAS-12LC passive cassette 85.00 USD
```

## Draw the sheets

`sheets()` draws a page for every SKU, numbered through the catalog. A transceiver's sheet
has its top, side and optical face views to scale, its specification and, when you gave
them, its purchasing fields:

```pycon
>>> pages = catalog.sheets(mine)
>>> [p.title for p in pages]
['QSFP28-4SFP28-DAC-3M-L0.5', 'XCVR-QSFP28-100GBASE-LR4', 'CAS-12LC']
>>> d = pages[1]
```

<!-- output: d as parts-catalog-transceiver.svg -->

![A spec sheet for a 100GBASE-LR4 QSFP28 with its top, side and optical face views, its specification and a purchasing table](images/parts-catalog-transceiver.svg)

A passive part's sheet draws it from the side with a row per port:

```pycon
>>> d = catalog.passive_sheet(mine.passives[0], mine, sheet="3 of 3")
```

<!-- output: d as parts-catalog-cassette.svg -->

![A spec sheet for an MPO-12 to LC cassette drawn from the side, with its specification and purchasing table](images/parts-catalog-cassette.svg)

`write()` puts the index, the sheets and the PDF in a folder, as for any catalog
([Write the catalog](catalog.md#write-the-catalog)). Prices and lead times change; keep your
rows in their own file and read them in each time, so the standards data and your own stay
apart.
