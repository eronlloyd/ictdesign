---
date: 2027-01-27T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: osp-prints
draft: true
description: "A campus's outside plant on a sheet set: the plan and a cable's straight line, details of a duct profile, a butterfly, a pole and the strand, and every schedule with the bill of materials."
tags:
  - spaces
  - draw
  - pathways
---

# OSP prints: plan, strand map, profile and butterfly

An outside plant design goes out as prints: a plan of the routes and structures, details of
what the plan can't show, and the schedules a contractor bids and builds from. With the
[outside plant](2027-01-08-outside-plant.md) in 0.7, every one of those drawings comes from
the site model, and [`draw.sheets`](../../reference/draw/sheets.md) puts them on a sheet set
the way it does a building's.

<!-- more -->

## The campus

The campus is the one from [Plan a campus's outside plant](../../howto/outside-plant.md): HQ
feeds a maintenance hole and a hand hole underground, a three-pole line carries the cable on to
the Shop, and a water main crosses the second duct route, which dips under it. F-1 is placed
along its shortest route, with a coil of slack at the hand hole, where a splice closure sits:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.cabling.osp import Closure, Slack
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.locates import Utility
>>> from ictdesign.pathways.structures import Guy, Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.routing.site import placement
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
...     DuctRoute(
...         "D-2",
...         ((80000, 0), (200000, 0)),
...         a="MH-1",
...         b="HH-1",
...         ducts=2,
...         elevation_mm=-760,
...         profile=((60, -1200),),
...         sweep_radius_mm=1219.2,
...     ),
...     DuctRoute("D-3", ((200000, 0), (250000, 0)), a="HH-1", b="P-1", elevation_mm=-610),
...     Span("S-1", ((250000, 0), (310000, 0)), a="P-1", b="P-2", heights_m=(6.5, 6.5)),
...     Span("S-2", ((310000, 0), (370000, 0)), a="P-2", b="P-3", heights_m=(6.5, 6.5)),
...     DuctRoute("D-4", ((370000, 0), (390000, 0)), a="P-3", b="Shop", elevation_mm=-610),
... ]
>>> # A water main in the way
>>> site.utilities.append(
...     Utility("W-1", "water", ((140000, -15000), (140000, 15000)), elevation_mm=-1500, size_mm=200)
... )
>>> # The cable, with slack in the handhole
>>> f1 = placement(site, "F-1", "loose-tube-144", "HQ", "Shop")
>>> site.cables.append(replace(f1, slack=(Slack("HH-1", 15),)))
>>> site.closures.append(Closure("SC-1", "HH-1"))
>>> # An empty list: no problems
>>> site.check()
[]
```

## The set

A `Project` says what every title block says, and the `SheetSet` puts the sheets on ARCH D
with a cover and a sheet index. `split` cuts the drawing area, less the sheet notes column,
into the boxes the views go in:

```pycon
>>> from ictdesign.draw.logos import ictdesign_logo
>>> from ictdesign.draw.sheets import Project, Sheet, SheetSet, View
>>> # What goes in the title block
>>> project = Project(
...     "North campus outside plant",
...     "P-014",
...     firm="Example Design Group",
...     date="2027-01-27",
...     drawn="CDG",
...     checked="EL",
...     logo=ictdesign_logo(),
... )
>>> # The set, on large paper
>>> ss = SheetSet(project, [], "ARCH D")
>>> # Leave room for the notes
>>> area = ss.split(notes=True)[0]
```

## The plan and a straight line

The plan sheet carries the [`site_plan`](../../reference/spaces/site_plan.md) at 1:1000, with
a north arrow, and below it F-1's straight line diagram: the cable laid out straight from HQ to
the Shop, each pathway it runs through with its length and placement, the stations of its
structures and poles, and its slack and closure:

```pycon
>>> from ictdesign.spaces.site_plan import site_plan, straight_line
>>> # Two views on the first sheet
>>> top, bottom = ss.split(area, rows=2)
>>> ss.sheets.append(
...     Sheet(
...         "T-101",
...         "Outside plant plan",
...         [
...             View(site_plan(site), top, "1:1000", "Outside plant plan", "1", north_deg=0),
...             View(straight_line(site, "F-1"), bottom, "NTS", "F-1 straight line", "2"),
...         ],
...         notes=["Utilities are shown from records. Locate them before excavating."],
...     )
... )
>>> # Draw the pages
>>> pages = ss.pages()
```

<!-- output: pages[2] as osp-prints-t101.svg -->
![Sheet T-101: the North campus plan at 1:1000 in the top half, HQ to the Shop through MH-1, HH-1 and poles P-1 to P-3 with the water main crossing D-2, and F-1's straight line below it with each pathway's length, the stations from 0 m to 375 m and the 15 m coil at HH-1](../images/osp-prints-t101.svg)

## The details

The details sheet takes what the plan can't show, each view at the largest standard scale that
fits its box. D-2's [profile](2027-01-11-duct-runs-with-a-profile.md) shows the dip under the
water main and the cover at each station; MH-1's butterfly unfolds its walls, with the ducts
of D-1 and D-2 where they come in; P-1's elevation shows the strand's height, the guy and how
deep the pole is set; and the strand map shows the pole line with its spans, strand and guys:

```pycon
>>> from ictdesign.spaces.site_plan import butterfly, duct_profile, pole_elevation, strand_map
>>> # Four details on the next one
>>> boxes = ss.split(area, 2, rows=2)
>>> details = [
...     (duct_profile(site, "D-2"), "D-2 profile"),
...     (butterfly(site, "MH-1"), "MH-1 butterfly"),
...     (pole_elevation(site, "P-1"), "P-1 elevation"),
...     (strand_map(site), "Strand map"),
... ]
>>> # Put them on a sheet
>>> ss.sheets.append(
...     Sheet(
...         "T-501",
...         "Outside plant details",
...         [
...             View(d, box, "fit", title, str(k + 1))
...             for k, ((d, title), box) in enumerate(zip(details, boxes))
...         ],
...     )
... )
>>> # Draw the pages again
>>> pages = ss.pages()
```

<!-- output: pages[3] as osp-prints-t501.svg -->
![Sheet T-501 with four details: D-2's profile dipping between MH-1 and HH-1, MH-1's butterfly with D-1's four ducts on the west wall and D-2's two on the east, P-1's elevation with the strand at 6.50 m and the guy to grade, and the strand map of P-1 to P-3](../images/osp-prints-t501.svg)

## The schedules

[`site_bom.schedules`](../../reference/spaces/site_bom.md) gives every schedule the site has as
a table: structures, duct routes, duct positions, spans, the sag chart, pole loading, cables,
bonds and utility approaches. With the bill of materials, that's ten:

```pycon
>>> from ictdesign.spaces.site_bom import bom_table, schedules
>>> # Every table, and the list of parts
>>> tables = [*schedules(site), bom_table(site)]
>>> [t.title for t in tables]  # doctest: +NORMALIZE_WHITESPACE
['Structures', 'Duct routes', 'Duct positions', 'Spans', 'Sag chart', 'Pole loading', 'Cables',
 'Bonds', 'Utility approaches', 'Outside plant bill of materials']
```

`flow` sets tables in a box the way a newspaper sets columns: down a column, into the next
when the next table doesn't fit, onto another sheet when the columns are full, cutting a table
taller than the box into parts. These ten fit on one sheet:

```pycon
>>> from ictdesign.draw.sheets import flow
>>> # Spread them over as many sheets as it takes
>>> placed = flow(tables, ss.area)
>>> # One is enough
>>> len(placed)
1
>>> # Add it to the set
>>> for k, sheet in enumerate(placed):
...     ss.sheets.append(Sheet(f"T-60{k + 1}", "Outside plant schedules", tables=sheet))
>>> pages = ss.pages()
>>> # The whole set
>>> [p.title for p in pages]
['T-000 Cover sheet', 'T-001 Sheet index', 'T-101 Outside plant plan', 'T-501 Outside plant details', 'T-601 Outside plant schedules']
```

<!-- output: pages[4] as osp-prints-t601.svg -->
![Sheet T-601: the outside plant schedules down the left side, structures, duct routes, duct positions, spans, the sag chart, pole loading, cables, bonds and utility approaches, then the bill of materials grouped into plant, accessories and bonding hardware](../images/osp-prints-t601.svg)

`ss.pdf()` writes the whole set as one PDF, a page a sheet, and each page is a drawing that
`svg_file`, `png_file` and the DXF writer take like any other.

## Learn more

- [`spaces.site_plan`](../../reference/spaces/site_plan.md) for the plan, straight line,
  profile, butterfly, pole elevation and strand map, and
  [`spaces.site_bom`](../../reference/spaces/site_bom.md) for the schedules and the bill of
  materials.
- [`draw.sheets`](../../reference/draw/sheets.md) for sheet sets, views and `flow`, and
  [Put drawings on sheets as a construction set](../../howto/drawing-sets.md) for the rest of what a set can do.
- [Plan a campus's outside plant](../../howto/outside-plant.md), which builds this campus step
  by step.
