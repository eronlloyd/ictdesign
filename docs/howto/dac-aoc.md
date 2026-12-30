---
index: 35
group: "Cabling and fiber"
summary: "direct-attach copper, active optical and breakout cables as assemblies with module ends, part numbers and drawings."
---

# Specify DAC, AOC and breakout cables

A direct-attach copper cable (DAC), an active copper cable or an active optical cable (AOC)
is a cable assembly whose ends are pluggable modules instead of plugs. In
[`cabling.assemblies`](../reference/cabling/assemblies.md) such an end is
`End.of_module("qsfp28")`, a form factor of
[`parts.formfactors`](../reference/parts/formfactors.md), and the assembly gets the same
profile, lanes, part number, line, drawing and spec sheet a fiber cord has. For cords and
trunks, start with [Generate a cable assembly catalog](catalog.md).

## Write one as a line

A line names each end's module, the NetBox cable type (`dac-passive`, `dac-active` or `aoc`)
and the length. A breakout fans one module out to several, with legs:

```pycon
>>> from ictdesign.cabling.build import parse
>>> # Describe the cable in words: one end, the other end, type and length
>>> dac = parse("QSFP28 → 4 × SFP28, dac-passive, 3 m, legs 0.5 m")
>>> dac.name
'QSFP28 to 4 × SFP28 passive DAC breakout, 3 m'
>>> dac.part_number
'QSFP28-4SFP28-DAC-3M-L0.5'
>>> # One plug on one side, four on the other
>>> dac.profile.slug, dac.profile.lanes
('breakout-1c4p-4c1p', 4)
```

Each module's electrical lanes are its positions: a QSFP28's four lanes go one to each SFP28.
A module can't take more lanes than its form factor has, and both ends must be modules.

## Read a part number

The part number reads the same way as a cord's: end A's module, end B's count and module,
`DAC` (passive), `ACC` (active copper) or `AOC`, the length and the legs. Form factor codes
drop the hyphen and write + as P (`QSFPDD`, `SFPP`):

```pycon
>>> from ictdesign.cabling.catalog import from_part_number
>>> # Or start from a part number
>>> aoc = from_part_number("QSFPDD-QSFPDD-AOC-10M")
>>> aoc.name, aoc.type, aoc.profile.slug
('QSFP-DD AOC, 10 m', 'aoc', 'single-1c8p')
>>> from_part_number("OSFP-2QSFP112-ACC-2M-L0.3").name
'OSFP to 2 × QSFP112 active copper cable breakout, 2 m'
```

## Draw it

`assembly_drawing` draws each module 1:1 from its form factor's sizes, the cable between them
and the legs fanning out from the furcation, with the lane map under it:

```pycon
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> d = assembly_drawing(dac)
```

<!-- output: d as dac-breakout.svg -->
![A QSFP28 to 4 × SFP28 passive DAC breakout: the QSFP28 module on the left, a dark twinax cable to a furcation, four legs fanning out to four SFP28 modules, the 3 m length dimensioned and the lanes A1.1 to B1.1 through A1.4 to B4.1 listed below](images/dac-breakout.svg)

`spec_sheet` from [`cabling.catalog`](../reference/cabling/catalog.md) puts it on a catalog
page. A module cable lists its lanes in place of a TIA-568 polarity, which is for fiber:

```pycon
>>> from ictdesign.cabling.assemblies import spec
>>> # Which lane goes to which
>>> dict(spec(aoc))["Lanes"]
'8, end A lane n to its end B lane in order'
```

A DAC or AOC is chosen by its ends and length; an optical module with its own reach and
cages is a transceiver, specified separately and patched with a fiber cord.
