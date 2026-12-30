---
date: 2026-12-12T22:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: assembly-lines
description: "Write a cable assembly in one line of text, in the words of a spec sheet, and read it back into the model the library checks and draws."
tags:
  - cabling
---

# New feature: cable assemblies in one line of text

A cable assembly takes a dozen fields to describe: the plug on each end, its polish and pins,
how many plugs, the cable type, the length, the polarity and, for a breakout, its legs.
[Part numbers](../../howto/catalog.md#read-a-part-number) pack them into a key such as
`MPO8AM-8LCU-OS2-5M-A-L0.5`, which is good for a catalog and hard to write from memory.
[`cabling.build`](../../reference/cabling/build.md) adds a form that people and agents can
both read and write: one line, in the words a spec sheet already prints.

<!-- more -->

## One line per assembly

A line names end A, an arrow, end B, the cable type and the length, then any options:

```pycon
>>> from ictdesign.cabling.build import describe, parse
>>> # A cable in one line of text
>>> fanout = parse("MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m")
>>> # Its layout and its part number
>>> fanout.profile.slug, fanout.part_number
('breakout-1c8p-8c1p', 'MPO8AM-8LCU-OS2-5M-A-L0.5')
>>> # Its full name
>>> fanout.name
'MPO-8/APC/pinned to 8 × LC/UPC breakout, OS2, 5 m'
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> # Draw it
>>> d = assembly_drawing(fanout)
```

<!-- output: d as line-fanout.svg -->
![The MPO-8/APC pinned to eight LC/UPC breakout drawn from the line: a green MPO plug on the left, 5 m of yellow single-mode cable to a furcation, eight legs of 0.5 m each ending in a blue LC plug, both end faces enlarged and the lane map below](../images/line-fanout.svg)

The result is an ordinary [`Assembly`](2026-12-07-cable-assemblies.md), so it draws, checks,
goes into a bill of materials and exports to NetBox like any other. `describe` writes the line
back, and the line, the assembly and its part number turn into one another without losing
anything:

```pycon
>>> from ictdesign.cabling.build import describe, parse
>>> from ictdesign.cabling.catalog import from_part_number
>>> # It works the other way too, from a part number
>>> for pn in ("2LCU-2LCU-OS2-3M-B", "MPO12PF-MPO12PF-OM4-15M-B", "RJ45-RJ45-C6A-3M-A"):
...     print(describe(from_part_number(pn)))
2 × LC/UPC → 2 × LC/UPC, OS2, 3 m, type B
MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 15 m, type B
RJ45 → RJ45, Cat6A, 3 m, type A
```

Input can be plain ASCII (`->` for the arrow and `x` for the count), and `describe` always
writes the canonical form. A two-fiber cord can say `A-to-B` for type B. Colors take their
TIA-598 names (`color Blue`, `color Aqua`) and are stored as hex, as NetBox stores them.

## Errors an agent can fix in one step

A line written by a person or an agent is usually nearly right. When it isn't, the error
points at the words it is about and says what to change:

```pycon
>>> from ictdesign.cabling.build import BuildError, parse
>>> # A typing mistake
>>> try:
...     parse("2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m")
... except BuildError as e:
...     print(e)
“OM6” is not a cable type. Did you mean OM5?
  2 x LC/UPC -> 2 x LC/UPC, OM6, 3 m
                            ^^^
```

The library's design checks report the same way, so one loop handles a typo and a wrong
design alike. `diagnose` lists every problem instead of stopping at the first:

```pycon
>>> from ictdesign.cabling.build import diagnose
>>> # Two mistakes at once, each with a hint
>>> for problem in diagnose("MPO-12/PC → 12 × LC/APC, OM4, 15 m, legs 0.5 m"):
...     print(problem.message, problem.hint)
End A: an MPO-12 plug is pinned or unpinned. Add /pinned or /unpinned.
End B: APC is for single-mode fiber, not mmf-om4. Use PC or UPC, or a single-mode cable (OS2).
```

Each `BuildError` carries its `span` and `hint` as fields too, so a program can underline the
words or apply the fix itself.

## Or add it piece by piece, like a schematic

[Single line diagrams](2026-12-08-schematics.md) are drawn by adding elements one after
another. An assembly can be built the same way: end A, the cable, a fanout for a breakout and
end B, in the order the drawing shows them, left to right:

```pycon
>>> from ictdesign.cabling.build import Build, Cable, Fanout, Plug
>>> # Or build it in code, piece by piece
>>> with Build() as b:
...     b += Plug("MPO-8").apc().pinned()
...     b += Cable("OS2").length(5).polarity("A").color("Yellow")
...     b += Fanout(8).legs(0.5).stagger(0.1)
...     b += Plug("LC").upc()
>>> # The same cable as text
>>> str(b)
'MPO-8/APC/pinned → 8 × LC/UPC, OS2, 5 m, type A, legs 0.5 m, stagger 0.1 m, color Yellow'
>>> # Its part number
>>> b.assembly().part_number
'MPO8AM-8LCU-OS2-5M-A-L0.5S0.1'
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> # Draw it
>>> built = assembly_drawing(b.assembly())
```

<!-- output: built as line-builder.svg -->
![The same breakout built piece by piece, with its legs staggered by 0.1 m: the green MPO plug, the yellow cable, the furcation and eight blue LC plugs](../images/line-builder.svg)

The builder writes a line and parses it, so its checks and messages are the line's.

## Different plugs on different legs

A breakout can end in more than one kind of plug: four LC legs for one panel and four SC
legs for another. End B lists its groups joined by `+`, and the part number does the same:

```pycon
>>> from ictdesign.cabling.build import parse
>>> # Two kinds of plug on one end
>>> mixed = parse("MPO-8/APC/pinned → 4 × LC/UPC + 4 × SC/UPC, OS2, 5 m, legs 0.5 m")
>>> mixed.part_number
'MPO8AM-4LCU+4SCU-OS2-5M-A-L0.5'
>>> # The plug on each leg
>>> [e.connector for e in mixed.ends("B")]
['lc', 'lc', 'lc', 'lc', 'sc', 'sc', 'sc', 'sc']
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> # Draw it
>>> mixed_drawing = assembly_drawing(mixed)
```

<!-- output: mixed_drawing as line-mixed.svg -->
![A breakout with mixed legs: a green MPO-8 plug, the yellow cable and a furcation, then four legs ending in LC/UPC plugs and four ending in larger SC/UPC plugs, numbered 1 to 8](../images/line-mixed.svg)

It is an ordinary fiber assembly with one more field, `b_mixed`, so it draws each leg with
its own plug and checks each port it is cabled to against that leg's plug. In the builder,
give each `Plug` after the `Fanout` its count.

## One string everywhere

The line names an assembly the same way wherever it goes:

- **Catalogs:** a SKU row can be `text = "..."`, beside a part number or the fields.
- **TRACE records:** a [connection's](2026-12-10-trace.md) `assembly` can be a line or a part
  number as well as a generic slug, and `build.resolve` reads any of the three.
- **NetBox:** a cable has no field for a plug's polish or pins, so `Cable.to_netbox` keeps the
  line in the custom field `ictdesign_assembly`, and `resolve` reads the full assembly back
  from it.
- **Drawings:** the assembly drawing's description starts with the line, and the cable carries
  it, with the part number, in its `Meta`, so an interactive page can show it on hover.

```pycon
>>> from ictdesign.cabling.build import NETBOX_FIELD, parse, resolve
>>> from ictdesign.cabling.connections import Cable, Termination
>>> # A cord between two ports
>>> cord = Cable(
...     (Termination("SW1", "front", "1"),),
...     (Termination("PP-A", "front", "1"),),
...     parse("SN/UPC -> SN/UPC, OS2, 2 m"),
... )
>>> # The line of text NetBox keeps
>>> line = cord.to_netbox()["custom_fields"][NETBOX_FIELD]
>>> line
'SN/UPC → SN/UPC, OS2, 2 m, type B'
>>> # It is enough to get the cord back
>>> resolve(line) == cord.assembly
True
>>> from ictdesign.cabling.assemblies import assembly_drawing
>>> # Draw it
>>> sn = assembly_drawing(resolve(line))
```

<!-- output: sn as line-sn-cord.svg -->
![The SN/UPC to SN/UPC cord read back from NetBox's custom field: one blue SN plug on each end of 2 m of yellow single-mode cable, with the two-fiber end faces enlarged below](../images/line-sn-cord.svg)

## What's next

The work is tracked in [#315](https://github.com/eronlloyd/ictdesign/issues/315). Next come
hybrid cables, with fiber and DC power in one jacket. If lines prove as pleasant as they look,
the same syntax will grow to channels, a chain of cords, panels and trunks from one port to another,
and then to racks.

## Learn more

- [`cabling.build` reference](../../reference/cabling/build.md): `parse`, `describe`,
  `diagnose`, `resolve`, `BuildError` and the builder.
- [Generate a cable assembly catalog](../../howto/catalog.md#write-an-assembly-as-a-line): lines
  in a catalog.
- [Cable assemblies, modeled the way NetBox models cables](2026-12-07-cable-assemblies.md): the
  model a line describes.
- [Single line diagrams in code](2026-12-08-schematics.md): the API the builder follows.
- [Channels, racks and hybrid cables in text](2026-12-12-network-items-in-text.md): the same
  style, grown to more network items.
- [TRACE records](../../standards/trace-format.md) and
  [model records](../../standards/records.md#netbox-payloads): where the line is kept.
