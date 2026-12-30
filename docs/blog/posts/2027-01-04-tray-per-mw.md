---
date: 2027-01-04T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: tray-per-mw
draft: true
description: "Cable tray planned per MW of IT load, like power and cooling: what NVIDIA's DGX SuperPOD generations take per route, checked against reach and rolled up with a module."
tags:
  - planning
  - network
  - pathways
---

# New feature: cable tray per MW of IT load

A data hall's power is planned in MW and its cooling in kW of heat, long before anyone draws a
rack. Cable tray has had no such figure: it waits for a cable schedule, and by then the
pathways are boxed in by the power and cooling around them. With 0.7,
[`planning.trays`](../../reference/planning/trays.md) gives it one, worked out from the fabric
the hall will hold.

<!-- more -->

## A coefficient that holds

A rail-optimized GPU fabric takes one scale-out cable per GPU per plane on each switch tier. NVIDIA
has kept that from DGX H100 to Vera Rubin while each GPU's power climbed, and doubled the
planes when the power doubled, so the cables follow the watts. Counted by
[`network.rail`](../../reference/network/rail.md) against NVIDIA's published tables, at four
SUs:

```pycon
>>> from ictdesign.planning.trays import tray_capacity
>>> # Compare six systems
>>> ras = ["dgx-h100", "dgx-b200", "dgx-b300-xdr", "dgx-gb200", "dgx-gb300", "dgx-vera-rubin-nvl72"]
>>> # Cables for each MW, on each switch tier
>>> [tray_capacity(ra, sus=4).cables_per_mw_per_tier for ra in ras]
[781.0, 557.4, 571.4, 600.0, 480.0, 576.0]
```

About 600 cables per MW per switch tier, 480 to 781, and the figure doesn't move as a fabric grows
from one SU to eight. In NVIDIA's 3.0 mm MPO-12 cords that is about 4,200 mm² of cable per MW
per switch tier, so one 12 × 4 in ladder at the TIA-569 initial fill of 25 % carries 1.5 to 2 MW of IT.

## Per route, not per hall

Tray isn't one number for a hall, though: the cables gather. `tray_capacity` splits them by
where they run. The row route carries one SU's node cables into its network rack; the MDA
route carries every leaf's spine links into the spines, so it grows with the whole fabric:

```pycon
>>> # A larger plan of one system
>>> plan = tray_capacity("dgx-vera-rubin-nvl72", sus=8)
>>> # The tray each route needs
>>> for r in plan.routes:
...     print(r.name, r.cables, f"{r.width_in} in x {r.tray_tiers}")
row 1440 18 in x 1
mda 10288 30 in x 4
```

Sixteen MW of Vera Rubin takes an 18 in tray down each SU's row and four tray tiers of 30 in into
the spines, if every link is a cord. Trunk the MDA route in rollable ribbon instead (`mda=`
any cable of the fiber construction catalog) and it shrinks to about a third. Put each rack's
management cords on the row tray instead of a switch in the rack (`oob="row"`) and the copper
nearly doubles a B200 row's fill.

Reach comes with it: each route reports its optic's reach, the 90 % NVIDIA plans to, and the
horizontal route that leaves after the rise, drop and slack. Once a layout exists,
`route_loads` routes the cables through the real pathways and says which route class runs out
of reach or fill.

## With power and cooling

The point of a per-MW figure is to scale with the rest of the plan. A
[module](../../howto/modules.md) can declare the tray it brings as a `tray_mm2` supply, and
its roll-up sets that against its IT load, beside its PDUs and CDU. The
[how-to](../../howto/tray-capacity.md) walks through all of it, with the routed check and the
roll-up.

The numbers lean on NVIDIA's design maxima for rack power and on its documents for the cords;
the 8-GPU systems give no Ethernet port count, so you supply one.

## Learn more

- [Plan cable tray per MW for a GPU cluster](../../howto/tray-capacity.md), the how-to.
- [`planning.trays`](../../reference/planning/trays.md) and
  [`data/fabric_cords.toml`](../../reference/data/fabric_cords.md) in the reference.
- [Plan the fiber for a GPU cluster fabric](../../howto/ai-fabric.md), where the counts come
  from.
- The plan, with what is still to come: [#705](https://github.com/eronlloyd/ictdesign/issues/705).
