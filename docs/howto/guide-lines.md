---
index: 168
group: "Pathways"
summary: "one route through a tray, the conduits that take over from it and the J-hooks after them, joined by a guide line, with cables routed from end to end and each pathway held to its own limit."
---

# Route cables through tray, conduit and J-hooks

A tray, the conduits that carry its cables over a closed ceiling, and the J-hooks after them are each a
pathway of their own, and nothing joins one to the next. To route cables from end to end, draw a guide
line through them with [`pathways.guide_lines`](../reference/pathways/guide_lines.md). It is a line of the
design, like a centerline, and never a part: no drawing or bill of materials shows it.

## Draw the line

This route changes three times: from tray to conduits over the lobby, back to tray, then to J-hooks up to
the last cabinet. [`through_conduits`](../reference/pathways/transitions.md) cuts the tray at the lobby and
lays the conduits.

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways import guide_lines
>>> from ictdesign.pathways.transitions import through_conduits
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A low ceiling lies between the tray and the hooks
>>> lobby = Keepout("Lobby ceiling", rect(4000, 0, 4000, 3000), "ceiling", 2500, 2525)
>>> cables = [CableLine.of("cat6a", 60)]
>>> first = Pathway("T-1", ((500, 1500), (10500, 1500)), 304.8, 2700, product="generic:ladder-12x4")
>>> last = Pathway("H-1", ((10600, 1500), (15500, 1500)), 101.6, 2700, product="generic:jhook-4")
>>> way = Layout(Floor("Level 1", rect(0, 0, 16000, 3000), ceiling_mm=3900, keepouts=[lobby]))
>>> # Go through it in conduits, then on to the hooks
>>> way.pathways += [*through_conduits(first, lobby.outline, cables, "emt-78").pathways, last]
>>> cabinet = rack_type("generic-cabinet-42u-600x1070")
>>> for name, x in (("A01", 1800), ("B01", 13800)):
...     _ = way.place(Rack(cabinet, name=name), x, 965, facing="south")
>>> # One line along everything
>>> line = guide_lines.draw(way, "Route 1", ((500, 1500), (15500, 1500)))
>>> # The pathways it joins, in order
>>> line.pathways
('T-1', 'T-1 conduit-A1', 'T-1 conduit-A2', 'T-1 after', 'H-1')
>>> # An empty list: no gaps
>>> guide_lines.check(way)
[]
```

## Route cables along it

The [routing graph](../reference/routing/graph.md) now takes cables across each gap, as long as it is 6 in or less:

```pycon
>>> from ictdesign.routing import build
>>> from ictdesign.routing.assign import Request, assign
>>> # Route twelve bundles from one cabinet to the other
>>> graph = build(way)
>>> five = CableLine.of("cat6a", 5)
>>> bundles = [Request(f"Bundle {n}", "rack:A01", "rack:B01", five) for n in range(1, 13)]
>>> done = assign(graph, way, bundles, standard="nec")
>>> all(placed.route for placed in done.placed)
True
>>> # How long the first one is
>>> print(f"{done.placed[0].route.length_mm / 1000:.1f} m")
13.5 m
>>> # The fullest place in each pathway
>>> fullest = {}
>>> for fill in done.fills:
...     fullest[fill.pathway] = max(fill.fill_pct, fullest.get(fill.pathway, 0))
>>> for name in line.pathways:
...     print(f"{name}: {fullest[name]:.0f}% full")
T-1: 9% full
T-1 conduit-A1: 24% full
T-1 conduit-A2: 24% full
T-1 after: 9% full
H-1: 61% full
```

The two conduits share the cables, and each pathway is held to its own limit: the tray and the conduits by area, the hooks by the count
they are listed for, where 100% is all of it.

```pycon
>>> from ictdesign.routing.views import iso
>>> # See the first and last bundle in 3D
>>> routed = iso(graph, [done.placed[0].route, done.placed[-1].route], layout=way, marks=False)
```

<!-- output: routed as guide-lines.svg -->
![Two bundles in three dimensions, from one cabinet to the other, along a tray, through a conduit each, a tray again and J-hooks](images/guide-lines.svg)

## Check it after a change

Move the hooks half a meter away, and the check says where the route no longer holds together:

```pycon
>>> from dataclasses import replace
>>> # Move the hooks away, and the gap is found
>>> way.pathways[-1] = replace(last, points=((11000, 1500), (15500, 1500)))
>>> for problem in guide_lines.check(way):
...     print(problem.message)
Route 1 breaks between T-1 after and H-1: they are 500 mm apart, and cables can cross 152 mm at most.
```

It also finds a pathway that has left the line, and a corner between two pathways, where nothing holds the cables to a bend. Draw the line
through the pathways of one route only, and check the load on the hooks [on its own](check-j-hooks.md).
