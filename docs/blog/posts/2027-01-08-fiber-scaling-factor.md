---
date: 2027-01-08T09:00:00
draft: true
authors:
  - eronlloyd
categories:
  - Research
slug: fiber-scaling-factor
description: "Power and cooling are planned per MW of IT load. A fiber scaling factor lets fiber and tray rise with them: across NVIDIA's DGX SuperPODs, about 600 fabric cables per MW per tier."
tags:
  - planning
  - network
  - pathways
  - routing
  - draw
---

# Research: a fiber scaling factor, so fiber rises with power and cooling

A data hall's power and cooling are planned per megawatt of IT load long before anyone picks a
rack: so many MW of IT, so many MW of UPS and of heat to reject. Fiber and cable tray usually
aren't. They wait for a cable schedule, and the cable schedule waits for a fabric design. We
wanted a **fiber scaling factor**: one number per MW of IT that makes the fiber and the tray
rise in proportion with the IT load, the way power and cooling do. So we counted the fabric
cables in every DGX SuperPOD generation that NVIDIA publishes a reference architecture for,
H100 through Vera Rubin, and divided by the IT load. The factor is steadier than we expected:
about **600 fabric cables per MW of IT, per fabric tier** (480 to 780), or about 1,150 cables
and 14,000 fibers per MW for a two-tier fabric.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    numbers you see are what the library returns today. The fabric counts come from the
    library's `network.rail` models of NVIDIA's reference architectures. What NVIDIA documents
    and what we inferred are set apart [at the end](#what-nvidia-documents-and-what-we-inferred).
    The trays are wire basket throughout.

## Why fiber follows watts

A rail-optimized fabric gives every GPU one scale-out port per plane, and every tier of the
fabric repeats that count: a cable from each GPU's port to its leaf, then as many again from
the leaves to the spines (a non-blocking fabric has as many uplinks as downlinks). As GPUs drew
more power, NVIDIA kept one port per GPU per plane and moved each port to a faster speed, so
the cable count grew with the GPUs, and the GPUs grew with the watts.

`planning.trays.fiber_scaling()` reads the factor off a generation at four scalable units
(SUs): the compute fabric's cables per MW of IT per tier and over every tier, the fiber strands
(12 to an MPO-12 cord), and the tray those cords take at the TIA-569 initial fill of 25 %. The
rack loads are NVIDIA's, from [`data/planning.toml`](../../reference/data/planning.md):

```pycon
>>> from ictdesign.planning.trays import fiber_scaling
>>> ras = ["dgx-h100", "dgx-b200", "dgx-b300-xdr", "dgx-gb200", "dgx-gb300", "dgx-vera-rubin-nvl72"]
>>> names = ["H100", "B200", "B300", "GB200 NVL72", "GB300 NVL72", "Vera Rubin NVL72"]
>>> factors = [fiber_scaling(ra) for ra in ras]
>>> for name, f in zip(names, factors, strict=True):
...     print(
...         f"{name:<17} {f.cables_per_tier_per_mw:>4.0f} a tier x {f.tiers}"
...         f" = {f.cables_per_mw:>5,.0f} cables {f.fibers_per_mw:>6,.0f} fibers"
...         f" {f.tray_mm2_per_mw:>6,.0f} mm² of tray per MW"
...     )
H100               781 a tier x 2 = 1,565 cables 18,781 fibers 44,252 mm² of tray per MW
B200               557 a tier x 2 = 1,117 cables 13,403 fibers 31,581 mm² of tray per MW
B300               571 a tier x 2 = 1,143 cables 13,714 fibers 32,314 mm² of tray per MW
GB200 NVL72        600 a tier x 3 = 1,800 cables 21,600 fibers 50,894 mm² of tray per MW
GB300 NVL72        480 a tier x 2 =   960 cables 11,520 fibers 27,143 mm² of tray per MW
Vera Rubin NVL72   576 a tier x 2 = 1,152 cables 13,824 fibers 32,572 mm² of tray per MW

```

Six times the power per rack from H100 to Vera Rubin, and the cables per MW per tier move by
less than half. H100 is the outlier because its racks draw the least; GB300 is low because its
rack power rose from GB200's without more ports; GB200 is high only because its fabric has a
third tier. Five of the six sit within 20 % of 600 a tier.

## Rising with the IT load

That is the point of a factor: once it's known, fiber and tray are a multiplication, the same
one power and cooling get. `demand(mw)` gives the compute fabric's cables, fibers and tray
area at any IT load; here is Vera Rubin from 5 to 40 MW:

```pycon
>>> vr = factors[-1]
>>> for mw in (5, 10, 20, 40):
...     cables, fibers, tray_mm2 = vr.demand(mw)
...     print(
...         f"{mw:>2} MW of IT: {cables:>6,} cables {fibers:>7,} fibers {tray_mm2 / 1e6:.2f} m² of tray"
...     )
 5 MW of IT:  5,760 cables  69,120 fibers 0.16 m² of tray
10 MW of IT: 11,520 cables 138,240 fibers 0.33 m² of tray
20 MW of IT: 23,040 cables 276,480 fibers 0.65 m² of tray
40 MW of IT: 46,080 cables 552,960 fibers 1.30 m² of tray

```

A square meter of tray cross-section for every 30 MW or so, summed over every tray the fabric
crosses at its fullest point. In the planner, `modules.rollup` sets the same factor against a
module's `tray_mm2` supply beside its power and cooling balances (see
[Plan cable tray per MW for a GPU cluster](../../howto/tray-capacity.md)).

## What one tray carries

A 400G or 800G fabric port takes one MPO-12 fiber cord, and NVIDIA's data center guides give
it as 3.0 mm across. `pathways.tray.calculate()` checks a tray's fill against the TIA-569
limits: 50 % at most, and a 25 % target for the initial installation, which leaves room for
the moves and adds every hall sees. Wire basket fills to the same limits as ladder. Here are
three basket sizes, 12 x 4, 24 x 6 and 30 x 6 in, and the most cords each takes within the 25 %
target:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import tray
>>> sizes = [(12, 4), (24, 6), (30, 6)]
>>> def most_cords(width_in, depth_in, fill="target"):
...     lo, hi = 1, 20_000
...     while lo < hi:
...         n = (lo + hi + 1) // 2
...         r = tray.calculate(
...             "tia", "basket", width_in * 25.4, depth_in * 25.4, [CableLine.custom(3.0, n)]
...         )
...         lo, hi = (n, hi) if (r.within_target if fill == "target" else r.passes) else (lo, n - 1)
...     return lo
>>> [most_cords(w, d) for w, d in sizes]
[1095, 3285, 4107]
>>> [most_cords(w, d, fill="max") for w, d in sizes]
[2190, 6571, 8214]

```

A 24 x 6 holds three times a 12 x 4: twice the width and, since TIA counts cable depth up to
6 in, half as much again in depth. Divide by the factor and each generation gets the IT load
one tray carries, per fabric tier:

```pycon
>>> from ictdesign.draw import MUTED, Drawing, Text
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> from ictdesign.draw.svg import svg_file
>>> per_tray = {f"{w} x {d} in": [f.mw_per_tray(w, d) for f in factors] for w, d in sizes}
>>> per_tray["24 x 6 in"]
[4.2, 5.88, 5.75, 5.48, 6.85, 5.7]
>>> chart = BarChart(
...     names,
...     [Series(size, values) for size, values in per_tray.items()],
...     title="MW of IT whose fabric cords one basket tray carries, per tier, at 25 % fill",
...     value_axis=Axis("MW of IT per tray, per fabric tier", format="{:.1f}"),
...     across=True,
...     value_labels=True,
...     width_mm=180.0,
...     height_mm=130.0,
... )
>>> note = (
...     "DGX SuperPOD reference architectures at 4 SUs, compute fabric only; counts from "
...     "ictdesign network.rail.\nCords 3.0 mm MPO-12 (NVIDIA). Wire basket, TIA-569 25 % "
...     "initial fill, cable depth counted to 6 in. Rack IT load: NVIDIA's design maxima."
... )
>>> d = Drawing(title="Fiber scaling factor: MW of IT per basket tray", layers=chart.layers())
>>> d = d.add(
...     chart.group(0, 0),
...     Text(0, 137, note, 2.2, color=MUTED, anchor="start", layer="notes"),
...     Text(
...         0, 144, "© 2027 ictdesign.dev · CC BY 4.0", 2.2, color=MUTED, anchor="start", layer="notes"
...     ),
... ).fit(4)
>>> credit = {
...     "creator": "ictdesign.dev",
...     "rights": "© 2027 ictdesign.dev · CC BY 4.0",
...     "license": "https://creativecommons.org/licenses/by/4.0/",
... }
>>> svg = svg_file(d, metadata=credit | {"title": d.title})

```

<!-- output: svg as fiber-scaling-trays.svg -->
![A horizontal bar chart of six DGX SuperPOD generations, three bars each for a 12 by 4, 24 by 6 and 30 by 6 inch basket tray: the MW of IT whose fabric cords one tray carries per tier at 25 percent fill. 12 by 4: 1.4 for H100 to 2.3 for GB300. 24 by 6: 4.2 to 6.9. 30 by 6: 5.3 to 8.6](../images/fiber-scaling-trays.svg)

So a 12 x 4 basket carries about 2 MW of IT per tier, a 24 x 6 about 5.5 and a 30 x 6 about 7.
Basket has one limit ladder doesn't: weight. A 24 x 6 full of cords at 25 % weighs about
30 kg/m, within a typical basket's rating at a 5 ft support span, but at the 50 % maximum it
doesn't hold:

```pycon
>>> cords_at = {"25 %": 3285, "50 %": 6571}
>>> span = tray.LoadInput(span_m=1.524)  # a 5 ft span
>>> for fill, n in cords_at.items():
...     cords = [CableLine.custom(3.0, n, weight_kg_per_m=0.009)]
...     r = tray.calculate("tia", "basket", 609.6, 152.4, cords, load=span)
...     print(
...         fill, f"{r.cable_weight_kg_per_m:.1f} kg/m of {r.load_rating_kg_per_m:.1f}", r.load_passes
...     )
25 % 29.6 kg/m of 44.6 True
50 % 59.1 kg/m of 44.6 False

```

That rating is a typical figure for wire basket, not one maker's: take a project's basket from
its maker's load table, and shorten the span if a full tray needs it.

## Derating: abandoned cable and slack coils

The factor assumes a clean tray. Two habits of poor cable management take capacity away from
it, and the library's `Derating` puts both into the sizing.

**Abandoned cable** counts toward fill exactly as live cable does. A tray sized at 25 % has
room for one fabric generation and its growth; leave that generation in place at a refresh and
the next one takes the tray to 50 %, the code maximum, with nothing left for moves and adds. A
third generation doesn't fit at all. That is one reason the NEC asks for accessible abandoned
cable to be removed (770.25 for optical fiber cable, 800.25 for communications cable).

**Slack coils** cost space only where they lie, but they cost a lot there. A coil laid in the
tray crosses its cross-section twice a loop, so 1 m of slack in a 300 mm coil, about one loop,
makes each coiled cord take about three cords' area at that spot. When a whole row's cords
coil in the same stretch, that stretch is the tray's fullest, and the tray is sized for it.

Here is the IT load one 24 x 6 in basket carries for Vera Rubin, clean and derated:

```pycon
>>> from ictdesign.planning.trays import Derating
>>> cases = {
...     "clean": Derating(),
...     "10 % abandoned": Derating(abandoned_fraction=0.1),
...     "1 m coils on half the cords": Derating(coil_slack_m=1.0, coiled_fraction=0.5),
...     "1 m coils on every cord": Derating(coil_slack_m=1.0),
...     "both, 10 % and every cord": Derating(abandoned_fraction=0.1, coil_slack_m=1.0),
... }
>>> for case, derating in cases.items():
...     f = fiber_scaling("dgx-vera-rubin-nvl72", derating=derating)
...     print(f"{case:<28} {f.derating_factor:>5.0%} of a clean tray  {f.mw_per_tray(24, 6):.2f} MW")
clean                         100% of a clean tray  5.70 MW
10 % abandoned                 60% of a clean tray  3.42 MW
1 m coils on half the cords    48% of a clean tray  2.77 MW
1 m coils on every cord        32% of a clean tray  1.83 MW
both, 10 % and every cord      19% of a clean tray  1.10 MW

```

A previous generation abandoned in a tray sized at 25 % leaves nothing for the next one, and
the library says so rather than size a tray around it:

```pycon
>>> fiber_scaling("dgx-vera-rubin-nvl72", derating=Derating(abandoned_fraction=0.25))
Traceback (most recent call last):
...
ictdesign.planning.reference.PlanningError: Abandoned cable at 25% of the tray takes all of a 25% fill: remove it (NEC 770.25, 800.25) or size to a higher fill.

```

The coil geometry is ours, a simple model, not a published figure. Disordered dressing,
crossed and twisted cables bulging above the side rail, takes more still, and we have no
sourced factor for it, so the library doesn't guess one.

## Backbone and row distribution, and where the spine sits

A factor sizes the tray in total; the routing engine shows where the cables actually crowd. Here
are eight SUs of DGX GB300 NVL72 (9.6 MW) in four rows of two SUs, each SU's network rack at
its west end, under 18 x 4 in basket row trays that tee into one 24 x 6 in basket backbone
along the west wall. The fabric's spines stand in one rack under the backbone: first at the
front of the hall, then halfway down it. `routing.demand` routes every cable of the fabric,
bundled rack to rack, and `routing.fills` shades each stretch of tray by its fill:

```pycon
>>> from ictdesign import routing
>>> from ictdesign.network.rail import superpod
>>> from ictdesign.routing.demand import demand, plan
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> def data_hall(spine_y_mm, where):
...     name = f"Data hall: 8 SUs of DGX GB300 NVL72, 9.6 MW, spines {where}"
...     lay = Layout(Floor(name, rect(0, 0, 14000, 14500), ceiling_mm=4200))
...     cab = rack_type("generic-cabinet-42u-600x1070")
...     racks = {"SPINE": "rack:SPINE"}
...     lay.place(Rack(cab, name="SPINE"), 900, spine_y_mm)
...     for row in range(4):
...         y = 1500 + row * 3600
...         for half in range(2):
...             su, x = 2 * row + half + 1, 2400 + half * 5400
...             lay.place(Rack(cab, name=f"N{su}"), x, y)
...             racks[f"SU{su}-NET"] = f"rack:N{su}"
...             for i in range(1, 9):
...                 lay.place(Rack(cab, name=f"C{su}-{i}"), x + i * 600, y)
...                 racks[f"SU{su}-R0{i}"] = f"rack:C{su}-{i}"
...         row_tray = ((1200, y + 535), (13000, y + 535))
...         lay.pathways.append(
...             Pathway(f"Row {row + 1}", row_tray, 457.2, depth_mm=101.6, carrier="basket")
...         )
...     backbone = ((1200, 500), (1200, 1500 + 3 * 3600 + 535))
...     lay.pathways.append(Pathway("Backbone", backbone, 609.6, depth_mm=152.4, carrier="basket"))
...     return lay, racks
>>> fabric = superpod("dgx-gb300", 8)
>>> def route(spine_y_mm, where):
...     lay, racks = data_hall(spine_y_mm, where)
...     g = routing.build(lay)
...     done = plan(g, lay, demand(fabric, racks=racks), slack_mm=2000)
...     fills = sorted(done.assignment.fills, key=lambda f: f.key)
...     backbone = [round(f.fill_pct) for f in fills if "Backbone" in f.key]
...     print("backbone fill by stretch, front to back:", backbone, "%")
...     print("longest cable:", max(c.routed_mm for c in done.cuts) / 1000, "m of 37 m")
...     d = routing.fills(lay, g, done.assignment)
...     x0, _, _, y1 = d.bounds()
...     d.add(
...         Text(
...             x0,
...             y1 + 500,
...             "Every compute fabric link of the 8 SUs routed by ictdesign routing.demand,"
...             " MPO-12 cords 3.0 mm, 2 m slack at each end.\nBasket: 18 x 4 in rows, 24 x 6 in"
...             " backbone.",
...             220,
...             color=MUTED,
...             anchor="start",
...             layer="notes",
...         ),
...         Text(
...             x0,
...             y1 + 900,
...             "© 2027 ictdesign.dev · CC BY 4.0",
...             220,
...             color=MUTED,
...             anchor="start",
...             layer="notes",
...         ),
...     )
...     return svg_file(d.fit(300), metadata=credit | {"title": lay.floor.name})
>>> front = route(300, "at the front")
backbone fill by stretch, front to back: [35, 26, 18, 9] %
longest cable: 24.467 m of 37 m

```

<!-- output: front as fiber-scaling-spine-front.svg -->
![The data hall with the spine rack at the front: the west backbone shaded amber from the spine down, 35 percent at the spine and falling by 9 points past each row, 26 percent on the west end of each row tray where both network racks' uplinks join](../images/fiber-scaling-spine-front.svg)

With the spines at the front, all 4,608 spine links converge on the first stretch of
backbone, 35 % full, over the 25 % target, and the next stretch is over it too. The backbone
is fullest exactly where the hall has the least room to add tray, by the entrance and the MDA.
The longest cable, from the farthest network rack, is 24.5 m of the 37 m that a 50 m multimode
SR4 link leaves for tray once 90 % of its reach, a 3 m rise and drop at each end and 2 m of
slack are taken out. A hall twice as deep would be out of reach. Move the spines halfway
down:

```pycon
>>> middle = route(1500 + 1.5 * 3600, "halfway down")
backbone fill by stretch, front to back: [9, 35, 9] %
longest cable: 17.867 m of 37 m

```

<!-- output: middle as fiber-scaling-spine-middle.svg -->
![The same hall with the spine rack halfway down the west wall: the backbone 9 percent on either side and 35 percent only on the one stretch where the spine drops, the row trays unchanged at 26 percent at their west ends](../images/fiber-scaling-spine-middle.svg)

The load now arrives from both directions, so the backbone on either side carries half or
less, and only the one stretch over the spine rack is still at 35 %: every link ends in that
rack, wherever it stands. The longest cable drops from 24.5 m to 17.9 m. The rows don't change:
each row tray is 26 % full at its west end, where both SUs' uplinks join it, so the row trays
want the next size up as much as the backbone does. Spreading the spines over several racks
along the backbone spreads that last stretch too.

## Trunks on the MDA route

The row route is cords: each runs from a node's port to a leaf's. The MDA route doesn't have
to be. Between patch fields at the network racks and the spine racks, the links can ride in
high-count ribbon trunks, each link taking the 12 fibers of its MPO-12. `tray_capacity()` sizes
both, here for the same 9.6 MW of GB300 in basket:

```pycon
>>> from ictdesign.planning.trays import tray_capacity
>>> for mda in ("mpo12-cord", "corning-altos-144", "corning-rocketribbon-xd-1728"):
...     r = tray_capacity("dgx-gb300", sus=8, tray="basket", mda=mda).route("mda")
...     print(f"{mda:<30} {r.cables:>5,} cables {r.width_in} in x {r.levels}")
mpo12-cord                     5,680 cables 36 in x 2
corning-altos-144                474 cables 30 in x 5
corning-rocketribbon-xd-1728      40 cables 24 in x 1

```

A 1,728-fiber ribbon trunk carries 144 links in 20 mm, so the MDA route shrinks to one 24 in
tray from two levels of 36 in. A 144-fiber trunk does the opposite: 12 links in a cable five
times a cord's diameter needs more tray than the cords. Trunks pay off only at high fiber
counts, and they add two patch fields and their loss to every link.

## What NVIDIA documents and what we inferred

| | Source |
|---|---|
| Nodes, GPUs and racks per SU; leaves, spines and cores per SU count | NVIDIA, each generation's DGX SuperPOD reference architecture (cited row by row in [`data/superpods.toml`](../../reference/data/superpods.md)) |
| Rack IT load | NVIDIA user guides and reference architectures, in [`data/planning.toml`](../../reference/data/planning.md) |
| MPO-12 cord 3.0 mm, 0.009 kg/m; 90 % of reach | NVIDIA data center design guides for DGX SuperPOD, in [`data/fabric_cords.toml`](../../reference/data/fabric_cords.md) |
| 25 % initial fill, 50 % maximum, 6 in of depth | TIA-569, as `pathways.tray` applies it |
| Basket load rating | A typical figure for wire basket at a 5 ft span, not one maker's |
| Abandoned cable removal | NEC 770.25 and 800.25 |
| The fiber scaling factor: cables, fibers and tray per MW | **Inferred**: our arithmetic on the counts above, not an NVIDIA figure |
| One cable per GPU per plane per tier holding for future generations | **Inferred** from the six published so far |
| Slack coil derating (two passes a loop) | **Inferred**: our geometry |
| The hall, its trays and where its racks stand | Made up for the example |

The factor counts each fabric's compute links only. Storage, in-band Ethernet and out-of-band
management add to it: `tray_capacity()` counts node Ethernet where NVIDIA gives the ports, and
management cords with `oob="row"`; a Cat6 cord of 7.55 mm takes the tray of six fiber cords.
The rack loads are NVIDIA's design maxima; a hall planned on average load gets more MW per
tray, and `load_factor` plans it that way.

## What's next

The fiber scaling factor, `Derating` and the per-route planner ship in 0.7, with a tray
capacity planner on the tools site to follow. The factor is the first of the per-MW
coefficients for telecom; the same treatment for the front-end network, storage and
management, and for copper, comes next. See the [roadmap](../../roadmap.md).

## Learn more

- [New feature: cable tray per MW of IT load](2027-01-04-tray-per-mw.md): the planner per
  route class, announced.
- [Plan cable tray per MW for a GPU cluster](../../howto/tray-capacity.md): the planner per
  route class, routed lengths and the module rollup.
- [Plan an AI fabric](../../howto/ai-fabric.md): the fabrics these counts come from, drawn.
- [Route cables through cable tray](../../howto/tray-routing.md): fill by stretch, lanes and
  the plan shaded by fill.
- [`planning.trays`](../../reference/planning/trays.md),
  [`network.rail`](../../reference/network/rail.md),
  [`pathways.tray`](../../reference/pathways/tray.md) and
  [`routing.demand`](../../reference/routing/demand.md) in the reference.

*Text and drawings © 2027 ictdesign.dev · CC BY 4.0*
