---
date: 2027-02-01T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: pon-on-the-plant
draft: true
description: "A passive optical network defined on the outside plant it rides: budgets measured along the cables, a tree, loss ladders, fiber assignments, splice plans and a sheet set, from hand or from a generated FTTH design."
tags:
  - network
  - spaces
  - cabling
---

# New feature: a PON on the outside plant

A PON design and the plant it rides are usually two documents: a splitter tree with a loss
budget in a spreadsheet, and prints of the ducts, poles and cables. When the two drift apart,
the budget is computed on lengths no one will build. In 0.7, a
[`SitePon`](../../reference/network/pon/osp.md) puts the OLTs, splitters and ONTs on the same
site model as the [outside plant](2027-01-08-outside-plant.md), so every fiber is measured
along the cables it is spliced into, and the tree, the losses, the fiber assignments, the
splice plans and the sheets all come from one model.

<!-- more -->

## The plant

The campus is small: HQ feeds a hand hole that branches to a cabinet, a second hand hole that
branches to the Lab, and on to the Shop. Three cables are placed along the ducts, and a splice
closure sits at HH-2:

```pycon
>>> from ictdesign.cabling.osp import Closure
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.routing.site import placement
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.site import Site, SiteBuilding, SiteSpace
>>> # A site with three buildings
>>> site = Site("East campus", boundary=rect(-10000, -60000, 330000, 140000))
>>> site.buildings += [
...     SiteBuilding("HQ", rect(0, -10000, 30000, 20000)),
...     SiteBuilding("Lab", rect(160000, 40000, 30000, 20000)),
...     SiteBuilding("Shop", rect(290000, -5000, 15000, 10000)),
... ]
>>> # A cabinet outdoors, and two handholes
>>> site.spaces.append(SiteSpace("outdoor-cabinet", "FDH-1", rect(99400, -40600, 1200, 600)))
>>> site.structures += [
...     Structure("HH-1", 100000, 0, "handhole-30x48x36-t22"),
...     Structure("HH-2", 175000, 0, "handhole-30x48x36-t22"),
... ]
>>> # The ducts between them
>>> site.pathways += [
...     DuctRoute("D-1", ((30000, 0), (100000, 0)), a="HQ", b="HH-1", ducts=2, elevation_mm=-610),
...     DuctRoute("D-2", ((100000, 0), (175000, 0)), a="HH-1", b="HH-2", elevation_mm=-610),
...     DuctRoute("D-3", ((175000, 0), (290000, 0)), a="HH-2", b="Shop", elevation_mm=-610),
...     DuctRoute("D-4", ((175000, 0), (175000, 40000)), a="HH-2", b="Lab", elevation_mm=-610),
...     DuctRoute("D-5", ((100000, 0), (100000, -40000)), a="HH-1", b="FDH-1", elevation_mm=-610),
... ]
>>> # Three fiber cables, and one closure
>>> site.cables += [
...     placement(site, "F-1", "loose-tube-144", "HQ", "Shop"),
...     placement(site, "F-2", "loose-tube-72", "HH-2", "Lab"),
...     placement(site, "F-3", "loose-tube-72", "HQ", "FDH-1"),
... ]
>>> site.closures.append(Closure("SC-1", "HH-2"))
>>> # An empty list: no problems
>>> site.check()
[]
```

## The network

The PON names its parts by place: an XGS-PON OLT in HQ, a 1:8 splitter in SC-1 fed over F-1,
a 1:32 splitter in the cabinet fed over F-3, and three ONTs. Each part lists the cables its
feed rides, in order, so ONT-2 and ONT-3 leave SC-1 on F-2 toward the Lab. `check` finds a
part at a place that isn't on the site, a feed whose cables don't connect, or a splitter
output used twice; `runs` gives each feed's fiber length and its splices:

```pycon
>>> from ictdesign.network.pon.osp import Olt, Ont, SitePon, Splitter, budgets, check, runs
>>> # The fiber network on top: central unit, splitters and homes
>>> pon = SitePon(
...     [Olt("OLT-1", "HQ", ports=16, pon_class="xgs-pon-n1")],
...     [
...         Splitter("SP-1", "HH-2", "OLT-1/1", ("F-1",), split="1:8"),
...         Splitter("SP-2", "FDH-1", "OLT-1/2", ("F-3",), split="1:32"),
...     ],
...     [
...         Ont("ONT-1", "Shop", "SP-1/1", ("F-1",), drop_m=15),
...         Ont("ONT-2", "Lab", "SP-1/2", ("F-2",), drop_m=10),
...         Ont("ONT-3", "Lab", "SP-1/3", ("F-2",), drop_m=10),
...     ],
... )
>>> # An empty list: every part has fibers to use
>>> check(site, pon)
[]
>>> # Each stretch of fiber, and its length
>>> [(r.name, r.a, r.b, r.length_m) for r in runs(site, pon)]
[('SP-1', 'HQ', 'HH-2', 145.0), ('SP-2', 'HQ', 'FDH-1', 110.0), ('ONT-1', 'HH-2', 'Shop', 130.0), ('ONT-2', 'HH-2', 'Lab', 50.0), ('ONT-3', 'HH-2', 'Lab', 50.0)]
```

The lengths are the cables' own marks, so they count each building entrance and each coil of
slack, not the straight line. `odns` turns each lit port into an
[ODN](../../reference/network/pon/odn.md), and `budgets` checks every ONT against its OLT's
class with the connectors and splices the plant really has:

```pycon
>>> # Length and loss to each end point
>>> {n: (b.length_m, round(b.max_loss_db, 2)) for n, b in budgets(site, pon).items()}
{'ONT-1': (275.0, 17.13), 'ONT-2': (195.0, 17.09), 'ONT-3': (195.0, 17.09)}
```

## The tree and the ladder

[`osp_views`](../../reference/network/pon/osp_views.md) draws the network's own diagrams.
`pon_tree` lays each lit port out from the OLT through its splitters to the ONTs, each leg
labeled with its cables, length and splices and each ONT colored by its margin:

```pycon
>>> from ictdesign.network.pon.osp_views import assignment_diagram, loss_ladder, pon_tree
>>> # Draw it as a tree
>>> d = pon_tree(site, pon)
```

<!-- output: d as pon-plant-tree.svg -->
![The PON tree: OLT-1 port 1 at HQ feeds SP-1 1:8 in the closure at HH-2 over 145 m of F-1, whose outputs 1 to 3 feed ONT-1 at the Shop over 130 m of F-1 and ONT-2 and ONT-3 at the Lab over 50 m of F-2, all green at 17.1 dB with 11.9 dB of margin and 5 outputs spare; port 2 feeds SP-2 1:32 in the cabinet FDH-1 over 110 m of F-3, all 32 outputs spare](../images/pon-plant-tree.svg)

`loss_ladder` follows one ONT's light step by step, from the OLT's connectors through each
splice, span and splitter to the ONT, with the running loss against the class's window. Its
last total is the most loss downstream; `budgets` above takes the larger of the two
directions:

```pycon
>>> # Draw the loss along one way
>>> d = loss_ladder(site, pon, "ONT-2")
```

<!-- output: d as pon-plant-ladder.svg -->
![The loss ladder of ONT-2, downstream at 1577 nm: two connectors and a splice at HQ, 145 m of fiber, the splice, connector and 10.6 dB splitter at HH-2, 40 m of F-2, the terminal port, a 10 m drop, the ONT's connector and the 3 dB cable margin; the running loss steps down to 17.06 dB, inside the XGS-PON N1 window of 14 to 29 dB](../images/pon-plant-ladder.svg)

## Fibers and splices

`assignments` gives each run a fiber in every cable it rides, and `assignment_diagram` draws
them by cable and tube, with each cable's spare count:

```pycon
>>> # Draw which fibers are used
>>> d = assignment_diagram(site, pon)
```

<!-- output: d as pon-plant-fibers.svg -->
![The PON fiber assignments: F-1 fibers 1 and 2 in tube 1 Blue carry OLT-1/1 to SP-1 and SP-1/1 to ONT-1; F-2 fibers 1 and 2 carry SP-1/2 and SP-1/3 to the Lab; F-3 fiber 1 carries OLT-1/2 to SP-2, with each cable's used and spare count](../images/pon-plant-fibers.svg)

`splice_plans` writes the closures' splice plans. In SC-1, F-1's fiber 1 from HQ goes to the
splitter's input, and its outputs go out on F-1 toward the Shop and on F-2 toward the Lab.
[`splice_diagram`](../../reference/cabling/splices.md) draws it like any other plan:

```pycon
>>> from ictdesign.cabling.splices import splice_diagram
>>> from ictdesign.network.pon.osp import splice_plans
>>> # The splices in the closure
>>> plan = splice_plans(site, pon)["SC-1"]
>>> len(plan.splices)
4
>>> # Draw them
>>> d = splice_diagram(plan)
```

<!-- output: d as pon-plant-splices.svg -->
![The splice diagram of SC-1 at HH-2, 4 splices in one tray: F-1 toward HQ fiber 1 Blue spliced to SP-1's input, output 1 to fiber 2 Orange of F-1 toward the Shop, and outputs 2 and 3 to fibers 1 Blue and 2 Orange of F-2](../images/pon-plant-splices.svg)

## On the schematics and the sheets

The [pathway schematic](../../reference/spaces/site_schematic.md) draws the PON as a layer of
its own, beside `pathways`, `cables` and `checks`, and each layer is a layer in the SVG, PDF
and DXF, so a viewer switches the network on and off over the plant. `cable_schematic` draws
each cable as a line with the fibers working and spare on each stretch. With `pon`,
`sheet_set` adds the T-700 series after the schedules:

```pycon
>>> from ictdesign.spaces.site_schematic import pathway_schematic, sheet_set
>>> # Draw the ducts with the network on them
>>> d = pathway_schematic(site, pon=pon)
```

<!-- output: d as pon-plant-schematic.svg -->
![The pathway schematic of the East campus with the PON layer: OLT-1 under HQ, SP-1 1:8 in SC-1 at HH-2 fed from OLT-1/1, SP-2 1:32 in the cabinet FDH-1 fed from OLT-1/2, ONT-1 at the Shop and two ONTs at the Lab, with port 1's fibers traced in blue along D-1 to D-4 and port 2's in green along D-1 and D-5](../images/pon-plant-schematic.svg)

```pycon
>>> # A full set of sheets
>>> ss = sheet_set(site, pon=pon)
>>> # The sheets about this network
>>> [(s.number, s.title) for s in ss.sheets if s.number.startswith("T-7")]
[('T-701', 'PON tree'), ('T-702', 'PON fiber cables and assignments'), ('T-703', 'PON loss ladders'), ('T-704', 'PON splice diagrams')]
```

## From a generated neighborhood

A neighborhood designed by [`network.pon.ftth`](../../reference/network/pon/ftth.md) is routed
on street centerlines, with no plant yet.
[`to_site_pon`](../../reference/network/pon/ftth_osp.md) builds the plant on a copy of its
site: the central office, cabinets at the hubs, pedestals at the FATs, hand holes where the
cables meet or part, a duct route along each run of street, and every cable placed in them.
The PON comes with it, so everything above draws the design, and the site model's budgets
agree with the design's to a hundredth of a decibel:

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.network.pon.ftth_osp import to_site_pon
>>> from ictdesign.spaces.streets import neighborhood
>>> # A made-up town of 40 homes
>>> d = design(neighborhood(parcels=40, seed=3))
>>> town, town_pon = to_site_pon(d)
>>> # An empty list: no problems
>>> check(town, town_pon)
[]
>>> # Work out the loss in two ways
>>> mine, theirs = budgets(town, town_pon), d.budgets()
>>> # They agree within 0.01 dB
>>> round(max(abs(mine[n].max_loss_db - theirs[n].max_loss_db) for n in mine), 2)
0.01
>>> # Draw it
>>> d = pathway_schematic(town, pon=town_pon, layers=("pon",), root="CO")
```

<!-- output: d as pon-plant-ftth.svg -->
![The generated 40-parcel neighborhood carried over: the CO, hand holes HH-1 to HH-3, the cabinet FDH-1 with splitters FDH-1-S1 and S2, eight FAT pedestals with the ONTs each serves, and duct routes D-1 to D-12, with OLT-1/1's and OLT-1/2's fibers traced along them](../images/pon-plant-ftth.svg)

A design routed on pole lines (`guide="aerial"`) carries over the same way, with its cables
lashed to the spans and its hubs, splice cases and FATs on the poles.

## Learn more

- [`network.pon.osp`](../../reference/network/pon/osp.md) for `SitePon`, budgets, ladders,
  assignments and splice plans, and
  [`network.pon.osp_views`](../../reference/network/pon/osp_views.md) for its diagrams.
- [`network.pon.ftth_osp`](../../reference/network/pon/ftth_osp.md) for carrying a generated
  FTTH design over.
- [`spaces.site_schematic`](../../reference/spaces/site_schematic.md) for the pathway and cable
  schematics and the sheet set.
- [Plan a campus's outside plant](../../howto/outside-plant.md), whose last sections put a PON
  on the campus step by step.
