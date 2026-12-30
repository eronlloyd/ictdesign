---
date: 2027-01-20T09:00:00
authors:
  - eronlloyd
categories:
  - Articles
slug: slack-and-reels
draft: true
description: "Slack loops, snowshoes and reel breaks: storing slack along an outside plant cable, its sequential length marks, where its reels break and what the splice closure there has to hold."
tags:
  - cabling
  - spaces
---

# Slack loops, snowshoes and reel breaks

An outside plant cable is longer than its route. Slack is left in hand holes for the next
splice, coiled on poles, and stored in snowshoes on the strand, so a damaged length can be
pulled back and spliced instead of replaced. And a cable comes on reels: a long run breaks
where a reel runs out, at a splice closure. With the
[outside plant](2027-01-08-outside-plant.md) in 0.7, a placed cable in
[`cabling.osp`](../../reference/cabling/osp.md) carries all of it.

<!-- more -->

## A cable through the plant

A [`Placement`](../../reference/cabling/osp.md) runs a cable through a site's pathways in
order: here from MH-1 through three duct routes to a pole line, then along two spans. Its
`slack` is stored on the way, each `Slack` at a structure or pole: closure slack at HH-2,
where it will be spliced, a coil in HH-3, and a snowshoe on the strand beside P-2. It comes on
600 m reels:

```pycon
>>> from ictdesign.cabling.osp import Closure, Placement, Slack
>>> from ictdesign.pathways.aerial import Span
>>> from ictdesign.pathways.structures import Pole, Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.site import Site
>>> # A campus with a manhole, two handholes and three poles
>>> site = Site(
...     "Campus",
...     structures=[
...         Structure("MH-1", 0, 0, "mh-4x6x7-h20", setting="roadway"),
...         Structure("HH-2", 300000, 0, "handhole-30x48x36-t22"),
...         Structure("HH-3", 700000, 0, "handhole-24x36x24-t15"),
...     ],
...     poles=[Pole(f"P-{i + 1}", x, 0, 12.2) for i, x in enumerate((705000, 750000, 800000))],
... )
>>> # What joins them
>>> site.pathways += [
...     DuctRoute("D-1", ((0, 0), (300000, 0)), a="MH-1", b="HH-2", elevation_mm=-610),
...     DuctRoute("D-2", ((300000, 0), (700000, 0)), a="HH-2", b="HH-3", elevation_mm=-610),
...     DuctRoute("D-3", ((700000, 0), (705000, 0)), a="HH-3", b="P-1", elevation_mm=-610),
...     Span("S-1", ((705000, 0), (750000, 0)), a="P-1", b="P-2", heights_m=(6.5, 6.5)),
...     Span("S-2", ((750000, 0), (800000, 0)), a="P-2", b="P-3", heights_m=(6.5, 6.5)),
... ]
>>> # The cable: its way, its reels and its slack
>>> f = Placement(
...     "F-101",
...     "ribbon-288",
...     ("D-1", "D-2", "D-3", "S-1", "S-2"),
...     reel_m=600,
...     slack=(Slack("HH-2", 15, "closure"), Slack("HH-3", 15), Slack("P-2", 30, "snowshoe")),
... )
>>> # Put it on the site, with a closure
>>> site.cables.append(f)
>>> site.closures.append(Closure("SC-1", "HH-2"))
```

## Sequential marks

The cable's jacket is printed with its length every meter, and a crew records the marks where
it enters and leaves each structure. `marks` gives them: through a structure with slack, the
cable leaves at a higher mark than it arrived, by the slack stored there. `length_m` is the
whole cable, route plus slack:

```pycon
>>> from ictdesign.cabling.osp import length_m, marks
>>> # The length marks at each place, coming in and going out
>>> [(m.at, m.arrive_m, m.leave_m) for m in marks(site, f)]
[('MH-1', 0.0, 0.0), ('HH-2', 300.0, 315.0), ('HH-3', 715.0, 730.0), ('P-1', 735.0, 735.0), ('P-2', 780.0, 810.0), ('P-3', 860.0, 860.0)]
>>> # Its whole length, in meters
>>> length_m(site, f)
860.0
```

## Where the reels break

860 m won't come on one 600 m reel. `reels` breaks the cable at the last splice closure before
the reel runs out, here SC-1 in HH-2, so the first reel is 315 m (300 m of route and the
closure slack) and the second takes the rest:

```pycon
>>> from ictdesign.cabling.osp import reels
>>> # The reels to order
>>> [(r.a, r.b, r.length_m) for r in reels(site, f)]
[('MH-1', 'HH-2', 315.0), ('HH-2', 'P-3', 545.0)]
```

## What the closure has to hold

A reel break splices every fiber of the cable in that closure. The default closure, a dome with
six 24-fiber trays from [`enclosures.toml`](../../reference/data/enclosures.md), holds 144
splices, and a 288-fiber cable doesn't fit:

```pycon
>>> from ictdesign.cabling.osp import check, splices
>>> # Fibers to splice
>>> splices(site, site.closures[0])
288
>>> # Too many for this closure
>>> [p.message for p in check(site)]
['Closure SC-1 has 288 splices; a dome splice closure, 144 splices holds 144.']
```

The library's generic closures stop at 144 splices: put in the closure the design will use,
or place a 144-fiber cable instead, and the plant checks clean. The check also holds each
closure to the hand hole it sits in, and each slack coil to twice the cable's long-term bend
radius across:

```pycon
>>> from dataclasses import replace
>>> # Use a smaller cable
>>> site.cables[0] = f = replace(f, cable="loose-tube-144")
>>> # 144 splices, and no problems
>>> splices(site, site.closures[0]), check(site)
(144, [])
```

## The straight-line diagram

The straight-line diagram is how this reads on a print: the structures in order, evenly spaced,
the pathway and length between each, the marks, the slack coils and the closure:

```pycon
>>> from ictdesign.spaces.site_plan import straight_line
>>> # Draw the cable's way as one straight line
>>> d = straight_line(site, "F-101")
```

<!-- output: d as slack-straight-line.svg -->
![F-101's straight-line diagram from MH-1 through HH-2 and HH-3 to poles P-1, P-2 and P-3: the duct and lashed lengths between them, marks 300/315 at HH-2, 715/730 at HH-3 and 780/810 at P-2, the 15 m closure slack and splice closure at HH-2, the 15 m coil at HH-3 and the 30 m snowshoe at P-2](../images/slack-straight-line.svg)

The cable schedule of `cabling.osp.schedule` gives the same in a row per cable, with its reels
and the range of its marks, for the [drawing set](../../howto/drawing-sets.md).

## Learn more

- [`cabling.osp`](../../reference/cabling/osp.md) and
  [`spaces.site_plan`](../../reference/spaces/site_plan.md).
- [OSP cables in the catalog](2027-01-18-osp-cables.md) for the cables, and
  [Plan a campus's outside plant](../../howto/outside-plant.md) for the plant around them.
