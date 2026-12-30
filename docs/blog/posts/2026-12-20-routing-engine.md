---
date: 2026-12-20T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: routing-engine
description: "The routing engine finds every cable's route through the trays, says why it won, routes a whole hall within each tray's fill, and pathway systems resize the trays it fills."
tags:
  - routing
  - pathways
  - spaces
---

# New feature: a routing engine that says why

A cable schedule used to stop at "A1 to MDA, 18 m". The route behind that length lived in a
designer's head or in a marked-up PDF, so nobody could check it, and when a duct moved, nobody
knew which cables it touched. With 0.6, `ictdesign.routing` finds each cable's route through
the trays you drew, keeps its bend radius, steers round other trades, says why it chose that
route, and routes a whole hall without overfilling a tray. Pathway systems then let you fix
the trays it fills as one group.

<!-- more -->

## A hall and a duct

Twelve cabinets in two rows feed an MDA through a ladder tray over each row, a spine, and a
tray along the west wall that closes the loop. The mechanical engineer's supply duct crosses
Row A near the spine, at the trays' height:

```pycon
>>> from ictdesign import routing
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A hall with two rows and a cabinet to feed them
>>> lay = Layout(Floor("Hall 1", rect(0, 0, 12000, 8000), ceiling_mm=3600))
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> for row, y in (("A", 1330), ("B", 5330)):
...     for i in range(6):
...         _ = lay.place(Rack(cab, name=f"{row}{i + 1}"), 1800 + i * 600, y)
>>> _ = lay.place(Rack(cab, name="MDA"), 10700, 3330)
>>> # Its trays make a loop
>>> ladder = "generic:ladder-12x4"
>>> lay.pathways += [
...     Pathway("Row A", ((1200, 1865), (10500, 1865)), 304.8, product=ladder),
...     Pathway("Row B", ((1200, 5865), (10500, 5865)), 304.8, product=ladder),
...     Pathway("Spine", ((10500, 1865), (10500, 5865)), 457.2, product="generic:ladder-18x4"),
...     Pathway("West", ((1200, 1865), (1200, 5865)), 304.8, product=ladder),
... ]
>>> # A duct through the first tray
>>> lay.floor.keepouts.append(Keepout("Duct D1", rect(8200, 1500, 600, 700), "duct", 2300, 3000))

```

## One route, and why

`build` turns the trays, their fittings and the drops into the cabinets into a graph, in
whole millimeters with stable ids. `explain` routes one Category 6A cable from A1 to the MDA
under the rules in `data/routing_rules.toml` and tells the story of the choice:

```pycon
>>> # The trays as a network of ways
>>> g = routing.build(lay)
>>> # One cable
>>> cat6a = CableLine.of("cat6a", 1)
>>> # Find a way, and say why
>>> story = routing.explain(g, "rack:A1", "rack:MDA", cable=cat6a, rules=routing.Rules(lay))
>>> # Why it isn't the shortest one
>>> for line in story.text().splitlines()[3:5]:
...     print(line)
Ruled out: pathway:Row A:1:s2 runs through the duct Duct D1.
Without its rules: 11.94 m, ruled out at pathway:Row A:1:s2.
>>> # The way it chose instead
>>> print(story.text().splitlines()[0])
Route from rack:A1 to rack:MDA: 17.35 m, 32 hops, 0 violations.
>>> # The trays it uses
>>> r = story.route
>>> sorted({e.pathway for e in r.edges})
['Row A', 'Row B', 'Spine', 'West']
>>> # Draw it on the plan
>>> d = routing.plan(lay, g, [r], nodes=False)

```

<!-- output: d as routing-engine-detour.svg -->
![The hall in plan: the route from A1 leaves Row A westward, runs down the West tray, along Row B and up the spine to the MDA, 17.35 m, avoiding the duct over Row A, with its bends marked green and tagged with radius and margin](../images/routing-engine-detour.svg)

The straight way along Row A is 11.94 m, but it runs through the duct, so the cable goes west
and round the loop: 17.35 m. That's 5.4 m more, and the narrative says exactly why. Each bend
on the plan is named, `B1`, `B2` and so on, and tagged with its inside radius and the margin
it leaves the cable. No route ever takes a square corner or a turn tighter than the cable's
bend radius.

The same layout and request always give the same route. Ties are broken by a total order:
violations, cost, length, mated pairs, penetrations, hops, then node ids. Every route carries
a SHA-256 stamp of the layout, the graph and the algorithm version, so a changed route always
has a changed input behind it.

## Every cable in the hall

`assign` routes many cables in one pass, largest first. Each cable takes only trays with room
left for it under their fill limit, and a run costs more as it fills, so later cables spread
across parallel trays. Here each cabinet sends a 48-cable bundle to the MDA:

```pycon
>>> # A bundle from every cabinet
>>> reqs = [
...     routing.Request(
...         f"{p.rack.name}-MDA",
...         f"rack:{p.rack.name}",
...         "rack:MDA",
...         CableLine.of("cat6a", 48),
...         slack_mm=3000,
...     )
...     for p in lay.racks
...     if p.rack.name != "MDA"
... ]
>>> # Find a way for all of them together
>>> plan = routing.assign(g, lay, reqs, rules=routing.Rules(lay))
>>> # These found no room
>>> [p.request.name for p in plan.placed if p.route is None]
['B1-MDA', 'B2-MDA', 'B3-MDA', 'B4-MDA', 'B5-MDA', 'B6-MDA']
>>> # Why not?
>>> blocked = next(p for p in plan.placed if p.route is None)
>>> blocked.conflict
('fill',)
>>> # Draw the fill
>>> d = routing.fills(lay, g, plan)

```

<!-- output: d as routing-engine-full.svg -->
![The hall shaded by fill: Row A, West and Row B red at 43 percent with six bundles each, the spine orange at 29 percent, and a note that six of twelve cables have no route because of fill](../images/routing-engine-full.svg)

Row A's bundles had to go round the duct through Row B, and that left no room for Row B's
own. Each cable that finds no route comes with the set of rules that blocks it, here just
`fill`. The plan shows the runs at their fill and lists the cables left over.

## Fix the trays as one system

A pathway system is a named group of pathways that you can pick from like a Python list.
`create` gathers every tray joined to the spine. Everything but Row A then goes up to 24 in
ladder, and the hall is routed again:

```pycon
>>> from ictdesign.pathways.systems import create
>>> # Everything joined to the spine is one system
>>> t1 = create(lay, "T-1", connected_to="Spine")
>>> t1.pathway_names, round(t1.length_mm)
(('Spine', 'Row A', 'Row B', 'West'), 26600)
>>> # All of it except Row A
>>> wider = t1[:] - t1.on("Row A")
>>> wider.keys
('pathway:Spine:1', 'pathway:Row B:1', 'pathway:West:1')
>>> # Make those trays wider
>>> _ = wider.resize(width_mm=609.6, product="generic:ladder-24x4")
>>> # Try again
>>> g = routing.build(lay)
>>> plan = routing.assign(g, lay, reqs, rules=routing.Rules(lay))
>>> # Now all twelve fit
>>> sum(p.route is not None for p in plan.placed), len(plan.placed)
(12, 12)
>>> # How full each piece is
>>> for f in plan.fills:
...     print(f.key, f"{f.fill_pct:.1f}%", len(f.cables))
pathway:Row A:1:s1 43.1% 6
pathway:Row B:1:s1 43.1% 12
pathway:Row B:1:s2 43.1% 12
pathway:Row B:1:s3 43.1% 12
pathway:Spine:1 43.1% 12
pathway:West:1 21.6% 6
>>> # An empty list: no rule is broken
>>> routing.verify_assignment(plan, lay)
[]
>>> # Draw the fill
>>> d = routing.fills(lay, g, plan)

```

<!-- output: d as routing-engine-fixed.svg -->
![The hall after the resize: all twelve bundles routed, Row A, Row B and the spine at 43 percent, the West tray at 22 percent](../images/routing-engine-fixed.svg)

In 3D, each bundle in its own color, from its cabinet's top up into the tray, along the rows,
round the corners and down into the MDA:

```pycon
>>> # Draw every way in 3D
>>> routes = [p.route for p in plan.placed]
>>> d = routing.iso(g, routes, layout=lay, marks=False, title="Hall 1: twelve bundles, routed")

```

<!-- output: d as routing-engine-iso.svg -->
![An isometric view of the hall: twelve bundles in twelve colors rise from the tops of the A and B cabinets into the trays, run along Row A, Row B and the West tray, sweep round the corners onto the spine and drop into the MDA](../images/routing-engine-iso.svg)

All twelve bundles now have a route, and every run is under its 50% limit, the fullest at 43.1%. The plan still draws those runs red, because they are close to the limit.
`verify_assignment` checks each route and each run's fill again, with code that shares nothing
with the search, and finds no problem. A system's sections can also be moved, rotated,
mirrored, offset, elevated, copied or deleted, with the neighbors and tees following, and
colored on the floor plan with `style_sheet`.

## What's next

0.7 takes the engine into 3D and routes pathways and cables in either order. It adds rip-up
and reroute, so an early cable can give way to a later one, routes A and B paths that never
share a tray, and carries routes into the federated IFC model. See the
[roadmap](../../roadmap.md).

## Learn more

- [Route cables through cable tray](../../howto/tray-routing.md): fill by stretch, lanes and
  the plan shaded by fill.
- [`routing.search`](../../reference/routing/search.md),
  [`routing.explain`](../../reference/routing/explain.md),
  [`routing.rules`](../../reference/routing/rules.md),
  [`routing.assign`](../../reference/routing/assign.md),
  [`routing.verify`](../../reference/routing/verify.md) and
  [`routing.horizontal`](../../reference/routing/horizontal.md) in the reference.
- [`pathways.systems`](../../reference/pathways/systems.md) for systems, selections and
  styles.

*Text and drawings © 2026 ictdesign.dev · CC BY 4.0*
