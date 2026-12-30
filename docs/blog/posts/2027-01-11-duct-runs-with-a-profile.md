---
date: 2027-01-11T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: duct-runs-with-a-profile
draft: true
description: "A duct route between two maintenance holes, down its profile: its formation, the depth of cover along it, where it enters each structure, and the sweeps its dips need."
tags:
  - pathways
  - spaces
---

# Duct runs with a profile

A duct bank used to be a cross-section in the library: how the ducts sit in the envelope, how
much concrete goes around them. A route underground has a length too, and a profile: grade
rises and falls along it, the ducts dip under whatever is already in the ground, and both ends
must come into a structure between its roof and its floor. With the
[outside plant](2027-01-08-outside-plant.md) in 0.7, a duct route has all of that.

<!-- more -->

## Two maintenance holes and a road

A [`DuctRoute`](../../reference/pathways/underground.md) runs from one structure to the next on
a [`Site`](../../reference/spaces/site.md): its centerline, its formation (here a concrete
encased duct bank of four ducts in two rows) and the top of the formation above the site datum.
MH-1 sits in a planting strip 1.2 m above MH-2, which is in the road. Under the road the duct
bank needs NEC 300.5's 24 in of cover, so the route takes that depth rule from
[`depth.toml`](../../reference/data/depth.md):

```pycon
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute, check, profile_points
>>> from ictdesign.spaces.site import Site
>>> # Two manholes under a street
>>> site = Site("Main Street crossing")
>>> site.structures += [
...     Structure("MH-1", 0, 0, "mh-4x6x7-h20", grade_mm=1200),
...     Structure("MH-2", 90000, 0, "mh-4x6x7-h20", setting="roadway"),
... ]
>>> # A straight run of ducts between them
>>> site.pathways.append(
...     DuctRoute(
...         "DB-1",
...         ((0, 0), (90000, 0)),
...         a="MH-1",
...         b="MH-2",
...         formation="duct-bank",
...         ducts=4,
...         rows=2,
...         elevation_mm=-700,
...         depth_rule="nec-roadway",
...     )
... )
>>> db = site.pathways[0]
>>> # The size of the bank, in mm
>>> round(db.width_mm), round(db.depth_mm)
(457, 457)
>>> # How deep it is at each end
>>> [(p.station_m, p.cover_mm) for p in profile_points(site, db)]
[(0.0, 1900.0), (90.0, 700.0)]
>>> # It comes in too low at one end
>>> [p.message for p in check(site)]
['DB-1 comes into MH-1 from -0.70 to -1.16 m; its walls run from 1.20 m down to its floor at -0.93 m.']
```

Laid level, the duct bank has 1.9 m of cover at MH-1 and comes in below its floor.

## Following grade, and dipping under a drain

The `profile` offsets the top of the formation along the route, as `(station_m, dz_mm)`: here
it follows grade down from MH-1, dips a meter under a storm drain between 40 m and 50 m, and
comes into MH-2 at 800 mm of cover.
[`profile_points`](../../reference/pathways/underground.md) gives grade, the top of the
formation and the cover wherever one of them changes:

```pycon
>>> from dataclasses import replace
>>> # Start higher, and dip under what is in the way
>>> db = replace(db, elevation_mm=300, profile=((40, -1300), (50, -1300), (90, -1100)))
>>> site.pathways[0] = db
>>> # How deep it is now, point by point
>>> [(p.station_m, round(p.cover_mm)) for p in profile_points(site, db)]
[(0.0, 900), (40, 1667), (50, 1533), (90.0, 800)]
```

Every change of slope is a bend in the ducts, and a bend means sweeps. The route's check holds
them to the duct rule of [`underground.toml`](../../reference/data/underground.md) (ANSI/TIA-758
as specifications reproduce it, to be validated): no more than 180° between structures, and
sweeps of at least ten times the duct's inside diameter. The default 36 in sweeps are too tight
for 4 in duct; 48 in ones pass:

```pycon
>>> from ictdesign.pathways.underground import bends
>>> # How much it bends at each dip
>>> [(plane, station, round(deg, 1)) for plane, station, deg in bends(db)]
[('profile', 40.0, 1.9), ('profile', 50.0, 0.3)]
>>> # One thing left: the bends are too sharp
>>> [p.kind for p in check(site)]
['sweep']
>>> # Make them wider
>>> site.pathways[0] = db = replace(db, sweep_radius_mm=1219.2)
>>> # An empty list: that solved it
>>> check(site)
[]
```

## The profile drawing

[`duct_profile`](../../reference/spaces/site_plan.md) draws the route down its stations, with
the structures at each end, grade along the top, the formation as deep as it is and the cover
marked where it changes. Heights are drawn ten times their length, as profiles are:

```pycon
>>> from ictdesign.spaces.site_plan import duct_profile
>>> # Draw it from the side
>>> d = duct_profile(site, "DB-1")
```

<!-- output: d as duct-profile-main-street.svg -->
![DB-1 in profile from MH-1 to MH-2: grade falling 1.2 m across the road, the duct bank following it down, dipping under the drain between 40 m and 50 m and coming into MH-2, with cover marked at 0, 40, 50 and 90 m](../images/duct-profile-main-street.svg)

The same route is a pull section for [`pathways.pull`](../../reference/pathways/pull.md), with
its profile's bends in it; [Plan a pull between maintenance holes](../../howto/osp-pull.md)
works one through.

## Learn more

- [Plan a campus's outside plant](../../howto/outside-plant.md) and
  [Plan a pull between maintenance holes](../../howto/osp-pull.md).
- [`pathways.underground`](../../reference/pathways/underground.md),
  [`pathways.structures`](../../reference/pathways/structures.md) and
  [`spaces.site_plan`](../../reference/spaces/site_plan.md).
- The cross-section of a duct bank is [`pathways.ductbank`](../../reference/pathways/ductbank.md),
  from [version 0.1](2026-12-05-0-1-metric-native-pathways.md).
