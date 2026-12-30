---
date: 2027-01-18T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: osp-cables
draft: true
description: "Outside plant cables in the catalog: loose tube, ribbon, armored, direct buried, ADSS, figure-8, micro, drop and filled copper, where each may go and what it is rated for."
tags:
  - cabling
  - pathways
---

# OSP cables in the catalog

Outside, a cable has to say where it can go. A loose tube cable rated for duct and lashing is
not a direct buried cable, an ADSS cable carries itself between poles only so far, and a
micro cable goes only in microduct. With the [outside plant](2027-01-08-outside-plant.md) in
0.7, [`cabling.osp`](../../reference/cabling/osp.md) has a catalog of typical constructions that
knows where each one may be placed.

<!-- more -->

## Twelve constructions

[`osp_cables.toml`](../../reference/data/osp_cables.md) lists a typical cable of each
construction: what's in it, how big it is, its tension and bend limits while it is pulled and
once it is in place, and its placements (`duct`, `microduct`, `lashed`, `self-support`,
`buried`). The values are typical of each construction across makers' data sheets, not a
product, and each row says so:

```pycon
>>> from ictdesign.cabling.osp import osp_cables
>>> # Every cable: size, diameter, and where it may go
>>> for c in osp_cables():
...     count = f"{c.fibers}F" if c.fibers else f"{c.pairs} pr"
...     print(f"{c.slug:24} {count:7} {c.od_mm:5} mm  {', '.join(c.placements)}")
loose-tube-72            72F      11.0 mm  duct, lashed
loose-tube-144           144F     13.5 mm  duct, lashed
loose-tube-armored-144   144F     16.5 mm  duct, lashed, buried
direct-buried-96         96F      15.5 mm  buried, duct
ribbon-288               288F     14.0 mm  duct, lashed
ribbon-864               864F     20.5 mm  duct
adss-144                 144F     15.0 mm  self-support, duct
figure-8-96              96F      21.0 mm  self-support
micro-288                288F      9.0 mm  microduct
drop-flat-12             12F       8.0 mm  duct, self-support, buried
filled-copper-25-24awg   25 pr    14.0 mm  duct, lashed, buried
filled-copper-100-24awg  100 pr   25.0 mm  duct, lashed, buried
```

The fiber cables are all-dielectric except the armored, direct buried, figure-8 and drop
cables, and that matters underground: a buried run of dielectric cable needs a tracer wire to
be found again, which [`pathways.locates`](../../reference/pathways/locates.md) adds.

## Where each one may go

`osp_cables(placement=...)` gives the cables that may go somewhere, and `check_placement` says
why one may not. A self-supporting cable also has the longest span its type is typically rated
for:

```pycon
>>> from ictdesign.cabling.osp import check_placement
>>> # Those that may be buried
>>> [c.slug for c in osp_cables(placement="buried")]
['loose-tube-armored-144', 'direct-buried-96', 'drop-flat-12', 'filled-copper-25-24awg', 'filled-copper-100-24awg']
>>> # This one may not
>>> check_placement("loose-tube-144", "buried")
['Loose tube, single jacket, all-dielectric, 144F may go in duct or lashed, not buried.']
>>> # Those that hang without a strand, and how far
>>> [(c.slug, c.max_span_m) for c in osp_cables(placement="self-support")]
[('adss-144', 150.0), ('figure-8-96', 90.0), ('drop-flat-12', 60.0)]
>>> # 180 m is too far for this one
>>> check_placement("adss-144", "self-support", span_m=180)
['ADSS, all-dielectric self-supporting, 144F spans 180 m; its type is typically rated for 150 m.']
```

A placed cable is checked the same way along its whole route: each duct route or span it runs
through says how it goes there, and `cabling.osp.check` reports a cable in a place its type
doesn't allow.

## Sizes side by side

The diameters set what fits in a duct and what the wind catches on a strand. Drawn side by
side, the micro cable's 288 fibers in 9 mm stand out, as does the figure-8's messenger:

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> # Compare their diameters
>>> cables = osp_cables()
>>> d = BarChart(
...     tuple(c.slug for c in cables),
...     (Series("Diameter", tuple(c.od_mm for c in cables)),),
...     title="Typical OSP cables: outside diameter",
...     value_axis=Axis("Diameter (mm)", lo=0),
...     across=True,
...     value_labels=True,
... ).drawing()
```

<!-- output: d as osp-cable-diameters.svg -->
![A horizontal bar chart of the twelve typical OSP cables' outside diameters, from the 8 mm flat drop and 9 mm micro cable to the 21 mm figure-8 and the 25 mm 100-pair filled copper cable](../images/osp-cable-diameters.svg)

## A cable is a cable line

`line()` turns a type into a [`CableLine`](../../reference/cabling/cables.md), so it goes
anywhere a cable goes: pulled through a duct route with
[`pathways.pull`](../../reference/pathways/pull.md), lashed to a span, where its weight and
diameter load the strand, or filled into a duct. Its limits come with it:

```pycon
>>> from ictdesign.cabling.osp import osp_cable
>>> # Two of one cable, ready to use in other tools
>>> line = osp_cable("ribbon-288").line(2)
>>> # How many, how thick, how hard to pull, how tight to bend
>>> line.count, line.od_mm, line.max_tension_n, line.min_bend_radius_mm
(2, 14.0, 2700.0, 280.0)
```

Makers' own fiber cables, by count, with their published diameters, are in
[`cabling.constructions`](../../reference/cabling/constructions.md); use one of those, or the
data sheet of the cable you buy, once the design names a product.

## Learn more

- [`cabling.osp`](../../reference/cabling/osp.md) and the catalog
  [`osp_cables.toml`](../../reference/data/osp_cables.md).
- [Plan a pull between maintenance holes](../../howto/osp-pull.md), which pulls the 864-fiber
  ribbon cable, and [Sag and tension on a strand](2027-01-13-sag-and-tension.md), which lashes
  a loose tube cable.
