---
index: 30
group: "Cabling and fiber"
summary: "part numbers, spec sheets, channel kits and a PDF catalog from a list of SKUs."
---

# Generate a cable assembly catalog

This guide turns a list of SKUs into a catalog: a spec sheet per assembly, a sheet per
channel kit, an index, and one PDF. It builds on the [tutorial](../intro/tutorial01.md) and
uses [`cabling.catalog`](../reference/cabling/catalog.md). PDF output needs reportlab:
`pip install ictdesign[pdf]`. The
[cable assemblies](../blog/posts/2026-12-07-cable-assemblies.md) post on the blog explains the
assemblies a catalog is made of.

Each code block is run as a test, so the output shown here is what you'll see.

## Read a part number

Every assembly has a part number that encodes its fields, and parses back:

```pycon
>>> from ictdesign.cabling import catalog
>>> # Read a part number back into an assembly
>>> cord = catalog.from_part_number("2LCU-2LCU-OS2-3M-B")
>>> cord.name
'LC/UPC–LC/UPC duplex cord, OS2, 3 m'
>>> cord.profile.slug, cord.type, cord.polarity
('trunk-2c1p', 'smf-os2', 'B')
```

Read it left to right: end A is two LC plugs (`2LC`) with a UPC polish (`U`), end B the same,
on OS2 fiber, 3 m long, TIA-568 polarity type B. A multi-fiber plug adds its positions and
pins, and a breakout adds its legs:

```pycon
>>> # A fanout, with legs of half a meter
>>> fanout = catalog.from_part_number("MPO8AM-8LCU-OS2-5M-A-L0.5")
>>> fanout.name
'MPO-8/APC/pinned to 8 × LC/UPC breakout, OS2, 5 m'
>>> fanout.legs.leg_length_m
0.5
```

`A` is APC, `M` is pinned (male) and `F` unpinned (female); `L0.5` is half-meter legs.

## Write an assembly as a line

A part number is a good key but hard to write from memory. [`cabling.build`](../reference/cabling/build.md)
reads the same assembly from one line in the words a spec sheet prints: end A, an arrow, end
B, the cable type and the length, then options such as the polarity type and the legs:

```pycon
>>> from ictdesign.cabling.build import describe, parse
>>> # Or describe it in words, and get the part number
>>> fanout = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> fanout.part_number, fanout.profile.slug
('MPO8AM-8LCU-OS2-5M-A-L0.5', 'breakout-1c8p-8c1p')
>>> describe(catalog.from_part_number("2LCU-2LCU-OS2-3M-B"))
'2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B'
```

`describe` writes the line back, so a line, an assembly and its part number turn into each
other without losing anything. Plain ASCII works on input (`->` for the arrow, `x` for the
count), and `describe` always writes the canonical form. Colors take their TIA-598 names and
are stored as hex, as NetBox stores them:

```pycon
>>> from ictdesign.cabling.build import describe, parse
>>> # Color and label are kept, and aren't part of the number
>>> cord = parse('RJ45 -> RJ45, Cat6A, 3 m, color Blue, label "PP-A01:12"')
>>> cord.color, cord.part_number
('0072ce', 'RJ45-RJ45-C6A-3M-A')
>>> describe(cord)
'RJ45 → RJ45, Cat6A, 3 m, type A, color Blue, label "PP-A01:12"'
```

A breakout whose legs end in different plugs lists end B's groups with `+`, in the line and
in the part number alike:

```pycon
>>> from ictdesign.cabling.build import parse
>>> parse("MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, OS2, 5 m, legs 0.5 m").part_number
'MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5'
```

When a line is wrong, the error points at the words it is about and says how to fix them, so
a person or an agent can correct it in one step. `diagnose` lists every problem instead of
raising the first:

```pycon
>>> from ictdesign.cabling.build import diagnose
>>> # What is wrong with a description, and how to fix it
>>> for problem in diagnose("MPO-12/PC → 12 × LC/APC, OM4, 15 m, legs 0.5 m"):
...     print(problem)
End A: an MPO-12 plug is pinned or unpinned. Add /pinned or /unpinned.
  MPO-12/PC → 12 × LC/APC, OM4, 15 m, legs 0.5 m
  ^^^^^^^^^
End B: APC is for single-mode fiber, not mmf-om4. Use PC or UPC, or a single-mode cable (OS2).
  MPO-12/PC → 12 × LC/APC, OM4, 15 m, legs 0.5 m
              ^^^^^^^^^^^
```

The same assembly can be built the way a [schematic](../blog/posts/2026-12-08-schematics.md)
is drawn, adding end A, the cable, a fanout and end B in order:

```pycon
>>> from ictdesign.cabling.build import Build, Cable, Fanout, Plug
>>> # The same fanout built up part by part
>>> with Build() as b:
...     b += Plug("MPO-8").apc().pinned()
...     b += Cable("OS2").length(5).polarity("A")
...     b += Fanout(8).legs(0.5)
...     b += Plug("LC").upc()
>>> str(b)
'MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m'
>>> b.assembly() == fanout
True
```

## List the SKUs

A catalog is TOML (or CSV) with a row per SKU. A row is a part number, a line (`text`), or the
fields that make one, and the part number is worked out for you:

```pycon
>>> skus = """
... [catalog]
... title = "Single-mode assemblies"
... company = "Example Cabling Co."
... date = "2026-12-06"
...
... [[sku]]
... part_number = "2LCU-2LCU-OS2-3M-B"
...
... [[sku]]
... part_number = "2LCU-2LCU-OS2-1.2KM-B"
... name = "Permanent link, OS2, 1.2 km"
...
... [[sku]]
... a = "mpo"
... a_polish = "apc"
... a_pins = "pinned"
... b = "lc"
... b_polish = "upc"
... type = "smf-os2"
... fibers = 8
... length = 5
... leg_length_m = 0.5
... """
>>> # Read a whole catalog from text
>>> cat = catalog.read(skus)
>>> [a.part_number for a in cat.assemblies]
['2LCU-2LCU-OS2-3M-B', '2LCU-2LCU-OS2-1.2KM-B', 'MPO8AM-8LCU-OS2-5M-A-L0.5']
>>> # An empty list: every entry can be built
>>> cat.problems
[]
```

## Catch impossible SKUs

A row that can't be built is reported with its table (`sku` or `kit`) and row number and left
out, never guessed. An LC/APC end on multimode fiber, or an MPO without pins:

```pycon
>>> # Two entries that can't be made, each with the reason
>>> bad = catalog.read("""
... [[sku]]
... part_number = "2LCA-2LCU-OM4-2M-B"
... [[sku]]
... part_number = "MPO12P-MPO12PF-OM4-15M-B"
... """)
>>> for p in bad.problems:
...     print(p.kind, *p.refs, p.message)
sku 1 2LCA-2LCU-OM4-2M-B End A: APC is for single-mode fiber, not mmf-om4.
sku 2 MPO12P-MPO12PF-OM4-15M-B End A: an MPO-12 plug is pinned or unpinned.
>>> bad.assemblies
[]
```

## Draw a spec sheet

`spec_sheet()` draws a landscape page: the assembly at the left, its specification and
performance at the right, and a title block. Performance comes from the standards the library
carries: connector grades (IEC 61753-1), cabled attenuation (TIA-568.3), and the TIA-598 jacket
and TIA-568 housing colors:

```pycon
>>> # The figures for a specification sheet
>>> for row in catalog.performance(fanout):
...     print(*row, sep=": ")
Insertion loss, per mated pair: ≤ 0.5 dB, mean ≤ 0.25 dB (grade C)
Return loss, end A: ≥ 60 dB (grade 1)
Return loss, end B: ≥ 45 dB (grade 2)
Cable attenuation: 1 dB/km at 1310 and 1550 nm
Jacket color: Yellow
Connector housing: Green / Blue
>>> # One sheet, numbered within its set
>>> sheet = catalog.spec_sheet(cat.assemblies[2], cat, sheet="3 of 4")
>>> sheet.view
(0, 0, 279.4, 215.9)
```

<!-- output: sheet as spec-sheet.svg -->

![A spec sheet for an MPO-8 breakout](images/spec-sheet.svg)

The sheet is a drawing like any other, in millimeters: `svg_file()` writes it as SVG, and
`draw.pdf.pdf_pages()` as a PDF page at 1:1.

## Sell a hybrid cable

A hybrid cable carries fiber and DC power pairs under one jacket: an assembly with `power`
([`cabling.assemblies`](../reference/cabling/assemblies.md), and
[Write cabling and racks as text](text.md#a-hybrid-cable)). A row whose line or part number
joins power conductors to its fiber with `+` is one: it goes to `assemblies` with the rest,
checked as any assembly is, and its sheet draws the one jacket breaking out into the fiber and the power
pairs, and lists the power conductors' resistance from
[`power.conductors`](../reference/power/conductors.md):

```pycon
>>> from ictdesign.cabling import catalog
>>> # Hybrid cables: fibers and power in one jacket
>>> cables = catalog.read(
...     """
... [[sku]]
... text = "2 × LC/UPC → 2 × LC/UPC, OS2 + 2 × 12 AWG Cu stranded, 30 m, type B"
... label = "Camera 4"
...
... [[sku]]
... part_number = "2LCU-2LCU-OS2+2X16AWGCU-50M-B"
... """
... )
>>> [(a.part_number, a.power[0].text) for a in cables.assemblies]
[('2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B', '2 × 12 AWG Cu stranded'), ('2LCU-2LCU-OS2+2X16AWGCU-50M-B', '2 × 16 AWG Cu')]
>>> for row in catalog.hybrid_rows(cables.assemblies[1]):
...     print(*row, sep=": ")
Cable types: smf-os2
Length: 50 m
Fiber: 2 × LC/UPC → 2 × LC/UPC
Profile, polarity: trunk-2c1p, type B
Power conductors: 2 × 16 AWG Cu
Resistance: 13.17 Ω/km at 20 °C
Out and back: 1.32 Ω over 50 m
>>> sheet = catalog.spec_sheet(cables.assemblies[0], cables, sheet="1 of 2")
```

<!-- output: sheet as hybrid-spec-sheet.svg -->

![A spec sheet for a hybrid cable: one jacket breaking out into duplex LC legs and a pair of bare power conductors at each end](images/hybrid-spec-sheet.svg)

In the index a hybrid's cable type is its fiber's and its power conductors', joined by `+`.
A kit lists it by its part number like any assembly; the channel's loss is the fiber's, and
its parts list counts the hybrid cable once:

```pycon
>>> # A kit is a list of assemblies and parts with one number
>>> kits = catalog.read(
...     """
... [[kit]]
... name = "Camera feed"
... part_number = "KIT-CAM-1"
... items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter",
...          "2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B"]
... """,
...     catalog=cables,
... )
>>> catalog.kit_bom(kits.kits[0])
[('2LCU-2LCU-OS2-3M-B', '× 1'), ('LC adapter', '× 1'), ('2LCU-2LCU-OS2+2X12AWGCUSTR-30M-B', '× 1')]
```

## Add a channel kit

A kit is a channel sold under one part number. List its items in order, by part number or join
slug, and the sheet adds its parts list and loss budget:

```pycon
>>> # A kit can be a whole link, and then it has a loss
>>> cat = catalog.read(
...     """
... [[kit]]
... name = "Building 1 to building 2, OS2"
... part_number = "KIT-OS2-1200M"
... items = ["2LCU-2LCU-OS2-3M-B", "lc-adapter", "2LCU-2LCU-OS2-1.2KM-B",
...          "lc-adapter", "2LCU-2LCU-OS2-3M-B"]
... """,
...     catalog=cat,
... )
>>> kit = cat.kits[0]
>>> catalog.kit_bom(kit)
[('2LCU-2LCU-OS2-3M-B', '× 2'), ('LC adapter', '× 2'), ('2LCU-2LCU-OS2-1.2KM-B', '× 1')]
>>> round(kit.channel.total_loss(1310), 2)
2.71
```

### Write a kit as text

A kit's channel can also be written as text, one item a line, with
[`cabling.chain`](../reference/cabling/chain.md): the ports at the ends, each assembly by its
line, part number or slug, and each join by its slug. Give the row a `text` in place of
`items`:

```pycon
>>> from ictdesign.cabling import catalog
>>> from ictdesign.cabling.channels import channel_drawing
>>> # Or write the link in text, from switch to server
>>> kits = catalog.read(
...     '''
... [[kit]]
... name = "Switch to server, OM4"
... part_number = "KIT-OM4-SRV"
... text = """
... equipment Switch, 2 × LC/UPC
... 2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
... part lc-adapter, panel AD02-35
... 2 × LC/UPC → 2 × LC/UPC, OM4, 3 m, type B
... equipment Server, 2 × LC/UPC
... """
... '''
... )
>>> kit = kits.kits[0]
>>> kit.channel.length_m, kits.problems
(5.022, [])
>>> d = channel_drawing(kit.channel)
```

<!-- output: d as kit-from-text.svg -->
![The kit's channel drawn from its text: switch, cord, adapter, cord, server](images/kit-from-text.svg)

A line the library can't use is a problem on the kit's row, with the item it is about and how
to fix it, as for an assembly's line.

## Write the catalog

`write()` puts everything in a folder: an index as CSV and HTML, an SVG per sheet, and the
whole catalog as one PDF:

```pycon
>>> import tempfile
>>> from pathlib import Path
>>> # Write the sheets and the index to a folder
>>> folder = Path(tempfile.mkdtemp())
>>> files = catalog.write(cat, folder)
>>> sorted(p.relative_to(folder).as_posix() for p in files)  # doctest: +NORMALIZE_WHITESPACE
['catalog.pdf', 'index.csv', 'index.html', 'sheets/2LCU-2LCU-OS2-1.2KM-B.svg',
 'sheets/2LCU-2LCU-OS2-3M-B.svg', 'sheets/KIT-OS2-1200M.svg',
 'sheets/MPO8AM-8LCU-OS2-5M-A-L0.5.svg']
>>> print(catalog.index_csv(cat).splitlines()[1])
2LCU-2LCU-OS2-3M-B,"LC/UPC–LC/UPC duplex cord, OS2, 3 m",smf-os2,trunk-2c1p,2 × LC/UPC,2 × LC/UPC,3 m,B
```

Sheets are numbered through the catalog, so the PDF reads as one document. Change a row and
run it again, and every sheet, the index and the PDF change with it.

The whole flow, as a script you can run on your own SKU list, is
[`examples/catalog/make_catalog.py`](https://github.com/eronlloyd/ictdesign/tree/main/examples/catalog),
with an example `skus.toml`:

```console
$ python examples/catalog/make_catalog.py skus.toml catalog --page A4
Assemblies: 5, kits: 1, problems: 0. 9 files written to catalog/
```
