---
index: 291
group: "Pathways"
summary: "the tray each route class of a fabric takes per MW of IT load, the routed lengths checked against reach, and the tray rolled up with a module's power and cooling."
---

# Plan cable tray per MW for a GPU cluster

Power is planned in MW and cooling in kW of heat; cable tray can be planned the same way. A
rail-optimized fabric takes one scale-out cable per GPU per plane on each switch tier, and NVIDIA has
kept that while GPU power climbed, so a fabric's cables track its IT load: about 600 per MW
per switch tier across the DGX SuperPOD generations. This recipe sizes the tray a fabric takes per
route class with [`planning.trays`](../reference/planning/trays.md), checks the routed lengths
against reach once a layout exists, and rolls the tray up with power and cooling in a
[module](modules.md). It builds on
[planning the fiber for a GPU cluster fabric](ai-fabric.md), whose counts it uses.

## Size the tray from the IT load

`tray_capacity` takes a generation of
[`data/superpods.toml`](../reference/data/superpods.md) and a size, in SUs or MW (rounded up to
whole SUs). It counts the fabric with [`network.rail`](../reference/network/rail.md), takes the
3.0 mm MPO-12 cord NVIDIA's data center guides give from
[`data/fabric_cords.toml`](../reference/data/fabric_cords.md), the rack power from
[`data/planning.toml`](../reference/data/planning.md), and checks every tray tier with
[`pathways.tray`](../reference/pathways/tray.md) at the TIA-569 initial target of 25 % fill:

```pycon
>>> from ictdesign.planning.trays import tray_capacity
>>> # How much tray does 4.5 MW of this system need?
>>> plan = tray_capacity("dgx-gb300", mw=4.5)
>>> # Whole units, so a little more power than asked
>>> plan.sus, plan.mw, plan.racks, plan.gpus
(4, 4.8, 32, 2304)
>>> # Each kind of route, and the tray it needs
>>> for r in plan.routes:
...     print(r.name, r.per, r.cables, f"{r.width_in} in x {r.tray_tiers}", r.fill_pct, r.usable_m)
row SU 864 12 in x 1 19.7 450.0
mda fabric 2864 36 in x 1 21.8 450.0
>>> # Cables and tray area for each MW, and MW for each tray
>>> plan.cables_per_mw_per_tier, plan.mm2_per_mw("row"), plan.mw_per_tray("row")
(480.0, 20358, 1.52)
```

The `row` route is one SU's node cables where they reach the SU's network rack: the compute
fabric and each compute tray's two Ethernet ports. The `mda` route is every leaf's spine links
and the Ethernet leaves' uplinks, where they reach the spines. A fabric with three switch tiers (DGX GB200)
adds a `core` route; `oob="row"` puts each rack's Cat6 management cords on the row route
instead of a switch in the rack. Each route gives its media's reach, 90 % of it as NVIDIA asks,
and the horizontal route left after the rise and drop at both ends and the slack.

The MDA route is where trunks pay. Rollable ribbon carries 216 links of 8 lit fibers in one
20 mm cable, so the same fabric's spine links, one trunk for each of the 16 pairs of network
rack and spine rack, and the Ethernet uplinks, in 3, fit a 12 in tray instead of a 36 in one.
The plan's notes say what that asks of the hall: this cable is listed for outdoor use, so a
hall needs its indoor-listed sibling, and its bend radius has to clear the tray's fittings:

```pycon
>>> # The same with thick trunks to the MDA
>>> trunks = tray_capacity("dgx-gb300", sus=4, mda="corning-rocketribbon-xd-1728")
>>> m = trunks.route("mda")
>>> # Far fewer cables, in a smaller tray
>>> [n for _, n, _ in m.kinds], m.width_in, m.tray_tiers
([16, 3], 12, 1)
```

## Compare the generations

The cables per MW per switch tier hold from 1 SU to 8 within a generation and stay close across
them; one 12 × 4 in ladder carries about 1.5 to 2 MW of IT on either route:

```pycon
>>> from ictdesign.draw.chart import Axis, BarChart, Series
>>> # Compare six systems
>>> ras = ["dgx-h100", "dgx-b200", "dgx-b300-xdr", "dgx-gb200", "dgx-gb300", "dgx-vera-rubin-nvl72"]
>>> plans = [tray_capacity(ra, sus=4) for ra in ras]
>>> # Cables for each MW
>>> [p.cables_per_mw_per_tier for p in plans]
[781.0, 557.4, 571.4, 600.0, 480.0, 576.0]
>>> names = ["H100", "B200", "B300", "GB200 NVL72", "GB300 NVL72", "Vera Rubin NVL72"]
>>> # Chart the power one tray can serve
>>> chart = BarChart(
...     names,
...     [
...         Series("Row route", [p.mw_per_tray("row") for p in plans]),
...         Series("MDA route", [p.mw_per_tray("mda") for p in plans]),
...     ],
...     title="MW of IT one 12 x 4 in ladder carries at 25 % fill",
...     value_axis=Axis("MW per tray", format="{:.1f}"),
...     across=True,
...     value_labels=True,
... )
>>> # Draw the chart
>>> d = chart.drawing()
```

<!-- output: d as tray-capacity-generations.svg -->
![MW of IT one 12 by 4 inch ladder tray carries at 25 percent fill, on the row and MDA routes, for six DGX SuperPOD generations: 1.4 for H100, about 2 for B200 and B300, 0.9 on GB200's row route with its four Ethernet ports per tray, and 1.5 to 1.8 for GB300 and Vera Rubin](images/tray-capacity-generations.svg)

Two caveats come with the data. The 8-GPU systems (H100, B200, B300) have no Ethernet port
count from NVIDIA, so none is counted on their row route until you give `ethernet_ports`. And
the rack power is NVIDIA's design maximum; plan at a lower load with `load_factor`, which
raises the cables per MW.

## Size the patch fields

Trunks save tray, and take rack space for it: each end of a trunk lands in a patch field, with a
cord in front for every link. Where `mda` names a trunk, `patch_fields` gives the fullest field
at each end: the links patched, the trunks landed, the MPO ports they bring and the rack units
those ports take, in a housing of [`data/fabric_cords.toml`](../reference/data/fabric_cords.md)
(`patch_panel`):

```pycon
>>> # Eight SUs of GB300, their uplinks in 144-fiber trunks
>>> trunked = tray_capacity("dgx-gb300", sus=8, mda="edge-mtp-trunk-144")
>>> # The patch fields at both ends
>>> for f in trunked.patch_fields:
...     print(
...         f"{f.label}: {f.fields} at the {f.end}, each {f.links} links, {f.trunks} trunks,"
...         f" {f.ports} ports, {f.rack_units}U"
...     )
spine links: 8 at the network racks, each 576 links, 32 trunks, 576 ports, 8U
spine links: 4 at the spine racks, each 1152 links, 64 trunks, 1152 ports, 16U
Ethernet uplinks: 1 at the rows, each 1072 links, 60 trunks, 1080 ports, 16U
Ethernet uplinks: 1 at the spines, each 1072 links, 60 trunks, 1080 ports, 16U
>>> # Does a field fit beside the switches?
>>> [n for n in trunked.notes if n.startswith("the patch field")]
['the patch field at each of the spine racks takes 16U: with 9 switches of 4U that is 52U, more than a 42U rack: give the field racks of its own (trunk_pairs)']

```

Nine spines and their patch field don't fit in one rack, so this design needs more spine racks or
a patch field of its own. `trunk_pairs=1` pools every link between two shared fields: 64U at each
end for the spine links.

## Check the routed lengths

The estimate assumes a route; once a layout exists, `route_loads` routes the fabric's cables
through its pathways with [`routing.demand`](../reference/routing/demand.md) and checks each
route class: the longest cable against 90 % of its optic's reach, and the fullest run. Here
one SU of GB300 stands in a row of ten cabinets under one ladder, its spines at the far end:

```pycon
>>> from ictdesign.network.rail import superpod
>>> from ictdesign.planning.trays import route_loads
>>> from ictdesign.routing.catalog import hall
>>> # Which cabinet in the hall holds which rack
>>> racks = {f"SU1-R0{i}": f"rack:R{i - 1:03d}" for i in range(1, 9)}
>>> racks |= {"SU1-NET": "rack:R008", "SPINE": "rack:R009"}
>>> # Route the real cables, and compare with the estimate
>>> for c in route_loads(superpod("dgx-gb300", 1), hall(1, 10), racks=racks):
...     print(c.name, c.cables, c.longest_mm, c.usable_mm, c.within_reach, c.fullest, c.fill_pct)
row 576 10692 450000 True Row 0 27.1
mda 576 5792 450000 True Row 0 27.1
```

GB300's XDR links are single-mode DR4, 500 m, so reach rarely binds in a hall. On NDR's 50 m
multimode (DGX GB200 and earlier), spines 71 cabinets away would no longer reach, and the check
says so, with the length the cheapest route would have needed.

## Roll it up with power and cooling

A module can declare the tray it brings as a `tray_mm2` supply, its inside cross-section, and
[`modules.rollup`](../reference/modules/rollup.md) sets it against the copy's IT load times the
tray area per MW, next to its power and cooling balances:

```pycon
>>> from ictdesign.modules import Module, Supply, rollup, row
>>> from ictdesign.spaces.capacity import RackProfile
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # What one rack draws, and how much of it goes to liquid
>>> nvl72 = RackProfile("gb300", it_kw=150, liquid_fraction=0.85)
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> # A module of eight racks, with what it needs and offers
>>> su = Module(
...     "su",
...     "GB300 SU",
...     row([Rack(cab, name=f"R{i}") for i in range(1, 9)], (0, 0), group="A", profile=nvl72),
...     size_mm=(4800, 2270),
...     supplies=(Supply("power_kw", 1300), Supply("tray_mm2", 304.8 * 101.6)),
... )
>>> # Add it all up
>>> r = rollup(su, tray_mm2_per_mw=plan.mm2_per_mw("row"))
>>> # Needed and offered, for power and for tray
>>> [
...     (b.service, b.demand_value, round(b.supply_value))
...     for b in r.copies[0].balances
...     if b.supply_value is not None
... ]
[('power_kw', 1200.0, 1300), ('tray_mm2', 24429.6, 30968)]
```

The SU's 1.2 MW takes 24,430 mm² of tray at 25 % fill against the 30,968 mm² of one
12 × 4 in ladder, so the row tray, like the power, is sized with the module and stamped with
it.
