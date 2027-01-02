---
index: 138
group: "Spaces and data halls"
summary: "run trays under a raised floor: the space between the slab and the stringers, trays moved clear of the pedestals, crossings at separate heights, power kept apart from telecom, and cable cutouts in the panels."
---

# Run trays under a raised floor

In many older halls the cables still run under the floor, between the pedestals. This recipe checks
the trays of a small colocation suite against its floor, moves the ones that don't fit, and cuts the
panels where cables come up. It uses
[`pathways.underfloor`](../reference/pathways/underfloor.md) with the floor of
[Frame a raised floor and check its loads](raised-floor.md).

## Draw the trays

Two rows of six cabinets stand on a floor 450 mm over the slab. A 12 in basket tray runs under each row,
a third one joins them, and a power wireway crosses it. A pathway's height is that of its underside over the
finished floor, so it is negative here:

```pycon
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, RackGroup, Structure, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A room with a raised floor
>>> kind = rack_type("generic-cabinet-42u-600x1070")
>>> suite = Floor(
...     "Suite 4",
...     rect(0, 0, 7200, 6000),
...     structure=Structure(raised_floor_mm=450, tile_mm=600),
...     ceiling_mm=3000,
... )
>>> # Two rows of cabinets
>>> racks = [
...     PlacedRack(
...         Rack(kind, name=f"R{n}-{i + 1}"),
...         1200 + 600 * i,
...         y_mm,
...         facing,
...         RackGroup(f"row-{n}", f"Row {n}"),
...     )
...     for n, y_mm, facing in ((1, 1200, "north"), (2, 3600, "south"))
...     for i in range(6)
... ]
>>> # A basket tray under the floor
>>> def tray(name, start, end):
...     return Pathway(
...         name, (start, end), 304.8, -220, "underfloor", depth_mm=101.6, product="generic:basket-12x4"
...     )
>>> # Three trays, and a power pathway
>>> trays = [
...     tray("Row 1", (600, 2100), (5400, 2100)),
...     tray("Row 2", (600, 3900), (5400, 3900)),
...     tray("Link", (5400, 2100), (5400, 3900)),
...     Pathway(
...         "Power",
...         ((600, 2700), (6600, 2700)),
...         101.6,
...         -250,
...         "underfloor",
...         "power",
...         depth_mm=101.6,
...         product="generic:wireway-4x4",
...     ),
... ]
```

## See what is in the way

`space` gives the height from the slab to the stringers, and the width from one post to the next.
`check_underfloor` then compares each tray with them:

```pycon
>>> from ictdesign.pathways.underfloor import check_underfloor, space, underfloor_plan
>>> from ictdesign.spaces.raised_floor import RaisedFloor, rack_load
>>> # Put it all in the room
>>> layout = Layout(suite, racks=racks, pathways=trays, power_separation_mm=100)
>>> # The panels and posts of its floor
>>> floor = RaisedFloor.of(layout)
>>> # The height under it, and the gap between posts
>>> space(floor).clear_mm, space(floor).between_mm
(375.0, 577.8)
>>> # What doesn't fit
>>> for problem in check_underfloor(floor, trays):
...     print(problem.message)
Row 1 is 43 mm under the stringers; leave 50 mm.
Row 2 is 43 mm under the stringers; leave 50 mm.
Link runs into 3 pedestals (P62, P75, P88). Move it: see between_posts.
Link is 43 mm under the stringers; leave 50 mm.
Link and Power cross at one height. Put one of them 72 mm higher or lower.
>>> # What the cabinets weigh
>>> cabinets = [rack_load(r, r.rack.name) for r in racks]
>>> # Draw it
>>> d = underfloor_plan(floor, layout, cabinets, title="As drawn")
```

<!-- output: d as underfloor-as-drawn.svg -->
![The suite's floor in plan with two rows of cabinets, blue trays under them joined by a third, a red power wireway across it, and red rings round the pedestals the link runs into](images/underfloor-as-drawn.svg)

The panel and stringer take 75 mm here, and a tray stays 50 mm under them so that hands and cables
fit. Those two are our own numbers, not a standard's: use the ones for your floor.

## Move the trays

`between_posts` moves each tray to the nearest lane between the posts. The ends that join another
tray follow it. It doesn't choose the heights of a crossing, so the power wireway is set down near the
slab here:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.pathways.underfloor import between_posts, underfloor_section
>>> # Move the trays between the posts
>>> moved = between_posts(floor, trays)
>>> # The new place of one of them
>>> moved[2].points, moved[2].elevation_mm
(((5614, 2100), (5614, 3900)), -226.6)
>>> # Lower the power pathway
>>> moved[3] = replace(moved[3], elevation_mm=-430)
>>> # An empty list: it all fits
>>> check_underfloor(floor, moved)
[]
```

Telecom and power are kept apart by the layout's own check, with the distance the project asks for,
100 mm here:

```pycon
>>> # Telecom and power, before and after
>>> after = Layout(suite, racks=racks, pathways=moved, power_separation_mm=100)
>>> for name, lay in (("as drawn", layout), ("moved", after)):
...     print(name, [p.message for p in lay.check() if p.kind == "separation"])
as drawn ['Link is 0 mm from Power; keep 100 mm between telecom and power.']
moved []
```

## Cut the panels for cables

A brush grommet closes the hole round the cables, so that cold air stays under the floor. `cutout`
gives the opening its maker asks for, in the middle of a panel or at one side:

```pycon
>>> from ictdesign.pathways.underfloor import check_cutouts, cutout, with_cutouts
>>> # Cut a panel behind each cabinet
>>> behind = [cutout(floor, f"A{c}{row}") for row in ("04", "07") for c in "CDEFGH"]
>>> # Put the openings in the floor
>>> floor = with_cutouts(floor, behind)
>>> # An empty list: the panels can take it
>>> check_cutouts(floor)
[]
>>> # How many panels are cut
>>> sum(t.cut for t in floor.tiles)
12
>>> # Draw it
>>> d = underfloor_plan(floor, after, cabinets, title="Trays moved, panels cut")
```

<!-- output: d as underfloor-moved.svg -->
![The same plan with the link moved one lane right, clear of the pedestals, and a cutout in the panel under the rear of each cabinet](images/underfloor-moved.svg)

A panel with a cutout counts as cut. Makers rate whole panels, so ask yours what a cut one carries
and whether it needs more support.

```pycon
>>> from ictdesign.spaces.hall import SectionLine
>>> # Cut through the room at x = 1.5 m
>>> line = SectionLine("A", (1500, 1200), (1500, 4800))
>>> # Draw the section
>>> d = underfloor_section(floor, after, line, title="Section at x = 1.5 m")
```

<!-- output: d as underfloor-section.svg -->
![A section through the floor: the slab, pedestals, stringers and panels, a tray high under each row, and the power wireway low between them](images/underfloor-section.svg)

## Hold the trays

Trays can stand on the slab or hang on brackets clamped to the pedestals.
[`pathways.components`](../reference/pathways/components.md) places the stands, and `check_stands`
finds those that land on a pedestal's base plate. None do here, since `between_posts` clears the
base plates as well where the tray leaves room for them:

```pycon
>>> from ictdesign.pathways.components import components
>>> from ictdesign.pathways.underfloor import check_stands
>>> # The stands under the trays
>>> stands = [c for c in components(after) if c.mount == "stand"]
>>> len(stands)
14
>>> # An empty list: they all fit
>>> check_stands(floor, stands)
[]
```

`bracket_loads` shares
each tray's full rated load over the posts at both its sides, as the checks of trapezes and racking do
overhead. A wireway has no rated load, so give its weight with its cables, here 15 kg a meter:

```pycon
>>> from ictdesign.pathways.underfloor import bracket_loads, check_brackets
>>> # The weight each floor post takes
>>> loads, unknown = bracket_loads(floor, after, kg_per_m={"Power": 15})
>>> # An empty list: every tray's weight is known
>>> unknown
[]
>>> # The post that carries most
>>> max(loads, key=lambda b: b.load_kn)
BracketLoad(pathway='Link', pedestal='P75', load_kn=0.594, bracket='', most_kn=None)
>>> # An empty list: none are over
>>> check_brackets(loads)
[]
```

Fiber raceway can take one arm on the nearer pedestal instead: see
[Run patch cords in fiber raceway](fiber-raceway.md#hold-it-store-slack-and-reach-the-racks).

The bracket's rating is its maker's for one bracket. Whether the pedestals can take the trays as well
as the cabinets is a question for the floor's maker.

## Learn more

- [Plan what runs under a hall's raised floor](plan-underfloor.md): these trays laid by the hall planner.
- [Bond a raised floor](raised-floor-bonding.md): the grid that bonds the pedestals, racks and trays.
- [Frame a raised floor and check its loads](raised-floor.md): pedestals, stringers and panels.
- [Bring racks in over a raised floor](raised-floor-access.md): ramps, doors and stronger panels.
- [Route cables through a data hall's trays](tray-routing.md): the cables in these trays, and how full
  they are.
- [Cool a room through a raised floor](raised-floor-airflow.md): how much of the space for air the trays
  take.
- [Fit a cage onto an existing raised floor](raised-floor-retrofit.md): all of these checks on one job, in the
  order of the work.
