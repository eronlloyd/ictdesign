---
date: 2027-01-08T09:00:00
draft: true
authors:
  - eronlloyd
categories:
  - Research
slug: fiber-scaling-factor
description: "Power and cooling are planned per MW of IT load. A fiber scaling factor lets fiber and tray rise with them: fabric cables per MW per switch tier = 1,000 x ports per GPU ÷ kW per GPU, tested across NVIDIA's DGX SuperPODs."
tags:
  - planning
  - network
  - pathways
  - routing
  - draw
  - spaces
---

# Research: a fiber scaling factor, so fiber rises with power and cooling

A data hall's power and cooling are planned per megawatt of IT load long before anyone picks a
rack: so many MW of IT, so many MW of UPS and of heat to reject. Fiber and cable tray usually
aren't. They wait for a cable schedule, and the cable schedule waits for a fabric design. We
wanted a **fiber scaling factor**: one number per MW of IT that makes the fiber and the tray
rise in proportion with the IT load, the way power and cooling do. So we counted the fabric
cables in the DGX SuperPOD reference architectures NVIDIA publishes, H100 through Vera Rubin,
and divided by the IT load. The factor comes down to one line:

**fabric cables per MW of IT, per switch tier = 1,000 x ports per GPU ÷ kW per GPU**

MW here is the design IT load of the compute racks; switches, storage and optics add a few
percent. The line is an identity, cables per MW being ports per GPU over MW per GPU, and its
use is that two published inputs replace a cable schedule. Across the nine architectures with
NVIDIA's counts and a rack power it runs from 284 to 781 cables per MW per switch tier; seven
of them sit between 480 and 781, near 600, because NVIDIA kept one port per GPU per plane
while each GPU's power rose. Two-tier Vera Rubin takes about 1,150 cables and
9,200 lit fibers per MW. The switch tiers are a step, not a constant: past the size a fabric's
switches can serve in two switch tiers, a third switch tier adds half as many cables again.

Two things here are called tiers, and we always say which. A *switch tier* is a layer of the
network fabric (leaf, spine or core) and the cables that climb to it. A *tray tier* is one cable
tray stacked above another.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    numbers you see are what the library returns today. The fabric counts come from the
    library's `network.rail` models of NVIDIA's reference architectures. What NVIDIA documents
    and what we inferred are set apart [at the end](#what-nvidia-documents-and-what-we-inferred).
    The trays are wire basket throughout. Before it went out, the post was reviewed by a panel
    playing an NVIDIA network architect, a fiber cable applications engineer and a data hall
    fabric designer, and it was corrected where they found it wrong.

## The units: GPU, rack, SU, fabric, hall

Power, cooling and fiber all scale by the same units, and they are easy to confuse. A compute
tray (a node) holds four GPUs; an NVL72 rack holds 18 trays, 72 GPUs. NVIDIA builds a
SuperPOD from **scalable units** (SUs) of eight racks with their leaf switches. A **fabric** is
the SUs that share one set of spines, and a **hall** is a room, sized by its power and
cooling, that may hold part of a fabric, one, or several:

```pycon
>>> from ictdesign.planning.trays import fiber_scaling, switch_racks, tray_capacity
>>> # Two systems: the rack, one unit, and the largest two-tier network
>>> for ra, name in [("dgx-gb300", "GB300 NVL72"), ("dgx-vera-rubin-nvl72", "Vera Rubin NVL72")]:
...     su = tray_capacity(ra, sus=1)
...     f = fiber_scaling(ra)
...     sus = round(f.max_mw / su.mw)
...     print(
...         f"{name:<17} rack {su.rack_kw:g} kW; SU {su.racks} racks, {su.gpus} GPUs,"
...         f" {su.mw:g} MW; two-tier fabric up to {sus} SUs, {sus * su.racks} racks,"
...         f" {f.max_mw:g} MW"
...     )
GB300 NVL72       rack 150 kW; SU 8 racks, 576 GPUs, 1.2 MW; two-tier fabric up to 18 SUs, 144 racks, 21.6 MW
Vera Rubin NVL72  rack 250 kW; SU 8 racks, 576 GPUs, 2 MW; two-tier fabric up to 18 SUs, 144 racks, 36 MW

```

Those are compute racks only: the leaf and spine switches take network racks of their own
([below](#where-the-spines-go-backbone-and-aisle-congestion)).

## The formula, in three steps

The whole planner reduces to three lines a designer can check by hand:

1. **The factor.** Fabric cables per MW of IT, per switch tier = 1,000 x *p* ÷ *kW*, where
   *p* is the scale-out ports each GPU takes (one per plane) and *kW* the IT load per GPU
   (a compute rack's design power over its GPUs). Both come from the reference architecture.
   It assumes one cord per port, no breakout, and a non-blocking fabric, in which every switch tier
   repeats the count; an oversubscribed fabric takes fewer above its leaves.
2. **The switch tiers.** A non-blocking fat tree of *k*-port switches serves 2 x (*k* / 2)^*T*
   ports in *T* switch tiers. The fabric needs at least the fewest switch tiers that cover its GPU ports per
   plane, and every switch tier adds the same cables again, so cables per MW = factor x *T*. The rule
   is a ceiling reached only when every leaf is full; an architecture whose leaves stay part
   empty adds a switch tier sooner.
3. **The tray.** Backbone paths = ⌈ SUs x backbone cords per SU ÷ (cords one tray takes x
   tray tiers) ⌉, and the row works the same way per SU
   ([below](#how-many-paths-and-tray-tiers)). "Cords one tray takes" is area fill: 25 %
   of the tray's width times its depth over one cord's cross-section. Dressing takes more,
   and we have no sourced factor for it. Counting every backbone cord at one meeting point
   is the worst case; trunks, which the post comes to, change the count.

Here are the two inputs and the factor for every architecture in
[`data/superpods.toml`](../../reference/data/superpods.md) with a rack power in
[`data/planning.toml`](../../reference/data/planning.md). `formula_cables_per_tier_per_mw`
works the factor from *p* and *kW* alone; `cables_per_tier_per_mw` counts every cable of the
fabric the library builds from NVIDIA's switch and node tables:

```pycon
>>> from ictdesign.network.rail import superpods
>>> # Work out the factor for every system
>>> every = {}
>>> for ra, row in superpods().items():
...     # Leave out systems whose data isn't final
...     if "provisional" in row["name"]:
...         print(f"left out: {row['name']}")
...     else:
...         every[ra] = fiber_scaling(ra)
left out: AMD Helios (provisional)
>>> # The formula beside a real count
>>> for ra, f in every.items():
...     print(
...         f"{ra:<21} p {f.gpu_port_count:<5g} kW {f.gpu_kw:<5.3f}"
...         f" formula {f.formula_cables_per_tier_per_mw:>6.1f} counted {f.cables_per_tier_per_mw:>6.1f}"
...         f" x {f.tiers} tiers; two tiers to {f.max_mw_at(2):>5.1f} MW"
...     )
dgx-h100              p 0.996 kW 1.275 formula  781.2 counted  781.0 x 2 tiers; two tiers to   2.6 MW
dgx-h200              p 0.996 kW 1.275 formula  781.2 counted  781.0 x 2 tiers; two tiers to   2.6 MW
dgx-b200              p 0.996 kW 1.788 formula  557.0 counted  557.4 x 2 tiers; two tiers to   3.7 MW
dgx-b300-xdr          p 1     kW 1.750 formula  571.4 counted  571.4 x 2 tiers; two tiers to  18.1 MW
dgx-b300-ethernet     p 2     kW 1.750 formula 1142.9 counted 1142.9 x 2 tiers; two tiers to  14.3 MW
dgx-gb200             p 1     kW 1.667 formula  599.9 counted  600.0 x 3 tiers; two tiers to   3.4 MW
dgx-gb300             p 1     kW 2.083 formula  480.1 counted  480.0 x 2 tiers; two tiers to  21.6 MW
dgx-vera-rubin-nvl72  p 2     kW 3.472 formula  576.0 counted  576.0 x 2 tiers; two tiers to  36.0 MW
dgx-rubin-nvl8        p 1     kW 3.516 formula  284.4 counted  284.4 x 2 tiers; two tiers to  36.5 MW

```

The formula and the count agree to within half a cable per MW. At four SUs NVIDIA's H100,
H200 and B200 tables give 1,020 compute and UFM cables where 128 nodes would take 1,024, one
node's place going to UFM; that is the 0.996. B300 comes twice: on InfiniBand each GPU takes one
800G port, and on Spectrum-4 Ethernet two 400G ports, one in each of two planes, so the same GPU
takes twice the cables. Provisional rows, which have no NVIDIA count
table to test against, are left out.

Drawn as a chart, with the two plane counts in two colors:

```pycon
>>> from ictdesign.draw import MUTED, Drawing, Text
>>> from ictdesign.draw.chart import PALETTE, Axis, BarChart, Series
>>> from ictdesign.draw.svg import svg_file
>>> # Write a number without extra zeros
>>> def tidy(x):
...     return f"{x:.3f}".rstrip("0").rstrip(".")
>>> fs = list(every.values())
>>> # One bar for each system
>>> factor = Series(
...     "Cables per MW per switch tier",
...     [f.cables_per_tier_per_mw for f in fs],
...     colors=[PALETTE[round(f.gpu_port_count) - 1] for f in fs],
...     labels=[
...         f"{f.cables_per_tier_per_mw:.0f} = 1000 x {tidy(f.gpu_port_count)} ÷ {tidy(f.gpu_kw)} kW"
...         for f in fs
...     ],
... )
>>> # Chart them
>>> chart = BarChart(
...     [f.name.removeprefix("DGX SuperPOD with ") for f in fs],
...     [factor],
...     title="Fiber scaling factor = 1000 x ports per GPU ÷ kW per GPU",
...     value_axis=Axis("Fabric cables per MW of IT, per switch tier"),
...     across=True,
...     value_labels=True,
...     width_mm=180.0,
...     height_mm=120.0,
... )
>>> # Say where the numbers come from
>>> note = (
...     "Blue: one scale-out port a GPU; orange: two (two planes). Ports and cables counted from "
...     "NVIDIA's DGX SuperPOD reference architectures by ictdesign network.rail;\nkW a GPU is "
...     "the rack's IT load (data/planning.toml) over its GPUs."
... )
>>> # Put the chart, the note and the credit on one drawing
>>> d = Drawing(title="Fiber scaling factor across DGX SuperPOD architectures", layers=chart.layers())
>>> d = d.add(
...     chart.group(0, 0),
...     Text(0, 127, note, 2.2, color=MUTED, anchor="start", layer="notes"),
...     Text(
...         0, 134, "© 2027 ictdesign.dev · CC BY 4.0", 2.2, color=MUTED, anchor="start", layer="notes"
...     ),
... ).fit(4)
>>> # The credit goes into the file too
>>> credit = {
...     "creator": "ictdesign.dev",
...     "rights": "© 2027 ictdesign.dev · CC BY 4.0",
...     "license": "https://creativecommons.org/licenses/by/4.0/",
... }
>>> svg = svg_file(d, metadata=credit | {"title": d.title})

```

<!-- output: svg as fiber-scaling-formula.svg -->
![A horizontal bar chart of the fiber scaling factor for nine DGX SuperPOD architectures, each bar labeled with its formula: H100 and H200 781, B200 557, B300 XDR 571, B300 Ethernet 1,143 with two ports a GPU, GB200 600, GB300 480, Vera Rubin NVL72 576 with two ports a GPU, and Rubin NVL8 284](../images/fiber-scaling-formula.svg)

How we tested it, and where it can be wrong:

- **The counts against NVIDIA's tables.** The leaves, spines, cores and cables the library
  builds for each architecture are tested against the tables in NVIDIA's reference
  architectures (H100, H200, B200, both B300s, GB200, GB300 and Vera Rubin), size by size.
  B300 Ethernet's table counts one cable a GPU; its parts list counts one a port, as we do.
- **The factor against the counts.** The one line above matches the counted cables for all
  nine architectures, and a test keeps it so. That checks the arithmetic, not the
  architecture: both sides come from the same counts.
- **The switch tier rule against the largest two-tier fabrics NVIDIA publishes.** It matches B300 XDR
  (1,296 nodes), B300 Ethernet (1,024 nodes) and Vera Rubin NVL72 (18 SUs) exactly; GB300, H100 and B200 tables stop short
  of it. GB200 adds its third switch tier from 2 SUs, well before the limit, because NVIDIA gives each
  SU 32 leaves with 18 ports down each, so its leaves never fill: the rule is a floor on switch tiers,
  not a prediction.
- **The paths line against the planner.** It matches in all 196 cases we ran: every
  architecture, pods of 1 to 18 SUs, 24 or 36 in tray on one or two tray tiers. Cords per SU
  move a little with the pod's size, as the front-end uplinks step, so read them as "about".
- **The inputs.** *p* is NVIDIA's. *kW* is NVIDIA's for H100 to B300, but for GB300, Vera Rubin
  and Rubin NVL8 it is a rack's or SU's power over its GPUs. AMD Helios has no published rack
  power, so it is left out.

## Why fiber follows watts

A rail-optimized fabric gives every GPU one scale-out port per plane, and every switch tier of the
fabric repeats that count: a cable from each GPU's port to its leaf, then as many again from
the leaves to the spines (a non-blocking fabric has as many uplinks as downlinks). As GPUs drew
more power, NVIDIA kept one port per GPU per plane and moved each port to a faster speed, so
the cable count grew with the GPUs, and the GPUs grew with the watts.

`planning.trays.fiber_scaling()` reads the factor off a generation at four SUs: the compute
fabric's cables per MW of IT per switch tier and over every switch tier, the lit fibers (8 of an MPO-12
cord's 12: SR4 and DR4 light four pairs), and the tray those cords take at a 25 % initial
fill. The rack loads are from [`data/planning.toml`](../../reference/data/planning.md):

```pycon
>>> # Six systems to compare
>>> ras = ["dgx-h100", "dgx-b200", "dgx-b300-xdr", "dgx-gb200", "dgx-gb300", "dgx-vera-rubin-nvl72"]
>>> names = ["H100", "B200", "B300", "GB200 NVL72", "GB300 NVL72", "Vera Rubin NVL72"]
>>> factors = [fiber_scaling(ra) for ra in ras]
>>> # Cables, fibers and tray area for each MW
>>> for name, f in zip(names, factors, strict=True):
...     print(
...         f"{name:<17} {f.cables_per_tier_per_mw:>4.0f} a switch tier x {f.tiers}"
...         f" = {f.cables_per_mw:>5,.0f} cables {f.fibers_per_mw:>6,.0f} lit fibers"
...         f" {f.tray_mm2_per_mw:>6,.0f} mm² of tray per MW"
...     )
H100               781 a switch tier x 2 = 1,565 cables 12,521 lit fibers 44,252 mm² of tray per MW
B200               557 a switch tier x 2 = 1,117 cables  8,936 lit fibers 31,581 mm² of tray per MW
B300               571 a switch tier x 2 = 1,143 cables  9,143 lit fibers 32,314 mm² of tray per MW
GB200 NVL72        600 a switch tier x 3 = 1,800 cables 14,400 lit fibers 50,894 mm² of tray per MW
GB300 NVL72        480 a switch tier x 2 =   960 cables  7,680 lit fibers 27,143 mm² of tray per MW
Vera Rubin NVL72   576 a switch tier x 2 = 1,152 cables  9,216 lit fibers 32,572 mm² of tray per MW

```

Six times the power per rack from H100 to Vera Rubin, and the cables per MW per switch tier move by
less than half. Read that as two steps that happen to offset, not a law: power per GPU rose
from about 1.3 kW (H100) to 2.1 kW (GB300) at one port per GPU, which took the factor from 781
down to 480; then Vera Rubin gave each GPU a second plane, doubling its ports, as its power
rose again. Without that plane it would read 288 a switch tier. GB200 is high only because its
fabric has a third switch tier. The factor is ports per GPU over kW per GPU, so a generation that
changes either moves it. Rubin NVL8 [above](#the-formula-in-three-steps) does: each of its
3.5 kW GPUs takes one port, where Vera Rubin NVL72's take two, so its factor is half,
284. The formula, not the 600, is the thing to plan with.

What doesn't hold is the count per rack. The factor stays near 600 per MW because each MW
takes fewer racks, and so the cables leaving each rack climb, which is what fills a row tray
and a rack's cable managers:

```pycon
>>> # Cables for each rack, and the data they carry
>>> for name, f in zip(names, factors, strict=True):
...     print(
...         f"{name:<17} {f.rack_cables:>4} cables a rack"
...         f" {f.tbps_per_mw_per_tier:>6.1f} Tb/s per MW per tier"
...     )
H100                31 cables a rack  312.4 Tb/s per MW per tier
B200                31 cables a rack  223.0 Tb/s per MW per tier
B300                32 cables a rack  457.1 Tb/s per MW per tier
GB200 NVL72         72 cables a rack  240.0 Tb/s per MW per tier
GB300 NVL72         72 cables a rack  384.0 Tb/s per MW per tier
Vera Rubin NVL72   144 cables a rack  460.8 Tb/s per MW per tier

```

## Switch tiers are a step

A non-blocking fat tree of k-port switches serves 2 x (k / 2)^T endpoint ports a plane in T
switch tiers: each switch below the top gives half its ports down. With NVIDIA's 144-port
Quantum-X800 switches that is 10,368 ports in two switch tiers and 746,496 in three, so every
generation has a size past which its fabric needs another switch tier, and its factor jumps by half:

```pycon
>>> # How large each can grow with two tiers, and with three
>>> for name, f in zip(names, factors, strict=True):
...     print(
...         f"{name:<17} {f.switch_ports}-port switches: {f.tiers} tiers to {f.max_mw:>6,.1f} MW,"
...         f" {f.tiers + 1} to {f.max_mw_at(f.tiers + 1):>6,.0f} MW"
...     )
H100              64-port switches: 2 tiers to    2.6 MW, 3 to     84 MW
B200              64-port switches: 2 tiers to    3.7 MW, 3 to    118 MW
B300              144-port switches: 2 tiers to   18.1 MW, 3 to  1,306 MW
GB200 NVL72       64-port switches: 3 tiers to  109.2 MW, 4 to  3,495 MW
GB300 NVL72       144-port switches: 2 tiers to   21.6 MW, 3 to  1,555 MW
Vera Rubin NVL72  144-port switches: 2 tiers to   36.0 MW, 3 to  2,592 MW

```

So a hall of today's hardware needs two switch tiers. At 150 to 250 kW a rack a two-tier fabric
fills 144 compute racks and 20 to 36 MW, about one hall; a third switch tier pays only for a fabric
that spans halls, and belongs in a network room between them. Larger switches (512-port
classes exist) or more planes keep a fabric at two switch tiers instead.


## Rising with the IT load

That is the point of a factor: once it's known, fiber and tray are a multiplication, the same
one power and cooling get. `demand(mw)` gives the compute fabric's cables, lit fibers and
tray area at any IT load, with a switch tier added past the fabric's limit; here is Vera Rubin from 5
to 40 MW:

```pycon
>>> # The newest system
>>> vr = factors[-1]
>>> # What it needs at four sizes
>>> for mw in (5, 10, 20, 40):
...     cables, fibers, tray_mm2 = vr.demand(mw)
...     print(
...         f"{mw:>2} MW of IT: {vr.tiers_at(mw)} tiers {cables:>6,} cables"
...         f" {fibers:>7,} lit fibers {tray_mm2 / 1e6:.2f} m² of tray"
...     )
 5 MW of IT: 2 tiers  5,760 cables  46,080 lit fibers 0.16 m² of tray
10 MW of IT: 2 tiers 11,520 cables  92,160 lit fibers 0.33 m² of tray
20 MW of IT: 2 tiers 23,040 cables 184,320 lit fibers 0.65 m² of tray
40 MW of IT: 3 tiers 69,120 cables 552,960 lit fibers 1.95 m² of tray

```

A square meter of tray cross-section for every 30 MW or so with two switch tiers, summed over
every tray the fabric crosses at its fullest point; past 36 MW the third switch tier makes it
every 20. In the planner, `modules.rollup` sets the same factor against a
module's `tray_mm2` supply beside its power and cooling balances (see
[Plan cable tray per MW for a GPU cluster](../../howto/tray-capacity.md)).

## More than one fabric

The factor so far is the ML fabric's: the compute fabric that joins the GPUs. A hall's trays
carry more than one. The front-end Ethernet fabric (in-band and storage) takes each node's
Ethernet ports to its leaves and their uplinks onward, on the same fiber cords, and the
out-of-band management fabric takes a Cat6 cord from every tray and switch. `by_fabric()`
gives each its own factor, and the hall's is their sum:

```pycon
>>> # The same split by network
>>> for ra, name in [("dgx-gb300", "GB300 NVL72"), ("dgx-vera-rubin-nvl72", "Vera Rubin NVL72")]:
...     for fabric, cables, mm2 in fiber_scaling(ra, sus=8).by_fabric(oob_in_row=True):
...         print(f"{name:<17} {fabric:<9} {cables:>6,.0f} cables {mm2:>7,.0f} mm² of tray per MW")
GB300 NVL72       ml           960 cables  27,143 mm² of tray per MW
GB300 NVL72       frontend     352 cables   9,944 mm² of tray per MW
GB300 NVL72       oob          180 cables  32,234 mm² of tray per MW
Vera Rubin NVL72  ml         1,152 cables  32,572 mm² of tray per MW
Vera Rubin NVL72  frontend     211 cables   5,966 mm² of tray per MW
Vera Rubin NVL72  oob          108 cables  19,340 mm² of tray per MW

```

The front end adds a third of the ML fabric's fiber for GB300 and a fifth for Vera Rubin,
which doubles its compute planes but not its Ethernet ports. Out-of-band copper is the
surprise: a 7.55 mm Cat6 cord takes the tray of six fiber cords, so run to the row it would
need more tray than the whole ML fabric. That is why NVIDIA's NVL72 designs put an out-of-band
switch in every rack, and why `oob_in_row` is off by default: those cords stay in the rack.

## What one tray carries

A 400G or 800G fabric port takes one MPO-12 fiber cord, and NVIDIA's data center guides give
it as 3.0 mm across. `pathways.tray.calculate()` checks a tray's fill against the limits
TIA-569 and BICSI practice give, as secondary sources describe them (figures vary between
editions): 50 % at most, and a 25 % target for the initial installation, which leaves room for
the moves and adds every hall sees. Wire basket fills to the same limits as ladder. Here are
three basket sizes, 12 x 4, 24 x 6 and 30 x 6 in, and the most cords each takes within the 25 %
target:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import tray
>>> # Three tray sizes
>>> sizes = [(12, 4), (24, 6), (30, 6)]
>>> # The most cords a tray may hold
>>> def most_cords(width_in, depth_in, fill="target"):
...     lo, hi = 1, 20_000
...     # Try a number, and halve the gap each time
...     while lo < hi:
...         n = (lo + hi + 1) // 2
...         r = tray.calculate(
...             "tia", "basket", width_in * 25.4, depth_in * 25.4, [CableLine.custom(3.0, n)]
...         )
...         lo, hi = (n, hi) if (r.within_target if fill == "target" else r.passes) else (lo, n - 1)
...     return lo
>>> # At the fill to plan for
>>> [most_cords(w, d) for w, d in sizes]
[1095, 3285, 4107]
>>> # At the most the rules allow
>>> [most_cords(w, d, fill="max") for w, d in sizes]
[2190, 6571, 8214]

```

A 24 x 6 holds three times a 12 x 4: twice the width and, since TIA counts cable depth up to
6 in, half as much again in depth. Divide by the factor and each generation gets the IT load
one tray carries on one route. A route carries one hop of the fabric: the row tray takes the
cords from the nodes to their leaves, and the backbone tray the cords from the leaves to the
spines, about the same count per MW:

```pycon
>>> from ictdesign.draw import MUTED, Drawing, Text
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> from ictdesign.draw.svg import svg_file
>>> # How many MW each tray can serve
>>> per_tray = {f"{w} x {d} in": [f.mw_per_tray(w, d) for f in factors] for w, d in sizes}
>>> per_tray["24 x 6 in"]
[4.2, 5.88, 5.75, 5.48, 6.85, 5.7]
>>> # Chart it
>>> chart = BarChart(
...     names,
...     [Series(size, values) for size, values in per_tray.items()],
...     title="MW of IT whose fabric cords one basket tray carries on one route, at 25 % fill",
...     value_axis=Axis("MW of IT per tray, on one route", format="{:.1f}"),
...     across=True,
...     value_labels=True,
...     width_mm=180.0,
...     height_mm=130.0,
... )
>>> # Say where the numbers come from
>>> note = (
...     "DGX SuperPOD reference architectures at 4 SUs, compute fabric only; counts from "
...     "ictdesign network.rail.\nCords 3.0 mm MPO-12 (NVIDIA). Wire basket, TIA-569 25 % "
...     "initial fill, cable depth counted to 6 in. Rack IT load from data/planning.toml."
... )
>>> # Put the chart, the note and the credit on one drawing
>>> d = Drawing(title="Fiber scaling factor: MW of IT per basket tray", layers=chart.layers())
>>> d = d.add(
...     chart.group(0, 0),
...     Text(0, 137, note, 2.2, color=MUTED, anchor="start", layer="notes"),
...     Text(
...         0, 144, "© 2027 ictdesign.dev · CC BY 4.0", 2.2, color=MUTED, anchor="start", layer="notes"
...     ),
... ).fit(4)
>>> # The credit goes into the file too
>>> credit = {
...     "creator": "ictdesign.dev",
...     "rights": "© 2027 ictdesign.dev · CC BY 4.0",
...     "license": "https://creativecommons.org/licenses/by/4.0/",
... }
>>> svg = svg_file(d, metadata=credit | {"title": d.title})

```

<!-- output: svg as fiber-scaling-trays.svg -->
![A horizontal bar chart of six DGX SuperPOD generations, three bars each for a 12 by 4, 24 by 6 and 30 by 6 inch basket tray: the MW of IT whose fabric cords one tray carries on one route at 25 percent fill. 12 by 4: 1.4 for H100 to 2.3 for GB300. 24 by 6: 4.2 to 6.9. 30 by 6: 5.3 to 8.6](../images/fiber-scaling-trays.svg)

So a 12 x 4 basket carries about 2 MW of IT on a route, a 24 x 6 about 5.5 and a 30 x 6 about 7,
in NVIDIA's 3.0 mm cords. The cord is the cheapest lever there is, since its area goes with
the square of its diameter: a 2.0 mm 8-fiber single-mode cord
([`data/fabric_cords.toml`](../../reference/data/fabric_cords.md) has one maker's) takes 44 % of
the tray, and a tray carries more than twice the IT load. Depth is the other side of it: a
pile of thin cords deeper than a few inches can't be traced or pulled out, which is how
abandoned cable starts, so `pile_in` counts the pile only so deep:

```pycon
>>> # Thinner cords serve more than twice the power
>>> thin = [fiber_scaling(ra, fabric_cord="mpo8-cord-2mm") for ra in ras]
>>> [f.mw_per_tray(24, 6) for f in thin]
[9.45, 13.24, 12.94, 12.32, 15.4, 12.84]
>>> # Cords piled only 4 in deep serve two thirds of it
>>> [f.mw_per_tray(24, 6, pile_in=4) for f in factors]
[2.8, 3.92, 3.83, 3.65, 4.56, 3.8]

```

Basket has one limit ladder doesn't: weight. `pathways.tray.basket_rating()` gives a maker's
working load for the basket's width ([`data/basket_loads.toml`](../../reference/data/basket_loads.md),
one maker's table), reduced to the support span; a 24 in basket at a 5 ft span holds a 24 x 6
of cords even at the 50 % maximum:

```pycon
>>> # How many cords at each fill
>>> cords_at = {"25 %": 3285, "50 %": 6571}
>>> # What the tray may weigh
>>> rating = tray.basket_rating(609.6)  # 24 in, at a 5 ft span
>>> # Is the tray strong enough?
>>> for fill, n in cords_at.items():
...     cords = [CableLine.custom(3.0, n, weight_kg_per_m=0.009)]
...     r = tray.calculate("tia", "basket", 609.6, 152.4, cords, load=rating)
...     print(
...         fill, f"{r.cable_weight_kg_per_m:.1f} kg/m of {r.load_rating_kg_per_m:.1f}", r.load_passes
...     )
25 % 29.6 kg/m of 90.6 True
50 % 59.1 kg/m of 90.6 True

```

That rating is for one maker's 4 in deep basket; a deeper basket, another maker's or a
seismic brace changes it, and the rods and trapeze that hang the tray often govern before the
basket does. Take a project's from the tray it buys.

## Derating: abandoned cable and slack coils

The factor assumes a clean tray. Two habits of poor cable management take capacity away from
it, and the library's `Derating` puts both into the sizing.

**Abandoned cable** counts toward fill exactly as live cable does. A tray sized at 25 % has
room for one fabric generation and its growth; leave that generation in place at a refresh and
the next one takes the tray to 50 %, the code maximum, with nothing left for moves and adds. A
third generation doesn't fit at all. That is one reason the NEC asks for accessible abandoned
cable to be removed (770.25 for optical fiber cable, 800.25 for communications cable).
`Derating.left_in_place(share)` takes the abandoned cable as a share of the cables the tray
was designed for: 40 % of them left behind is a tenth of the tray's cross-section. Read
these cases as warnings, not allowances: accessible abandoned cable is a code violation to
remove, not a load to plan around.

**Slack coils** cost space only where they lie, but they cost a lot there. A coil laid in the
tray crosses its cross-section twice a loop, so 1 m of slack in a 300 mm coil, about one loop,
makes each coiled cord take about three cords' area, and weight, at that spot. When a whole
row's cords coil in the same stretch, that stretch is the tray's fullest, and the tray is sized
for it; the rest of the route carries the clean load. Slack belongs in the cabinets' vertical
managers, in cords ordered to length, or in a slack tray at the patch field, not in the tray,
and the planner refuses a coil tighter than the cord's bend radius allows.

Here is the IT load one 24 x 6 in basket carries for Vera Rubin, clean and derated:

```pycon
>>> from ictdesign.planning.trays import Derating
>>> # What takes room away in practice
>>> cases = {
...     "clean": Derating(),
...     "40 % left in place": Derating.left_in_place(0.4),
...     "1 m coils on half the cords": Derating(coil_slack_m=1.0, coiled_fraction=0.5),
...     "1 m coils on every cord": Derating(coil_slack_m=1.0),
...     "both, 40 % and every cord": Derating.left_in_place(0.4, coil_slack_m=1.0),
... }
>>> # The power left in each case
>>> for case, derating in cases.items():
...     f = fiber_scaling("dgx-vera-rubin-nvl72", derating=derating)
...     print(f"{case:<28} {f.derating_factor:>5.0%} of a clean tray  {f.mw_per_tray(24, 6):.2f} MW")
clean                         100% of a clean tray  5.70 MW
40 % left in place             60% of a clean tray  3.42 MW
1 m coils on half the cords    48% of a clean tray  2.77 MW
1 m coils on every cord        32% of a clean tray  1.83 MW
both, 40 % and every cord      19% of a clean tray  1.10 MW

```

A whole previous generation abandoned in a tray sized at 25 % leaves nothing for the next one,
and the library says so rather than size a tray around it:

```pycon
>>> # If all the old cable stays, there is no room at all
>>> fiber_scaling("dgx-vera-rubin-nvl72", derating=Derating.left_in_place(1.0))
Traceback (most recent call last):
...
ictdesign.planning.reference.PlanningError: Abandoned cable at 25% of the tray takes all of a 25% fill: remove it (NEC 770.25, 800.25) or size to a higher fill.

```

The coil geometry is ours, a simple model, not a published figure. Disordered dressing,
crossed and twisted cables bulging above the side rail, takes more still, and we have no
sourced factor for it, so the library doesn't guess one.

## Where the spines go: backbone and aisle congestion

A factor sizes the tray in total; the routing engine shows where the cables actually crowd.
Here are eight SUs of DGX GB300 NVL72 (9.6 MW) in four rows of two SUs, under 18 x 4 in basket
row trays that meet a 24 x 6 in basket backbone, every tee, cross and bend swept round its
radius as it would be installed. `routing.demand` routes every cable of the compute fabric,
bundled rack to rack, through those trays and their fittings.

First, the spines need racks. A Quantum-X800 Q3400 is 4U, so the 36 spines of eight SUs take
144U: four racks at least, before the patch fields. `switch_racks()` counts them by rack
units, and says how much of the fabric one spine rack takes with it:

```pycon
>>> # Where do the spine switches go?
>>> spine_racks = switch_racks("dgx-gb300", 8)
>>> # Switches, their height, and the racks they fill
>>> spine_racks.spines, spine_racks.switch_u, spine_racks.spine_racks
(36, 4.0, 4)
>>> # Leaf racks in each unit, and what a missing spine rack costs
>>> spine_racks.leaf_racks_per_su, spine_racks.lost_per_spine_rack
(1, 0.25)

```

Every leaf has two links to every spine, so losing one of four spine racks takes a quarter of
every leaf's uplinks, evenly. We tried two hall plans and two ways to place the four spine
racks:

- **West wall:** the backbone runs along the west wall and each SU's network rack stands at
  its west end, so the east SU's uplinks run the length of the west SU's row first.
- **Center aisle:** the backbone runs down a cross aisle between each row's two SUs, and both
  network racks stand at the aisle, 900 mm clear of it so the crosses fit.
- **Spines together** at the front of the backbone, by the entrance, or **spread** along it,
  one rack in front of the rows and one between each pair of rows.

```pycon
>>> import dataclasses
>>> import math
>>> from ictdesign import routing
>>> from ictdesign.network.rail import superpod
>>> from ictdesign.pathways.detail import add_pathways
>>> from ictdesign.routing.demand import demand, plan
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A cabinet, and where the four rows stand
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> row_y = [5000 + r * 3600 for r in range(4)]
>>> # Spine racks side by side, or one by each row
>>> together, spread = [300, 1370, 2440, 3510], [300, 6900, 10500, 14100]
>>> # Put the switches in those racks
>>> def fabric(groups):
...     t = superpod("dgx-gb300", 8)
...     spines = [d for d in t.devices if d.tier == "spine"]
...     per = math.ceil(len(spines) / groups)
...     where = {d.name: f"SPINE{i // per + 1}" for i, d in enumerate(spines)}
...     devices = [dataclasses.replace(d, location=where.get(d.name, d.location)) for d in t.devices]
...     return dataclasses.replace(t, devices=devices)
>>> # A tray along these points
>>> def tray(name, points, width_mm, depth_mm):
...     return Pathway(name, points, width_mm, depth_mm=depth_mm, carrier="basket")
>>> # The hall, with its backbone at the wall or in the middle
>>> def data_hall(plan_name, spines_y_mm):
...     aisle = plan_name == "center aisle"
...     bx = 7900 if aisle else 1200  # the backbone's centerline
...     lay = Layout(Floor(plan_name, rect(0, 0, 17200 if aisle else 14000, 17500), ceiling_mm=4200))
...     racks = {}
...     for k, y in enumerate(spines_y_mm, 1):
...         lay.place(Rack(cab, name=f"S{k}"), bx - 300, y)
...         racks[f"SPINE{k}"] = f"rack:S{k}"
...     for r, y in enumerate(row_y):
...         for h in range(2):
...             su = 2 * r + h + 1
...             if aisle:  # C8 ... C1 N1 | aisle | N2 C1 ... C8
...                 x, step = (bx - 1500, -600) if h == 0 else (bx + 900, 600)
...             else:  # N1 C1 ... C8 N2 C1 ... C8
...                 x, step = 2400 + h * 5400, 600
...             lay.place(Rack(cab, name=f"N{su}"), x, y)
...             racks[f"SU{su}-NET"] = f"rack:N{su}"
...             for i in range(1, 9):
...                 lay.place(Rack(cab, name=f"C{su}-{i}"), x + i * step, y)
...                 racks[f"SU{su}-R0{i}"] = f"rack:C{su}-{i}"
...         ends = (1200, bx, 16000) if aisle else (bx, 13000)
...         for k, (x0, x1) in enumerate(zip(ends, ends[1:])):
...             lay.pathways.append(
...                 tray(
...                     f"Row {r + 1}{'WE'[k] if aisle else ''}",
...                     ((x0, y + 535), (x1, y + 535)),
...                     457.2,
...                     101.6,
...                 )
...             )
...     stops = [500] + [y + 535 for y in row_y]
...     for k, (y0, y1) in enumerate(zip(stops, stops[1:]), 1):
...         lay.pathways.append(tray(f"Backbone {k}", ((bx, y0), (bx, y1)), 609.6, 152.4))
...     return lay, racks
>>> # Add the notes and the credit, and save it
>>> def finish(d):
...     """The drawing with its notes and credit, as an SVG file."""
...     x0, _, _, y1 = d.bounds()
...     d.add(
...         Text(
...             x0,
...             y1 + 500,
...             "Every compute fabric link routed by ictdesign routing.demand, MPO-12"
...             " cords 3.0 mm, 2 m slack at each end.\nBasket: 18 x 4 in rows, 24 x 6 in backbone."
...             " Four spine racks of nine 4U spines. Hall and rack positions made up for the example.",
...             220,
...             color=MUTED,
...             anchor="start",
...             layer="notes",
...         ),
...         Text(
...             x0,
...             y1 + 1300,
...             "© 2027 ictdesign.dev · CC BY 4.0",
...             220,
...             color=MUTED,
...             anchor="start",
...             layer="notes",
...         ),
...     )
...     return svg_file(d.fit(300), metadata=credit | {"title": d.title})
>>> # Keep each result to draw later
>>> seen = {}
>>> # Route every cord, and print the totals
>>> def route(plan_name, spines_y_mm, how):
...     lay, racks = data_hall(plan_name, spines_y_mm)
...     g = routing.build(lay)
...     done = plan(g, lay, demand(fabric(len(spines_y_mm)), racks=racks), slack_mm=2000)
...     seen[plan_name, how] = lay, g, done
...     fills = done.assignment.fills
...     backbone = max(f.fill_pct for f in fills if "Backbone" in f.key)
...     rows = max(f.fill_pct for f in fills if "Row" in f.key)
...     over = sum(f.fill_pct > 25 for f in fills)
...     longest_m = max(c.routed_mm for c in done.cuts) / 1000
...     cord_km = sum(c.routed_mm * c.count for c in done.cuts) / 1e6
...     d = routing.fills(lay, g, done.assignment, title=f"9.6 MW of GB300, {plan_name}, spines {how}")
...     add_pathways(
...         d,
...         lay,
...         supports=False,
...         waterfalls=False,
...         legend=False,
...         look="revit",
...         radii=False,
...         centerlines=False,
...     )
...     print(
...         f"{plan_name:<12} spines {how:<8}: {cord_km:5.1f} km of cord, longest {longest_m:.1f} m,"
...         f" backbone {backbone:.0f} %, rows {rows:.0f} %, {over} stretches over 25 %,"
...         f" {len(done.unplaced)} unplaced"
...     )
...     return finish(d)
>>> # Along the wall, spines side by side
>>> front = route("west wall", together, "together")
west wall    spines together: 123.2 km of cord, longest 28.0 m, backbone 35 %, rows 26 %, 7 stretches over 25 %, 0 unplaced
```

<!-- output: front as fiber-scaling-spine-front.svg -->
![The west-wall hall with the four spine racks together at the front of the backbone: the basket trays drawn with their swept tees and bends, the backbone shaded orange from the spines down at 35 percent and falling past each row, and each row tray at 26 percent at its west end, where both network racks' uplinks join it](../images/fiber-scaling-spine-front.svg)

With the same racks, the other placements:

```pycon
>>> # Along the wall, spines spread out
>>> _ = route("west wall", spread, "spread")
west wall    spines spread  : 110.2 km of cord, longest 28.0 m, backbone 22 %, rows 26 %, 4 stretches over 25 %, 0 unplaced
>>> # In the middle, spines side by side
>>> _ = route("center aisle", together, "together")
center aisle spines together: 109.4 km of cord, longest 22.3 m, backbone 35 %, rows 18 %, 3 stretches over 25 %, 0 unplaced
>>> # In the middle and spread out: no tray is too full
>>> best = route("center aisle", spread, "spread")
center aisle spines spread  :  96.4 km of cord, longest 22.3 m, backbone 22 %, rows 18 %, 0 stretches over 25 %, 0 unplaced

```

<!-- output: best as fiber-scaling-spine-best.svg -->
![The center-aisle hall with the four spine racks spread along the backbone: basket crosses where each row meets the backbone, the backbone no more than 22 percent full, the row trays 18 percent at the aisle and falling toward the walls, no stretch over the 25 percent target](../images/fiber-scaling-spine-best.svg)

Fill plans give each stretch its number; a heat map shows where the congestion gathers.
`routing.congestion_map()` shades the floor by the fill of the nearest tray, fading over a
meter, in bands up to the 25 % initial target and past it, and the trays go back on top with
their fittings. Here are the same two halls:

```pycon
>>> # Draw a hall colored by how full its trays are
>>> def heat(plan_name, how):
...     lay, g, done = seen[plan_name, how]
...     title = f"9.6 MW of GB300, {plan_name}, spines {how}: tray congestion"
...     d = routing.congestion_map(lay, g, done.assignment, title=title)
...     add_pathways(
...         d,
...         lay,
...         supports=False,
...         waterfalls=False,
...         legend=False,
...         look="revit",
...         radii=False,
...         centerlines=False,
...     )
...     return finish(d)
>>> # The first plan
>>> front_heat = heat("west wall", "together")

```

<!-- output: front_heat as fiber-scaling-heat-front.svg -->
![A heat map of the west-wall hall with the spines together at the front: red over the first stretches of backbone below the spine racks and over the west ends of all four row trays, fading to yellow along the rows and down the backbone](../images/fiber-scaling-heat-front.svg)

```pycon
>>> # The best plan
>>> best_heat = heat("center aisle", "spread")

```

<!-- output: best_heat as fiber-scaling-heat-best.svg -->
![A heat map of the center-aisle hall with the spines spread along the backbone: orange where each row meets the backbone, and yellow along the rows and backbone, with no red](../images/fiber-scaling-heat-best.svg)

The robust numbers here are the cord and the longest link, not a point of fill either side of
25 %: the trays are sizes we chose. Read that way:

**Spines together** put every one of the 4,608 spine links on the first stretches of
backbone, 35 % full, fullest exactly where the hall has the least room to add tray, by the
entrance. **Spreading the spines** along the backbone gives each stretch only its share and
holds it at 22 %, wherever the rows are.

**The aisles** are a separate problem, and spine placement doesn't solve it. With the
backbone on the west wall, the east SU's uplinks ride the west SU's row tray, and every row is
26 % full at its west end whatever the spines do. A **center cross aisle** with each SU's
network rack beside it takes the uplinks straight into the backbone: the rows carry only their
own SU's node cables, 18 % at most, the longest link falls from 28.0 to 22.3 m and the hall
needs 11 % less cord.

So the placement that avoids both kinds of congestion is **a backbone down a center cross
aisle, the network racks at the aisle, and the spine racks spread along the backbone**: the
least cord of the four, and no stretch over the 25 % target. The cross aisle is not free: each
cross needs its radius clear of the racks, here 900 mm on either side of the backbone, the
floor space of about four racks a row; at 150 kW a rack, a hall runs out of power before it
runs out of floor. Two things the study leaves out: all four spine racks still share one
backbone, where a design for a whole fabric would want two on diverse paths; and it routes the
ML fabric only, where the front end adds its uplinks to the same backbone.

Reach doesn't limit any of these halls. NVIDIA's XDR optics are single-mode DR4, 500 m, so
the planner leaves 440 m for tray after 90 % of reach, a 3 m rise and drop at each end and
2 m of slack at each end. It would for NDR's 50 m multimode SR4, as in GB200:

```pycon
>>> # The longest row each system's optics allow, in meters
>>> [
...     tray_capacity(ra, sus=4, slack_m=4.0).route("row").horizontal_m
...     for ra in ("dgx-gb300", "dgx-gb200")
... ]
[440.0, 35.0]

```

A GB200 cord has 35 m of tray to run, and the 28 m longest link of the west-wall hall would be
most of it: a hall twice as deep would be out of reach.

## How many paths and tray tiers

A *tray tier* is one tray stacked above another; a *path* is one run of tray by its own way, so
a route can take several paths of so many tray tiers each. Hold each tray to the 25 % target and the
planner adds tray tiers where one tray of the widest size can't take a route. Here is each route
at its busiest point in 6 in basket: the row at its SU's network rack, and the backbone where
every leaf-to-spine cord meets at the spines:

```pycon
>>> # The tray sizes at three scales
>>> sizes = {"GB300": ("dgx-gb300", (4, 8, 16)), "Vera Rubin": ("dgx-vera-rubin-nvl72", (4, 8, 18))}
>>> for name, (ra, su_counts) in sizes.items():
...     for sus in su_counts:
...         p = tray_capacity(ra, sus=sus, tray="basket", depth_mm=152.4)
...         row, spines = p.route("row"), p.route("mda")
...         print(
...             f"{name:<10} {sus:>2} SUs {p.mw:>4g} MW: row {row.width_in} in on {row.tray_tiers},"
...             f" at the spines {spines.width_in} in on {spines.tray_tiers} ({spines.cables:,} cords)"
...         )
GB300       4 SUs  4.8 MW: row 9 in on 1, at the spines 24 in on 1 (2,864 cords)
GB300       8 SUs  9.6 MW: row 9 in on 1, at the spines 24 in on 2 (5,680 cords)
GB300      16 SUs 19.2 MW: row 9 in on 1, at the spines 30 in on 3 (11,312 cords)
Vera Rubin  4 SUs    8 MW: row 12 in on 1, at the spines 24 in on 2 (5,168 cords)
Vera Rubin  8 SUs   16 MW: row 12 in on 1, at the spines 30 in on 3 (10,288 cords)
Vera Rubin 18 SUs   36 MW: row 12 in on 1, at the spines 36 in on 5 (23,024 cords)

```

That is every route on one path. `backbone_paths` splits the backbone over parallel paths
where it meets the spines (2 for a backbone that reaches them from both ends), and
`row_paths` splits an SU's cords at its network rack (2 for tray over both aisles beside it).
Each path carries an even share and is sized on its own:

```pycon
>>> # Split the backbone over more ways
>>> heads = ["1 path", "2 paths", "3 paths", "4 paths"]
>>> print(" " * 19 + "".join(f"{h:<14}" for h in heads).rstrip())
                   1 path        2 paths       3 paths       4 paths
>>> # The tray each number of ways needs
>>> for name, (ra, su_counts) in sizes.items():
...     for sus in su_counts[1:]:
...         cells = []
...         for paths in (1, 2, 3, 4):
...             p = tray_capacity(ra, sus=sus, tray="basket", depth_mm=152.4, backbone_paths=paths)
...             r = p.route("mda")
...             cells.append(f"{r.width_in} in on {r.tray_tiers}")
...         print(f"{name:<10} {p.mw:>4g} MW " + "".join(f"{c:<14}" for c in cells).rstrip())
GB300       9.6 MW 24 in on 2    24 in on 1    18 in on 1    12 in on 1
GB300      19.2 MW 30 in on 3    24 in on 2    30 in on 1    24 in on 1
Vera Rubin   16 MW 30 in on 3    24 in on 2    30 in on 1    24 in on 1
Vera Rubin   36 MW 36 in on 5    30 in on 3    30 in on 2    24 in on 2

```

Each cell is one path's tray: "24 in on 2" is 24 in basket on two tray tiers, on each path. Two paths take every
hall but 36 MW of Vera Rubin to two tray tiers, and three take most to one. The row needs no
second path: an SU's cords fit one 9 or 12 in basket, and two paths of 6 in carry them too.

### Paths per pod

Turn it around and the planner gives the paths a pod needs. A *pod* here is the SUs whose
leaf-to-spine cords run to one spine zone, one fabric. `paths_needed()` finds the fewest
backbone paths that keep every path within so many tray tiers no wider than so many
inches:

```pycon
>>> from ictdesign.planning.trays import paths_needed
>>> # Or start from the tray you have
>>> trays = [(24, 1), (24, 2), (36, 1), (36, 2)]
>>> print(" " * 17 + "".join(f"{f'{w} in on {n}':<13}" for w, n in trays).rstrip())
                 24 in on 1   24 in on 2   36 in on 1   36 in on 2
>>> # How many ways it takes
>>> for name, ra in (("GB300", "dgx-gb300"), ("Vera Rubin", "dgx-vera-rubin-nvl72")):
...     for sus in (4, 8, 12, 16):
...         need = [
...             paths_needed(ra, sus, width_in=w, tray_tiers=n, tray="basket", depth_mm=152.4)
...             for w, n in trays
...         ]
...         paths = "".join(f"{f'{k} paths' if k > 1 else '1 path':<13}" for k in need)
...         print(f"{name:<10} {sus:>2} SUs  {paths.rstrip()}")
GB300       4 SUs  1 path       1 path       1 path       1 path
GB300       8 SUs  2 paths      1 path       2 paths      1 path
GB300      12 SUs  3 paths      2 paths      2 paths      1 path
GB300      16 SUs  4 paths      2 paths      3 paths      2 paths
Vera Rubin  4 SUs  2 paths      1 path       2 paths      1 path
Vera Rubin  8 SUs  4 paths      2 paths      3 paths      2 paths
Vera Rubin 12 SUs  5 paths      3 paths      4 paths      2 paths
Vera Rubin 16 SUs  7 paths      4 paths      5 paths      3 paths

```

It comes down to one line:

**paths = ⌈ SUs x backbone cords per SU ÷ (cords one tray takes x tray tiers) ⌉**

A GB300 SU sends about 710 cords to the spines (576 fabric, the rest front-end uplinks) and a
Vera Rubin SU about 1,280. A 24 x 6 in basket takes 3,285 cords of 3.0 mm at 25 % and a 36 x
6 in about 4,930. So a 16-SU Vera Rubin pod on 24 in tray capped at two tray tiers needs
⌈16 x 1,280 ÷ (3,285 x 2)⌉ = 4 paths. With 2.0 mm cords a tray takes 2.25 times as many, and
the paths drop to match. GB300's front-end uplinks are tabulated to 16 SUs, so this stops
there.

We put the question of a third tray tier to the same panel. They agreed on four points.

- **The rows need one tray tier** at every size. A second row tray tier appeared only when we derated
  the tray for abandoned cable, and that is a housekeeping failure, not a design case.
- **The backbone needs one or two tray tiers.** Two 36 x 6 in tray tiers take about 9,900 cords
  of 3.0 mm at 25 %. A single meeting point therefore needs a third tray tier above about 15 MW of
  Vera Rubin or 17 MW of GB300, front-end uplinks counted.
- **The single meeting point is the planner's worst case, not a layout.** It counts every
  backbone cord in one cross-section. The spines already take four racks at 8 SUs, so a
  backbone that reaches them from both ends, or over two to four paths, divides the peak. The
  spine study above shows it: spreading the spines took the same 9.6 MW from 35 % to 22 % in
  one 24 x 6 in tray, where the planner's single meeting point asks for two. Four paths take
  36 MW of Vera Rubin as about 5,800 cords each, two tray tiers of 3.0 mm cords or one of 2.0 mm.
- **More than three tray tiers is a layout fault.** Fix it with paths, spread spines, thinner
  cords and 6 in depth, not with more steel.

The panel's other reasons are physical. A tray tier costs about 450 mm of height: a 6 in tray
and about 300 mm of access above it. Over a 2.3 m rack, with clearance under the sprinkler
deflectors, three tray tiers need about 4.4 m clear before busway and cooling pipe, and a tray tier
above about 3.5 m needs a lift to reach. The hall already carries power and cooling overhead,
so the fabric shouldn't take a third tray tier of its own. A third tray tier is worth hanging only in
the last few meters at a concentrated spine zone, and then for trunks, which are laid once,
not for cords, which are touched at every move.

### When the backbone has only one path

Some halls can't divide the peak: the spines sit in one network room, and one corridor or
one penetration joins it to the rows. Then every leaf-to-spine link crosses the same cross-
section, and the levers are what crosses it and how full it may get. Here are the 36 MW of
Vera Rubin over one path:

```pycon
>>> # Four things that shrink the tray
>>> levers = {
...     "3.0 mm cords, 25 %": {},
...     "3.0 mm cords, 40 %": {"fill_fraction": 0.4},
...     "2.0 mm cords, 25 %": {"fabric_cord": "mpo8-cord-2mm"},
...     "2.0 mm cords, 40 %": {"fabric_cord": "mpo8-cord-2mm", "fill_fraction": 0.4},
...     "144F trunks, 25 %": {"mda": "edge-mtp-trunk-144", "trunk_pairs": 1},
...     "1,728F ribbon, 25 %": {"mda": "corning-rocketribbon-xd-1728", "trunk_pairs": 1},
...     "3,456F ribbon, 25 %": {"mda": "corning-rocketribbon-xd-3456", "trunk_pairs": 1},
... }
>>> # What each does to the largest system
>>> for lever, kw in levers.items():
...     p = tray_capacity("dgx-vera-rubin-nvl72", sus=18, tray="basket", depth_mm=152.4, **kw)
...     r = p.route("mda")
...     print(f"{lever:<20} {r.cables:>6,} cables: {r.width_in} in tray on {r.tray_tiers}")
3.0 mm cords, 25 %   23,024 cables: 36 in tray on 5
3.0 mm cords, 40 %   23,024 cables: 36 in tray on 3
2.0 mm cords, 25 %   23,024 cables: 30 in tray on 3
2.0 mm cords, 40 %   23,024 cables: 24 in tray on 2
144F trunks, 25 %     1,280 cables: 36 in tray on 5
1,728F ribbon, 25 %     107 cables: 36 in tray on 1
3,456F ribbon, 25 %      54 cables: 30 in tray on 1
>>> # What the last one takes in rack units of patch housings, at each end
>>> [(f.label, f.end, f.rack_units) for f in p.patch_fields]
[('spine links', 'rows', 288), ('spine links', 'spines', 288), ('Ethernet uplinks', 'rows', 36), ('Ethernet uplinks', 'spines', 36)]

```

`trunk_pairs=1` pools every link into trunks between two patch fields, one by the rows and
one by the spines, each cross-connected to its racks; by default each network rack and spine
rack pair gets its own trunks, which leaves high-count trunks mostly dark. Only the
high-count ribbon takes the path to one tray tier, and it has costs:

- **Listing and bend.** The ribbon cables we have data for are listed for outdoor use, so
  the hall needs their indoor-listed siblings, and a 1,728-fiber cable bends no tighter than
  302 mm, which the path's fittings have to allow.
- **Patch fields.** About 166,000 lit fibers end at each patch field, plus the front-end
  uplinks. The planner [puts them in](../../howto/tray-capacity.md#size-the-patch-fields) 324U of
  4U housings, which is eight racks at each end.
- **Loss.** Two more mated pairs on every link, about 1 dB at our planning figure.
- **Install.** Ribbon this size is spliced or pre-terminated into high-density frames,
  not plugged.

Raising the fill to 40 % is the cheap lever and the risky one. A GPU backbone is built once
for its generation, and TIA-569 and the NEC allow up to 50 %, but a refresh needs room for the
next generation to go in before the old one comes out. At 40 % there is none, so the old
cords have to come out first, which is exactly the abandoned-cable risk above. 2.0 mm cords
at 25 % take three tray tiers and leave the room. With one path the answer is ribbon trunks
between patch fields, or a third and fourth tray tier over the last stretch to the spines. Plan
for the tray tiers' height, load and access, and don't let cords sit above the second tray tier.

The planner doesn't yet split a route over parallel trays or paths, cap the tray tiers at a
ceiling, or add up a trapeze's load across tray tiers and services; those are next.

## Trunks on the MDA route

The row route is cords: each runs from a node's port to a leaf's. The MDA route doesn't have
to be. Between patch fields at the network racks and the spine racks, the links can ride in
pre-terminated trunks, each link taking its optic's 8 lit fibers, and a trunk runs between one
network rack and one spine rack, so each pair gets its own. `tray_capacity()` sizes both, here
for the same 9.6 MW of GB300 in basket, and says what each trunk asks of the hall:

```pycon
>>> # Cords or trunks to the MDA?
>>> for mda in ("cord", "edge-mtp-trunk-144", "corning-rocketribbon-xd-1728"):
...     p = tray_capacity("dgx-gb300", sus=8, tray="basket", mda=mda)
...     r = p.route("mda")
...     tiers = f"{r.tray_tiers} tray tier{'s' * (r.tray_tiers > 1)}"
...     print(f"{mda:<30} {r.cables:>5,} cables {r.width_in} in tray on {tiers}")
...     for note in p.notes[1:]:
...         print("   ", note)
cord                           5,680 cables 36 in tray on 2 tray tiers
edge-mtp-trunk-144               316 cables 36 in tray on 2 tray tiers
    the patch field at each of the spine racks takes 16U: with 9 switches of 4U that is 52U, more than a 42U rack: give the field racks of its own (trunk_pairs)
    MDA trunked: up to 18 links of 8 lit fibers a trunk, one set for each of 32 network-rack and spine-rack pairs, patched at both ends: 2 more mated pairs, 1 dB at 0.5 dB a connection, against the optic's channel budget
    edge-mtp-trunk-144 bends no tighter than 62.5 mm installed: check the tray's fittings
corning-rocketribbon-xd-1728      37 cables 24 in tray on 1 tray tier
    the patch field at each of the network racks takes 12U: with 8 switches of 4U that is 44U, more than a 42U rack: give the field racks of its own (trunk_pairs)
    the patch field at each of the spine racks takes 24U: with 9 switches of 4U that is 60U, more than a 42U rack: give the field racks of its own (trunk_pairs)
    MDA trunked: up to 216 links of 8 lit fibers a trunk, one set for each of 32 network-rack and spine-rack pairs, patched at both ends: 2 more mated pairs, 1 dB at 0.5 dB a connection, against the optic's channel budget
    corning-rocketribbon-xd-1728 is not listed for indoor use: a hall tray needs an OFNR or OFNP cable (NEC 770.113)
    corning-rocketribbon-xd-1728 bends no tighter than 302 mm installed: check the tray's fittings

```

A 144-fiber indoor trunk carries 18 links in 12.5 mm, about the tray of the 18 cords it
replaces, so it saves nothing in tray; it saves pulling and labeling. That is for a Base-8
trunk, whose 8-fiber connectors each carry a DR4 link; a Base-12 trunk plugged straight into
DR4 optics leaves 4 fibers of every 12 dark and carries 12 links (`trunk_base=12`). The 12.5 mm
is one maker's part; other 144-fiber indoor constructions run 13.6 to 15.5 mm, so take the
diameter from the trunk the project buys. The planner's 0.5 dB a mated pair is a planning
figure; low-loss MPO connectors are specified lower (`connection_db`). A 1,728-fiber ribbon
cable carries 216 links in 20 mm and shrinks the MDA route to one 24 in tray, but the planner
flags what that costs: the cable we have data for is listed for outdoor use, so a hall needs
its indoor-listed sibling; its 302 mm bend radius has to clear the tray's fittings; and two
patch fields add two mated pairs, about 1 dB at our planning loss a connection, to every
link's channel. The patch fields also take rack units and ports at both ends, which the
plan lists under `patch_fields`. Trunks pay off at high fiber counts, on a route with room for their
bends, where the optic's loss budget has the margin.

### Pulled, not placed: the pulling grip

A cord or trunk laid into an open tray from above can fill it to the design fill, and wire
basket is meant to be laid into, so on an open run the grip rarely matters. It matters where
the trunk can't be laid in: through sleeves, conduit and firestopped penetrations, covered
stretches, and a tray tight under the one above. A pre-terminated trunk that has to be *pulled* through the tray, past hangers, under the tray
above, through a covered stretch or a fitting, drags its connectors inside a pulling grip
several times the cable's diameter. The last trunk pulled has to pass over every cable already
in the tray, so a pulled tray is sized for the grip's clearance, not only for the cables'
area. Fill tables leave this out, as they leave out abandoned cable and slack coils.

The new [`pathways.grips`](../../reference/pathways/grips.md) module takes a maker's published
grip where there is one ([`data/pulling_grips.toml`](../../reference/data/pulling_grips.md)),
and otherwise estimates one from the connectors it holds: their area over a packing of 0.75,
plus the cable, plus the grip's wall. Without credit for staggered legs the estimate is at or
above every published grip, and it lands on the one maker's figure for an unstaggered 144-fiber
trunk:

```pycon
>>> from ictdesign.pathways.grips import grip_od_mm, published_grips, pulled_fill, sleeve_fill
>>> # The pulling grip of a 144-fiber trunk, in mm
>>> grip = grip_od_mm(144, 12.5)
>>> grip
51.7
>>> # Two that makers publish
>>> [(g.slug, g.grip_od_mm) for g in published_grips(144)]
[('leviton-optx-unity-144', 50.8), ('corning-plug-play-indoor-outdoor-12-288', 63.5)]

```

Makers publish the smallest duct a grip goes through at 1.32 to 1.56 times its diameter, so
the grip needs about 4/3 of its diameter clear. A tray at 50 % fill is taken as full to its
depth, so the pile rises with the fill, and the grip must pass between the pile and the rail.
In a sleeve the grip needs a clear circle:

```pycon
>>> # How full a tray may be when a grip has to pass
>>> for depth_mm in (101.6, 152.4):
...     print(f"{depth_mm:g} mm deep tray: pulled fill at most {pulled_fill(depth_mm, grip):.1%}")
101.6 mm deep tray: pulled fill at most 16.1%
152.4 mm deep tray: pulled fill at most 27.4%
>>> # The same for a sleeve
>>> for inner_mm in (76.2, 101.6):
...     print(f"{inner_mm:g} mm sleeve: fill at most {sleeve_fill(inner_mm, grip):.0%}")
76.2 mm sleeve: fill at most 18%
101.6 mm sleeve: fill at most 54%

```

So a 4 in basket that would take 144-fiber trunks at the 25 % target laid in takes them only
to 16 % pulled. `tray_capacity(pulled=True)` applies it to the MDA route (give `grip_od_mm`
from the assembly's data sheet when you have it, and `headroom_mm` where the grip can ride
above the rail):

```pycon
>>> # Lay the trunks in, or pull them?
>>> trunks = {"sus": 8, "tray": "basket", "mda": "edge-mtp-trunk-144"}
>>> for depth_mm in (101.6, 152.4):
...     for pulled in (False, True):
...         p = tray_capacity("dgx-gb300", depth_mm=depth_mm, pulled=pulled, **trunks)
...         r = p.route("mda")
...         how = "pulled" if pulled else "laid in"
...         tray = f"{r.width_in} in tray on {r.tray_tiers} tray tiers"
...         print(f"{depth_mm:g} mm, {how:<7} {tray} at {r.fill_pct}%")
101.6 mm, laid in 36 in tray on 2 tray tiers at 20.9%
101.6 mm, pulled  36 in tray on 3 tray tiers at 13.9%
152.4 mm, laid in 24 in tray on 2 tray tiers at 20.9%
152.4 mm, pulled  24 in tray on 2 tray tiers at 20.9%

```

Pulled through 4 in basket, the same trunks need a third tray tier. In 6 in basket the grip clears
the design fill and nothing changes, which is the cheaper fix: buy depth, lay the trunks in
from above, or stagger the legs (one maker's 288-fiber trunk with staggered legs pulls a grip
only 6 mm larger than its unstaggered 144-fiber one). The model is ours, from published grip and
duct sizes, not a maker's rule; a sharp fitting or a hanger rod can stop a grip that the
clearance passes.

## What NVIDIA documents and what we inferred

| | Source |
|---|---|
| Nodes, GPUs and racks per SU; leaves, spines and cores per SU count | NVIDIA, each generation's DGX SuperPOD reference architecture (cited row by row in [`data/superpods.toml`](../../reference/data/superpods.md)) |
| XDR optics single-mode DR4, 500 m; 8 of an MPO-12's fibers lit | NVIDIA's XDR transceiver and fiber parts list, which lists multimode as not used for XDR; NDR transceiver documents (in [`data/transceivers.toml`](../../reference/data/transceivers.md)) |
| Rack IT load, H100 to GB200 | NVIDIA user guides and reference architectures, in [`data/planning.toml`](../../reference/data/planning.md) |
| Rack IT load, GB300 and Vera Rubin | **Inferred**: NVIDIA gives the power of an SU (1.2 MW and about 2 MW); we divide it by the SU's eight racks. Network racks and fabric optics, a few percent more, are not in it |
| Rack IT load, Rubin NVL8 and B300 on NDR | NVIDIA's Rubin NVL8 architecture: eight to a rack at about 225 kW. B300 on NDR: **inferred**, the XDR architecture's 14 kW for the same DGX B300 |
| The formula, 1,000 x ports per GPU ÷ kW per GPU | **Inferred**: our arithmetic, an identity on the counts, checked for all nine architectures |
| Q3400 switch height, 4U | NVIDIA's Q32xx and Q34xx switch user manual, in [`data/racks.toml`](../../reference/data/racks.md) |
| MPO-12 cord 3.0 mm, 0.009 kg/m; 90 % of reach | NVIDIA data center design guides for DGX SuperPOD, in [`data/fabric_cords.toml`](../../reference/data/fabric_cords.md) |
| 2.0 mm 8-fiber cord; 144-fiber indoor trunk | One maker's published parts, in [`data/fabric_cords.toml`](../../reference/data/fabric_cords.md) |
| 25 % initial fill, 50 % maximum, 6 in of depth | TIA-569 and BICSI practice as secondary sources describe them, which `pathways.tray` applies; check the edition a project designs to |
| Basket working load by width | One maker's table, in [`data/basket_loads.toml`](../../reference/data/basket_loads.md) |
| Abandoned cable removal | NEC 770.25 and 800.25 |
| Pulling grip sizes and the smallest duct they pass | Two makers' data sheets and a generic specification, in [`data/pulling_grips.toml`](../../reference/data/pulling_grips.md) |
| Grip size estimate, 4/3 clearance, the pile rising with fill | **Inferred**: our geometry, checked against the published grips |
| The fiber scaling factor: cables, fibers and tray per MW | **Inferred**: our arithmetic on the counts above, not an NVIDIA figure |
| The switch tier limit, 2 x (k / 2)^T | **Inferred**: the standard capacity of a non-blocking fat tree |
| One cable per GPU per plane per switch tier holding for future generations | **Inferred** from the eight published so far |
| Slack coil derating (two passes a loop) | **Inferred**: our geometry |
| The hall, its trays and where its racks stand | Made up for the example |

The rack loads are design maxima; a hall planned on average load gets more MW per tray, and
`load_factor` plans it that way.

## What's next

The fiber scaling factor, `Derating`, `switch_racks()`, the pulling grip check, the
[patch fields](../../howto/tray-capacity.md#size-the-patch-fields) at both ends of a trunk and the
per-route planner ship in 0.7. A follow-up post looks at what co-packaged optics do to the factor, as
switches shed their transceivers. For the rest, see the [roadmap](../../roadmap.md).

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
