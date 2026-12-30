---
date: 2027-01-22T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: routing-across-a-campus
draft: true
description: "Routing across a campus: the outside plant as a routing graph, a cable from one entrance room to another, and diverse routes that share no duct, no maintenance hole or no duct bank."
tags:
  - routing
  - spaces
---

# Routing across a campus

The [routing engine](2026-12-20-routing-engine.md) routes cables through a building's trays.
With the [outside plant](2027-01-08-outside-plant.md) in 0.7 it routes between buildings too:
[`routing.site`](../../reference/routing/site.md) turns a site into the same kind of graph,
with structures and poles for nodes and duct routes and spans for edges, so the search and the
diverse routes of the engine work on it unchanged.

<!-- more -->

## Three ways from HQ to the Lab

The east campus has two buildings and three ways between them: the Main Street duct bank through
two maintenance holes, a smaller duct route to the south through a hand hole, which joins the
bank at MH-2 and comes into the Lab through its own duct beside the bank's, and a pole line to
the north. The duct bank (with its second duct into the Lab) and the pole line are named
[pathway systems](../../reference/pathways/systems.md), because each is one trench or one line
of poles, and one backhoe or one truck takes all of it:

```pycon
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Pole, Structure
>>> from ictdesign.pathways.systems import PathwaySystem
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.entrance import EntranceConduit
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> # A building with one conduit coming in
>>> def building(name, x, wall_x, inside_x):
...     floor = Layout(Floor("Level 1", rect(0, 0, 30000, 20000)))
...     floor.entrance.append(EntranceConduit("EC-1", ((wall_x, 10000), (inside_x, 10000))))
...     return SiteBuilding(name, rect(x, -10000, 30000, 20000), origin_mm=(x, -10000), layouts=[floor])
>>> # A site with two buildings
>>> site = Site("East campus", boundary=rect(-10000, -160000, 380000, 240000))
>>> site.buildings += [building("HQ", 0, 30000, 27000), building("Lab", 330000, 0, 3000)]
>>> # Two manholes and a handhole
>>> mh, hh = "mh-4x6x7-h20", "handhole-30x48x36-t22"
>>> site.structures += [
...     Structure("MH-1", 120000, 0, mh, "roadway"),
...     Structure("MH-2", 240000, 0, mh, "roadway"),
...     Structure("HH-3", 120000, 60000, hh),
... ]
>>> # A line of poles
>>> site.poles += [Pole(f"P-{i + 1}", x, -150000, 12.2) for i, x in enumerate((60000, 180000, 300000))]
>>> # Large duct banks, and small ones
>>> bank = {"ducts": 4, "rows": 2, "elevation_mm": -760}
>>> side = {"ducts": 2, "elevation_mm": -610, "sweep_radius_mm": 1219.2}
>>> # Three ways across the site
>>> site.pathways += [
...     DuctRoute("D-1", ((30000, 0), (120000, 0)), a="HQ", b="MH-1", **bank),
...     DuctRoute("D-2", ((120000, 0), (240000, 0)), a="MH-1", b="MH-2", **bank),
...     DuctRoute("D-3", ((240000, 0), (330000, 0)), a="MH-2", b="Lab", **bank),
...     DuctRoute("D-4", ((30000, 5000), (30000, 60000), (120000, 60000)), a="HQ", b="HH-3", **side),
...     DuctRoute("D-5", ((120000, 60000), (240000, 60000), (240000, 0)), a="HH-3", b="MH-2", **side),
...     DuctRoute("D-8", ((240000, 1000), (330000, 1000)), a="MH-2", b="Lab", **side),
...     DuctRoute("D-6", ((30000, -5000), (60000, -150000)), a="HQ", b="P-1", elevation_mm=-610),
...     Span("S-1", ((60000, -150000), (180000, -150000)), a="P-1", b="P-2"),
...     Span("S-2", ((180000, -150000), (300000, -150000)), a="P-2", b="P-3"),
...     DuctRoute("D-7", ((300000, -150000), (330000, -5000)), a="P-3", b="Lab", elevation_mm=-610),
... ]
>>> # Name two of them
>>> site.systems += [
...     PathwaySystem("Main Street bank", ("D-1", "D-2", "D-3", "D-8")),
...     PathwaySystem("Pole line", ("S-1", "S-2")),
... ]
>>> # An empty list: no problems
>>> site.check()
[]
```

## Building to building

`campus_route` goes from one building's entrance room to the other's: in through each
building's entrance conduit, placed on the site from its floor plan, and through the plant
between. It checks that each point of entrance meets the site pathway that reaches the
building, and how far an outside plant cable runs inside, where unlisted cable may go only so
far:

```pycon
>>> from ictdesign.routing.site import campus_route, path
>>> # The shortest way between the buildings
>>> r = campus_route(site, "HQ", "Lab")
>>> # Each part of it, and its length
>>> [(leg.where, leg.through, leg.length_m) for leg in r.legs]
[('HQ', ('EC-1',), 3.0), ('site', ('D-1', 'D-2', 'D-3'), 300.0), ('Lab', ('EC-1',), 3.0)]
>>> # Empty: no problems
>>> r.problems
()
>>> from ictdesign.spaces.site_plan import site_plan
>>> # Draw the site
>>> d = site_plan(site)
```

<!-- output: d as campus-routing-plan.svg -->
![The east campus OSP plan: HQ at the west and the Lab at the east, the Main Street duct bank between them through MH-1 and MH-2, the south duct route through HH-3 joining at MH-2 with its own duct into the Lab, and the pole line P-1 to P-3 to the north](../images/campus-routing-plan.svg)

## Two routes that don't fail together

A second route for the Lab is only worth having if the first one's failure doesn't take it
too. `diverse_routes` finds two routes that share as little as they can, and what "share" means
is the choice. By pathway (`edge`), the south route qualifies: it shares no duct route with the
bank, but it shares MH-2, where it joins:

```pycon
>>> from ictdesign.routing.site import diverse_routes
>>> # Two ways that share no duct
>>> d = diverse_routes(site, "HQ", "Lab", by="edge")
>>> # They still meet in one manhole
>>> [path(x) for x in d.routes], d.shared
([('D-1', 'D-2', 'D-3'), ('D-4', 'D-5', 'D-8')], ())
```

By structure (`node`), MH-2 is out, and the only route left is the pole line. By shared risk
(`risk`), the south route is out too, because its last duct, D-8, lies in the bank's trench:

```pycon
>>> # Two ways that share no manhole either, or no risk
>>> for by in ("node", "risk"):
...     d = diverse_routes(site, "HQ", "Lab", by=by)
...     print(by, [path(x) for x in d.routes], [x.length_mm for x in d.routes])
node [('D-1', 'D-2', 'D-3'), ('D-6', 'S-1', 'S-2', 'D-7')] [300000, 536142]
risk [('D-1', 'D-2', 'D-3'), ('D-6', 'S-1', 'S-2', 'D-7')] [300000, 536142]
```

Diversity by risk is the one a design review asks for, and it costs the second route 236 m
more than the first. `path` of either route is the list of pathways a cable's
[`Placement`](../../reference/cabling/osp.md) takes, and everything else follows from there:
its length, reels, slack, ducts and drawings.

Writing this post found a bug in the engine: two routes diverse by pathway could share the
last duct route into a building when they came into the structure before it from two
directions, because the search kept two routes from passing the same state twice but not from
taking the same edge from two states. They now take the parallel duct, as above.

## Learn more

- [`routing.site`](../../reference/routing/site.md) and
  [`pathways.systems`](../../reference/pathways/systems.md).
- [Plan a campus's outside plant](../../howto/outside-plant.md), with a cable routed from one
  entrance room to the other and kept in its duct.
