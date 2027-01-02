---
date: 2027-01-08T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: outside-plant
draft: true
description: "Outside plant: a site around the buildings, with maintenance holes and poles as structures, duct routes and strand as pathways, OSP cables through them, and the prints and IFC model of the plant."
tags:
  - spaces
  - pathways
  - cabling
  - routing
  - ifc
---

# New feature: outside plant, a site beyond the building

Until now the library stopped at the building's entrance conduit. A duct bank could be drawn
in section, but it went nowhere: no route, no structures at its ends, no cable through it. With
0.7 the plant goes outside. A site holds the buildings and what runs between them: maintenance
holes, hand holes and poles, the duct routes and spans of strand that connect them, the cables
placed through those, and the other utilities buried alongside. The library checks it, routes
through it, draws its prints and writes it to IFC.

<!-- more -->

## Structures and pathways

The first decision was where things live. A pole and a maintenance hole look like the plant,
but they are the points it runs between: **structures**, in
[`pathways.structures`](../../reference/pathways/structures.md), each with its type's size and
load rating from [`osp_structures.toml`](../../reference/data/osp_structures.md). What carries
a cable from one to the next is the **pathway**: a duct route underground
([`pathways.underground`](../../reference/pathways/underground.md)) or a span of strand
overhead ([`pathways.aerial`](../../reference/pathways/aerial.md)). They are pathways the way a
tray is, so they join named [pathway systems](2026-12-20-routing-engine.md) and the routing
engine runs over them. Only the outside spaces that house equipment, such as an equipment hut,
an outdoor cabinet or a controlled environment vault, are spaces.

All of it sits on a [`Site`](../../reference/spaces/site.md), on the same grid as every floor
plan (mm, x east, y south), with each building's floor layouts placed inside its footprint so
an entrance conduit has a place on the site:

```pycon
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Guy, Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> # Two buildings, each with one conduit coming in
>>> hq = Layout(Floor("Level 1", rect(0, 0, 30000, 20000)))
>>> hq.entrance.append(EntranceConduit("EC-1", ((30000, 10000), (27000, 10000))))
>>> shop = Layout(Floor("Level 1", rect(0, 0, 15000, 10000)))
>>> shop.entrance.append(EntranceConduit("EC-1", ((0, 5000), (3000, 5000))))
>>> # A site around them
>>> site = Site("North campus", boundary=rect(-10000, -20000, 420000, 70000))
>>> site.buildings += [
...     SiteBuilding("HQ", rect(0, -10000, 30000, 20000), origin_mm=(0, -10000), layouts=[hq]),
...     SiteBuilding(
...         "Shop", rect(390000, -5000, 15000, 10000), origin_mm=(390000, -5000), layouts=[shop]
...     ),
... ]
>>> # A manhole and a handhole
>>> site.structures += [
...     Structure("MH-1", 80000, 0, "mh-4x6x7-h20", "roadway"),
...     Structure("HH-1", 200000, 0, "handhole-30x48x36-t22"),
... ]
>>> # Three poles
>>> site.poles += [
...     Pole("P-1", 250000, 0, 12.2, guys=(Guy(7.0, 4.0, 180),)),
...     Pole("P-2", 310000, 0, 12.2),
...     Pole("P-3", 370000, 0, 12.2, guys=(Guy(7.0, 4.0, 0),)),
... ]
>>> # What joins them: ducts, then cable on the poles
>>> site.pathways += [
...     DuctRoute(
...         "D-1", ((30000, 0), (80000, 0)), a="HQ", b="MH-1", ducts=4, rows=2, elevation_mm=-760
...     ),
...     DuctRoute("D-2", ((80000, 0), (200000, 0)), a="MH-1", b="HH-1", ducts=2, elevation_mm=-760),
...     DuctRoute("D-3", ((200000, 0), (250000, 0)), a="HH-1", b="P-1", elevation_mm=-610),
...     Span("S-1", ((250000, 0), (310000, 0)), a="P-1", b="P-2", section="L-1", heights_m=(6.5, 6.5)),
...     Span("S-2", ((310000, 0), (370000, 0)), a="P-2", b="P-3", section="L-1", heights_m=(6.5, 6.5)),
...     DuctRoute("D-4", ((370000, 0), (390000, 0)), a="P-3", b="Shop", elevation_mm=-610),
... ]
>>> # An empty list: no problems
>>> site.check()
[]
```

## A cable from one entrance room to the other

[`routing.site`](../../reference/routing/site.md) builds a graph of the site, each duct route
and span an edge, and finds a cable's way from one building's entrance conduit to the other's.
The cable comes from [`osp_cables.toml`](../../reference/data/osp_cables.md), and
[`cabling.osp`](../../reference/cabling/osp.md) places it: its length with slack, its reels,
the closures it is spliced in:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.cabling import osp
>>> from ictdesign.cabling.osp import Closure, Slack
>>> from ictdesign.routing.site import placement
>>> # Find a way for the cable
>>> f1 = placement(site, "F-1", "loose-tube-144", "HQ", "Shop")
>>> # Leave 15 m of slack in the handhole
>>> f1 = replace(f1, slack=(Slack("HH-1", 15),))
>>> site.cables.append(f1)
>>> site.closures.append(Closure("SC-1", "HH-1"))
>>> # The way it takes, and its length in meters
>>> f1.path, osp.length_m(site, f1)
(('D-1', 'D-2', 'D-3', 'S-1', 'S-2', 'D-4'), 375.0)
```

Along the way every part is checked by its own rules: the duct route's bends and sweeps against
ANSI/TIA-758 as specifications reproduce it, the strand's sag and loaded tension in the loading
district, each span's clearance over what it crosses, the pull on each pole against its class,
tracer wire, warning tape and the separation from other utilities, and the bonds the plant
needs. Every rule is a row with its source, marked to be validated, and the aerial numbers are
labeled as planning numbers, not an engineer of record's analysis.

## The prints

The OSP plan draws the site at full size, the structures at their size and the duct routes as
wide as their formation:

```pycon
>>> from ictdesign.spaces.site_plan import butterfly, site_plan, straight_line
>>> # Draw the site
>>> d = site_plan(site)
```

<!-- output: d as osp-site-plan.svg -->
![The North campus OSP plan: HQ at the west, MH-1 and HH-1 on the duct line, the pole line P-1 to P-3 and the Shop at the east](../images/osp-site-plan.svg)

The straight-line diagram straightens one cable out, structure by structure, with its
sequential length marks, slack and splice closure:

```pycon
>>> # Draw the cable's way as one straight line
>>> d = straight_line(site, "F-1")
```

<!-- output: d as osp-straight-line.svg -->
![F-1's straight-line diagram from HQ through MH-1, HH-1 and the poles to the Shop, with the pathway and length between each, the 15 m slack coil and the splice closure at HH-1](../images/osp-straight-line.svg)

And the butterfly unfolds a maintenance hole's walls about its floor, with each route's ducts
where they come in and the cable in each, as the duct assignment keeps it from one structure to
the next:

```pycon
>>> # Draw the manhole's walls, folded flat
>>> d = butterfly(site, "MH-1")
```

<!-- output: d as osp-butterfly.svg -->
![MH-1's butterfly: its walls unfolded about the floor, D-1's four ducts in two rows on the west wall and D-2's two on the east wall, F-1 in W1 and E1](../images/osp-butterfly.svg)

The duct profile, strand map, pole elevation, sag chart, schedules and the bill of materials
come from the same site, and [`ifc.osp`](../../reference/ifc/osp.md) writes the whole plant as
an IFC model: chambers, poles and guys, each duct following its profile, the strand sagged
between its poles and each cable through what it is in.

A site is written in Python today: nothing reads one from a GIS yet, such as a GeoPackage in the
Open OSP Schema. The decisions behind the package are in the
[outside plant plan](https://github.com/eronlloyd/ictdesign/issues/670).

## Learn more

- [Plan a campus's outside plant](../../howto/outside-plant.md) walks through all of it, from
  the site to the IFC file.
- The reference: [`spaces.site`](../../reference/spaces/site.md),
  [`pathways.structures`](../../reference/pathways/structures.md),
  [`pathways.underground`](../../reference/pathways/underground.md),
  [`pathways.aerial`](../../reference/pathways/aerial.md),
  [`pathways.pole_loading`](../../reference/pathways/pole_loading.md),
  [`pathways.locates`](../../reference/pathways/locates.md),
  [`pathways.osp_bonding`](../../reference/pathways/osp_bonding.md),
  [`cabling.osp`](../../reference/cabling/osp.md),
  [`routing.site`](../../reference/routing/site.md),
  [`spaces.site_plan`](../../reference/spaces/site_plan.md),
  [`spaces.site_bom`](../../reference/spaces/site_bom.md) and
  [`ifc.osp`](../../reference/ifc/osp.md).
