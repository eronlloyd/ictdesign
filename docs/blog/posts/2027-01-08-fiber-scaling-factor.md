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
  - spaces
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

## Where the spines go: backbone and aisle congestion

A factor sizes the tray in total; the routing engine shows where the cables actually crowd.
Here are eight SUs of DGX GB300 NVL72 (9.6 MW) in four rows of two SUs, under 18 x 4 in basket
row trays that meet a 24 x 6 in basket backbone, every tee, cross and bend swept round its
radius as it would be installed. `routing.demand` routes every cable of the compute fabric,
bundled rack to rack, through those trays and their fittings. We tried two hall plans and
three ways to place the spines:

- **West wall:** the backbone runs along the west wall and each SU's network rack stands at
  its west end, so the east SU's uplinks run the length of the west SU's row first.
- **Center aisle:** the backbone runs down a cross aisle between each row's two SUs, and both
  network racks stand at the aisle, 900 mm clear of it so the crosses fit.
- **Spines:** all 36 in one rack at the front or halfway down the backbone, or spread over
  two or three racks along it.

```pycon
>>> import dataclasses
>>> import math
>>> from ictdesign import routing
>>> from ictdesign.network.rail import superpod
>>> from ictdesign.pathways.detail import add_pathways
>>> from ictdesign.routing.demand import demand, plan
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> row_y = [1500 + r * 3600 for r in range(4)]
>>> def fabric(groups):
...     t = superpod("dgx-gb300", 8)
...     spines = [d for d in t.devices if d.tier == "spine"]
...     per = math.ceil(len(spines) / groups)
...     where = {d.name: f"SPINE{i // per + 1}" for i, d in enumerate(spines)}
...     devices = [dataclasses.replace(d, location=where.get(d.name, d.location)) for d in t.devices]
...     return dataclasses.replace(t, devices=devices)
>>> def tray(name, points, width_mm, depth_mm):
...     return Pathway(name, points, width_mm, depth_mm=depth_mm, carrier="basket")
>>> def data_hall(plan_name, spines_y_mm):
...     aisle = plan_name == "center aisle"
...     bx = 7900 if aisle else 1200  # the backbone's centerline
...     lay = Layout(Floor(plan_name, rect(0, 0, 17200 if aisle else 14000, 14500), ceiling_mm=4200))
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
>>> def finish(d):
...     """The drawing with its notes and credit, as an SVG file."""
...     x0, _, _, y1 = d.bounds()
...     d.add(
...         Text(
...             x0,
...             y1 + 500,
...             "Every compute fabric link routed by ictdesign routing.demand, MPO-12"
...             " cords 3.0 mm, 2 m slack at each end.\nBasket: 18 x 4 in rows, 24 x 6 in backbone."
...             " Hall and rack positions made up for the example.",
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
>>> seen = {}
>>> def route(plan_name, spines_y_mm):
...     lay, racks = data_hall(plan_name, spines_y_mm)
...     g = routing.build(lay)
...     done = plan(g, lay, demand(fabric(len(spines_y_mm)), racks=racks), slack_mm=2000)
...     seen[plan_name, len(spines_y_mm)] = lay, g, done
...     fills = done.assignment.fills
...     backbone = max(f.fill_pct for f in fills if "Backbone" in f.key)
...     rows = max(f.fill_pct for f in fills if "Row" in f.key)
...     over = sum(f.fill_pct > 25 for f in fills)
...     longest_m = max(c.routed_mm for c in done.cuts) / 1000
...     cord_km = sum(c.routed_mm * c.count for c in done.cuts) / 1e6
...     d = routing.fills(
...         lay,
...         g,
...         done.assignment,
...         title=f"9.6 MW of GB300, {plan_name}, {len(spines_y_mm)} spine rack(s)",
...     )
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
...         f"{plan_name:<12} {len(spines_y_mm)} rack(s) at {spines_y_mm} mm: backbone {backbone:.0f} %, rows {rows:.0f} %, "
...         f"{over} stretches over 25 %, longest {longest_m:.1f} m, {cord_km:.1f} km of cord, {len(done.unplaced)} unplaced"
...     )
...     return finish(d)
>>> front = route("west wall", [300])
west wall    1 rack(s) at [300] mm: backbone 35 %, rows 26 %, 6 stretches over 25 %, longest 24.5 m, 114.5 km of cord, 0 unplaced
```

<!-- output: front as fiber-scaling-spine-front.svg -->
![The west-wall hall with all the spines in one rack at the front: the basket trays drawn with their swept tees and bends, the backbone shaded orange from the spine down at 35 percent and falling past each row, and each row tray at 26 percent at its west end, where both network racks' uplinks join it](../images/fiber-scaling-spine-front.svg)

With the same hall, the other placements:

```pycon
>>> _ = route("west wall", [6900])
west wall    1 rack(s) at [6900] mm: backbone 35 %, rows 26 %, 5 stretches over 25 %, longest 17.9 m, 100.7 km of cord, 0 unplaced
>>> _ = route("west wall", [3300, 10500])
west wall    2 rack(s) at [3300, 10500] mm: backbone 22 %, rows 26 %, 4 stretches over 25 %, longest 21.5 m, 104.8 km of cord, 0 unplaced
>>> _ = route("center aisle", [6900])
center aisle 1 rack(s) at [6900] mm: backbone 35 %, rows 18 %, 1 stretches over 25 %, longest 12.2 m, 86.8 km of cord, 0 unplaced
>>> best = route("center aisle", [3300, 6900, 10500])
center aisle 3 rack(s) at [3300, 6900, 10500] mm: backbone 23 %, rows 18 %, 0 stretches over 25 %, longest 15.8 m, 89.6 km of cord, 0 unplaced

```

<!-- output: best as fiber-scaling-spine-best.svg -->
![The center-aisle hall with the spines in three racks along the backbone: basket crosses where each row meets the backbone, the backbone no more than 23 percent full, the row trays 18 percent at the aisle and falling toward the walls, no stretch over the 25 percent target](../images/fiber-scaling-spine-best.svg)

Fill plans give each stretch its number; a heat map shows where the congestion gathers.
`routing.congestion_map()` shades the floor by the fill of the nearest tray, fading over a
meter, in bands up to the 25 % initial target and past it, and the trays go back on top with
their fittings. Here are the same two halls:

```pycon
>>> def heat(plan_name, racks):
...     lay, g, done = seen[plan_name, racks]
...     title = f"9.6 MW of GB300, {plan_name}, {racks} spine rack(s): tray congestion"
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
>>> front_heat = heat("west wall", 1)

```

<!-- output: front_heat as fiber-scaling-heat-front.svg -->
![A heat map of the west-wall hall with one spine rack at the front: red over the first stretches of backbone by the spine rack and over the west ends of all four row trays, fading to yellow along the rows and down the backbone](../images/fiber-scaling-heat-front.svg)

```pycon
>>> best_heat = heat("center aisle", 3)

```

<!-- output: best_heat as fiber-scaling-heat-best.svg -->
![A heat map of the center-aisle hall with three spine racks along the backbone: orange at the crosses in the middle of the hall, where each row meets the backbone, and yellow along the rows and backbone, with no red](../images/fiber-scaling-heat-best.svg)

**Spines at the front** are the worst case on every count. All 4,608 spine links converge on
the first stretch of backbone, 35 % full, and the backbone is over the 25 % target for two
stretches, fullest exactly where the hall has the least room to add tray, by the entrance and
the MDA. The longest cable, 24.5 m, is two thirds of the 37 m that a 50 m multimode SR4 link
leaves for tray once 90 % of its reach, a 3 m rise and drop at each end and 2 m of slack are
taken out, so a hall twice as deep would be out of reach.

**Moving one spine rack halfway** shortens the longest cable to 17.9 m but leaves the backbone
at 35 % where it drops into the rack: every link ends in that one rack, wherever it stands. The
fix for the backbone is **splitting the spines**: in two or three racks along it, each stretch
carries only its share, and the backbone stays within the 25 % target.

**The aisles** are a separate problem, and the spine placement doesn't solve it. With the
backbone on the west wall, the east SU's uplinks ride the west SU's row tray, and every row is
26 % full at its west end whatever the spines do. A **center cross aisle** with each SU's
network rack beside it takes the uplinks straight into the backbone: the rows carry only their
own SU's node cables, 18 % at most, and the hall needs 22 % less cord.

So the placement that avoids both kinds of congestion is **a backbone down a center cross
aisle, the network racks at the aisle, and the spines spread over several racks along the
backbone**: here no stretch of tray over the 25 % target, and the longest link at 15.8 m. One
spine rack at the very center gives the shortest links (12.2 m) at the cost of one hot
stretch over that rack. The cross aisle is not free: each cross needs its radius clear of the
racks, here 900 mm on either side of the backbone, the floor space of about four racks a row.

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
