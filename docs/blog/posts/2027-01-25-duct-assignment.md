---
date: 2027-01-25T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: duct-assignment
draft: true
description: "Duct assignment through a run of maintenance holes: each cable keeps its duct and innerduct from one structure to the next, as tray dressing keeps a cable's lane, and the butterfly shows where it is."
tags:
  - routing
  - pathways
---

# Duct assignment through a run of maintenance holes

A splicer opening a maintenance hole needs to know which duct a cable is in, on every wall. If
each cable keeps the same duct, and the same innerduct within it, through a whole run of
maintenance holes, the records stay simple and the ducts stay usable: a cable that wanders
from duct to duct blocks two of them. With the [outside plant](2027-01-08-outside-plant.md)
in 0.7, [`routing.site`](../../reference/routing/site.md) assigns the ducts the way tray
dressing keeps each cable in its lane.

<!-- more -->

## A run of four maintenance holes

Main Street has four maintenance holes, 150 m apart. Each of the first two sections is a duct
bank of four 4 in ducts with three 32 mm innerducts in each; the last is two bare ducts. Four
cables are placed through it along their shortest routes:

```pycon
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.routing.site import placement
>>> from ictdesign.spaces.site import Site
>>> # Four manholes in a row
>>> site = Site(
...     "Main Street",
...     structures=[
...         Structure(f"MH-{i + 1}", i * 150000, 0, "mh-4x6x7-h20", "roadway") for i in range(4)
...     ],
... )
>>> # Two sections with small tubes in the ducts, one without
>>> inner = {"ducts": 4, "rows": 2, "innerducts": 3, "innerduct_mm": 32, "elevation_mm": -760}
>>> site.pathways += [
...     DuctRoute("D-1", ((0, 0), (150000, 0)), a="MH-1", b="MH-2", **inner),
...     DuctRoute("D-2", ((150000, 0), (300000, 0)), a="MH-2", b="MH-3", **inner),
...     DuctRoute("D-3", ((300000, 0), (450000, 0)), a="MH-3", b="MH-4", ducts=2, elevation_mm=-760),
... ]
>>> # Four cables
>>> site.cables += [
...     placement(site, "F-1", "loose-tube-144", "MH-1", "MH-4"),
...     placement(site, "F-2", "loose-tube-144", "MH-1", "MH-4"),
...     placement(site, "F-3", "ribbon-288", "MH-2", "MH-4"),
...     placement(site, "F-4", "loose-tube-72", "MH-1", "MH-3"),
... ]
```

## Assign, and see who moved

`assign_ducts` takes the cables in the order they were placed. Each keeps the position it had
in the route before (`A1/2` is row A, duct 1, innerduct 2), and otherwise takes the first one
that fits it: an empty innerduct its size allows, or a bare duct whose fill stays within the
limit for its cables. Every change of position is reported:

```pycon
>>> from ictdesign.routing.site import assign_ducts
>>> # Give each cable a tube
>>> a = assign_ducts(site)
>>> # Some have to change place on the way
>>> for p in a.problems:
...     print(p.message)
F-1 moves from A1/1 to A1 at MH-3, entering D-3.
F-2 moves from A1/2 to A1 at MH-3, entering D-3.
F-3 moves from A1/3 to A1 at MH-3, entering D-3.
F-4 moves from A1/3 to A2/1 at MH-2, entering D-2.
```

Two things went wrong. D-3 has no innerducts, so every cable coming out of an innerduct at MH-3
lands loose in the same bare duct. And F-3, placed before F-4 but starting a section later,
took the innerduct F-4 was in when F-4 came through MH-2.

## Innerducts the whole way, and the long cables first

Give D-3 the same innerducts, and place F-4, the cable that comes from further back, before
F-3. Every cable now keeps its position through the run:

```pycon
>>> from dataclasses import replace
>>> # Put tubes in the last section too
>>> site.pathways[2] = replace(site.pathways[2], innerducts=3, innerduct_mm=32)
>>> # Pull the short cable first
>>> site.cables[2], site.cables[3] = site.cables[3], site.cables[2]
>>> # Try again
>>> a = assign_ducts(site)
>>> # Empty: that solved it
>>> a.problems
()
>>> # The tube each cable has in every section
>>> {c: [p.name for _, p in ps] for c, ps in a.positions.items()}
{'F-1': ['A1/1', 'A1/1', 'A1/1'], 'F-2': ['A1/2', 'A1/2', 'A1/2'], 'F-4': ['A1/3', 'A1/3'], 'F-3': ['A2/1', 'A2/1']}
```

The duct schedule lists every position of every route, with its cables and fill, and the spare
ones left:

```pycon
>>> from ictdesign.routing.site import duct_schedule
>>> # The list for one section
>>> [row for row in duct_schedule(site, a) if row[0] == "D-2" and row[2] != "spare"]
[('D-2', 'A1/1', 'F-1', '18'), ('D-2', 'A1/2', 'F-2', '18'), ('D-2', 'A1/3', 'F-4', '12'), ('D-2', 'A2/1', 'F-3', '19')]
```

## The butterfly

The butterfly drawing is the record the splicer opens: the structure's walls unfolded about its
floor, each route's ducts where they come in, named by the wall's letter and the duct's number
on that wall (`W1`), with the cables in them and each duct's position in its route. At
MH-3, F-4 ends, and the others go straight through:

```pycon
>>> from ictdesign.spaces.site_plan import butterfly
>>> # Draw one manhole
>>> d = butterfly(site, "MH-3")
```

<!-- output: d as duct-assignment-butterfly.svg -->
![MH-3's butterfly: D-2's four ducts on the west wall and D-3's two on the east wall, named by wall and number, with F-1, F-2 and F-4 in W1 and F-3 in W2 coming in from the west, and F-1, F-2 in E1 and F-3 in E2 going out to the east](../images/duct-assignment-butterfly.svg)

## Learn more

- [`routing.site`](../../reference/routing/site.md) for `assign_ducts` and `duct_schedule`,
  and [`spaces.site_plan`](../../reference/spaces/site_plan.md) for the butterfly.
- [Routing across a campus](2027-01-22-routing-across-a-campus.md), for the routes the cables
  are placed along.
