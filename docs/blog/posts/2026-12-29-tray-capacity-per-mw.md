---
date: 2026-12-29T09:00:00
draft: true
authors:
  - eronlloyd
categories:
  - Research
slug: tray-capacity-per-mw
description: "Power and cooling are planned per MW of IT load. Across NVIDIA's DGX SuperPOD generations, AI fabric cables scale the same way: about 600 per MW per tier, and a 12 x 4 in ladder tray carries about 2 MW."
tags:
  - network
  - pathways
  - cabling
  - draw
---

# Research: how much cable tray does a megawatt of AI take?

A data hall's power and cooling are planned per megawatt of IT load long before anyone picks a
rack. Cable tray usually isn't: it waits for a cable schedule, and the cable schedule waits for
a fabric design. We wanted to know whether tray can be planned the same way. So we counted the
fabric cables in every DGX SuperPOD generation that NVIDIA publishes a reference architecture
for, H100 through Vera Rubin, and divided by the IT load. The answer is steadier than we
expected: about **600 fabric cables per MW of IT load, per fabric tier** (480 to 780), and a
12 x 4 in ladder tray at the 25 % initial fill carries the cords of about **1.4 to 2.3 MW** per
tier.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    numbers you see are what the library returns today. The fabric counts come from the
    library's `network.rail` models of NVIDIA's reference architectures. What NVIDIA
    documents and what we inferred are set apart [at the end](#what-nvidia-documents-and-what-we-inferred).
    The planner that does all of this in one call, `tray_capacity()`, is coming in 0.7; this
    post uses the calls that exist now.

## Why cables follow watts

A rail-optimized fabric gives every GPU one scale-out port per plane, and every tier of the
fabric repeats that count: a cable from each GPU's port to its leaf, then as many again from
the leaves to the spines (a non-blocking fabric has as many uplinks as downlinks). As GPUs drew
more power, NVIDIA kept one port per GPU per plane and moved each port to a faster speed, so
the cable count grew with the GPUs, and the GPUs grew with the watts.

`fabric_counts()` gives a fabric's links tier by tier. Here is every generation at four
scalable units (SUs), with each compute rack's IT load from NVIDIA's documents: DGX H100 and
B200 at four nodes a rack (10.2 and 14.3 kW a node, from
[`data/planning.toml`](../../reference/data/planning.md)), DGX B300 at about 56 kW a rack,
and the NVL72 racks at 120 kW (GB200), 150 kW (GB300) and 250 kW (Vera Rubin):

```pycon
>>> from ictdesign.network.rail import fabric_counts, superpod, superpods
>>> rack_kw = {
...     "dgx-h100": 40.8,
...     "dgx-b200": 57.2,
...     "dgx-b300-xdr": 56.0,
...     "dgx-gb200": 120.0,
...     "dgx-gb300": 150.0,
...     "dgx-vera-rubin-nvl72": 250.0,
... }
>>> names, per_mw = [], []
>>> for ra, kw in rack_kw.items():
...     row = superpods()[ra]
...     links = fabric_counts(superpod(ra, 4)).node_links
...     mw = 4 * row["nodes_per_su"] // row["nodes_per_rack"] * kw / 1000
...     names.append(row["name"].removeprefix("DGX SuperPOD with DGX ").replace(", XDR", ""))
...     per_mw.append(round(links / mw))
...     print(f"{names[-1]:<17} {mw:5.2f} MW {links:5,} cables  {per_mw[-1]} per MW")
H100               1.31 MW 1,020 cables  781 per MW
B200               1.83 MW 1,020 cables  557 per MW
B300               4.03 MW 2,304 cables  571 per MW
GB200 NVL72        3.84 MW 2,304 cables  600 per MW
GB300 NVL72        4.80 MW 2,304 cables  480 per MW
Vera Rubin NVL72   8.00 MW 4,608 cables  576 per MW

```

<!-- output: none (shown after the next block) -->

Six times the power from H100 to Vera Rubin, and the cables per MW move by less than half.
H100 is the outlier because its racks draw the least; GB300 is low because its rack power rose
from GB200's without more ports. Five of the six sit within 20 % of 600.

## From cables to tray

A 400G or 800G fabric port takes one MPO-12 fiber cord, and NVIDIA's data center guides give
it as 3.0 mm across. `pathways.tray.calculate()` checks a tray's fill against the TIA-569
limits: 50 % at most, and a 25 % target for the initial installation, which leaves room for
the moves and adds every hall sees. A 12 x 4 in ladder takes 1,095 cords within that target,
and not one more:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import tray
>>> for n in (1095, 1096):
...     r = tray.calculate("tia", "ladder", 304.8, 101.6, [CableLine.custom(3.0, n)])
...     print(n, f"{r.fill_pct:.2f} %", r.within_target, r.passes)
1095 24.99 % True True
1096 25.02 % False True

```

<!-- output: none (shown after the next block) -->

Divide that by the cables per MW and each generation gets one number a designer can carry
into a concept plan: the IT load whose cords one 12 x 4 in ladder holds, per tier:

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> from ictdesign.draw.svg import svg_file
>>> credit = {
...     "creator": "ictdesign.dev",
...     "rights": "© 2026 ictdesign.dev · CC BY 4.0",
...     "license": "https://creativecommons.org/licenses/by/4.0/",
... }
>>> mw_per_tray = [round(1095 / n, 2) for n in per_mw]
>>> mw_per_tray
[1.4, 1.97, 1.92, 1.82, 2.28, 1.9]
>>> from ictdesign.draw import MUTED, Drawing, Text
>>> common = {"across": True, "value_labels": True, "width_mm": 110.0, "height_mm": 80.0}
>>> cables = BarChart(
...     names,
...     [Series("Cables per MW", per_mw)],
...     title="Fabric cables per MW of IT, per tier",
...     value_axis=Axis("Cables per MW of IT", format="{:,.0f}"),
...     **common,
... )
>>> trays = BarChart(
...     names,
...     [Series("MW per tray", mw_per_tray, color=MUTED)],
...     title="MW of IT one 12 x 4 in ladder carries at 25 % fill, per tier",
...     value_axis=Axis("MW per tray", format="{:.1f}"),
...     **common,
... )
>>> note = (
...     "DGX SuperPOD reference architectures at 4 SUs, compute fabric only; counts from "
...     "ictdesign network.rail.\nCords 3.0 mm MPO-12 (NVIDIA). Tray: 12 x 4 in ladder, "
...     "TIA-569 25 % initial fill (1,095 cords). Rack IT load: NVIDIA's maxima."
... )
>>> d = Drawing(title="Tray capacity per MW of IT by DGX SuperPOD generation", layers=cables.layers())
>>> d = d.add(
...     cables.group(0, 0),
...     trays.group(120, 0),
...     Text(0, 87, note, 2.2, color=MUTED, anchor="start", layer="notes"),
...     Text(
...         0, 94, "© 2026 ictdesign.dev · CC BY 4.0", 2.2, color=MUTED, anchor="start", layer="notes"
...     ),
... ).fit(4)
>>> svg = svg_file(d, metadata=credit | {"title": d.title})

```

<!-- output: svg as tray-capacity-per-mw.svg -->
![A horizontal bar chart of six DGX SuperPOD generations at four SUs. Fabric cables per MW of IT, per tier: H100 781, B200 557, B300 571, GB200 NVL72 600, GB300 NVL72 480, Vera Rubin NVL72 576. MW of IT whose cords one 12 x 4 in ladder tray holds at 25 % fill: 1.4, 1.97, 1.92, 1.82, 2.28 and 1.9](../images/tray-capacity-per-mw.svg)

The rule of thumb that falls out: **about 4,200 mm² of cord per MW of IT, per tier**, which at
25 % fill is about 17,000 mm² of tray, a little over half a 12 x 4 in ladder.

## Two routes, two ways of growing

A fabric's cables don't all share one tray, and the two big route classes grow differently.

- The **row route** carries one SU's node cables to its network rack: the equipment
  distribution area to the horizontal distribution area, in TIA-942 terms. Each SU has its
  own, so this tray stays the same size however many SUs the hall holds.
- The **MDA route** carries every leaf's spine links to the spine racks, for the whole fabric.
  It grows with the hall.

Here is DGX GB300 NVL72 from one SU to eight, with each route's narrowest standard ladder (and
how many stacked levels) that keeps the cords within the 25 % target:

```pycon
>>> import math
>>> def narrowest(lines, depth_mm=101.6):
...     for levels in range(1, 9):
...         for w_in, w_mm in zip(tray.TRAY_WIDTHS_IN, tray.TRAY_WIDTHS_MM, strict=True):
...             share = [CableLine.custom(c.od_mm, math.ceil(c.count / levels)) for c in lines]
...             r = tray.calculate("tia", "ladder", w_mm, depth_mm, share)
...             if r.within_target:
...                 return f"{w_in} in x {levels} ({r.fill_pct:.1f} %)"
>>> for sus in (1, 2, 4, 8):
...     c = fabric_counts(superpod("dgx-gb300", sus))
...     row = narrowest([CableLine.custom(3.0, c.node_links // sus)])
...     mda = narrowest([CableLine.custom(3.0, c.spine_links)])
...     print(f"{sus} SU  row {c.node_links // sus} cords: {row:<20} MDA {c.spine_links:,}: {mda}")
1 SU  row 576 cords: 9 in x 1 (17.5 %)    MDA 576: 9 in x 1 (17.5 %)
2 SU  row 576 cords: 9 in x 1 (17.5 %)    MDA 1,152: 18 in x 1 (17.5 %)
4 SU  row 576 cords: 9 in x 1 (17.5 %)    MDA 2,304: 30 in x 1 (21.0 %)
8 SU  row 576 cords: 9 in x 1 (17.5 %)    MDA 4,608: 30 in x 2 (21.0 %)

```

At eight SUs (9.6 MW) the MDA route needs two levels of 30 in ladder for the compute fabric
alone, before storage, in-band Ethernet and management join it. That route is where a hall
runs out of tray, and the per-MW coefficient sizes it: 9.6 MW x 480 cords is the 4,608 above.

## Trunks or cords on the MDA route

The row route is cords: each runs from a node's port to a leaf's. The MDA route doesn't have
to be. Between patch fields at the network racks and the spine racks, the links can ride in
high-count ribbon trunks, each link taking the 12 fibers of its MPO-12. Whether that saves
tray depends on the trunk. Here are the 4,608 spine links of eight GB300 SUs as cords and in
three trunks of [`data/fiber_constructions.toml`](../../reference/data/fiber_constructions.md):

```pycon
>>> from ictdesign.cabling.constructions import cable
>>> c = fabric_counts(superpod("dgx-gb300", 8))
>>> area = c.spine_links * math.pi / 4 * 3.0**2
>>> print(f"MPO-12 cords   {c.spine_links:>5,} x 3.0 mm  {area:>7,.0f} mm²")
MPO-12 cords   4,608 x 3.0 mm   32,572 mm²
>>> for slug in ("corning-altos-144", "corning-sst-ultraribbon-864", "corning-rocketribbon-xd-1728"):
...     t = cable(slug)
...     n = math.ceil(c.spine_links / (t.fibers // 12))
...     area = n * math.pi / 4 * t.od_mm**2
...     fit = narrowest([CableLine.custom(t.od_mm, n)])
...     print(f"{t.fibers:>4}-fiber trunk {n:>5,} x {t.od_mm} mm {area:>7,.0f} mm²  {fit}")
 144-fiber trunk   384 x 15.8 mm  75,290 mm²  30 in x 4 (24.3 %)
 864-fiber trunk    64 x 23.4 mm  27,523 mm²  24 in x 2 (22.2 %)
1728-fiber trunk    32 x 20.1 mm  10,154 mm²  18 in x 1 (21.9 %)

```

A 1,728-fiber ribbon trunk carries 144 links in 20 mm, so the MDA route shrinks to about a
third: one 18 in ladder in place of two levels of 30 in. A 144-fiber trunk does the opposite.
It carries only 12 links in a cable five times a cord's diameter, and needs more than twice
the tray the cords do. Trunks pay off only at high fiber counts, and they add two patch fields
and their loss to every link.

## Reach sets the other limit

Tray area is half the question; the other half is how far the cords may run. NVIDIA asks that
a run stay under 90 % of its media's rated reach. Multimode SR4 optics, on most of these
fabrics, reach 50 m, so 45 m is usable, and after a 3 m rise or drop at each end and 2 m of
slack, 37 m is left for the tray between them. The DGX B300's single-mode DR4 optics reach
500 m and take the limit away:

```pycon
>>> from ictdesign.network.topology import optic
>>> for slug in ("xdr-800g-sr4", "xdr-800g-dr4"):
...     reach_m = optic(slug)["reach_m"]
...     print(
...         f"{slug}: {reach_m} m rated, {0.9 * reach_m:g} m usable, {0.9 * reach_m - 2 * 3 - 2:g} m of tray"
...     )
xdr-800g-sr4: 50 m rated, 45 m usable, 37 m of tray
xdr-800g-dr4: 500 m rated, 450 m usable, 442 m of tray

```

So on a multimode fabric, the row route's network rack sits within about 37 m of tray of the
farthest compute rack it serves, and the MDA route's spine racks within 37 m of every leaf.
That, as much as tray width, is why the spines end up in the middle of the hall.

## What NVIDIA documents and what we inferred

| | Source |
|---|---|
| Nodes, GPUs and racks per SU; leaves, spines and cores per SU count | NVIDIA, each generation's DGX SuperPOD reference architecture (cited row by row in [`data/superpods.toml`](../../reference/data/superpods.md)) |
| Rack IT load: H100, B200, GB200 | NVIDIA user guides and reference architectures, in [`data/planning.toml`](../../reference/data/planning.md) |
| Rack IT load: B300 56 kW, GB300 150 kW, Vera Rubin 250 kW | NVIDIA reference architectures (SU TDP divided by its racks); rows for them arrive in `data/planning.toml` in 0.7 |
| MPO-12 cord 3.0 mm, 90 % of reach | NVIDIA data center design guides for DGX SuperPOD |
| 25 % initial fill, 50 % maximum | TIA-569, as `pathways.tray` applies it |
| Cables per MW per tier, MW per tray, the row and MDA split | **Inferred**: our arithmetic on the counts above, not an NVIDIA figure |
| One cable per GPU per plane per tier holding for future generations | **Inferred** from the six published so far |

The counts are each fabric's compute links only. Storage, in-band Ethernet and out-of-band
management add to them: NVIDIA keeps the NVL72 racks' management switches in the rack, so
their cords stay out of the tray, but a design with a management switch per row adds Cat6
cords of 7.55 mm, each taking the tray of six fiber cords. The rack loads are NVIDIA's design
maxima; a hall planned on average load gets more MW per tray. Every trunk figure is the
trunk's own data sheet value in the library's data, not a measurement of ours.

Two of the library's own models were wrong when we started, and the study caught them: DGX
B300 packs four nodes to a rack (about 56 kW), not two, and its fabric runs on single-mode DR4
optics. Both are fixed in 0.6, along with a cap of 1,000 cables on one cable line, which a hall's MDA route passes easily.

## What's next

0.7 brings `planning.trays.tray_capacity()`: give it a generation and a size, in MW or SUs, and
it returns the cables, tray width and levels, fill, weight and reach left for each route
class (row, MDA, core and out-of-band), with node Ethernet and management cords counted where
the reference architecture gives them, cords or trunks on the MDA route, and a note for every
assumption it makes. It comes with a `data/fabric_cords.toml` of NVIDIA's cord figures, the
missing rack loads in `data/planning.toml`, and a tray capacity planner on the tools site.
See the [roadmap](../../roadmap.md).

## Learn more

- [Plan an AI fabric](../../howto/ai-fabric.md): the fabrics these counts come from, drawn.
- [Route cables through cable tray](../../howto/tray-routing.md): fill by stretch, lanes and
  the plan shaded by fill.
- [`network.rail`](../../reference/network/rail.md),
  [`pathways.tray`](../../reference/pathways/tray.md) and
  [`data/superpods.toml`](../../reference/data/superpods.md) in the reference.

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
